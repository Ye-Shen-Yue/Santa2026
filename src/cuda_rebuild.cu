// Santa2026 CUDA batch DLL: reusable asynchronous Horner3/4 candidate generator.
//
// Independent implementation derived from the K1 PairGen / K2 256KB Blocked Bloom /
// K4a / K4b kernels in src/cuda_horner.cu.  This file has its own kernels and host
// orchestration (pinned host staging + 1 or 2 non-blocking CUDA streams) and exposes
// the C ABI in src/cuda_rebuild.h.
//
// Build:
//   nvcc -shared -O3 -std=c++17 -arch=sm_89 \
//        -ccbin "<MSVC cl.exe>" src/cuda_rebuild.cu -o build/cuda_rebuild.dll

#define SANTA_CUDA_REBUILD_BUILD
#include "cuda_rebuild.h"

#include <cuda_runtime.h>

#include <algorithm>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

using u64 = unsigned long long;

#define MAX_LEAVES 288
#define MAX_V 512
#define HASH_BITS 18
#define HASH_SIZE (1u << HASH_BITS)
#define BLOOM_BLOCKS 4096
#define BLOOM_U64 (BLOOM_BLOCKS * 8)
#define CAP3 (1u << 15)  // 32768 H3 candidates / batch-context-set
#define CAP4 (1u << 17)  // 131072 H4 candidates / batch-context-set

static_assert(sizeof(GpuContextDesc) == 48, "GpuContextDesc ABI");
static_assert(sizeof(GpuCand3) == 32, "GpuCand3 ABI");
static_assert(sizeof(GpuCand4) == 40, "GpuCand4 ABI");
static_assert(sizeof(GpuBatchResult) == 72, "GpuBatchResult ABI");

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
    uint32_t reserved;
};

struct Cand4 {
    u64 y, z, s;
    uint32_t ctx;
    uint16_t a, b, c, pi, pj;
    uint16_t reserved;
};

static_assert(sizeof(YRec) == 24, "YRec layout");
static_assert(sizeof(Cand3) == sizeof(GpuCand3), "Cand3 layout");
static_assert(sizeof(Cand4) == sizeof(GpuCand4), "Cand4 layout");

// ---------------------------------------------------------------- host helpers
static inline int ctz64Host(u64 x) {
    int n = 0;
    while (!(x & 1ULL)) { x >>= 1; ++n; }
    return n;
}

static inline void makeMagicHost(u64 a, u64& inv, uint8_t& shift) {
    if (a > 1) {
        uint8_t s = (uint8_t)ctz64Host(a);
        u64 m = a >> s;
        u64 x = m;
        for (int k = 0; k < 5; ++k) x *= (2ULL - m * x);
        inv = x;
        shift = s;
    } else {
        inv = 1;
        shift = 0;
    }
}

// ---------------------------------------------------------------- device exact arithmetic
__device__ inline void makeMagicDev(u64 a, u64& inv, int& shift) {
    if (a > 1) {
        int s = __ffsll((long long)a) - 1;
        u64 m = a >> s;
        u64 x = m;
        #pragma unroll
        for (int k = 0; k < 5; ++k) x *= (2ULL - m * x);
        inv = x;
        shift = s;
    } else {
        inv = 1;
        shift = 0;
    }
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
// ny is read from device memory so the kernel can be launched on the stream without
// a host synchronization between K4a and K4b; grid.y is the fixed cap yCap.
__global__ void k4_horner(const Context* __restrict__ ctxs, int B, const YRec* __restrict__ ys, uint32_t yCap,
                          const uint32_t* __restrict__ nyDev, const u64* __restrict__ tabVal,
                          const uint32_t* __restrict__ tabSrc, const u64* __restrict__ bloom,
                          Cand3* __restrict__ out3, uint32_t* cnt3, uint32_t cap3, uint32_t* ov3,
                          Cand4* __restrict__ out4, uint32_t* cnt4, uint32_t cap4, uint32_t* ov4) {
    uint32_t ny = *nyDev;
    if (ny > yCap) ny = yCap;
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
                cd.reserved = 0;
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
                        cd.reserved = 0;
                        out4[k] = cd;
                    } else atomicAdd(ov4, 1u);
                }
            });
        }
    });
}

