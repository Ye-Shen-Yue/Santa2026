// Whole-chain joint re-derivation, compiled after the public value-set engine.
// A window is a run of five to twelve required values where every link has a
// single consumer, plus the helper values used only inside the run. The whole
// window is re-derived from the kept values with a beam over coverage states;
// the window is replaced only when the new helpers cost fewer instructions
// than the old ones.
#include <fstream>
#include <unordered_map>
using Program = vector<array<int, 4>>;
using Wide = unsigned __int128;

// For a positive divisor d = odd * 2^shift, an exact quotient is
// recoverable modulo 2^64. Verify the full product to reject nonmultiples.
struct Divisor {
    u64 inv;
    int shift;
    explicit Divisor(u64 d) : shift(countr_zero(d)) {
        u64 odd = d >> shift;
        inv = (3 * odd) ^ 2; // five correct bits
        for (int i = 0; i < 4; ++i) inv *= 2 - odd * inv;
    }
    u64 quotient(u64 x, u64 d) const {
        u64 q = rotr(x * inv, shift);
        return Wide(q) * d == x ? q : 0;
    }
};

// Preserve callback order, including duplicates, since each costs budget.
template<class F> inline void ops(u64 x, u64 a, u64 limit, F visit) {
    if (x != a) visit(x > a ? x - a : a - x);
    if (x <= limit - a) visit(x + a);
    if (a > 1 && x > 1 && Wide(x) * a <= limit) visit(x * a);
    if (a > 1 && a <= x / 2 && x % a == 0) visit(x / a);
    if (x > 1 && x <= a / 2 && a % x == 0) visit(a / x);
}

struct Operand {
    u64 value, mulLimit;
    Divisor divisor;
    Operand(u64 a, u64 limit) : value(a), mulLimit(limit / a), divisor(a) {}

    template<class F> void apply(u64 x, const Divisor& dx, u64 limit, F visit) const {
        if (x != value) visit(x > value ? x - value : value - x);
        if (x <= limit - value) visit(x + value);
        if (value <= 1 || x <= 1) return;
        if (x <= mulLimit) visit(x * value);
        u64 q = x > value ? divisor.quotient(x, value) : dx.quotient(value, x);
        if (q > 1) visit(q);
    }
};

struct ValueSet {
    vector<u64> key;
    vector<uint32_t> epoch;
    uint32_t cur = 0;
    int bits = 8;
    size_t mask = 255, filled = 0;
    // n is the number of distinct values expected, not the number of inputs.
    void reset(size_t n) {
        int b = 8;
        while ((1ULL << b) < 4 * n) ++b;
        if (key.size() < (size_t(1) << b)) { key.assign(size_t(1) << b, 0); epoch.assign(size_t(1) << b, 0); cur = 0; }
        bits = b;
        mask = (size_t(1) << b) - 1;
        filled = 0;
        if (++cur == 0) { fill(epoch.begin(), epoch.end(), 0); cur = 1; }
    }
    inline size_t at(u64 v) const {
        size_t i = hsh(v) >> (64 - bits);
        while (epoch[i] == cur && key[i] != v) i = (i + 1) & mask;
        return i;
    }
    inline bool has(u64 v) const { return epoch[at(v)] == cur; }
    // Rehash at half load using the active mask, even after a smaller reset.
    void grow() {
        vector<u64> old;
        old.reserve(filled);
        for (size_t i = 0; i <= mask; ++i) if (epoch[i] == cur) old.push_back(key[i]);
        reset(filled);
        for (u64 v : old) insert(v);
    }
    inline bool insert(u64 v) {
        size_t i = at(v);
        if (epoch[i] != cur) {
            key[i] = v;
            epoch[i] = cur;
            if (++filled * 2 > mask + 1) grow();
            return true;
        }
        return false;
    }
};

struct ChainWin : Engine {
    using Engine::Engine;
    struct Cand { vector<u64> values; bool reuse = false; u64 tie = 0; };
    struct Combo { int helpers = 0; bool reuse = false; u64 tie = 0; };

    static constexpr int MAX_REBUILD = 10, FRAGS = 8, BEAM = 16, TRIES = 3, GROW = 2, MAX_EVAL = 6;

    vector<int> users[MV], stack_, J, touched, win_;
    int refc[MV] = {}, seenA[MV] = {}, stampA = 0;
    uint8_t inWin[MV] = {};
    vector<u64> leaves, first, avail;
    ValueSet pairs, extra, anewSet, seen, winValues;
    vector<Operand> all;
    // One bit per hash bucket. A miss excludes pairs, extra and anewSet.
    static constexpr int FILTER_BITS = 17;
    using Filter = array<u64, 1 << (FILTER_BITS - 6)>;
    Filter baseFilter, extraFilter;
    static void markValue(Filter& filter, u64 v) {
        size_t bit = hsh(v) >> (64 - FILTER_BITS);
        filter[bit >> 6] |= 1ULL << (bit & 63);
    }
    bool possible(u64 v) const {
        size_t bit = hsh(v) >> (64 - FILTER_BITS);
        return ((baseFilter[bit >> 6] | extraFilter[bit >> 6]) >> (bit & 63)) & 1;
    }
    size_t nBase = 0;
    ll budget = 0;
    ofstream chainLog;
    int debugLeft = getenv("CHAIN_DEBUG") ? atoi(getenv("CHAIN_DEBUG")) : 0;
    unordered_map<u64, array<u64, 2>> operandsOf;
    vector<u64> removedVals, rebuildVals;

