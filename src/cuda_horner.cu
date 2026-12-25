// T3-1: CUDA K1 Pair Dictionary + K2 256KB Blocked Bloom + K4 Horner3/4 prototype.
// Also contains a host CPU reference enumerator (--cpu-ref) for exact set comparison.
//
// Build:
//   nvcc -O3 -std=c++17 -arch=sm_89 -ccbin "<MSVC cl.exe>" performance_lab/cuda_horner.cu -o performance_lab/cuda_horner.exe
// Run:
//   cuda_horner.exe --contexts performance_lab/horner_contexts.txt --out performance_lab/cuda_horner_out.txt
//   cuda_horner.exe --cpu-ref  performance_lab/horner_contexts.txt --out performance_lab/cpu_ref_out.txt
#include <cuda_runtime.h>
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <string>
#include <unordered_map>
#include <vector>

using u64 = unsigned long long;

#define MAX_LEAVES 288
#define MAX_V 512
#define HASH_BITS 18
#define HASH_SIZE (1u << HASH_BITS)
#define BLOOM_BLOCKS 4096
#define BLOOM_U64 (BLOOM_BLOCKS * 8)

struct Context {
    u64 T, L;
    uint32_t m, width, vcnt;
    u64 leaves[MAX_LEAVES];
    u64 vvals[MAX_V];
    u64 linv[MAX_LEAVES];
    uint8_t lshift[MAX_LEAVES];
};

struct YRec {
    u64 y, yinv;
    uint32_t ctx;
    uint16_t a;
    uint8_t yshift, pad;
};

struct Cand3 {
    u64 y, z;
    uint32_t ctx;
    uint16_t a, b, pi, pj;
};

struct Cand4 {
    u64 y, z, s;
    uint32_t ctx;
    uint16_t a, b, c, pi, pj;
};

// ---------------------------------------------------------------- host exact arithmetic (reference + host tables)
struct DivMagic { u64 m_inv; uint8_t shift; };
static inline int ctz64Host(u64 x) { int n = 0; while (!(x & 1ULL)) { x >>= 1; ++n; } return n; }
static inline DivMagic makeMagic(u64 a) {
    if (a > 1) {
        uint8_t s = (uint8_t)ctz64Host(a);
        u64 m = a >> s;
        u64 inv = m;
        for (int k = 0; k < 5; ++k) inv *= 2ULL - m * inv;
        return {inv, s};
    }
    return {1, 0};
}
static inline u64 mulhi64(u64 a, u64 b) {
    u64 al = (uint32_t)a, ah = a >> 32, bl = (uint32_t)b, bh = b >> 32;
    u64 ll = al * bl, lh = al * bh, hl = ah * bl, hh = ah * bh;
    u64 mid = (ll >> 32) + (uint32_t)lh + (uint32_t)hl;
    return hh + (lh >> 32) + (hl >> 32) + (mid >> 32);
}
static inline bool exactDiv(u64 x, u64 a, const DivMagic& dm, u64& q_out) {
    u64 y = x * dm.m_inv;
    u64 q = dm.shift ? ((y >> dm.shift) | (y << (64 - dm.shift))) : y;
    if (mulhi64(q, a) == 0 && q * a == x) { q_out = q; return true; }
    return false;
}
template <class F>
static inline void operandsHost(u64 x, u64 a, u64 limit, const DivMagic& dm_x, const DivMagic& dm_a, F visit) {
    if (x != a) visit(x > a ? x - a : a - x);
    if (x + a <= limit) visit(x + a);
    if (a > 1 && x > 1) { u64 hi = mulhi64(x, a), lo = x * a; if (hi == 0 && lo <= limit) visit(lo); }
    if (x > a && a > 1) { u64 q; if (exactDiv(x, a, dm_a, q)) visit(q); }
    if (a > x && x > 1) { u64 q; if (exactDiv(a, x, dm_x, q)) visit(q); }
}
static bool inVHost(const Context& c, u64 v) {
    return std::binary_search(c.vvals, c.vvals + c.vcnt, v);
}