// ---------------------------------------------------------------- DLL engine state
namespace {

constexpr int kMaxSlots = 2;

enum CountSlot {
    C_YCNT = 0,
    C_YOV = 1,
    C_N3 = 2,
    C_N4 = 3,
    C_OV3 = 4,
    C_OV4 = 5,
    C_COUNT = 6
};

struct Slot {
    cudaStream_t stream = nullptr;
    Context* h_in = nullptr;   // pinned
    u64* d_tv = nullptr;
    uint32_t* d_ts = nullptr;
    u64* d_bl = nullptr;
    Context* d_ctx = nullptr;
    YRec* d_ys = nullptr;
    Cand3* d_c3 = nullptr;
    Cand4* d_c4 = nullptr;
    uint32_t* d_cnt = nullptr;
    Cand3* h_out3 = nullptr;   // pinned
    Cand4* h_out4 = nullptr;   // pinned
    uint32_t* h_cnt = nullptr; // pinned
    cudaEvent_t ev[7] = {};
    bool ev_created[7] = {};
    enum Phase { FREE = 0, BUSY1 = 1, BUSY2 = 2, READY = 3 };
    Phase phase = FREE;
    uint64_t batch_id = 0;
};

struct Batch {
    uint64_t id = 0;
    int B = 0;
    std::vector<Context> ctxs;
    double submit_ms = 0.0;
    enum State { PENDING = 0, LAUNCHED = 1, DONE = 2 };
    State state = PENDING;
    int slot = -1;
    int error_code = 0;
    uint32_t ycap = 0;
    uint32_t ny = 0, n3 = 0, n4 = 0, ov3 = 0, ov4 = 0, yov = 0;
    const Cand3* h3 = nullptr;
    const Cand4* h4 = nullptr;
    float memset_ms = 0, h2d_ms = 0, kernel_ms = 0, d2h_ms = 0;
    float total_gpu_ms = 0, e2e_ms = 0, cnt_copy_ms = 0;
};

struct Engine {
    bool initialized = false;
    int max_batch = 0;
    int num_streams = 0;
    int slot_count = 0;
    cudaStream_t streams[2] = {nullptr, nullptr};
    bool stream_created[2] = {false, false};
    Slot slots[kMaxSlots];
    std::unordered_map<uint64_t, Batch> batches;
    std::deque<uint64_t> pending;
    uint64_t next_id = 1;
    std::string last_error;
    std::mutex mu;
};

Engine g_eng;

double nowMs() {
    using namespace std::chrono;
    return duration<double, std::milli>(steady_clock::now().time_since_epoch()).count();
}

void setErrLocked(const char* msg) {
    g_eng.last_error = msg ? msg : "unknown error";
}

void setCudaErrLocked(const char* what, cudaError_t e) {
    char buf[256];
    std::snprintf(buf, sizeof(buf), "%s: %s", what, cudaGetErrorString(e));
    g_eng.last_error = buf;
}

bool eventElapsedMs(cudaEvent_t a, cudaEvent_t b, float& out) {
    float ms = 0.0f;
    cudaError_t e = cudaEventElapsedTime(&ms, a, b);
    if (e != cudaSuccess) return false;
    out = ms;
    return true;
}

void freeSlot(Slot& s) {
    for (int i = 0; i < 7; ++i) {
        if (s.ev_created[i]) {
            cudaEventDestroy(s.ev[i]);
            s.ev[i] = nullptr;
            s.ev_created[i] = false;
        }
    }
    if (s.h_in) { cudaFreeHost(s.h_in); s.h_in = nullptr; }
    if (s.h_out3) { cudaFreeHost(s.h_out3); s.h_out3 = nullptr; }
    if (s.h_out4) { cudaFreeHost(s.h_out4); s.h_out4 = nullptr; }
    if (s.h_cnt) { cudaFreeHost(s.h_cnt); s.h_cnt = nullptr; }
    if (s.d_tv) { cudaFree(s.d_tv); s.d_tv = nullptr; }
    if (s.d_ts) { cudaFree(s.d_ts); s.d_ts = nullptr; }
    if (s.d_bl) { cudaFree(s.d_bl); s.d_bl = nullptr; }
    if (s.d_ctx) { cudaFree(s.d_ctx); s.d_ctx = nullptr; }
    if (s.d_ys) { cudaFree(s.d_ys); s.d_ys = nullptr; }
    if (s.d_c3) { cudaFree(s.d_c3); s.d_c3 = nullptr; }
    if (s.d_c4) { cudaFree(s.d_c4); s.d_c4 = nullptr; }
    if (s.d_cnt) { cudaFree(s.d_cnt); s.d_cnt = nullptr; }
    s.phase = Slot::FREE;
    s.batch_id = 0;
}

bool allocSlot(Slot& s, int maxBatch) {
    s = Slot{};
    bool ok = true;
    const size_t maxYCap = (size_t)maxBatch * 64 * 6;
    if (ok) ok = (cudaHostAlloc((void**)&s.h_in, sizeof(Context) * (size_t)maxBatch, cudaHostAllocDefault) == cudaSuccess);
    if (ok) ok = (cudaHostAlloc((void**)&s.h_out3, sizeof(Cand3) * (size_t)CAP3, cudaHostAllocDefault) == cudaSuccess);
    if (ok) ok = (cudaHostAlloc((void**)&s.h_out4, sizeof(Cand4) * (size_t)CAP4, cudaHostAllocDefault) == cudaSuccess);
    if (ok) ok = (cudaHostAlloc((void**)&s.h_cnt, sizeof(uint32_t) * C_COUNT, cudaHostAllocDefault) == cudaSuccess);
    if (ok) ok = (cudaMalloc((void**)&s.d_ctx, sizeof(Context) * (size_t)maxBatch) == cudaSuccess);
    if (ok) ok = (cudaMalloc((void**)&s.d_tv, sizeof(u64) * (size_t)maxBatch * HASH_SIZE) == cudaSuccess);
    if (ok) ok = (cudaMalloc((void**)&s.d_ts, sizeof(uint32_t) * (size_t)maxBatch * HASH_SIZE) == cudaSuccess);
    if (ok) ok = (cudaMalloc((void**)&s.d_bl, sizeof(u64) * (size_t)maxBatch * BLOOM_U64) == cudaSuccess);
    if (ok) ok = (cudaMalloc((void**)&s.d_ys, sizeof(YRec) * maxYCap) == cudaSuccess);
    if (ok) ok = (cudaMalloc((void**)&s.d_c3, sizeof(Cand3) * (size_t)CAP3) == cudaSuccess);
    if (ok) ok = (cudaMalloc((void**)&s.d_c4, sizeof(Cand4) * (size_t)CAP4) == cudaSuccess);
    if (ok) ok = (cudaMalloc((void**)&s.d_cnt, sizeof(uint32_t) * C_COUNT) == cudaSuccess);
    if (ok) {
        for (int i = 0; i < 7; ++i) {
            if (cudaEventCreate(&s.ev[i]) != cudaSuccess) { ok = false; break; }
            s.ev_created[i] = true;
        }
    }
    if (!ok) {
        freeSlot(s);
        return false;
    }
    return true;
}

void shutdownLocked() {
    if (g_eng.stream_created[0] || g_eng.stream_created[1]) {
        cudaDeviceSynchronize();
    }
    for (int i = 0; i < kMaxSlots; ++i) {
        if (g_eng.slots[i].stream != nullptr) g_eng.slots[i].stream = nullptr;
        freeSlot(g_eng.slots[i]);
    }
    for (int i = 0; i < 2; ++i) {
        if (g_eng.stream_created[i]) {
            cudaStreamDestroy(g_eng.streams[i]);
            g_eng.streams[i] = nullptr;
            g_eng.stream_created[i] = false;
        }
    }
    g_eng.batches.clear();
    g_eng.pending.clear();
    g_eng.initialized = false;
    g_eng.max_batch = 0;
    g_eng.num_streams = 0;
    g_eng.slot_count = 0;
    g_eng.next_id = 1;
}

void advanceLocked() {
    for (int si = 0; si < g_eng.slot_count; ++si) {
        Slot& s = g_eng.slots[si];
        if (s.phase == Slot::BUSY1) {
            cudaError_t q = cudaEventQuery(s.ev[4]);
            if (q == cudaSuccess) {
                auto it = g_eng.batches.find(s.batch_id);
                if (it == g_eng.batches.end()) {
                    s.phase = Slot::FREE;
                    s.batch_id = 0;
                    continue;
                }
                Batch& b = it->second;
                uint32_t raw_ny = s.h_cnt[C_YCNT];
                uint32_t raw_n3 = s.h_cnt[C_N3];
                uint32_t raw_n4 = s.h_cnt[C_N4];
                b.yov = s.h_cnt[C_YOV];
                b.ov3 = s.h_cnt[C_OV3];
                b.ov4 = s.h_cnt[C_OV4];
                b.ny = raw_ny > b.ycap ? b.ycap : raw_ny;
                b.n3 = raw_n3 > CAP3 ? (uint32_t)CAP3 : raw_n3;
                b.n4 = raw_n4 > CAP4 ? (uint32_t)CAP4 : raw_n4;

                eventElapsedMs(s.ev[0], s.ev[1], b.memset_ms);
                eventElapsedMs(s.ev[1], s.ev[2], b.h2d_ms);
                eventElapsedMs(s.ev[2], s.ev[3], b.kernel_ms);
                eventElapsedMs(s.ev[3], s.ev[4], b.cnt_copy_ms);

                cudaStream_t st = s.stream;
                cudaEventRecord(s.ev[5], st);
                if (b.n3 > 0) {
                    cudaMemcpyAsync(s.h_out3, s.d_c3, sizeof(Cand3) * (size_t)b.n3,
                                    cudaMemcpyDeviceToHost, st);
                }
                if (b.n4 > 0) {
                    cudaMemcpyAsync(s.h_out4, s.d_c4, sizeof(Cand4) * (size_t)b.n4,
                                    cudaMemcpyDeviceToHost, st);
                }
                cudaEventRecord(s.ev[6], st);
                s.phase = Slot::BUSY2;
            } else if (q != cudaErrorNotReady) {
                setCudaErrLocked("cudaEventQuery(ev4)", q);
                auto it = g_eng.batches.find(s.batch_id);
                if (it != g_eng.batches.end()) it->second.error_code = -6;
                s.phase = Slot::READY;
            }
        } else if (s.phase == Slot::BUSY2) {
            cudaError_t q = cudaEventQuery(s.ev[6]);
            if (q == cudaSuccess) {
                auto it = g_eng.batches.find(s.batch_id);
                if (it == g_eng.batches.end()) {
                    s.phase = Slot::FREE;
                    s.batch_id = 0;
                    continue;
                }
                Batch& b = it->second;
                float copy_ms = 0.0f;
                eventElapsedMs(s.ev[5], s.ev[6], copy_ms);
                b.d2h_ms = b.cnt_copy_ms + copy_ms;
                b.total_gpu_ms = b.memset_ms + b.h2d_ms + b.kernel_ms + b.d2h_ms;
                b.e2e_ms = (float)(nowMs() - b.submit_ms);
                b.h3 = s.h_out3;
                b.h4 = s.h_out4;
                b.state = Batch::DONE;
                s.phase = Slot::READY;
            } else if (q != cudaErrorNotReady) {
                setCudaErrLocked("cudaEventQuery(ev6)", q);
                auto it = g_eng.batches.find(s.batch_id);
                if (it != g_eng.batches.end()) it->second.error_code = -6;
                s.phase = Slot::READY;
            }
        }
    }
}

bool launchLocked(Batch& b, int slotIdx) {
    Slot& s = g_eng.slots[slotIdx];
    const int B = b.B;
    std::memcpy(s.h_in, b.ctxs.data(), sizeof(Context) * (size_t)B);

    int maxM = 0, maxW = 0;
    for (int i = 0; i < B; ++i) {
        const Context& C = b.ctxs[i];
        if ((int)C.m > maxM) maxM = (int)C.m;
        int w = (int)C.width <= 0 ? 1 : (int)C.width;
        if (w > maxW) maxW = w;
    }
    if (maxW < 1) maxW = 1;
    if (maxW > 64) maxW = 64;
    uint32_t ycap = (uint32_t)std::max(1, B * maxW * 6);
    b.ycap = ycap;

    s.batch_id = b.id;
    b.slot = slotIdx;
    b.state = Batch::LAUNCHED;
    s.phase = Slot::BUSY1;
    // Context data is now in the pinned slot buffer; free the host copy early.
    std::vector<Context>().swap(b.ctxs);

    cudaStream_t st = s.stream;
    cudaError_t first = cudaSuccess;
    auto note = [&](cudaError_t e) { if (e != cudaSuccess && first == cudaSuccess) first = e; };

    note(cudaEventRecord(s.ev[0], st));
    note(cudaMemsetAsync(s.d_tv, 0, sizeof(u64) * (size_t)B * HASH_SIZE, st));
    note(cudaMemsetAsync(s.d_bl, 0, sizeof(u64) * (size_t)B * BLOOM_U64, st));
    note(cudaMemsetAsync(s.d_cnt, 0, sizeof(uint32_t) * C_COUNT, st));
    note(cudaEventRecord(s.ev[1], st));
    note(cudaMemcpyAsync(s.d_ctx, s.h_in, sizeof(Context) * (size_t)B, cudaMemcpyHostToDevice, st));
    note(cudaEventRecord(s.ev[2], st));

    int pairsMax = maxM * (maxM + 1) / 2;
    dim3 g1((pairsMax + 255) / 256, B);
    dim3 g2((HASH_SIZE + 255) / 256, B);
    dim3 g4a((maxW + 127) / 128, B);
    dim3 g4b((maxM + 127) / 128, ycap);

    k1_pairgen<<<g1, 256, 0, st>>>(s.d_ctx, B, s.d_tv, s.d_ts);
    note(cudaGetLastError());
    k2_bloom<<<g2, 256, 0, st>>>(B, s.d_tv, s.d_bl);
    note(cudaGetLastError());
    k4a_y<<<g4a, 128, 0, st>>>(s.d_ctx, B, s.d_ys, s.d_cnt + C_YCNT, ycap, s.d_cnt + C_YOV, maxW);
    note(cudaGetLastError());
    k4_horner<<<g4b, 128, 0, st>>>(s.d_ctx, B, s.d_ys, ycap, s.d_cnt + C_YCNT,
                                   s.d_tv, s.d_ts, s.d_bl,
                                   s.d_c3, s.d_cnt + C_N3, (uint32_t)CAP3, s.d_cnt + C_OV3,
                                   s.d_c4, s.d_cnt + C_N4, (uint32_t)CAP4, s.d_cnt + C_OV4);
    note(cudaGetLastError());
    note(cudaEventRecord(s.ev[3], st));
    note(cudaMemcpyAsync(s.h_cnt, s.d_cnt, sizeof(uint32_t) * C_COUNT, cudaMemcpyDeviceToHost, st));
    note(cudaEventRecord(s.ev[4], st));

    if (first != cudaSuccess) {
        setCudaErrLocked("launch batch", first);
        b.error_code = -5;
        b.state = Batch::DONE;
        s.phase = Slot::READY;
        return false;
    }
    return true;
}

void pumpLocked() {
    if (!g_eng.initialized) return;
    for (int si = 0; si < g_eng.slot_count; ++si) {
        while (g_eng.slots[si].phase == Slot::FREE && !g_eng.pending.empty()) {
            uint64_t id = g_eng.pending.front();
            g_eng.pending.pop_front();
            auto it = g_eng.batches.find(id);
            if (it == g_eng.batches.end()) continue;
            Batch& b = it->second;
            if (b.state != Batch::PENDING) continue;
            launchLocked(b, si);
            break;
        }
    }
}

void fillBatchResult(const Batch& b, GpuBatchResult* out) {
    std::memset(out, 0, sizeof(*out));
    out->status = 1;
    out->ny = b.ny;
    out->n3 = b.n3;
    out->n4 = b.n4;
    out->ov3 = b.ov3;
    out->ov4 = b.ov4;
    out->yov = b.yov;
    out->h3 = reinterpret_cast<const GpuCand3*>(b.h3);
    out->h4 = reinterpret_cast<const GpuCand4*>(b.h4);
    out->memset_ms = b.memset_ms;
    out->h2d_ms = b.h2d_ms;
    out->kernel_ms = b.kernel_ms;
    out->d2h_ms = b.d2h_ms;
    out->total_gpu_ms = b.total_gpu_ms;
    out->e2e_ms = b.e2e_ms;
}

}  // namespace