    bool forceGrow = false;
    ll stWindows = 0, stWinOk = 0, stSkipSlack = 0, stSkipBeam = 0, stFrags = 0, stBeamStates = 0, stFull = 0,
       stEval = 0, stPlateau = 0, stGrow = 0, stPackFail = 0, stGains = 0, stSaved = 0, stClosFail = 0, stBack = 0,
       stLinkFail = 0;
    ll stCollected = 0, stSupplies = 0, stPairs = 0, stCompoundGains = 0;
    vector<vector<u64>> supplies;
    ValueSet supplySeen;
    double tempNow = 0;
    // Demand-first diagnostics: x value -> number of slack windows that
    // could re-parent a boundary through x.
    unordered_map<u64, int> demandWin;
    unordered_map<u64, int> genDistinct, beamDistinct;
    ValueSet demandSet;
    ofstream* supplyDump = nullptr;
    int accepted = 0, attempts = 0, packTrials = 0, rescues = 0, scheduled = 0;

    // Inverse-solve, for every slack window boundary, the missing operand x
    // that would allow a direct re-parent from an out-of-window value with a
    // single legal operation. Diagnostic only; never archived.
    void demandScan(bool quiet) {
        if (!initSchedule()) return;
        buildUsers();
        buildWindows();
        int winTotal = 0, winCovered = 0, winMulti = 0;
        ll releaseSum = 0, rebuildSum = 0;
        demandWin.clear();
        for (Window& w : windows) {
            if (w.slack <= 0) continue;
            ++winTotal;
            rebuildSum += (ll)w.rebuild.size();
            collectLeaves(w);
            vector<u64> xs;
            int covered = 0;
            for (int r : w.rebuild) {
                u64 t = val[r];
                bool any = false;
                for (u64 a : leaves) {
                    auto tryX = [&](u64 x) {
                        if (!x || x > P.L || x == t || x == a || look(x) >= 0) return;
                        if (std::count(w.removed.begin(), w.removed.end(), x)) return;
                        if (std::find(xs.begin(), xs.end(), x) == xs.end()) xs.push_back(x);
                        any = true;
                    };
                    if (t > a) tryX(t - a);                        // t = a + x
                    if (a > t) tryX(a - t);                        // t = a - x
                    if (t + a <= P.L && t + a > t) tryX(t + a);    // t = x - a
                    if (a && t % a == 0 && t / a >= 2) tryX(t / a);// t = a * x
                    if (t >= 2 && a % t == 0 && a / t >= 2) tryX(a / t); // t = a / x
                    u64 p = t * a;
                    if (a && p / a == t && p <= P.L && p > t) tryX(p); // t = x / a
                }
                if (any) ++covered;
            }
            if (covered == (int)w.rebuild.size()) {
                ++winCovered;
                if (w.slack >= 2) ++winMulti;
                releaseSum += w.slack;
                for (u64 x : xs) ++demandWin[x];
            }
        }
        vector<pair<int, u64>> top;
        for (auto& kv : demandWin) top.push_back({kv.second, kv.first});
        sort(top.begin(), top.end(), [](const auto& x, const auto& y) { return x.first > y.first; });
        // Keep the most-shared demands as the supply targets: fragments that
        // produce one of these are worth extra temporary cost.
        demandSet.reset(4096);
        for (size_t i = 0; i < top.size() && i < 64; ++i) demandSet.insert(top[i].second);
        if (!quiet) {
            printf("D slackWindows %d covered %d multiSlack %d releaseSum %lld rebuildSum %lld distinctDemands %zu\n",
                   winTotal, winCovered, winMulti, releaseSum, rebuildSum, demandWin.size());
            printf("D topDemands");
            for (size_t i = 0; i < top.size() && i < 15; ++i) printf(" %llu:%d", (unsigned long long)top[i].second, top[i].first);
            printf("\n");
            fflush(stdout);
        }
    }

    bool pack(Program& output) {
        packTrials++;
        int degree[MV] = {}, need[MV] = {};
        vector<int> order;
        for (int x : sc.seq) { degree[sc.da[x]]++; degree[sc.db[x]]++; }
        int n = (int)sc.seq.size(), budgetLeft = 30000;
        auto dfs = [&](auto& self, int live) -> bool {
            if ((int)order.size() == n) return true;
            if (--budgetLeft < 0) return false;
            vector<pair<int, int>> ready;
            for (int i = n - 1; i >= 0; --i) {
                int x = sc.seq[i];
                if (degree[x] || live + !need[x] > P.regs) continue;
                int a = sc.da[x], b = sc.db[x];
                int delta = !need[a] + (a != b && !need[b]) - bool(need[x]);
                if (live + delta <= P.regs) ready.emplace_back(delta * MV - i, x);
            }
            sort(ready.begin(), ready.end());
            for (auto item : ready) {
                int x = item.second, a = sc.da[x], b = sc.db[x];
                int next = live - bool(need[x]);
                degree[x] = -1;
                for (int v : {a, b}) { --degree[v]; if (!need[v]++) ++next; }
                order.push_back(x);
                if (self(self, next)) return true;
                order.pop_back();
                for (int v : {a, b}) { ++degree[v]; --need[v]; }
                degree[x] = 0;
                if (budgetLeft < 0) return false;
            }
            return false;
        };
        if (!dfs(dfs, 0)) return false;
        sc.seq.assign(order.rbegin(), order.rend());
        if (overflow(P.regs) || !emitSchedule(output)) return false;
        rescues++;
        return true;
    }