// ---------------------------------------------------------------- device exact arithmetic
__device__ inline void makeMagicDev(u64 a, u64& inv, int& shift) {
    if (a > 1) {
        int s = __ffsll((long long)a) - 1;
        u64 m = a >> s;
        u64 x = m;
        #pragma unroll
        for (int k = 0; k < 5; ++k) x *= (2ULL - m * x);
        inv = x; shift = s;
    } else { inv = 1; shift = 0; }
}
__device__ inline u64 rotr64(u64 x, int s) { return s ? ((x >> s) | (x << (64 - s))) : x; }
__device__ inline bool exactDivDev(u64 x, u64 a, u64 inv, int shift, u64& q_out) {
    u64 q = rotr64(x * inv, shift);
    u64 hi = __umul64hi(q, a);
    if (hi == 0 && q * a == x) { q_out = q; return true; }
    return false;
}
template <class F>
__device__ inline void operandsDev(u64 x, u64 a, u64 L, u64 invx, int sx, u64 inva, int sa, F f) {
    if (x != a) f(x > a ? x - a : a - x);
    u64 sum = x + a;
    if (sum <= L) f(sum);
    if (a > 1 && x > 1) {
        u64 hi = __umul64hi(x, a);
        u64 lo = x * a;
        if (hi == 0 && lo <= L) f(lo);
    }
    if (x > a && a > 1) { u64 q; if (exactDivDev(x, a, inva, sa, q)) f(q); }
    if (a > x && x > 1) { u64 q; if (exactDivDev(a, x, invx, sx, q)) f(q); }
}
__device__ inline bool inVDev(const Context& c, u64 v) {
    int lo = 0, hi = (int)c.vcnt - 1;
    while (lo <= hi) {
        int mid = (lo + hi) >> 1;
        u64 x = c.vvals[mid];
        if (x == v) return true;
        if (x < v) lo = mid + 1; else hi = mid - 1;
    }
    return false;
}
__device__ inline u64 rowHash(u64 v) { return v * 0x9E3779B97F4A7C15ULL; }
__device__ inline u64 fastHashDev(u64 x) { x *= 0x9E3779B97F4A7C15ULL; x ^= x >> 32; return x; }
__device__ inline bool bloomHas(const u64* bl, u64 v) {
    u64 h = fastHashDev(v);
    uint32_t b = (uint32_t)((h >> 52) & (BLOOM_BLOCKS - 1));
    const u64* w = bl + (size_t)b * 8;
    return (((w[(h >> 0) & 7] >> ((h >> 3) & 63)) &
             (w[(h >> 9) & 7] >> ((h >> 12) & 63)) &
             (w[(h >> 18) & 7] >> ((h >> 21) & 63)) &
             (w[(h >> 27) & 7] >> ((h >> 30) & 63))) & 1ULL) != 0;
}
__device__ inline bool tableFind(const u64* tv, const uint32_t* ts, const u64* bl, u64 v, uint32_t& src) {
    if (!bloomHas(bl, v)) return false;
    uint32_t slot = (uint32_t)(rowHash(v) >> (64 - HASH_BITS));
    for (;;) {
        u64 x = __ldg(&tv[slot]);
        if (x == v) { src = __ldg(&ts[slot]); return true; }
        if (x == 0) return false;
        slot = (slot + 1) & (HASH_SIZE - 1);
    }
}

// ---------------------------------------------------------------- K1: Pair Dictionary Gen
__global__ void k1_pairgen(const Context* __restrict__ ctxs, int B, u64* __restrict__ tabVal,
                           uint32_t* __restrict__ tabSrc) {
    int c = blockIdx.y;
    if (c >= B) return;
    const Context& C = ctxs[c];
    int m = (int)C.m;
    int total = m * (m + 1) / 2;
    u64* tv = tabVal + (size_t)c * HASH_SIZE;
    uint32_t* ts = tabSrc + (size_t)c * HASH_SIZE;
    for (int idx = blockIdx.x * blockDim.x + threadIdx.x; idx < total; idx += gridDim.x * blockDim.x) {
        int i = (int)((sqrt(8.0 * idx + 1.0) - 1.0) / 2.0);
        while ((i + 1) * (i + 2) / 2 <= idx) ++i;
        while (i * (i + 1) / 2 > idx) --i;
        int j = idx - i * (i + 1) / 2;
        u64 x = C.leaves[i], a = C.leaves[j];
        uint32_t src = ((uint32_t)i << 16) | (uint32_t)j;
        operandsDev(x, a, C.L, C.linv[i], (int)C.lshift[i], C.linv[j], (int)C.lshift[j], [&](u64 v) {
            if (v == 0 || inVDev(C, v)) return;
            uint32_t slot = (uint32_t)(rowHash(v) >> (64 - HASH_BITS));
            for (;;) {
                u64 old = atomicCAS(&tv[slot], 0ULL, v);
                if (old == 0) { ts[slot] = src; break; }
                if (old == v) break;
                slot = (slot + 1) & (HASH_SIZE - 1);
            }
        });
    }
}