// ---------------------------------------------------------------- C ABI
int gpu_init(int max_batch, int num_streams) {
    std::lock_guard<std::mutex> lk(g_eng.mu);
    if (g_eng.initialized) {
        setErrLocked("gpu_init: already initialized");
        return -1;
    }
    if (max_batch < 1 || max_batch > GPU_REBUILD_MAX_BATCH) {
        setErrLocked("gpu_init: max_batch out of range");
        return -3;
    }
    if (num_streams < 1 || num_streams > 2) {
        setErrLocked("gpu_init: num_streams must be 1 or 2");
        return -3;
    }
    cudaError_t ce = cudaSetDevice(0);
    if (ce != cudaSuccess) { setCudaErrLocked("cudaSetDevice", ce); return -5; }
    ce = cudaFree(0);
    if (ce != cudaSuccess) { setCudaErrLocked("cudaFree(0)", ce); return -5; }

    g_eng.last_error.clear();
    g_eng.max_batch = max_batch;
    g_eng.num_streams = num_streams;
    g_eng.slot_count = num_streams;
    g_eng.next_id = 1;

    for (int i = 0; i < num_streams; ++i) {
        ce = cudaStreamCreateWithFlags(&g_eng.streams[i], cudaStreamNonBlocking);
        if (ce != cudaSuccess) {
            setCudaErrLocked("cudaStreamCreateWithFlags", ce);
            shutdownLocked();
            return -5;
        }
        g_eng.stream_created[i] = true;
    }
    for (int si = 0; si < num_streams; ++si) {
        if (!allocSlot(g_eng.slots[si], max_batch)) {
            setErrLocked("gpu_init: slot allocation failed");
            shutdownLocked();
            return -5;
        }
        g_eng.slots[si].stream = g_eng.streams[si];
    }
    g_eng.initialized = true;
    return 0;
}

