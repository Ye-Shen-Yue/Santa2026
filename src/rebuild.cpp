// Compiled after the public triwalk data structures by build.py.
// Optimized engine (gemini-v2 T1-1..T2-1) working copy; profile hooks compiled
// only with -DPROFILE. Env REBUILD_MAX_ATTEMPTS=N switches run() to a
// deterministic attempt budget (used for equivalence tests).
#include <bit>
#include <cstdlib>
#if defined(__AVX512DQ__) && defined(__AVX512F__)
#include <immintrin.h>
#define REBUILD_SIMD
#endif
using Program = vector<array<int, 4>>;
using Wide = unsigned __int128;
static long long MAX_ATTEMPTS = 0;
static bool FORCE_LEGACY = false;
#ifdef PROFILE
static bool AUDIT_BASE = false;
static long long auditCount = 0, auditEntries = 0, auditMismatch = 0;
#endif

#ifdef PROFILE
static double profDict = 0, profProp = 0, profHorner = 0, profSplit = 0, profClos = 0, profSched = 0, profPack = 0, profTotal = 0;
#define PROF_DECL(name) double name = now()
#define PROF_ADD(var, name) var += now() - name
#else
#define PROF_DECL(name) ((void)0)
#define PROF_ADD(var, name) ((void)0)
#endif

// ---------------------------------------------------------------- T1-4 exact arithmetic
struct DivMagic { u64 m_inv; uint8_t shift; };

static inline DivMagic makeMagic(u64 a) {
    if (a > 1) {
        uint8_t s = (uint8_t)__builtin_ctzll(a);
        u64 m = a >> s;
        u64 inv = (3 * m) ^ 2ULL;  // Five correct bits for odd m, then double each step.
        for (int k = 0; k < 4; ++k) inv *= 2ULL - m * inv;
        return {inv, s};
    }
    return {1, 0};
}

// Exact divisibility test + quotient, no hardware div: q = rotr64(x * m^-1, s),
// then a | x iff q * a == x exactly (verified in 128-bit).
static inline bool exactDiv(u64 x, u64 a, const DivMagic& dm, u64& q_out) {
    u64 q = std::rotr(x * dm.m_inv, (int)dm.shift);
    if (Wide(q) * a == x) { q_out = q; return true; }
    return false;
}

// x op a with precomputed limit/a for the multiply bound.
template<class F> inline void operands(u64 x, u64 a, u64 limit, const DivMagic& dm_x, const DivMagic& dm_a, u64 lim_a, F visit) {
    if (x != a) visit(x > a ? x - a : a - x);
    if (x + a <= limit) visit(x + a);
    if (a > 1 && x > 1 && x <= lim_a) visit(x * a);
    if (x > a && a > 1) { u64 q; if (exactDiv(x, a, dm_a, q)) visit(q); }
    if (a > x && x > 1) { u64 q; if (exactDiv(a, x, dm_x, q)) visit(q); }
}
// One-use second operand: use a wide product and divmod instead of building an inverse.
template<class F> inline void operandsW(u64 x, u64 a, u64 limit, const DivMagic& dm_x, F visit) {
    if (x != a) visit(x > a ? x - a : a - x);
    if (x + a <= limit) visit(x + a);
    if (a > 1 && x > 1 && Wide(x) * a <= limit) visit(x * a);
    if (x > a && a > 1 && x % a == 0) visit(x / a);
    if (a > x && x > 1) { u64 q; if (exactDiv(a, x, dm_x, q)) visit(q); }
}

enum ShapeIdx { SHAPE_NONE = 0, SHAPE_HORNER2 = 1, SHAPE_HORNER3 = 2, SHAPE_HORNER4 = 3, SHAPE_SPLIT21 = 4, SHAPE_SPLIT22 = 5 };

struct Search : Engine {
    using Engine::Engine;
    int accepted = 0, attempts = 0, packTrials = 0, rescues = 0;
    string method;
    vector<int> users[MV];
    vector<int> cuts[MV];
    bool blocked[MV];
    static constexpr size_t MAX_LEAVES = 280;
    vector<u64> leaves, singles;
    vector<DivMagic> leafM;
    vector<u64> leafLim;
    bool leavesTruncated = false;

    // T1-3: epoch-stamped open-addressing table + 64B blocked Bloom filter.
    vector<u64> table;
    vector<uint32_t> tableEpoch;
    uint32_t tableCur = 1;
    int shift = 0;
    size_t tableMask = 0;