// ---------------------------------------------------------------- K2: 256KB Blocked Bloom build
__global__ void k2_bloom(int B, const u64* __restrict__ tabVal, u64* __restrict__ bloom) {
    int c = blockIdx.y;
    if (c >= B) return;
    const u64* tv = tabVal + (size_t)c * HASH_SIZE;
    u64* bl = bloom + (size_t)c * BLOOM_U64;
    for (uint32_t idx = blockIdx.x * blockDim.x + threadIdx.x; idx < HASH_SIZE; idx += gridDim.x * blockDim.x) {
        u64 v = tv[idx];
        if (!v) continue;
        u64 h = fastHashDev(v);
        uint32_t b = (uint32_t)((h >> 52) & (BLOOM_BLOCKS - 1));
        u64* w = bl + (size_t)b * 8;
        atomicOr(&w[(h >> 0) & 7], 1ULL << ((h >> 3) & 63));
        atomicOr(&w[(h >> 9) & 7], 1ULL << ((h >> 12) & 63));
        atomicOr(&w[(h >> 18) & 7], 1ULL << ((h >> 21) & 63));
        atomicOr(&w[(h >> 27) & 7], 1ULL << ((h >> 30) & 63));
    }
}

// ---------------------------------------------------------------- K4a: Horner outer inverse (target, leaf[a]) -> y
__global__ void k4a_y(const Context* __restrict__ ctxs, int B, YRec* __restrict__ ys, uint32_t* yCount,
                      uint32_t yCap, uint32_t* yOverflow, int maxWidth) {
    int c = blockIdx.y;
    if (c >= B) return;
    const Context& C = ctxs[c];
    int a = blockIdx.x * blockDim.x + threadIdx.x;
    if (a >= (int)C.width || a >= maxWidth) return;
    u64 invT; int sT;
    makeMagicDev(C.T, invT, sT);
    operandsDev(C.T, C.leaves[a], C.L, invT, sT, C.linv[a], (int)C.lshift[a], [&](u64 y) {
        if (y == 0 || inVDev(C, y)) return;
        uint32_t k = atomicAdd(yCount, 1u);
        if (k < yCap) {
            YRec r;
            r.y = y; r.ctx = (uint32_t)c; r.a = (uint16_t)a;
            u64 inv; int sh; makeMagicDev(y, inv, sh);
            r.yinv = inv; r.yshift = (uint8_t)sh; r.pad = 0;
            ys[k] = r;
        } else {
            atomicAdd(yOverflow, 1u);
        }
    });
}

// ---------------------------------------------------------------- K4b: Horner3/4 expansion
__global__ void k4_horner(const Context* __restrict__ ctxs, int B, const YRec* __restrict__ ys, uint32_t ny,
                          const u64* __restrict__ tabVal, const uint32_t* __restrict__ tabSrc,
                          const u64* __restrict__ bloom,
                          Cand3* __restrict__ out3, uint32_t* cnt3, uint32_t cap3, uint32_t* ov3,
                          Cand4* __restrict__ out4, uint32_t* cnt4, uint32_t cap4, uint32_t* ov4) {
    uint32_t yi = blockIdx.y;
    if (yi >= ny) return;
    YRec yr = ys[yi];
    int ci = (int)yr.ctx;
    if (ci >= B) return;
    const Context& C = ctxs[ci];
    int b = blockIdx.x * blockDim.x + threadIdx.x;
    if (b >= (int)C.m) return;
    const u64* tv = tabVal + (size_t)ci * HASH_SIZE;
    const uint32_t* ts = tabSrc + (size_t)ci * HASH_SIZE;
    const u64* bl = bloom + (size_t)ci * BLOOM_U64;

    operandsDev(yr.y, C.leaves[b], C.L, yr.yinv, (int)yr.yshift, C.linv[b], (int)C.lshift[b], [&](u64 z) {
        if (z == 0) return;
        uint32_t srcZ = 0;
        if (tableFind(tv, ts, bl, z, srcZ)) {
            uint32_t k = atomicAdd(cnt3, 1u);
            if (k < cap3) {
                Cand3 cd;
                cd.y = yr.y; cd.z = z; cd.ctx = (uint32_t)ci;
                cd.a = yr.a; cd.b = (uint16_t)b; cd.pi = (uint16_t)(srcZ >> 16); cd.pj = (uint16_t)(srcZ & 0xFFFF);
                out3[k] = cd;
            } else atomicAdd(ov3, 1u);
        }
        if (inVDev(C, z)) return;
        u64 invZ; int sZ;
        makeMagicDev(z, invZ, sZ);
        for (int c = 0; c < (int)C.m; ++c) {
            operandsDev(z, C.leaves[c], C.L, invZ, sZ, C.linv[c], (int)C.lshift[c], [&](u64 s) {
                if (s == 0) return;
                uint32_t srcS = 0;
                if (tableFind(tv, ts, bl, s, srcS)) {
                    uint32_t k = atomicAdd(cnt4, 1u);
                    if (k < cap4) {
                        Cand4 cd;
                        cd.y = yr.y; cd.z = z; cd.s = s; cd.ctx = (uint32_t)ci;
                        cd.a = yr.a; cd.b = (uint16_t)b; cd.c = (uint16_t)c;
                        cd.pi = (uint16_t)(srcS >> 16); cd.pj = (uint16_t)(srcS & 0xFFFF);
                        out4[k] = cd;
                    } else atomicAdd(ov4, 1u);
                }
            });
        }
    });
}