int gpu_submit_batch(const GpuContextDesc* descs, int count,
                                                      uint64_t* out_batch_id) {
    std::lock_guard<std::mutex> lk(g_eng.mu);
    if (!g_eng.initialized) {
        setErrLocked("gpu_submit_batch: not initialized");
        return -2;
    }
    if (!descs || !out_batch_id || count < 1 || count > g_eng.max_batch) {
        setErrLocked("gpu_submit_batch: invalid arguments");
        return -3;
    }

    Batch b;
    b.id = g_eng.next_id++;
    b.B = count;
    b.submit_ms = nowMs();
    b.ctxs.resize((size_t)count);

    for (int i = 0; i < count; ++i) {
        const GpuContextDesc& d = descs[i];
        if (d.m < 1 || d.m > MAX_LEAVES || d.vcnt > MAX_V || d.width > 64 ||
            !d.leaves || (d.vcnt > 0 && !d.vvals)) {
            setErrLocked("gpu_submit_batch: invalid context descriptor");
            return -3;
        }
        Context c{};
        c.T = d.T;
        c.L = d.L;
        c.m = d.m;
        c.width = d.width;
        c.vcnt = d.vcnt;
        for (uint32_t j = 0; j < d.m; ++j) c.leaves[j] = d.leaves[j];
        for (uint32_t j = 0; j < d.vcnt; ++j) c.vvals[j] = d.vvals[j];
        if (c.vcnt > 1) std::sort(c.vvals, c.vvals + c.vcnt);
        for (uint32_t j = 0; j < d.m; ++j) makeMagicHost(c.leaves[j], c.linv[j], c.lshift[j]);
        b.ctxs[i] = c;
    }

    uint64_t id = b.id;
    g_eng.batches.emplace(id, std::move(b));
    g_eng.pending.push_back(id);
    pumpLocked();
    *out_batch_id = id;
    return 0;
}