    struct alignas(64) BloomBlock { uint64_t w[8]; };
    static constexpr uint32_t BLOOM_BLOCKS = 4096;  // 256 KB
    BloomBlock bloom[BLOOM_BLOCKS];
    uint32_t bloomEpoch[BLOOM_BLOCKS] = {};
    uint32_t curBloomEpoch = 1;
    // One word per probe, with two bits from disjoint hash fields.
    static constexpr int FILTER_BITS = 15;
    alignas(64) u64 pairFilter[1 << FILTER_BITS];
#ifdef REBUILD_SIMD
    u64 leafInv[MAX_LEAVES], leafShift[MAX_LEAVES];
#endif

    static inline u64 fastHash(u64 x) {
        x *= 0x9E3779B97F4A7C15ULL;
        x ^= x >> 32;
        return x;
    }
    inline void bloomClear() {
        if (++curBloomEpoch == 0) { memset(bloomEpoch, 0, sizeof(bloomEpoch)); curBloomEpoch = 1; }
    }
    inline void bloomInsert(u64 v) {
        u64 h = fastHash(v);
        uint32_t b = (uint32_t)((h >> 52) & (BLOOM_BLOCKS - 1));
        if (bloomEpoch[b] != curBloomEpoch) { memset(&bloom[b], 0, 64); bloomEpoch[b] = curBloomEpoch; }
        bloom[b].w[(h >> 0) & 7] |= 1ULL << ((h >> 3) & 63);
        bloom[b].w[(h >> 9) & 7] |= 1ULL << ((h >> 12) & 63);
        bloom[b].w[(h >> 18) & 7] |= 1ULL << ((h >> 21) & 63);
        bloom[b].w[(h >> 27) & 7] |= 1ULL << ((h >> 30) & 63);
    }
    inline bool bloomMayContain(u64 v) const {
        u64 h = fastHash(v);
        uint32_t b = (uint32_t)((h >> 52) & (BLOOM_BLOCKS - 1));
        if (bloomEpoch[b] != curBloomEpoch) return false;
        return (((bloom[b].w[(h >> 0) & 7] >> ((h >> 3) & 63)) &
                 (bloom[b].w[(h >> 9) & 7] >> ((h >> 12) & 63)) &
                 (bloom[b].w[(h >> 18) & 7] >> ((h >> 21) & 63)) &
                 (bloom[b].w[(h >> 27) & 7] >> ((h >> 30) & 63))) & 1ULL) != 0;
    }
    static u64 filterMask(u64 h) {
        return (1ULL << ((h >> 32) & 63)) | (1ULL << ((h >> 38) & 63));
    }
    void insertPair(u64 v) {
        u64 h = hsh(v);
        pairFilter[h >> (64 - FILTER_BITS)] |= filterMask(h);
    }

    void ensureTable(int bits) {
        size_t need = size_t(1) << bits;
        if (table.size() < need) { table.resize(need, 0); tableEpoch.assign(need, 0); }
        tableMask = need - 1;
        shift = 64 - bits;
        if (++tableCur == 0) { fill(tableEpoch.begin(), tableEpoch.end(), 0); tableCur = 1; }
    }
    size_t index(u64 v) const {
        size_t i = hsh(v) >> shift;
        while (tableEpoch[i] == tableCur && table[i] != v) i = (i + 1) & tableMask;
        return i;
    }
    bool exactHas(u64 v) const {
        size_t i = hsh(v) >> shift;
        while (tableEpoch[i] == tableCur && table[i] != v) i = (i + 1) & tableMask;
        return tableEpoch[i] == tableCur;
    }
    bool pairValue(u64 v) {
        if (useBase) {
            u64 h = hsh(v), mask = filterMask(h);
            if ((pairFilter[h >> (64 - FILTER_BITS)] & mask) != mask) return false;
            return basePairValue(v);
        }
        if (!bloomMayContain(v)) return false;
        return exactHas(v);
    }
    bool newValue(u64 v) const { return look(v) < 0; }

    // T2-1: base dictionary shared across rebuild roots of one value set.
    struct BaseEntry { u64 val; uint16_t s1a, s1b, s2a, s2b; uint8_t nsrc; uint8_t overflow; };
    vector<u64> bvals;
    vector<u64> bvalsLim;
    vector<BaseEntry> bentries;
    vector<int> bhash;
    vector<uint32_t> bhashEpoch;
    uint32_t bhashCur = 1;
    size_t bhashMask = 0;
    int bshift = 0;
    vector<uint8_t> bblocked;
    vector<u64> baseSingles;
    bool useBase = false;
    bool baseValid = false;

