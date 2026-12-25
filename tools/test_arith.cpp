// T1-4 correctness test: Granlund-Montgomery odd-inverse divisibility and limit_div
// vs hardware % and 128-bit multiply, 1M random positive 64-bit pairs + edges.
#include <cstdint>
#include <cstdio>
#include <random>
#include <vector>
#include <bit>
using u64 = unsigned long long;
using Wide = unsigned __int128;

struct DivMagic { u64 m_inv; uint8_t shift; };
static inline DivMagic makeMagic(u64 a) {
    if (a > 1) {
        uint8_t s = (uint8_t)__builtin_ctzll(a);
        u64 m = a >> s;
        u64 inv = m;
        for (int k = 0; k < 5; ++k) inv *= 2ULL - m * inv;
        return {inv, s};
    }
    return {1, 0};
}
static inline bool exactDiv(u64 x, u64 a, const DivMagic& dm, u64& q_out) {
    u64 q = std::rotr(x * dm.m_inv, (int)dm.shift);
    if (Wide(q) * a == x) { q_out = q; return true; }
    return false;
}
int main() {
    const u64 L = 1000000000000000000ULL;
    std::mt19937_64 gen(12345);
    std::vector<u64> edges = {1, 2, 3, 4, 6, 8, 9, 10, 12, 64, 65536, 1024, 1023,
                              1000000000ULL, 999999999999999999ULL, 1000000000000000000ULL,
                              (1ULL << 60) - 1, 1ULL << 60, (1ULL << 63), (1ULL << 63) + 1,
                              ~0ULL - 1, ~0ULL};
    long long badDiv = 0, badMul = 0, totalDiv = 0, totalMul = 0, divHits = 0, mulTrue = 0;
    auto test_pair = [&](u64 x, u64 a) {
        if (a == 0 || x == 0) return;
        DivMagic dm = makeMagic(a);
        u64 q = 0;
        bool ok = exactDiv(x, a, dm, q);
        bool want = (x % a == 0);
        ++totalDiv;
        if (ok != want || (want && q != x / a)) { if (badDiv < 10) std::printf("DIV BAD x=%llu a=%llu ok=%d want=%d q=%llu\n", x, a, (int)ok, (int)want, q); ++badDiv; }
        if (want) ++divHits;
        bool mul1 = ((Wide)x * a <= L);
        bool mul2 = (x <= L / a);
        ++totalMul;
        if (mul1 != mul2) { if (badMul < 10) std::printf("MUL BAD x=%llu a=%llu\n", x, a); ++badMul; }
        if (mul1) ++mulTrue;
    };
    for (u64 e1 : edges) for (u64 e2 : edges) test_pair(e1, e2);
    for (u64 e : edges) for (int i = 0; i < 400; ++i) { test_pair(e, gen() % L + 1); test_pair(gen() % L + 1, e); }
    for (int i = 0; i < 500000; ++i) {
        u64 x = gen() % L + 1;
        u64 a = gen() % (gen() % 3 == 0 ? 1000000ULL : L) + 1;
        test_pair(x, a);
    }
    for (int i = 0; i < 500000; ++i) {
        u64 a = gen() % 100000 + 1;
        u64 k = gen() % (L / a) + 1;
        test_pair(a * k, a);
    }
    for (u64 s = 0; s < 63; ++s) {
        u64 a = (1ULL << s) * (2 * (gen() % 1000) + 1);
        for (int i = 0; i < 200; ++i) test_pair(gen() % L + 1, a);
    }
    // Also test full 64-bit x (outside L) for exactDiv only.
    for (int i = 0; i < 200000; ++i) {
        u64 x = gen(), a = gen() | 1;
        DivMagic dm = makeMagic(a); u64 q = 0;
        bool ok = exactDiv(x, a, dm, q); bool want = (x % a == 0); ++totalDiv;
        if (ok != want || (want && q != x / a)) { if (badDiv < 10) std::printf("DIV64 BAD x=%llu a=%llu\n", x, a); ++badDiv; }
    }
    std::printf("tested div=%lld mul=%lld divHits=%lld mulTrue=%lld badDiv=%lld badMul=%lld\n",
                totalDiv, totalMul, divHits, mulTrue, badDiv, badMul);
    return (badDiv || badMul) ? 1 : 0;
}