    void buildUsers() {
        for (int i = 0; i < nal; ++i) users[al[i]].clear();
        for (int v : sc.seq) {
            users[sc.da[v]].push_back(v);
            if (sc.db[v] != sc.da[v]) users[sc.db[v]].push_back(v);
        }
        for (int i = 0; i < nal; ++i) refc[al[i]] = (int)users[al[i]].size();
    }

    // A window: a cluster of one to four non-required helpers, everything
    // that loses its last use when their definitions go (reference count
    // peel), and the boundaries that have to be restored because they are
    // required values or have consumers outside the cut. The beam re-derives
    // every restored value; the window pays off when the new helpers cost
    // fewer instructions than the values that disappear.
    struct Window {
        vector<int> rebuild, removed;
        int slack = 0;
    };
    vector<Window> windows;

    void buildWindows() {
        windows.clear();
        vector<int> seeds, cluster, removed, rebuild;
        for (int w : sc.seq)
            if (!isS[w] && !isT[w] && users[w].size() >= 1 && users[w].size() <= 8) seeds.push_back(w);
        if (seeds.empty()) return;
        for (int attempt = 0; attempt < 32; ++attempt) {
            int seed = seeds[rng(seeds.size())];
            cluster.assign(1, seed);
            // Extend with helpers that share a consumer with the cluster.
            for (int e = 0; e < 4 && (int)cluster.size() < 4; ++e) {
                int baseSlot = cluster[rng(cluster.size())];
                for (int u : users[baseSlot]) {
                    int o1 = sc.da[u], o2 = sc.db[u];
                    for (int o : {o1, o2}) {
                        if (o != baseSlot && !isS[o] && !isT[o] && users[o].size() >= 1 && users[o].size() <= 8 &&
                            find(cluster.begin(), cluster.end(), o) == cluster.end()) {
                            cluster.push_back(o);
                            break;
                        }
                        if (o1 == o2) break;
                    }
                    if ((int)cluster.size() >= 4) break;
                }
            }
            for (int x : J) inWin[x] = 0;
            J.clear();
            // The definitions of the members die, so the outputs of their
            // consumers have to be re-derived and join the cut. Values whose
            // every use dies with the cut are removed and keep propagating;
            // required values and values with outside consumers are restored.
            for (int x : cluster) { inWin[x] = 1; J.push_back(x); }
            removed = cluster;
            for (size_t h = 0; h < J.size(); ++h) {
                int x = J[h];
                if (std::count(removed.begin(), removed.end(), x)) {
                    // Consumers of a removed value need re-derivation.
                    for (int u : users[x]) if (!inWin[u]) { inWin[u] = 1; J.push_back(u); }
                    // Operands that lose their last use peel too.
                    int o1 = sc.da[x], o2 = sc.db[x];
                    for (int o : {o1, o2}) {
                        if (isS[o] || isT[o] || inWin[o]) { if (o1 == o2) break; continue; }
                        bool last_use = true;
                        for (int u2 : users[o]) if (!inWin[u2]) { last_use = false; break; }
                        if (last_use) { inWin[o] = 1; J.push_back(o); removed.push_back(o); }
                        if (o1 == o2) break;
                    }
                }
            }
            // Split: removed values are those nothing outside the cut uses;
            // everything else in the cut is restored by the beam.
            rebuild.clear();
            for (int x : J) {
                bool needed = isT[x];
                for (int u : users[x]) if (!inWin[u]) { needed = true; break; }
                if (needed) rebuild.push_back(x);
            }
            removed.erase(std::remove_if(removed.begin(), removed.end(), [&](int x) {
                return std::count(rebuild.begin(), rebuild.end(), x) > 0 || !std::count(J.begin(), J.end(), x);
            }), removed.end());
            int slack = (int)removed.size();
            if (slack >= 1 && slack <= 24 && (int)rebuild.size() <= MAX_REBUILD) {
                windows.push_back({rebuild, removed, slack});
            }
            for (int x : J) inWin[x] = 0;
            J.clear();
        }
    }

    void collectLeaves(const Window& win) {
        for (int x : J) inWin[x] = 0;
        J.clear();
        for (int v : win.removed) inWin[v] = 1;
        for (int v : win.rebuild) inWin[v] = 1;
        leaves.clear();
        for (int i = 0; i < nal; ++i) if (!inWin[al[i]]) leaves.push_back(av[i]);
    }