    size_t bIndex(u64 v) const {
        size_t i = hsh(v) >> bshift;
        while (bhashEpoch[i] == bhashCur && bentries[bhash[i]].val != v) i = (i + 1) & bhashMask;
        return i;
    }
    bool baseSourceValid(int a, int b) const { return !bblocked[a] && !bblocked[b]; }
    bool baseFallback(u64 v) const {
        DivMagic dmV = makeMagic(v);
        for (int i = 0; i < nal; ++i) {
            int s = al[i];
            if (blocked[s]) continue;
            u64 a = av[i];
            bool found = false;
            operandsW(v, a, L, dmV, [&](u64 b) {
                if (found) return;
                int sb = look(b);
                if (sb >= 0 && !blocked[sb]) found = true;
            });
            if (found) return true;
        }
        return false;
    }
    bool baseEntryValid(const BaseEntry& e) const {
        if (baseSourceValid(e.s1a, e.s1b)) return true;
        if (e.nsrc > 1 && baseSourceValid(e.s2a, e.s2b)) return true;
        if (e.overflow) return baseFallback(e.val);
        return false;
    }
    bool basePairValue(u64 v) const {
        size_t i = hsh(v) >> bshift;
        while (bhashEpoch[i] == bhashCur && bentries[bhash[i]].val != v) i = (i + 1) & bhashMask;
        if (bhashEpoch[i] != bhashCur) return false;
        return baseEntryValid(bentries[bhash[i]]);
    }
    void buildBaseDict() {
        bvals.assign(av, av + nal);
        int bits = 8;
        while ((1ULL << bits) < 4ULL * bvals.size() * bvals.size()) ++bits;
        size_t need = size_t(1) << bits;
        if (bhash.size() < need) { bhash.resize(need, 0); bhashEpoch.assign(need, 0); }
        bhashMask = need - 1;
        bshift = 64 - bits;
        if (++bhashCur == 0) { fill(bhashEpoch.begin(), bhashEpoch.end(), 0); bhashCur = 1; }
        bentries.clear();
        bblocked.assign(bvals.size(), 0);
        fill_n(pairFilter, 1 << FILTER_BITS, 0ULL);
        int n = (int)bvals.size();
        vector<DivMagic> m(n);
        bvalsLim.resize(n);
        for (int i = 0; i < n; ++i) { m[i] = makeMagic(bvals[i]); bvalsLim[i] = L / bvals[i]; }
        for (int i = 0; i < n; ++i) {
            u64 x = bvals[i];
            for (int j = 0; j <= i; ++j) {
                operands(x, bvals[j], L, m[i], m[j], bvalsLim[j], [&](u64 v) {
                    if (!newValue(v)) return;
                    size_t slot = bIndex(v);
                    if (bhashEpoch[slot] != bhashCur) {
                        int idx = (int)bentries.size();
                        bentries.push_back({v, (uint16_t)i, (uint16_t)j, 0, 0, 1, 0});
                        bhash[slot] = idx;
                        bhashEpoch[slot] = bhashCur;
                        insertPair(v);
                    } else {
                        BaseEntry& e = bentries[bhash[slot]];
                        if ((e.s1a == i && e.s1b == j) || (e.nsrc > 1 && e.s2a == i && e.s2b == j)) return;
                        if (e.nsrc == 1) { e.s2a = (uint16_t)i; e.s2b = (uint16_t)j; e.nsrc = 2; }
                        else e.overflow = 1;
                    }
                });
            }
        }
        baseValid = true;
    }
    bool pickBaseSingle(u64& out) {
        if (baseSingles.empty()) return false;
        out = baseSingles[rng(baseSingles.size())];
        return true;
    }

    // T1-2: zero-allocation packing scratch + enum shapes.
    vector<pair<int, int>> readyPool;