int gpu_poll_results(uint64_t batch_id, int wait_ms, GpuBatchResult* out) {
    std::unique_lock<std::mutex> lk(g_eng.mu);
    if (!g_eng.initialized) {
        setErrLocked("gpu_poll_results: not initialized");
        return -2;
    }
    if (!out) {
        setErrLocked("gpu_poll_results: null result pointer");
        return -3;
    }
    if (g_eng.batches.find(batch_id) == g_eng.batches.end()) {
        setErrLocked("gpu_poll_results: unknown batch id");
        return -4;
    }

    double start = nowMs();
    for (;;) {
        pumpLocked();
        advanceLocked();
        auto it = g_eng.batches.find(batch_id);
        if (it == g_eng.batches.end()) {
            setErrLocked("gpu_poll_results: batch disappeared");
            return -4;
        }
        Batch& b = it->second;
        if (b.error_code != 0) {
            std::memset(out, 0, sizeof(*out));
            out->status = b.error_code;
            return b.error_code;
        }
        if (b.state == Batch::DONE) {
            fillBatchResult(b, out);
            return 0;
        }
        if (wait_ms == 0) {
            std::memset(out, 0, sizeof(*out));
            out->status = 0;
            return 1;
        }
        if (wait_ms > 0 && (nowMs() - start) >= (double)wait_ms) {
            std::memset(out, 0, sizeof(*out));
            out->status = 0;
            return 1;
        }
        // Let other host threads submit/poll/release while this poll waits.
        lk.unlock();
        std::this_thread::yield();
        lk.lock();
    }
}