    void buildLeaves(const Window& win) {
        collectLeaves(win);
        nBase = leaves.size();
        all.clear();
        all.reserve(nBase + 32);
        for (u64 v : leaves) all.emplace_back(v, L);
        baseFilter.fill(0);
        pairs.reset(nBase * (nBase + 1) + 64);
        winValues.reset(256);
        for (int v : win.removed) winValues.insert(val[v]);
        for (size_t i = 0; i < leaves.size(); ++i)
            for (size_t j = 0; j <= i; ++j)
                all[j].apply(leaves[i], all[i].divisor, L, [&](u64 v) {
                    if (look(v) < 0 && pairs.insert(v)) markValue(baseFilter, v);
                });
    }

    // Values available for reuse: new helpers plus already recovered targets.
    void setAvail(const vector<u64>& values) {
        all.erase(all.begin() + nBase, all.end());
        extraFilter.fill(0);
        anewSet.reset(64);
        for (u64 v : values) {
            all.emplace_back(v, L);
            anewSet.insert(v);
            markValue(extraFilter, v);
        }
        extra.reset(values.size() * (nBase + values.size()) * 5 + 64);
        auto add = [&](u64 v) {
            if (look(v) < 0 && !anewSet.has(v) && extra.insert(v)) markValue(extraFilter, v);
        };
        for (size_t i = nBase; i < all.size(); ++i)
            for (size_t j = 0; j <= i; ++j)
                all[j].apply(all[i].value, all[i].divisor, L, add);
    }

    // Chains of the shape target = ((s op c) op b) op a, with y = z op b:
    // s is one step from a pair of available values, z and y are the new ones.
    void gen(u64 target, const vector<u64>& firstList, int cap, vector<Cand>& out) {
        int baseCount = (int)out.size();
        bool fresh = all.size() > nBase;
        auto isNew = [&](u64 v) { return look(v) < 0 && !anewSet.has(v); };
        auto pairOK = [&](u64 v) { return pairs.has(v) || (fresh && extra.has(v)); };
        auto add = [&](vector<u64> values, bool reuse) {
            sort(values.begin(), values.end());
            u64 h = 0;
            for (u64 v : values) h = (h ^ hsh(v)) * 0x100000001B3ULL;
            if (!seen.insert(h)) return;
            out.push_back({move(values), reuse, rng(1ULL << 62)});
        };
        auto room = [&]() { return (int)out.size() - baseCount < cap; };
        auto emit = [&](u64 z, u64 y, bool reuse) {
            if (!possible(z)) return;
            if (pairOK(z)) add({z, y}, reuse);
            else if (anewSet.has(z)) add({y}, true);
        };
        auto level3 = [&](u64 y, bool fa) {
            Divisor dy(y);
            for (size_t bi = 0; bi < all.size() && budget > 0; ++bi) {
                all[bi].apply(y, dy, L, [&](u64 z) {
                    if (--budget <= 0 || z == y) return;
                    emit(z, y, fa || bi >= nBase);
                });
            }
        };
        auto level4 = [&](u64 y, bool fa) {
            Divisor dy(y);
            for (size_t bi = 0; bi < all.size() && budget > 0; ++bi) {
                all[bi].apply(y, dy, L, [&](u64 z) {
                    if (budget <= 0 || z == y || !isNew(z)) return;
                    Divisor dz(z);
                    for (size_t ci = 0; ci < all.size() && budget > 0; ++ci) {
                        all[ci].apply(z, dz, L, [&](u64 s) {
                            if (--budget <= 0 || s == z || s == y) return;
                            if (possible(s) && (pairOK(s) || anewSet.has(s))) add({s, z, y}, fa || bi >= nBase || ci >= nBase);
                        });
                    }
                });
            }
        };
        seen.reset(1024);
        budget = 50000;
        bool direct = false;
        auto addEmpty = [&]() { if (!direct) { direct = true; add({}, true); } };
        // Full scan for a zero-cost recovery: the target may already follow
        // from two values that survive the window.
        for (const Operand& a : all) {
            bool stop = false;
            ops(target, a.value, L, [&](u64 y) {
                if ((look(y) >= 0 && !winValues.has(y)) || anewSet.has(y)) { addEmpty(); stop = true; }
            });
            if (stop) return;
        }
        for (u64 a : firstList) {
            ops(target, a, L, [&](u64 y) {
                // The target may already follow from values that survive the
                // window; then this target costs nothing.
                if (look(y) >= 0 && !winValues.has(y)) addEmpty();
                else if (isNew(y)) level3(y, anewSet.has(a));
            });
            if (budget <= 0 || !room()) break;
        }
        if (!room()) return;
        budget = 80000;
        for (size_t i = 0; i < firstList.size() && i < 4 && budget > 0 && room(); ++i)
            ops(target, firstList[i], L, [&](u64 y) { if (isNew(y)) level4(y, anewSet.has(firstList[i])); });
        sort(out.begin() + baseCount, out.end(), [](const Cand& x, const Cand& y) {
            if (x.values.size() != y.values.size()) return x.values.size() < y.values.size();
            if (x.reuse != y.reuse) return x.reuse;
            return x.tie < y.tie;
        });
        if ((int)out.size() > baseCount + cap) out.resize(baseCount + cap);
    }