    // Exact reverse topological packing of a fixed recipe DAG. A ready node
    // has all consumers in the suffix. Count a dead output for its write.
    // Exhausting the search budget leaves feasibility unknown.
    bool pack(Program& output) {
        PROF_DECL(tp);
        packTrials++;
        int degree[MV] = {}, need[MV] = {};
        int order[MV], position[MV];
        fill_n(position, MV, -1);
        u64 available[(MV + 63) / 64] = {};
        for (int x : sc.seq) {
            degree[sc.da[x]]++;
            degree[sc.db[x]]++;
        }
        int n = (int)sc.seq.size();
        for (int i = 0; i < n; ++i) {
            int x = sc.seq[i];
            position[x] = i;
            if (!degree[x]) available[i / 64] |= 1ULL << (i % 64);
        }
        // Starting values are outside sc.seq and never enter the ready set.
        auto toggle = [&](int x) {
            int i = position[x];
            available[i / 64] ^= 1ULL << (i % 64);
        };
        if (readyPool.size() < (size_t)n * (n + 1)) readyPool.resize((size_t)n * (n + 1));
        int budget = 30000;
        auto dfs = [&](auto& self, int live, int depth) -> bool {
            if (depth == n) return true;
            if (--budget < 0) return false;
            pair<int, int>* ready = readyPool.data() + depth * (size_t)n;
            int cnt = 0;
            for (int word = 0; word * 64 < n; ++word) {
                for (u64 bits = available[word]; bits; bits &= bits - 1) {
                    int i = word * 64 + __builtin_ctzll(bits);
                    int x = sc.seq[i];
                    if (live + !need[x] > P.regs) continue;
                    int a = sc.da[x], b = sc.db[x];
                    int delta = !need[a] + (a != b && !need[b]) - bool(need[x]);
                    if (live + delta <= P.regs) ready[cnt++] = {delta * MV - i, x};
                }
            }
            sort(ready, ready + cnt);
            for (int k = 0; k < cnt; ++k) {
                int x = ready[k].second, a = sc.da[x], b = sc.db[x];
                int next = live - bool(need[x]);
                toggle(x);
                for (int v : {a, b}) {
                    if (--degree[v] == 0 && position[v] >= 0) toggle(v);
                    if (!need[v]++) ++next;
                }
                order[n - 1 - depth] = x;
                if (self(self, next, depth + 1)) return true;
                for (int v : {a, b}) {
                    if (degree[v]++ == 0 && position[v] >= 0) toggle(v);
                    --need[v];
                }
                toggle(x);
                if (budget < 0) return false;
            }
            return false;
        };
        auto finish = [&](bool ok) { PROF_ADD(profPack, tp); return ok; };
        if (!dfs(dfs, 0, 0)) return finish(false);
        sc.seq.assign(order, order + n);
        if (overflow(P.regs) || !emitSchedule(output)) return finish(false);
        rescues++;
        return finish(true);
    }

    vector<int> roots() {
        vector<int> result;
        for (int i = 0; i < nal; ++i) users[al[i]].clear();
        for (int v : sc.seq) {
            users[sc.da[v]].push_back(v);
            if (sc.db[v] != sc.da[v]) users[sc.db[v]].push_back(v);
        }
        for (int v : sc.seq) {
            auto& cut = cuts[v];
            cut.clear();
            for (int w : {sc.da[v], sc.db[v]}) {
                if (removable(w) && users[w].size() == 1) {
                    cut.push_back(w);
                    cut.insert(cut.end(), cuts[w].begin(), cuts[w].end());
                }
                if (sc.da[v] == sc.db[v]) break;
            }
            if (cut.size() >= 2) result.push_back(v);
        }
        for (size_t n = result.size(); n > 1; --n) swap(result[n-1], result[rng(n)]);
        stable_sort(result.begin(), result.end(), [&](int a, int b) {
            return min<size_t>(4, cuts[a].size()) > min<size_t>(4, cuts[b].size());
        });
        return result;
    }

    void rootSetup(int root) {
        memset(blocked, 0, sizeof blocked);
        blocked[root] = true;
        for (int v : cuts[root]) blocked[v] = true;
        for (int v : sc.seq) blocked[v] |= blocked[sc.da[v]] || blocked[sc.db[v]];
        leaves.clear();
        for (int i = 0; i < nal; ++i) if (!blocked[al[i]]) leaves.push_back(av[i]);
        // Sample the large practice controls to bound memory per worker.
        for (size_t n = leaves.size(); n > 1; --n) swap(leaves[n-1], leaves[rng(n)]);
        leavesTruncated = leaves.size() > MAX_LEAVES;
        if (leavesTruncated) leaves.resize(MAX_LEAVES);
        leafM.resize(leaves.size());
        leafLim.resize(leaves.size());
        for (size_t i = 0; i < leaves.size(); ++i) {
            leafM[i] = makeMagic(leaves[i]);
            leafLim[i] = L / leaves[i];
#ifdef REBUILD_SIMD
            leafInv[i] = leafM[i].m_inv;
            leafShift[i] = leafM[i].shift;
#endif
        }
    }