int gpu_release_batch(uint64_t batch_id) {
    std::lock_guard<std::mutex> lk(g_eng.mu);
    if (!g_eng.initialized) {
        setErrLocked("gpu_release_batch: not initialized");
        return -2;
    }
    auto it = g_eng.batches.find(batch_id);
    if (it == g_eng.batches.end()) {
        setErrLocked("gpu_release_batch: unknown batch id");
        return -4;
    }
    if (it->second.state == Batch::PENDING) {
        for (auto pit = g_eng.pending.begin(); pit != g_eng.pending.end(); ++pit) {
            if (*pit == batch_id) { g_eng.pending.erase(pit); break; }
        }
        g_eng.batches.erase(it);
        return 0;
    }
    // If still in flight, wait for its slot to finish before recycling the slot.
    while (it->second.state != Batch::DONE && it->second.error_code == 0) {
        advanceLocked();
        if (it->second.state == Batch::DONE || it->second.error_code != 0) break;
        std::this_thread::yield();
    }
    int si = it->second.slot;
    if (si >= 0 && si < g_eng.slot_count) {
        Slot& s = g_eng.slots[si];
        if (s.batch_id == batch_id) {
            s.phase = Slot::FREE;
            s.batch_id = 0;
        }
    }
    g_eng.batches.erase(it);
    return 0;
}

int gpu_shutdown(void) {
    std::lock_guard<std::mutex> lk(g_eng.mu);
    if (!g_eng.initialized) return 0;
    shutdownLocked();
    return 0;
}

const char* gpu_last_error(void) {
    std::lock_guard<std::mutex> lk(g_eng.mu);
    if (g_eng.last_error.empty()) return "";
    return g_eng.last_error.c_str();
}