// ---------------------------------------------------------------- host helpers
static bool loadContexts(const std::string& path, std::vector<Context>& out) {
    std::ifstream in(path);
    if (!in) { std::cerr << "cannot open " << path << "\n"; return false; }
    char tag;
    while (in >> tag) {
        if (tag != 'C') { std::string line; std::getline(in, line); continue; }
        Context c{};
        if (!(in >> c.T >> c.L >> c.m >> c.width >> c.vcnt)) break;
        for (uint32_t i = 0; i < c.m; ++i) in >> c.leaves[i];
        for (uint32_t i = 0; i < c.vcnt; ++i) in >> c.vvals[i];
        std::sort(c.vvals, c.vvals + c.vcnt);
        for (uint32_t i = 0; i < c.m; ++i) {
            DivMagic dm = makeMagic(c.leaves[i]);
            c.linv[i] = dm.m_inv; c.lshift[i] = dm.shift;
        }
        out.push_back(c);
    }
    return true;
}

static void cpuReference(const std::vector<Context>& ctxs, const std::string& outPath) {
    std::ofstream out(outPath);
    for (size_t ci = 0; ci < ctxs.size(); ++ci) {
        const Context& C = ctxs[ci];
        std::unordered_map<u64, uint32_t> pairs;
        pairs.reserve((size_t)C.m * C.m * 2);
        std::vector<DivMagic> lm(C.m);
        for (uint32_t i = 0; i < C.m; ++i) lm[i] = makeMagic(C.leaves[i]);
        // Insert in deterministic i,j order; keep first witness.
        for (uint32_t i = 0; i < C.m; ++i)
            for (uint32_t j = 0; j <= i; ++j) {
                uint32_t src = (i << 16) | j;
                operandsHost(C.leaves[i], C.leaves[j], C.L, lm[i], lm[j], [&](u64 v) {
                    if (v == 0 || inVHost(C, v)) return;
                    pairs.emplace(v, src);
                });
            }
        DivMagic dmT = makeMagic(C.T);
        uint32_t width = std::min<uint32_t>(C.width, C.m);
        for (uint32_t a = 0; a < width; ++a) {
            operandsHost(C.T, C.leaves[a], C.L, dmT, lm[a], [&](u64 y) {
                if (y == 0 || inVHost(C, y)) return;
                DivMagic dmY = makeMagic(y);
                for (uint32_t b = 0; b < C.m; ++b) {
                    operandsHost(y, C.leaves[b], C.L, dmY, lm[b], [&](u64 z) {
                        if (z == 0) return;
                        auto it = pairs.find(z);
                        if (it != pairs.end()) {
                            uint32_t src = it->second;
                            out << "H3 " << ci << ' ' << y << ' ' << z << ' ' << a << ' ' << b << ' '
                                << (src >> 16) << ' ' << (src & 0xFFFF) << '\n';
                        }
                        if (inVHost(C, z)) return;
                        DivMagic dmZ = makeMagic(z);
                        for (uint32_t c = 0; c < C.m; ++c) {
                            operandsHost(z, C.leaves[c], C.L, dmZ, lm[c], [&](u64 s) {
                                if (s == 0) return;
                                auto it2 = pairs.find(s);
                                if (it2 != pairs.end()) {
                                    uint32_t src = it2->second;
                                    out << "H4 " << ci << ' ' << y << ' ' << z << ' ' << s << ' ' << a << ' ' << b << ' ' << c
                                        << ' ' << (src >> 16) << ' ' << (src & 0xFFFF) << '\n';
                                }
                            });
                        }
                    });
                }
            });
        }
    }
    out.close();
}