    void legacyBuildTable() {
        useBase = false;
        int bits = 8;
        while ((1ULL << bits) < 4 * leaves.size() * leaves.size()) ++bits;
        ensureTable(bits);
        bloomClear();
        singles.clear();
        for (size_t i = 0; i < leaves.size(); ++i) {
            for (size_t j = 0; j <= i; ++j) {
                operands(leaves[i], leaves[j], L, leafM[i], leafM[j], leafLim[j], [&](u64 v) {
                    size_t slot = index(v);
                    if (tableEpoch[slot] != tableCur && newValue(v)) {
                        table[slot] = v;
                        tableEpoch[slot] = tableCur;
                        singles.push_back(v);
                        bloomInsert(v);
                    }
                });
            }
        }
    }

    void auditBase(int root) {
#ifdef PROFILE
        int n = (int)bentries.size();
        vector<uint8_t> baseRes(n);
        for (int i = 0; i < n; ++i) baseRes[i] = pairValue(bentries[i].val) ? 1 : 0;
        legacyBuildTable();
        int mis = 0, bt = 0, lt = 0;
        for (int i = 0; i < n; ++i) {
            bool leg = pairValue(bentries[i].val);
            bool bas = baseRes[i] != 0;
            if (bas) ++bt;
            if (leg) ++lt;
            if (bas != leg) {
                if (mis < 5) cout << "  MISMATCH v=" << bentries[i].val << " base=" << bas << " legacy=" << leg << '\n';
                ++mis;
            }
        }
        ++auditCount;
        auditEntries += n;
        auditMismatch += mis;
        cout << "AUDIT root=" << root << " entries=" << n << " baseTrue=" << bt << " legacyTrue=" << lt
             << " mismatches=" << mis << " audits=" << auditCount << " totalEntries=" << auditEntries
             << " totalMismatch=" << auditMismatch << '\n';
        useBase = true;
#endif
    }

    void dictionary(int root) {
        rootSetup(root);
        if (FORCE_LEGACY || leavesTruncated) { legacyBuildTable(); return; }
        useBase = true;
        for (int i = 0; i < (int)bvals.size(); ++i) {
            int s = look(bvals[i]);
            bblocked[i] = (s >= 0 && blocked[s]) ? 1 : 0;
        }
        baseSingles.clear();
        for (const auto& e : bentries) if (baseEntryValid(e)) baseSingles.push_back(e.val);
#ifdef PROFILE
        if (AUDIT_BASE) auditBase(root);
#endif
    }

    // Rebuild shapes, in the order they are reported. none = no proposal found.
    static constexpr const char* shapeName[6] = {"none", "Horner2", "Horner3", "Horner4", "split21", "split22"};
    static int shapeIndex(const char* shape) { int i = 0; while (strcmp(shapeName[i], shape)) ++i; return i; }
    ll tried[6] = {}, hits[6] = {}, kept[6] = {}, gains[6] = {}, savedBy[6] = {};

    struct Proposal {
        vector<u64> values;
        int shape = 0;
        int ties = 0;
    };
    struct Branch { u64 value, first; };
    vector<Branch> branches;
    vector<uint32_t> branchEpoch;
    uint32_t branchCur = 1;

#ifdef REBUILD_SIMD
    __mmask8 filterPairs(__m512i values, __mmask8 valid) const {
        const auto hash = _mm512_mullo_epi64(values, _mm512_set1_epi64(hsh(1)));
        const auto index = _mm512_srli_epi64(hash, 64 - FILTER_BITS);
        const auto words = _mm512_mask_i64gather_epi64(_mm512_setzero_si512(), valid, index, pairFilter, 8);
        const auto one = _mm512_set1_epi64(1);
        const auto first = _mm512_rolv_epi64(one, _mm512_srli_epi64(hash, 32));
        const auto second = _mm512_rolv_epi64(one, _mm512_srli_epi64(hash, 38));
        const auto mask = _mm512_or_si512(first, second);
        return _mm512_cmpeq_epi64_mask(_mm512_and_si512(words, mask), mask);
    }