    // Base in order, the window targets back in place, then the new helpers.
    vector<u64> base_, winTargets_;
    size_t insertAt = 0;
    void buildKeep(const Window& win) {
        operandsOf.clear();
        for (int w : sc.seq) operandsOf[val[w]] = {val[sc.da[w]], val[sc.db[w]]};
        removedVals.clear();
        for (int v : win.removed) removedVals.push_back(val[v]);
        rebuildVals.clear();
        for (int v : win.rebuild) rebuildVals.push_back(val[v]);
        base_.clear();
        winTargets_.clear();
        insertAt = SIZE_MAX;
        for (int w : sc.seq) {
            if (!inWin[w]) { base_.push_back(val[w]); continue; }
            if (insertAt == SIZE_MAX) insertAt = base_.size();
            winTargets_.push_back(val[w]);
        }
        if (insertAt == SIZE_MAX) insertAt = base_.size();
    }

    // Loads the candidate set and prunes it. False means the set is not closed.
    bool evaluate(const Window& win, const vector<u64>& helpers) {
        vector<u64> next(base_.begin(), base_.begin() + insertAt);
        next.insert(next.end(), winTargets_.begin(), winTargets_.end());
        next.insert(next.end(), helpers.begin(), helpers.end());
        next.insert(next.end(), base_.begin() + insertAt, base_.end());
        for (u64 t : P.targets)
            if (std::count(next.begin(), next.end(), t) == 0) {
                cerr << "EVAL MISS target " << t << " insertAt=" << insertAt
                     << " base=" << base_.size() << " winT=" << winTargets_.size()
                     << " helpers=" << helpers.size() << " nal=" << nal << endl;
            }
        loadSet(next);
        if (!closureOK(-1)) {
            ++stClosFail;
            if (debugLeft > 0) {
                --debugLeft;
                vector<char> vis(MV, 0);
                vector<int> que;
                for (int s2 : startSlots) { vis[s2] = 1; que.push_back(s2); }
                if (one >= 0 && !vis[one]) { vis[one] = 1; que.push_back(one); }
                for (size_t qh = 0; qh < que.size(); ++qh)
                    for (int t : inc[que[qh]]) {
                        int x = ta[t], y = tb[t], c = tc[t];
                        int miss = x == y ? (x == que[qh] ? c : -1) : vis[x] + vis[y] + vis[c] == 2 ? (!vis[x] ? x : !vis[y] ? y : c) : -1;
                        if (miss >= 0 && !vis[miss]) { vis[miss] = 1; que.push_back(miss); }
                    }
                cerr << "removed";
                for (u64 v : removedVals) cerr << " " << v;
                cerr << " | rebuild";
                for (u64 v : rebuildVals) cerr << " " << v;
                cerr << " | helpers";
                for (u64 v : helpers) cerr << " " << v;
                cerr << "\n";
                for (size_t i = 0; i < next.size(); ++i) {
                    int v = look(next[i]);
                    if (v < 0 || vis[v]) continue;
                    auto it = operandsOf.find(next[i]);
                    cerr << "  lost " << next[i] << (it == operandsOf.end() ? " new:" : ":");
                    if (it != operandsOf.end())
                        for (u64 o : it->second) fprintf(stderr, " %llu(%s)", (unsigned long long)o,
                            std::count(removedVals.begin(), removedVals.end(), o) ? "removed" : look(o) < 0 ? "absent" : vis[look(o)] ? "ok" : "lost");
                    fprintf(stderr, "\n");
                }
            }
            return false;
        }
        for (int i = nal - 1; i >= 0; --i) {
            int v = al[i];
            if (removable(v) && !crit[v] && tryRemove(v)) commitRemove(v);
        }
        return true;
    }

    void pickLeaves(int count, vector<u64>& out) {
        out.clear();
        for (int i = 0; i < count && !leaves.empty(); ++i) out.push_back(leaves[rng(leaves.size())]);
    }

    // Beam state: which window targets have a derivation, the new helpers and
    // the recovered target values available to later fragments.
    struct BState {
        unsigned covered = 0;
        vector<u64> helpers, recovered;
        bool reuse = false;
        bool dem = false;
    };