static void checkCuda(cudaError_t e, const char* what) {
    if (e != cudaSuccess) { std::fprintf(stderr, "CUDA error %s: %s\n", what, cudaGetErrorString(e)); std::exit(1); }
}

struct Timings {
    float k1, k2, k4a, k4b, h2d, d2h;
    uint32_t ny, n3, n4, ov3, ov4, yov;
};

static Timings runBatch(const std::vector<Context>& all, int B, int start, bool writeOut,
                        const std::string* outPath, int iters) {
    int maxW = 0, maxM = 0;
    for (int i = 0; i < B; ++i) {
        maxW = std::max(maxW, (int)all[start + i].width <= 0 ? 1 : (int)all[start + i].width);
        maxM = std::max(maxM, (int)all[start + i].m);
    }
    maxW = std::min(maxW, 64);
    std::vector<Context> batch(all.begin() + start, all.begin() + start + B);
    uint32_t ycap = (uint32_t)std::max(1, B * maxW * 6);
    uint32_t cap3 = 1u << 18, cap4 = 1u << 20;

    Context* d_ctx; u64 *d_tv, *d_bl, *d_ys; uint32_t *d_ts, *d_ycnt, *d_yov, *d_cnt3, *d_cnt4, *d_ov3, *d_ov4;
    Cand3* d_c3; Cand4* d_c4;
    checkCuda(cudaMalloc(&d_ctx, sizeof(Context) * B), "malloc ctx");
    checkCuda(cudaMalloc(&d_tv, sizeof(u64) * (size_t)B * HASH_SIZE), "malloc tv");
    checkCuda(cudaMalloc(&d_ts, sizeof(uint32_t) * (size_t)B * HASH_SIZE), "malloc ts");
    checkCuda(cudaMalloc(&d_bl, sizeof(u64) * (size_t)B * BLOOM_U64), "malloc bloom");
    checkCuda(cudaMalloc(&d_ys, sizeof(YRec) * ycap), "malloc ys");
    checkCuda(cudaMalloc(&d_c3, sizeof(Cand3) * cap3), "malloc c3");
    checkCuda(cudaMalloc(&d_c4, sizeof(Cand4) * cap4), "malloc c4");
    checkCuda(cudaMalloc(&d_ycnt, 4), "malloc ycnt");
    checkCuda(cudaMalloc(&d_yov, 4), "malloc yov");
    checkCuda(cudaMalloc(&d_cnt3, 4), "malloc cnt3");
    checkCuda(cudaMalloc(&d_cnt4, 4), "malloc cnt4");
    checkCuda(cudaMalloc(&d_ov3, 4), "malloc ov3");
    checkCuda(cudaMalloc(&d_ov4, 4), "malloc ov4");

    cudaEvent_t ev[6];
    for (auto& e : ev) cudaEventCreate(&e);
    float h2d = 0;
    for (int it = 0; it < iters; ++it) {
        cudaMemset(d_tv, 0, sizeof(u64) * (size_t)B * HASH_SIZE);
        cudaMemset(d_bl, 0, sizeof(u64) * (size_t)B * BLOOM_U64);
        cudaMemset(d_ycnt, 0, 4); cudaMemset(d_yov, 0, 4);
        cudaMemset(d_cnt3, 0, 4); cudaMemset(d_cnt4, 0, 4); cudaMemset(d_ov3, 0, 4); cudaMemset(d_ov4, 0, 4);
        cudaEventRecord(ev[0]);
        checkCuda(cudaMemcpy(d_ctx, batch.data(), sizeof(Context) * B, cudaMemcpyHostToDevice), "h2d");
        cudaEventRecord(ev[1]);
        cudaEventSynchronize(ev[1]);
        float ms = 0; cudaEventElapsedTime(&ms, ev[0], ev[1]);
        if (it == 0) h2d = ms;
    }

    int pairsMax = maxM * (maxM + 1) / 2;
    dim3 g1((pairsMax + 255) / 256, B);
    dim3 g2((HASH_SIZE + 255) / 256, B);
    dim3 g4a((maxW + 127) / 128, B);
    float t1 = 0, t2 = 0, t4a = 0, t4b = 0;
    for (int it = 0; it < iters; ++it) {
        cudaMemset(d_tv, 0, sizeof(u64) * (size_t)B * HASH_SIZE);
        cudaMemset(d_bl, 0, sizeof(u64) * (size_t)B * BLOOM_U64);
        cudaMemset(d_ycnt, 0, 4); cudaMemset(d_yov, 0, 4);
        cudaMemset(d_cnt3, 0, 4); cudaMemset(d_cnt4, 0, 4); cudaMemset(d_ov3, 0, 4); cudaMemset(d_ov4, 0, 4);
        float ms = 0;
        cudaEventRecord(ev[2]);
        k1_pairgen<<<g1, 256>>>(d_ctx, B, d_tv, d_ts);
        cudaEventRecord(ev[3]);
        checkCuda(cudaEventSynchronize(ev[3]), "k1");
        cudaEventElapsedTime(&ms, ev[2], ev[3]); if (it == 0 || ms < t1) t1 = it == 0 ? ms : std::min(t1, ms);
        cudaEventRecord(ev[2]);
        k2_bloom<<<g2, 256>>>(B, d_tv, d_bl);
        cudaEventRecord(ev[3]);
        checkCuda(cudaEventSynchronize(ev[3]), "k2");
        cudaEventElapsedTime(&ms, ev[2], ev[3]); if (it == 0 || ms < t2) t2 = it == 0 ? ms : std::min(t2, ms);
        cudaEventRecord(ev[2]);
        k4a_y<<<g4a, 128>>>(d_ctx, B, (YRec*)d_ys, d_ycnt, ycap, d_yov, maxW);
        cudaEventRecord(ev[3]);
        checkCuda(cudaEventSynchronize(ev[3]), "k4a");
        cudaEventElapsedTime(&ms, ev[2], ev[3]); if (it == 0 || ms < t4a) t4a = it == 0 ? ms : std::min(t4a, ms);
        uint32_t ny = 0; cudaMemcpy(&ny, d_ycnt, 4, cudaMemcpyDeviceToHost);
        if (ny > ycap) ny = ycap;
        dim3 g4b((maxM + 127) / 128, std::max(1u, (unsigned)ny));
        cudaEventRecord(ev[2]);
        k4_horner<<<g4b, 128>>>(d_ctx, B, (const YRec*)d_ys, ny, d_tv, d_ts, d_bl,
                                d_c3, d_cnt3, cap3, d_ov3, d_c4, d_cnt4, cap4, d_ov4);
        cudaEventRecord(ev[3]);
        checkCuda(cudaEventSynchronize(ev[3]), "k4b");
        cudaEventElapsedTime(&ms, ev[2], ev[3]); if (it == 0 || ms < t4b) t4b = it == 0 ? ms : std::min(t4b, ms);
    }
    uint32_t n3 = 0, n4 = 0, ov3 = 0, ov4 = 0, yov = 0, ny = 0;
    cudaMemcpy(&ny, d_ycnt, 4, cudaMemcpyDeviceToHost);
    cudaMemcpy(&n3, d_cnt3, 4, cudaMemcpyDeviceToHost);
    cudaMemcpy(&n4, d_cnt4, 4, cudaMemcpyDeviceToHost);
    cudaMemcpy(&ov3, d_ov3, 4, cudaMemcpyDeviceToHost);
    cudaMemcpy(&ov4, d_ov4, 4, cudaMemcpyDeviceToHost);
    cudaMemcpy(&yov, d_yov, 4, cudaMemcpyDeviceToHost);
    float d2h = 0;
    if (writeOut) {
        uint32_t w3 = std::min(n3, cap3), w4 = std::min(n4, cap4);
        std::vector<Cand3> h3(std::min(n3, cap3));
        std::vector<Cand4> h4(std::min(n4, cap4));
        cudaEventRecord(ev[4]);
        checkCuda(cudaMemcpy(h3.data(), d_c3, sizeof(Cand3) * w3, cudaMemcpyDeviceToHost), "d2h3");
        checkCuda(cudaMemcpy(h4.data(), d_c4, sizeof(Cand4) * w4, cudaMemcpyDeviceToHost), "d2h4");
        cudaEventRecord(ev[5]);
        cudaEventSynchronize(ev[5]);
        cudaEventElapsedTime(&d2h, ev[4], ev[5]);
        std::ofstream out(*outPath);
        for (auto& cd : h3)
            out << "H3 " << (cd.ctx + start) << ' ' << cd.y << ' ' << cd.z << ' ' << cd.a << ' ' << cd.b << ' '
                << cd.pi << ' ' << cd.pj << '\n';
        for (auto& cd : h4)
            out << "H4 " << (cd.ctx + start) << ' ' << cd.y << ' ' << cd.z << ' ' << cd.s << ' ' << cd.a << ' '
                << cd.b << ' ' << cd.c << ' ' << cd.pi << ' ' << cd.pj << '\n';
        out.close();
    }
    Timings t{t1, t2, t4a, t4b, h2d, d2h, std::min(ny, ycap), n3, n4, ov3, ov4, yov};
    for (auto& e : ev) cudaEventDestroy(e);
    cudaFree(d_ctx); cudaFree(d_tv); cudaFree(d_ts); cudaFree(d_bl); cudaFree(d_ys);
    cudaFree(d_c3); cudaFree(d_c4); cudaFree(d_ycnt); cudaFree(d_yov);
    cudaFree(d_cnt3); cudaFree(d_cnt4); cudaFree(d_ov3); cudaFree(d_ov4);
    return t;
}