    // Screen eight leaves together. Replay surviving lanes through scalar operands
    // in increasing order to preserve duplicates and reservoir sampling order.
    template<class F> size_t hornerBatch(u64 z, DivMagic dmZ, F visit) {
        const auto x = _mm512_set1_epi64(z);
        const auto limit = _mm512_set1_epi64(L);
        const auto one = _mm512_set1_epi64(1);
        const auto limZ = _mm512_set1_epi64(L / z);
        size_t i = 0;
        for (; i + 8 <= leaves.size(); i += 8) {
            const auto a = _mm512_loadu_si512(leaves.data() + i);
            const auto limA = _mm512_loadu_si512(leafLim.data() + i);
            const auto smaller = _mm512_min_epu64(x, a);
            const auto larger = _mm512_max_epu64(x, a);
            const auto diff = _mm512_sub_epi64(larger, smaller);
            const auto sum = _mm512_add_epi64(x, a);
            unsigned pending = filterPairs(diff, 0xff);
            pending |= filterPairs(sum, _mm512_cmple_epu64_mask(sum, limit));
            const auto nontrivial = _mm512_cmpgt_epu64_mask(smaller, one);
            const auto multiply = nontrivial & _mm512_cmple_epu64_mask(x, limA);
            if (multiply) pending |= filterPairs(_mm512_mullo_epi64(x, a), multiply);

            // An exact quotient cannot exceed L / divisor. Scalar replay checks
            // divisibility, so even a spurious small rotated quotient is safe.
            const auto reverse = _mm512_cmpgt_epu64_mask(a, x);
            const auto inv = _mm512_mask_set1_epi64(_mm512_loadu_si512(leafInv + i), reverse, dmZ.m_inv);
            const auto shift = _mm512_mask_set1_epi64(_mm512_loadu_si512(leafShift + i), reverse, dmZ.shift);
            const auto q = _mm512_rorv_epi64(_mm512_mullo_epi64(larger, inv), shift);
            const auto bound = _mm512_mask_mov_epi64(limA, reverse, limZ);
            pending |= nontrivial & _mm512_cmple_epu64_mask(q, bound);
#ifdef PROFILE
            if (AUDIT_BASE) {
                for (unsigned skipped = pending ^ 0xff; skipped; skipped &= skipped - 1) {
                    size_t j = i + __builtin_ctz(skipped);
                    operands(z, leaves[j], L, dmZ, leafM[j], leafLim[j], [&](u64 s) {
                        if (basePairValue(s)) throw runtime_error("Horner filter false negative");
                    });
                }
            }
#endif
            while (pending) {
                size_t j = i + __builtin_ctz(pending);
                operands(z, leaves[j], L, dmZ, leafM[j], leafLim[j], visit);
                pending &= pending - 1;
            }
        }
        return i;
    }
#endif