    // One window attempt. mode 0: drift walk (accepts plateau/growth);
    // mode 1: supply collection (records equal-length and +1 rewrites as
    // candidate states, never moves the baseline); mode 2: compound search
    // from a supplied state (accepts strictly shorter only). Returns true if
    // the baseline improved.
    bool windowRound(double deadline, int mode, vector<Cand>& frags,
                     vector<BState>& beam, vector<BState>& next, vector<BState>& fulls) {
        if (!initSchedule()) throw runtime_error("invalid closure");
        buildUsers();
        ++stWindows;
        ++attempts;
        buildWindows();
        if (windows.empty()) {
            ++stSkipSlack;
            loadSet(bestSet);
            return false;
        }
        const Window& win = windows[rng(windows.size())];
        ++stWinOk;
        buildLeaves(win);
        buildKeep(win);
            // Beam over coverage levels; states of equal coverage keep the
            // cheapest helper sets, the beam keeps the best few per level.
            vector<int> unc;
            vector<u64> more;
            beam.assign(1, BState());
            double beamEnd = min(deadline, now() + 0.25);
            bool timedOut = false;
            for (size_t level = 0; level < win.rebuild.size() && !beam.empty(); ++level) {
                next.clear();
                for (const BState& st : beam) {
                    // Order the uncovered targets: recovered neighbours first,
                    // then random; at most TRIES of them per state.
                    unc.clear();
                    for (size_t i = 0; i < win.rebuild.size(); ++i)
                        if (!(st.covered >> i & 1)) unc.push_back((int)i);
                    for (size_t i = 1; i < unc.size(); ++i) swap(unc[i], unc[i + rng(unc.size() - i)]);
                    avail = st.helpers;
                    avail.insert(avail.end(), st.recovered.begin(), st.recovered.end());
                    setAvail(avail);
                    int tried = 0;
                    for (int idx : unc) {
                        if (tried >= TRIES || now() > beamEnd) { timedOut = now() > beamEnd; break; }
                        first = st.recovered;
                        // The kept operand of the original definition is the
                        // best hint for re-parenting the value.
                        u64 tv = val[win.rebuild[idx]];
                        auto it = operandsOf.find(tv);
                        if (it != operandsOf.end())
                            for (u64 o : it->second)
                                if (look(o) >= 0 && !winValues.has(o) && !anewSet.has(o) &&
                                    std::count(first.begin(), first.end(), o) == 0)
                                    first.push_back(o);
                        pickLeaves(16, more);
                        first.insert(first.end(), more.begin(), more.end());
                        frags.clear();
                        gen(val[win.rebuild[idx]], first, FRAGS, frags);
                        if ((int)frags.size() < 2) {
                            first.clear();
                            pickLeaves(16, first);
                            frags.clear();
                            gen(val[win.rebuild[idx]], first, FRAGS, frags);
                        }
                        if (frags.empty()) continue;
                        ++tried;
                        stFrags += (ll)frags.size();
                        for (const Cand& f : frags) {
                            u64 gh = (u64)f.values.size();
                            for (u64 v : f.values) gh = (gh ^ hsh(v)) * 0x100000001B3ULL;
                            ++genDistinct[gh];
                            // Fragments producing a shared demanded value buy
                            // up to three extra temporary helpers.
                            bool fHasD = false;
                            for (u64 v : f.values) if (demandSet.has(v)) { fHasD = true; break; }
                            if ((int)(st.helpers.size() + f.values.size()) > win.slack + (fHasD ? 3 : GROW)) continue;
                            BState ns;
                            ns.covered = st.covered | (1u << idx);
                            ns.helpers = st.helpers;
                            ns.helpers.insert(ns.helpers.end(), f.values.begin(), f.values.end());
                            ns.recovered = st.recovered;
                            ns.recovered.push_back(val[win.rebuild[idx]]);
                            ns.reuse = st.reuse || f.reuse;
                            ns.dem = st.dem || fHasD;
                            next.push_back(move(ns));
                        }
                    }
                    if (timedOut) break;
                }
                ++stBeamStates += (ll)next.size();
                // Deduplicate on (coverage, helper set) and keep per coverage
                // count the cheapest states, then the global beam.
                sort(next.begin(), next.end(), [](const BState& x, const BState& y) {
                    if (x.covered != y.covered) return x.covered < y.covered;
                    if (x.helpers.size() != y.helpers.size()) return x.helpers.size() < y.helpers.size();
                    return x.reuse > y.reuse;
                });
                vector<BState> dedup;
                {
                    ValueSet ded;
                    ded.reset(4096);
                    unsigned lastCov = ~0u;
                    size_t lastSize = 0;
                    for (BState& s : next) {
                        u64 h = s.covered * 0x9E3779B97F4A7C15ULL;
                        for (u64 v : s.helpers) h = (h ^ hsh(v)) * 0x100000001B3ULL;
                        bool dup = ded.has(h) && s.covered == lastCov && s.helpers.size() == lastSize;
                        if (!dup && !ded.has(h)) {
                            ded.insert(h);
                            dedup.push_back(move(s));
                            lastCov = s.covered;
                            lastSize = s.helpers.size();
                        }
                    }
                }
                next.swap(dedup);
                stable_sort(next.begin(), next.end(), [](const BState& x, const BState& y) {
                    size_t cx = __builtin_popcount(x.covered), cy = __builtin_popcount(y.covered);
                    if (cx != cy) return cx > cy;
                    if (x.dem != y.dem) return x.dem;
                    return x.helpers.size() < y.helpers.size();
                });
                if ((int)next.size() > BEAM) next.resize(BEAM);
                beam.swap(next);
                if (timedOut) break;
            }
            fulls.clear();
            for (const BState& st : beam) {
                unsigned full = (1u << win.rebuild.size()) - 1;
                if (st.covered == full) fulls.push_back(st);
            }
            if (fulls.empty()) {
                ++stSkipBeam;
                loadSet(bestSet);
                return false;
            }
            ++stFull;
            for (const BState& st : fulls) {
                u64 bh = st.helpers.size();
                for (u64 v : st.helpers) bh = (bh ^ hsh(v)) * 0x100000001B3ULL;
                ++beamDistinct[bh];
            }
            sort(fulls.begin(), fulls.end(), [](const BState& x, const BState& y) { return x.helpers.size() < y.helpers.size(); });
            for (size_t k = 0; k < fulls.size() && (int)k < MAX_EVAL; ++k) {
                bool ok = evaluate(win, fulls[k].helpers);
                if (!ok) continue;
                ++stEval;
                int len = cost();
                Program out;
                bool shorter = len < best;
                if (shorter && chainLog.is_open())
                    chainLog << "short win rebuild=" << win.rebuild.size() << " oldHelpers=" << win.slack
                             << " newHelpers=" << fulls[k].helpers.size() << " len=" << len << " best=" << best << '\n';
                if (mode == 1) {
                    if (shorter) {
                        // A strict gain is a real improvement even while
                        // collecting; apply it to the baseline.
                        ++scheduled;
                        bool valid = schedule(out, 3, 30000);
                        if (!valid && initSchedule()) valid = pack(out);
                        if (!valid) { ++stPackFail; loadSet(bestSet); return false; }
                        stSaved += best - len;
                        best = len;
                        bestProg = out;
                        bestSet = orderedSet();
                        ++stGains;
                        return true;
                    }
                    bool hasDem = false;
                    for (u64 v : fulls[k].helpers) if (demandSet.has(v)) { hasDem = true; break; }
                    // Supply collection: record the resulting live-value set
                    // as a candidate rewrite, never move the baseline.
                    // Demand-carrying states may be up to three over.
                    if (len == best || len == best + 1 || (hasDem && len <= best + 3)) {
                        ++stCollected;
                        // orderedSet() reads the schedule sequence, which
                        // loadSet leaves stale; rebuild it first.
                        if (initSchedule()) {
                            vector<u64> s = orderedSet();
                            sort(s.begin(), s.end());
                            u64 h = 0;
                            for (u64 v : s) h = (h ^ hsh(v)) * 0x100000001B3ULL;
                            if (!supplySeen.has(h)) {
                                supplySeen.insert(h);
                                supplies.push_back(move(s));
                                ++stSupplies;
                                if (supplyDump)
                                    { *supplyDump << P.id << ' ' << supplies.back().size(); for (u64 v : supplies.back()) *supplyDump << ' ' << v; *supplyDump << '\n'; supplyDump->flush(); }
                            }
                        }
                    }
                    loadSet(bestSet);
                    return false;
                }
                if (mode == 2 && !shorter) continue;
                if (mode == 0 && len > best && !forceGrow) {
                    double temp = tempNow;
                    if (rng.u() > temp) continue;
                }
                bool valid = true;
                if (shorter) {
                    ++scheduled;
                    valid = schedule(out, 3, 30000);
                    if (!valid && initSchedule()) valid = pack(out);
                    if (!valid) ++stPackFail;
                }
                if (!valid) continue;
                if (shorter) {
                    stSaved += best - len;
                    best = len;
                    bestProg = out;
                    bestSet = orderedSet();
                    ++stGains;
                    if (mode == 2) ++stCompoundGains;
                    return true;
                } else if (len == best) ++stPlateau;
                else ++stGrow;
                ++accepted;
                loadSet(bestSet); // unreachable for mode 2 (shorter only); drift continues from the moved state
                return false;
            }
            loadSet(bestSet);
            return false;
    }
    // Nothing accepted: keep the baseline loaded.