int main(int argc, char** argv) {
    std::string ctxPath, outPath;
    bool cpuRef = false;
    int benchIters = 3;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--contexts" && i + 1 < argc) ctxPath = argv[++i];
        else if (a == "--out" && i + 1 < argc) outPath = argv[++i];
        else if (a == "--cpu-ref") cpuRef = true;
        else if (a == "--iters" && i + 1 < argc) benchIters = std::atoi(argv[++i]);
    }
    if (ctxPath.empty() || outPath.empty()) {
        std::fprintf(stderr, "usage: cuda_horner --contexts <file> --out <file> [--cpu-ref] [--iters N]\n");
        return 2;
    }
    std::vector<Context> ctxs;
    if (!loadContexts(ctxPath, ctxs)) return 1;
    std::printf("loaded contexts=%zu\n", ctxs.size());
    if (cpuRef) {
        auto t0 = std::chrono::steady_clock::now();
        cpuReference(ctxs, outPath);
        double s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        std::printf("cpu_ref done in %.3fs -> %s\n", s, outPath.c_str());
        return 0;
    }
    // Correctness run: one batch with all contexts (up to 32; if more, chunk).
    if (ctxs.size() <= 32) {
        Timings t = runBatch(ctxs, (int)ctxs.size(), 0, true, &outPath, 1);
        std::printf("correctness B=%zu K1=%.3f K2=%.3f K4a=%.3f K4b=%.3f h2d=%.3f d2h=%.3f ms ny=%u n3=%u n4=%u ov3=%u ov4=%u yov=%u\n",
                    ctxs.size(), t.k1, t.k2, t.k4a, t.k4b, t.h2d, t.d2h, t.ny, t.n3, t.n4, t.ov3, t.ov4, t.yov);
    }
    // Benchmark B=1,4,8,16,32 (pad by repeating contexts if fewer; we expect >=32 exported).
    int bsizes[] = {1, 4, 8, 16, 32};
    for (int targetB : bsizes) {
        if ((int)ctxs.size() < targetB) continue;
        Timings t = runBatch(ctxs, targetB, 0, false, &outPath, benchIters);
        double total = t.k1 + t.k2 + t.k4a + t.k4b;
        std::printf("BENCH B=%d K1=%.3f K2=%.3f K4a=%.3f K4b=%.3f total_kernel=%.3f h2d=%.3f ms ny=%u n3=%u n4=%u ov3=%u ov4=%u yov=%u\n",
                    targetB, t.k1, t.k2, t.k4a, t.k4b, total, t.h2d, t.ny, t.n3, t.n4, t.ov3, t.ov4, t.yov);
    }
    return 0;
}