    Proposal propose(int root, int limit, int effort) {
        Proposal pick;
        u64 target = val[root];
        auto offer = [&](int shapeIdx, initializer_list<u64> group) {
            if (int(group.size()) > limit) return;
            for (auto it = group.begin(); it != group.end(); ++it) {
                if (!newValue(*it) || find(group.begin(), it, *it) != it) return;
            }
            ++hits[shapeIdx];
            if (int(group.size()) < limit) { limit = group.size(); pick.ties = 0; }
            if (rng(++pick.ties) == 0) {
                pick.values = group;
                pick.shape = shapeIdx;
            }
        };
        DivMagic dmTarget = makeMagic(target);
        PROF_DECL(th);
        // Invert up to three successive operations, checking the final leaf exactly.
        int width = min<int>(leaves.size(), effort);
        for (int i = 0; i < width && pick.ties < 30; ++i) {
            const DivMagic& dmA = leafM[i];
            operands(target, leaves[i], L, dmTarget, dmA, leafLim[i], [&](u64 y) {
                if (!newValue(y)) return;
                DivMagic dmY = makeMagic(y);
                for (size_t bi = 0; bi < leaves.size(); ++bi) {
                    const DivMagic& dmB = leafM[bi];
                    operands(y, leaves[bi], L, dmY, dmB, leafLim[bi], [&](u64 z) {
                        if (pairValue(z)) offer(SHAPE_HORNER3, {z, y});
                        if (limit < 3 || !newValue(z)) return;
                        DivMagic dmZ = makeMagic(z);
                        auto check = [&](u64 s) {
                            if (pairValue(s)) offer(SHAPE_HORNER4, {s, z, y});
                        };
                        size_t ci = 0;
#ifdef REBUILD_SIMD
                        if (useBase) ci = hornerBatch(z, dmZ, check);
#endif
                        for (; ci < leaves.size(); ++ci) {
                            operands(z, leaves[ci], L, dmZ, leafM[ci], leafLim[ci], check);
                        }
                    });
                }
            });
        }
        PROF_ADD(profHorner, th);
        PROF_DECL(ts);
        if (useBase ? baseSingles.empty() : singles.empty()) { PROF_ADD(profSplit, ts); return pick; }
        if (limit < 3) { PROF_ADD(profSplit, ts); return pick; }
        // Build a sampled index of two-step branches. Match complementary
        // branches exactly, so both halves of the split can change together.
        int bits = effort > 10 ? 19 : 16;
        size_t needB = size_t(1) << bits;
        if (limit >= 4) {
            if (branches.size() < needB) { branches.resize(needB); branchEpoch.assign(needB, 0); branchCur = 1; }
            if (++branchCur == 0) { fill(branchEpoch.begin(), branchEpoch.end(), 0); branchCur = 1; }
        }
        size_t singlePool = useBase ? baseSingles.size() : singles.size();
        int samples = min<int>((int)(singlePool * leaves.size()), (1 << bits) / 4);
        for (int i = 0; i < samples && pick.ties < 40; ++i) {
            u64 s = useBase ? baseSingles[rng(baseSingles.size())] : singles[rng(singles.size())];
            size_t ai = rng(leaves.size());
            u64 a = leaves[ai];
            DivMagic dmS = makeMagic(s);
            operands(s, a, L, dmS, leafM[ai], leafLim[ai], [&](u64 d) {
                if (!newValue(d) || d == s) return;
                operandsW(target, d, L, dmTarget, [&](u64 e) {
                    if (pairValue(e)) offer(SHAPE_SPLIT21, {s, d, e});
                    if (limit >= 4) {
                        size_t bi = hsh(e) >> (64 - bits);
                        if (branchEpoch[bi] == branchCur && branches[bi].value == e)
                            offer(SHAPE_SPLIT22, {s, d, branches[bi].first, e});
                    }
                });
                // limit can only decrease, so no future split22 can read this slot at 3.
                if (limit >= 4) {
                    size_t bd = hsh(d) >> (64 - bits);
                    branches[bd] = {d, s};
                    branchEpoch[bd] = branchCur;
                }
            });
        }
        PROF_ADD(profSplit, ts);
        return pick;
    }

    void run(double seconds, int effort, int plateau) {
        double start = now(), end = start + seconds;
        int stagnation = 0;
        while (MAX_ATTEMPTS ? attempts < MAX_ATTEMPTS : now() < end) {
            if (!initSchedule()) throw runtime_error("invalid closure");
            auto candidates = roots();
            if (candidates.empty()) { PROF_ADD(profTotal, start); return; }
            {
                PROF_DECL(tb);
                if (!FORCE_LEGACY && !baseValid) buildBaseDict();
                PROF_ADD(profDict, tb);
            }
            bool moved = false;
            for (int x : candidates) {
                if (!MAX_ATTEMPTS && now() >= end) break;
                ++attempts;
                ++tried[0];
                int freed = cuts[x].size();
                // A bounded upward step: one extra value while the walk stays near the best.
                bool kick = cost() < best + 3 && rng(8) == 0;
                int limit = min(4, freed + int(kick));
                PROF_DECL(td);
                dictionary(x);
                PROF_ADD(profDict, td);
                PROF_DECL(tp);
                auto replacement = propose(x, limit, effort);
                PROF_ADD(profProp, tp);
                int shape = replacement.shape;
                ++tried[shape];
                if (replacement.values.empty()) continue;
                vector<u64> before = orderedSet(), next;
                for (int w : sc.seq) {
                    if (w == x) next.insert(next.end(), replacement.values.begin(), replacement.values.end());
                    if (find(cuts[x].begin(), cuts[x].end(), w) == cuts[x].end()) next.push_back(val[w]);
                }
                baseValid = false;
                loadSet(next);
                PROF_DECL(tc);
                bool closed = closureOK(-1);
                PROF_ADD(profClos, tc);
                // Schedule slots were rebuilt, so remaining candidates are stale.
                if (!closed) { loadSet(before); baseValid = true; moved = true; break; }
                // Alternate derivations can release additional values outside the cut.
                for (int i = nal - 1; i >= 0; --i) {
                    int v = al[i];
                    if (removable(v) && !crit[v] && tryRemove(v)) commitRemove(v);
                }
                int grown = cost();
                bool shorter = grown < best;
                // Annealed drift: longer walks are accepted with a falling
                // probability so the set can cross valleys but stays near best.
                if (grown > best) {
                    double frac = MAX_ATTEMPTS ? double(attempts) / MAX_ATTEMPTS : (now() - start) / seconds;
                    double temp = 0.05 * exp(-5.0 * frac) + 0.0005;
                    if (double(rng(1000000)) / 1000000.0 > temp) { loadSet(before); baseValid = true; moved = true; break; }
                }
                Program out;
                bool valid = true;
                if (shorter) {
                    PROF_DECL(tsc);
                    valid = schedule(out, 3, 30000);
                    PROF_ADD(profSched, tsc);
                    if (!valid && initSchedule()) valid = pack(out);
                }
                if (!valid) {
                    loadSet(before);
                    baseValid = true;
                    moved = true;
                    break;
                }
                if (shorter) {
                    method = shapeName[shape];
                    savedBy[shape] += best - cost();
                    ++gains[shape];
                    best = cost();
                    bestProg = out;
                    bestSet = orderedSet();
                    stagnation = 0;
                }
                moved = true;
                ++accepted;
                ++kept[shape];
                break;
            }
            if (++stagnation >= plateau || !moved) {
                baseValid = false;
                loadSet(bestSet);
                stagnation = 0;
            }
        }
        PROF_ADD(profTotal, start);
    }
};