    void run(double seconds, int effort, int plateau) {
        double start = now(), end = start + seconds;
        demandScan(true);
        int stagnation = 0;
        vector<Cand> frags;
        vector<BState> beam, next, fulls;
        supplies.clear();
        supplySeen.reset(1 << 16);
        const int SUPPLY_CAP = 32;
        while (now() < end) {
            // Phase A: collect candidate rewrites from the baseline graph.
            double collectEnd = min(end, now() + 0.3 * (end - now()));
            while ((int)supplies.size() < SUPPLY_CAP && now() < collectEnd) {
                tempNow = 0.05 * exp(-5.0 * (now() - start) / seconds) + 0.0005;
                windowRound(collectEnd, 1, frags, beam, next, fulls);
            }
            // Phase B: load each supplied state and search only for strict
            // gains that the supplied values unlock elsewhere.
            if (supplies.empty()) continue;
            double share = (end - now()) / (double)supplies.size();
            for (size_t si = 0; si < supplies.size() && now() < end; ++si) {
                ++stPairs;
                for (u64 t : P.targets)
                    if (std::count(supplies[si].begin(), supplies[si].end(), t) == 0)
                        cerr << "SUPPLY MISS target " << t << " size=" << supplies[si].size() << endl;
                loadSet(supplies[si]);
                double sEnd = min(end, now() + share);
                while (now() < sEnd) {
                    if (windowRound(sEnd, 2, frags, beam, next, fulls)) break;
                }
                loadSet(bestSet);
            }
            supplies.clear();
            supplySeen.reset(1 << 16);
        }
    }
};

static Puzzle makeCase(vector<u64> start, vector<u64> targets, Program prog) {
    Puzzle p;
    p.id = "selftest";
    p.start = start;
    p.targets = targets;
    p.L = 1000000;
    p.regs = 48;
    p.prog = prog;
    return p;
}