int main(int argc, char** argv) {
    ios::sync_with_stdio(false);
    if (argc != 2) return 2;
    rng.s = stoull(argv[1]) | 1;
    if (const char* ma = getenv("REBUILD_MAX_ATTEMPTS")) MAX_ATTEMPTS = atoll(ma);
    if (getenv("REBUILD_LEGACY_DICT")) FORCE_LEGACY = true;
#ifdef PROFILE
    if (getenv("REBUILD_AUDIT_BASE")) AUDIT_BASE = true;
#endif
    Puzzle p;
    double seconds;
    int effort, plateau;
    while (cin >> seconds >> effort >> plateau && readPuzzle(cin, p)) {
        auto e = make_unique<Search>(p);
        vector<u64> regs(48);
        copy(p.start.begin(), p.start.end(), regs.begin());
        set<u64> seen(p.start.begin(), p.start.end());
        for (auto step : p.prog) {
            u64 a = regs[step[1]], b = regs[step[2]];
            Wide value = 0;
            switch (step[0]) {
                case '+': value = a + b; break;
                case '-': if (a > b) value = a - b; break;
                case '*': value = Wide(a) * b; break;
                case '/': if (b && a % b == 0) value = a / b; break;
            }
            if (!value || value > p.L) throw runtime_error("input arithmetic");
            regs[step[3]] = u64(value);
            if (seen.insert(u64(value)).second) e->bestSet.push_back(u64(value));
        }
        if (seen.size() + 8 >= MV) throw runtime_error("value capacity");
        e->best = p.prog.size();
        e->bestProg = p.prog;
        e->loadSet(e->bestSet);
        if (!e->closureOK(-1)) throw runtime_error("seed closure");
        Program initial;
        bool reproduced = e->schedule(initial, 2, 3000);
        int initialLength = reproduced ? int(initial.size()) : -1;
        double t0 = now();
        e->run(seconds, effort, plateau);
        cout << "O " << p.id << ' ' << p.prog.size() << ' ' << e->bestProg.size() << ' ' << reproduced
             << ' ' << initialLength << ' ' << e->packTrials << ' ' << e->rescues << ' '
             << (int)(100 * (now() - t0)) / 100.0 << '\n';
#ifdef PROFILE
        cout << "T dict=" << profDict << " propose=" << profProp << " horner=" << profHorner << " split=" << profSplit
             << " closure=" << profClos << " schedule=" << profSched << " pack=" << profPack << " total=" << profTotal << '\n';
#endif
        for (int i = 0; i < 6; ++i)
            cout << "S " << Search::shapeName[i] << ' ' << e->tried[i] << ' ' << e->hits[i] << ' ' << e->kept[i] << ' '
                 << e->gains[i] << ' ' << e->savedBy[i] << '\n';
        cout << "E\n";
        for (auto s : e->bestProg) cout << char(s[0]) << ' ' << s[1] << ' ' << s[2] << ' ' << s[3] << '\n';
        cout.flush();
    }
}