// A run of six required values, each one addition away from the previous one,
// with three single-use helper constants: re-deriving the run from 3 and 6
// costs fewer instructions than the three helpers.
// A run of six required values, each one addition away from the previous
// one, with two single-use helper constants: every target already follows
// from the starting values, so the helpers become dead and are pruned.
static int selftest() {
    int fails = 0;
    cout.setf(ios::unitbuf);
    // 4=2+2 (r3), 6=3+3 (r4), 10=4+6 (r5), then +5 each: 15..35
    Program prog = {{'+', 0, 0, 3}, {'+', 1, 1, 4}, {'+', 3, 4, 5},
                    {'+', 5, 2, 6}, {'+', 6, 2, 7}, {'+', 7, 2, 8}, {'+', 8, 2, 9}, {'+', 9, 2, 10}};
    Puzzle p = makeCase({2, 3, 5}, {10, 15, 20, 25, 30, 35}, prog);
    ChainWin e(p);
    e.loadSet({4, 6, 10, 15, 20, 25, 30, 35});
    if (!e.closureOK(-1)) { cout << "seed FAIL\n"; return 1; }
    e.best = 8;
    e.bestProg = prog;
    e.bestSet = {4, 6, 10, 15, 20, 25, 30, 35};
    e.run(3.0, 4, 20);
    cout << "windows=" << e.stWindows << " ok=" << e.stWinOk << " slackSkip=" << e.stSkipSlack << " beamSkip=" << e.stSkipBeam
         << " full=" << e.stFull << " evaluated=" << e.stEval << " gains=" << e.stGains << " best=" << e.best << '\n';
    if (e.best >= 8) { cout << "SELFTEST FAILED 1\n"; return 1; }
    cout << "SELFTEST OK 0\n";
    return 0;
}

int main(int argc, char** argv) {
    ios::sync_with_stdio(false);
    if (argc != 2) return 2;
    if (string(argv[1]) == "selftest") { rng.s = 12345; return selftest(); }
    rng.s = stoull(argv[1]) | 1;
    Puzzle p;
    double seconds;
    int effort, plateau;
    while (cin >> seconds >> effort >> plateau && readPuzzle(cin, p)) {
        auto e = make_unique<ChainWin>(p);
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
        if (getenv("CHAIN_DEBUG")) { cerr << "targets"; for (u64 t : p.targets) cerr << " " << t; cerr << " | bestSet"; for (u64 v : e->bestSet) cerr << " " << v; cerr << endl; }
        e->loadSet(e->bestSet);
        if (!e->closureOK(-1)) throw runtime_error("seed closure");
        Program initial;
        bool reproduced = e->schedule(initial, 2, 3000);
        int initialLength = reproduced ? int(initial.size()) : -1;
        if (getenv("CHAIN_DEMAND")) { e->demandScan(false); continue; }
        if (const char* dump = getenv("CHAIN_DUMP")) e->supplyDump = new ofstream(dump, ios::app);
        double t0 = now();
        e->run(seconds, effort, plateau);
        cout << "O " << p.id << ' ' << p.prog.size() << ' ' << e->bestProg.size() << ' ' << reproduced
             << ' ' << initialLength << ' ' << e->packTrials << ' ' << e->rescues << ' '
             << (int)(100 * (now() - t0)) / 100.0 << '\n';
        for (int i = 0; i < 6; ++i) cout << "S std" << i << " 0 0 0 0 0\n";
        // Windows: tried, with slack, slack-skipped, beam-skipped, full coverages.
        cout << "S windows " << e->stWindows << ' ' << e->stWinOk << ' ' << e->stSkipSlack << ' ' << e->stSkipBeam << ' ' << e->stFull << '\n';
        // Beams: fragments, beam states, evaluated, closure failures, recovered links.
        cout << "S beams " << e->stFrags << ' ' << e->stBeamStates << ' ' << e->stEval << ' ' << e->stClosFail << ' ' << e->stLinkFail << '\n';
        // Moves: plateau, growth, accepted, saved, gains.
        cout << "S moves " << e->stPlateau << ' ' << e->stGrow << ' ' << e->accepted << ' ' << e->stSaved << ' ' << e->stGains << '\n';
        // Compound: collected rewrites, distinct supplies, supplied states
        // tried, gains from compound rounds.
        cout << "S compound " << e->stCollected << ' ' << e->stSupplies << ' ' << e->stPairs << ' ' << e->stCompoundGains << '\n';
        // Diversity: distinct new-value sets at gen output, beam survivors,
        // supply pool.
        cout << "S diversity " << e->genDistinct.size() << ' ' << e->beamDistinct.size() << ' ' << e->stSupplies << '\n';
        if (const char* dump = getenv("CHAIN_DUMP")) {
            ofstream df(dump, ios::app);
            for (const auto& s : e->supplies) {
                df << p.id << ' ' << s.size();
                for (u64 v : s) df << ' ' << v;
                df << '\n';
            }
        }
        cout << "E\n";
        for (auto s : e->bestProg) cout << char(s[0]) << ' ' << s[1] << ' ' << s[2] << ' ' << s[3] << '\n';
        cout.flush();
    }
}
