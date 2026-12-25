// Dual-root joint rebuild, compiled after the public value-set engine.
// One window removes two roots together with every node that loses its last
// use, then rebuilds the first root from the remaining values and the second
// from the remaining values plus the intermediates the first one added.
#include <numeric>
#include <fstream>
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

struct Dual : Engine {
    using Engine::Engine;
    struct Cand { vector<u64> values; int shape = 0; bool reuse = false; u64 tie = 0; };
    struct Combo { int a = 0, b = 0, added = 0; bool reuse = false; u64 tie = 0; };

    static constexpr int CAP_A = 16, CAP_B = 16, USE_A = 8, MAX_EVAL = 16, GROW = 2, MAX_ORPHANS = 4;

    vector<int> users[MV], mids, stack_, J, touched;
    int refc[MV] = {}, seenA[MV] = {}, stampA = 0;
    uint8_t inJ[MV] = {};
    vector<u64> leaves, first, orphans;
    vector<vector<u64>> comboValues;
    ValueSet pairs, extra, anewSet, seen;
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
    int rootA = -1, rootB = -1;
    ofstream chainLog;
    u64 rootAv = 0, rootBv = 0;
    bool forceGrow = false;

    ll stOrphans = 0, stSkip = 0;
    ll stWindows = 0, stPairs = 0, stACand = 0, stBCand = 0, stReuse = 0, stNetShort = 0, stGrowCombo = 0,
       stEval = 0, stPlateau = 0, stGrow = 0, stPackFail = 0, stGains = 0, stSaved = 0, stClosFail = 0,
       stBack = 0;
    int accepted = 0, attempts = 0, packTrials = 0, rescues = 0, scheduled = 0;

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

    // A candidate set has to keep every target; anything else is a generator bug.
    void load2(const vector<u64>& S) {
        for (u64 t : P.targets)
            if (!std::count(S.begin(), S.end(), t)) throw runtime_error("candidate set lost a target");
        Engine::loadSet(S);
    }
    void buildUsers() {
        for (int i = 0; i < nal; ++i) users[al[i]].clear();
        for (int v : sc.seq) {
            users[sc.da[v]].push_back(v);
            if (sc.db[v] != sc.da[v]) users[sc.db[v]].push_back(v);
        }
        mids.clear();
        for (int v : sc.seq) if (users[v].size() >= 2) mids.push_back(v);
        for (int i = 0; i < nal; ++i) refc[al[i]] = (int)users[al[i]].size();
    }

    // Is b an operand ancestor of a in the current derivation?
    bool ancestorOf(int a, int b) {
        ++stampA;
        stack_.assign(1, a);
        while (!stack_.empty()) {
            int x = stack_.back();
            stack_.pop_back();
            int o1 = sc.da[x], o2 = sc.db[x];
            for (int o : {o1, o2}) {
                if (o == b) return true;
                if (!isS[o] && seenA[o] != stampA) { seenA[o] = stampA; stack_.push_back(o); }
                if (o1 == o2) break;
            }
        }
        return false;
    }

    // Joint cut: both roots and, by reference count, everything that loses
    // its last use. Starting values and targets are never removed here.
    int buildJ(int A, int B) {
        for (int x : J) inJ[x] = 0;
        J.clear();
        stack_.assign({A, B});
        for (size_t h = 0; h < stack_.size(); ++h) {
            int x = stack_[h];
            if (inJ[x]) continue;
            inJ[x] = 1;
            J.push_back(x);
            int o1 = sc.da[x], o2 = sc.db[x];
            for (int o : {o1, o2}) {
                if (!isS[o]) {
                    if (--refc[o] == 0 && removable(o)) stack_.push_back(o);
                    touched.push_back(o);
                }
                if (o1 == o2) break;
            }
        }
        for (int o : touched) ++refc[o];
        touched.clear();
        return (int)J.size();
    }

    void buildLeaves() {
        leaves.clear();
        for (int i = 0; i < nal; ++i)
            if (!inJ[al[i]] && !isOrphan[al[i]]) leaves.push_back(av[i]);
        nBase = leaves.size();
        all.clear();
        all.reserve(nBase + 32);
        for (u64 v : leaves) all.emplace_back(v, L);
        baseFilter.fill(0);
        pairs.reset(nBase * (nBase + 1) + 64);
        for (size_t i = 0; i < leaves.size(); ++i)
            for (size_t j = 0; j <= i; ++j)
                all[j].apply(leaves[i], all[i].divisor, L, [&](u64 v) {
                    if (look(v) < 0 && pairs.insert(v)) markValue(baseFilter, v);
                });
    }

    // Values that stay but whose scheduled derivation depends, directly or
    // through other orphans, on a removed value. They are rebuilt first, from
    // the untouched values only, so nothing generated later can depend on
    // them in a cycle. Schedule order makes every orphan follow its orphans.
    uint8_t isOrphan[MV] = {};
    void buildOrphans() {
        orphans.clear();
        for (int i = 0; i < nal; ++i) isOrphan[al[i]] = 0;
        for (int pass = 0; pass < MAX_ORPHANS; ++pass) {
            int added = 0;
            for (int w : sc.seq)
                if (!inJ[w] && !isOrphan[w] && (inJ[sc.da[w]] || isOrphan[sc.da[w]] || inJ[sc.db[w]] || isOrphan[sc.db[w]])) {
                    isOrphan[w] = 1;
                    orphans.push_back(val[w]);
                    if (orphans.size() > MAX_ORPHANS) return;
                    ++added;
                }
            if (!added) return;
        }
        // Still unresolved dependents: report more than the window accepts.
        for (int w : sc.seq)
            if (!inJ[w] && !isOrphan[w] && (isOrphan[sc.da[w]] || isOrphan[sc.db[w]])) { orphans.push_back(val[w]); break; }
    }

    // Pairs that involve one of the values added so far.
    void setAnew(const vector<u64>& values) {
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
    void gen(u64 target, const vector<u64>& firstList, bool requireReuse, int cap, vector<Cand>& out) {
        bool fresh = all.size() > nBase;
        int baseCount = (int)out.size();
        auto isNew = [&](u64 v) { return look(v) < 0 && !anewSet.has(v); };
        auto pairOK = [&](u64 v) { return pairs.has(v) || (fresh && extra.has(v)); };
        auto add = [&](vector<u64> values, bool reuse) {
            sort(values.begin(), values.end());
            u64 h = 0;
            for (u64 v : values) h = (h ^ hsh(v)) * 0x100000001B3ULL;
            if (!seen.insert(h)) return;
            out.push_back({move(values), 0, reuse, rng(1ULL << 62)});
        };
        auto room = [&]() { return (int)out.size() - baseCount < cap; };
        auto emit = [&](u64 z, u64 y, bool reuse) {
            if (!possible(z)) return;
            if (pairOK(z)) add({z, y}, reuse);
            else if (anewSet.has(z)) add({y}, true);
        };
        auto level3 = [&](u64 y, bool fa) {
            Divisor dy(y);
            for (size_t bi = requireReuse && !fa ? nBase : 0; bi < all.size() && budget > 0; ++bi) {
                bool reuse = fa || bi >= nBase;
                all[bi].apply(y, dy, L, [&](u64 z) {
                    if (--budget <= 0 || z == y) return;
                    emit(z, y, reuse);
                });
            }
        };
        auto level4 = [&](u64 y, bool fa) {
            Divisor dy(y);
            for (size_t bi = 0; bi < all.size() && budget > 0; ++bi) {
                bool fb = bi >= nBase;
                all[bi].apply(y, dy, L, [&](u64 z) {
                    if (budget <= 0 || z == y || !isNew(z)) return;
                    Divisor dz(z);
                    for (size_t ci = requireReuse && !fa && !fb ? nBase : 0; ci < all.size() && budget > 0; ++ci) {
                        bool reuse = fa || fb || ci >= nBase;
                        all[ci].apply(z, dz, L, [&](u64 s) {
                            if (--budget <= 0 || s == z || s == y) return;
                            if (possible(s) && (pairOK(s) || anewSet.has(s))) add({s, z, y}, reuse);
                        });
                    }
                });
            }
        };
        seen.reset(1024);
        budget = 120000;
        for (u64 a : firstList) {
            bool fa = fresh && anewSet.has(a);
            ops(target, a, L, [&](u64 y) { if (isNew(y)) level3(y, fa); });
            if (budget <= 0 || !room()) break;
        }
        if (!room()) return;
        budget = 200000;
        for (size_t i = 0; i < firstList.size() && i < 6 && budget > 0 && room(); ++i) {
            bool fa = fresh && anewSet.has(firstList[i]);
            ops(target, firstList[i], L, [&](u64 y) { if (isNew(y)) level4(y, fa); });
        }
        sort(out.begin() + baseCount, out.end(), [](const Cand& x, const Cand& y) {
            if (x.values.size() != y.values.size()) return x.values.size() < y.values.size();
            if (x.reuse != y.reuse) return x.reuse;
            return x.tie < y.tie;
        });
        if ((int)out.size() > baseCount + cap) out.resize(baseCount + cap);
    }

    // Keep the non-removed values in order and remember where the roots sat.
    vector<u64> keep_, back_;
    size_t insertAt = 0;
    void buildKeep() {
        keep_.clear();
        back_.clear();
        insertAt = SIZE_MAX;
        for (int w : sc.seq) {
            if (inJ[w]) {
                if (insertAt == SIZE_MAX) insertAt = keep_.size();
                if (w != rootA && w != rootB) back_.push_back(val[w]);
            } else {
                keep_.push_back(val[w]);
            }
        }
        if (insertAt == SIZE_MAX) insertAt = keep_.size();
    }

    // Loads the candidate set and prunes it. False means the set is not closed
    // and the caller moves on to the next chain. When kept values have no
    // derivation left, the other removed values are offered again; pruning
    // then decides which of them are really needed.
    bool evaluate(const vector<u64>& values) {
        vector<u64> next(keep_.begin(), keep_.begin() + insertAt);
        next.push_back(rootAv);
        next.push_back(rootBv);
        next.insert(next.end(), values.begin(), values.end());
        next.insert(next.end(), keep_.begin() + insertAt, keep_.end());
        load2(next);
        if (!closureOK(-1)) {
            ++stClosFail;
            next.insert(next.end(), back_.begin(), back_.end());
            load2(next);
            if (!closureOK(-1)) return false;
            ++stBack;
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

    // Available values rebuilt so far: the chain's new values, then each
    // rebuilt orphan value once its chain exists.
    vector<u64> avail;
    void run(double seconds, int effort, int plateau) {
        double start = now(), end = start + seconds;
        int stagnation = 0;
        vector<Cand> ac, step;
        vector<u64> chain, extraFirst;
        vector<Combo> combos;
        while (now() < end) {
            if (!initSchedule()) throw runtime_error("invalid closure");
            buildUsers();
            vector<u64> before = orderedSet();
            ++stWindows;
            ++attempts;
            int A = -1, B = -1, D = 0;
            for (int t = 0; t < 24; ++t) {
                if (sc.seq.empty()) return;
                int x, y;
                if (!mids.empty() && rng(4)) {
                    int w = mids[rng(mids.size())];
                    if (users[w].size() < 2) continue;
                    x = users[w][rng(users[w].size())];
                    y = users[w][rng(users[w].size())];
                } else {
                    x = sc.seq[rng(sc.seq.size())];
                    y = sc.seq[rng(sc.seq.size())];
                }
                if (x == y || ancestorOf(x, y) || ancestorOf(y, x)) continue;
                D = buildJ(x, y);
                if (D < 4 || D > 16) continue;
                A = x;
                B = y;
                break;
            }
            if (A < 0) continue;
            rootA = A;
            rootB = B;
            rootAv = val[A];
            rootBv = val[B];
            buildOrphans();
            if ((int)orphans.size() > MAX_ORPHANS) {
                ++stSkip;
                continue;
            }
            ++stPairs;
            stOrphans += (ll)orphans.size();
            buildLeaves();
            anewSet.reset(64);
            extraFilter.fill(0);
            pickLeaves(48, first);
            ac.clear();
            gen(rootAv, first, false, CAP_A, ac);
            if (ac.empty()) continue;
            stACand += (ll)ac.size();
            // Sequential rebuild: each orphan first, from the untouched values
            // plus the first root's chain; then the second root, which may use
            // everything rebuilt before it.
            // -1 when no chain exists, otherwise whether it reused a value.
            auto stepRoot = [&](u64 target, bool requireReuse, int cap, bool rebuilt) -> int {
                setAnew(avail);
                first = avail;
                pickLeaves(4, extraFirst);
                first.insert(first.end(), extraFirst.begin(), extraFirst.end());
                step.clear();
                gen(target, first, requireReuse, cap, step);
                if (step.size() < 2) {
                    pickLeaves(8, first);
                    step.clear();
                    gen(target, first, false, 8, step);
                }
                if (step.empty()) return -1;
                const Cand& choice = step[rng(min<size_t>(step.size(), 2))];
                chain.insert(chain.end(), choice.values.begin(), choice.values.end());
                avail.insert(avail.end(), choice.values.begin(), choice.values.end());
                if (rebuilt) avail.push_back(target);
                stBCand += (ll)step.size();
                return choice.reuse ? 1 : 0;
            };
            combos.clear();
            comboValues.clear();
            for (size_t ai = 0; ai < ac.size() && (int)ai < USE_A; ++ai) {
                chain = ac[ai].values;
                avail = chain;
                bool ok = true;
                for (size_t oi = 0; ok && oi < orphans.size(); ++oi) ok = stepRoot(orphans[oi], false, 8, true) >= 0;
                int second = ok ? stepRoot(rootBv, true, CAP_B, false) : -1;
                bool reuse = second > 0;
                ok = second >= 0;
                if (!ok || (int)chain.size() > D + GROW) continue;
                combos.push_back({(int)ai, 0, (int)chain.size(), reuse, rng(1ULL << 62)});
                comboValues.push_back(chain);
            }
            if (combos.empty()) continue;
            stReuse += count_if(combos.begin(), combos.end(), [](const Combo& c) { return c.reuse; });
            stNetShort += count_if(combos.begin(), combos.end(), [&](const Combo& c) { return c.added < D; });
            stGrowCombo += count_if(combos.begin(), combos.end(), [&](const Combo& c) { return c.added > D; });
            // Order of evaluation: shortest chains first.
            vector<int> order(combos.size());
            iota(order.begin(), order.end(), 0);
            sort(order.begin(), order.end(), [&](int x, int y) {
                if (combos[x].added != combos[y].added) return combos[x].added < combos[y].added;
                return combos[x].tie < combos[y].tie;
            });
            buildKeep();
            bool moved = false;
            // Every evaluation loads its own set, so a rejected chain only
            // skips to the next one.
            for (size_t k = 0; k < order.size() && (int)k < MAX_EVAL; ++k) {
                const Combo& c = combos[order[k]];
                if (!evaluate(comboValues[order[k]])) continue;
                ++stEval;
                int len = cost();
                // Per-candidate trace for net-short chains, against the state
                // the window started from and the recorded best.
                if (c.added < D && chainLog.is_open())
                    chainLog << "netshort D=" << D << " added=" << c.added << " reused=" << c.reuse
                             << " len=" << len << " windowLen=" << (int)before.size() << " best=" << best << '\n';
                bool shorter = len < best;
                if (len > best && !forceGrow) {
                    double frac = (now() - start) / seconds;
                    double temp = 0.05 * exp(-5.0 * frac) + 0.0005;
                    if (rng.u() > temp) continue;
                }
                Program out;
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
                    stagnation = 0;
                } else if (len == best) ++stPlateau;
                else ++stGrow;
                ++accepted;
                moved = true;
                break;
            }
            if (!moved) loadSet(before);
            if (++stagnation >= plateau) { loadSet(bestSet); stagnation = 0; }
        }
    }
};

static Puzzle makeCase(vector<u64> targets, Program prog) {
    Puzzle p;
    p.id = "selftest";
    p.start = {3};
    p.targets = targets;
    p.L = 1000000;
    p.regs = 48;
    p.prog = prog;
    return p;
}

// Small case where two roots share a removable chain: the single-root cut is
// empty for both, the joint cut has five values and four are enough.
static int selftest() {
    int fails = 0;
    cout.setf(ios::unitbuf);
    Program prog = {{'+', 0, 0, 1}, {'+', 1, 1, 2}, {'+', 2, 2, 3}, {'+', 3, 2, 4}, {'+', 3, 1, 5}};
    auto play = [&](vector<u64> targets, bool protect, const char* name, int& gained) {
        Puzzle p = makeCase(targets, prog);
        Dual e(p);
        e.load2({6, 12, 24, 36, 30});
        if (!e.closureOK(-1)) { cout << name << " FAIL seed not closed\n"; return 1; }
        e.best = 5;
        e.bestProg = prog;
        e.bestSet = {6, 12, 24, 36, 30};
        e.run(3.0, 4, 20);
        gained = 5 - e.best;
        cout << name << " windows=" << e.stWindows << " pairs=" << e.stPairs << " aCand=" << e.stACand
             << " bCand=" << e.stBCand << " reuseCombos=" << e.stReuse << " netShort=" << e.stNetShort
             << " growCombos=" << e.stGrowCombo << " evaluated=" << e.stEval << " plateau=" << e.stPlateau
             << " growth=" << e.stGrow << " gains=" << e.stGains << " best=" << e.best << '\n';
        return 0;
    };
    int gained = 0;
    if (play({30, 36}, false, "joint", gained)) ++fails;
    if (!(gained > 0)) { cout << "joint FAIL no shorter program found\n"; ++fails; }
    else {
        Puzzle p = makeCase({30, 36}, prog);
        Dual f(p);
        f.load2({6, 12, 24, 36, 30});
        f.best = 5;
        f.bestProg = prog;
        f.bestSet = {6, 12, 24, 36, 30};
        f.run(3.0, 4, 20);
        if (f.stReuse == 0) { cout << "reuse FAIL second root never used a first-root value\n"; ++fails; }
        if (f.bestSet == vector<u64>({6, 12, 24, 36, 30})) { cout << "state FAIL best set unchanged\n"; ++fails; }
    }
    if (play({6, 30, 36}, true, "protect", gained)) ++fails;
    {
        Puzzle p = makeCase({6, 30, 36}, prog);
        Dual f(p);
        f.load2({6, 12, 24, 36, 30});
        f.best = 5;
        f.bestProg = prog;
        f.bestSet = {6, 12, 24, 36, 30};
        f.run(3.0, 4, 20);
        if (f.stPairs == 0 || f.best != 3) {
            cout << "protect FAIL pairs=" << f.stPairs << " best=" << f.best << '\n';
            ++fails;
        }
    }
    // Longer moves only, then equal length: the recorded best is set below
    // anything reachable so the same moves take the growth path, and every
    // accepted move has to leave a state the engine keeps working from.
    {
        Puzzle p = makeCase({30, 36}, prog);
        Dual f(p);
        f.load2({6, 12, 24, 36, 30});
        f.best = 3;
        f.bestProg = prog;
        f.bestSet = {6, 12, 24, 36, 30};
        f.forceGrow = true;
        f.run(3.0, 4, 3);
        ll growMoves = f.stGrow;
        f.forceGrow = false;
        f.best = 4;
        f.run(3.0, 4, 3);
        if (growMoves == 0 || f.stGains != 0 || !f.initSchedule() || f.accepted != growMoves) {
            cout << "growth FAIL growth=" << growMoves << " plateau=" << f.stPlateau << " gains=" << f.stGains
                 << " best=" << f.best << " windows=" << f.stWindows << '\n';
            ++fails;
        }
    }
    cout << (fails ? "SELFTEST FAILED " : "SELFTEST OK ") << fails << '\n';
    return fails ? 1 : 0;
}

int main(int argc, char** argv) {
    ios::sync_with_stdio(false);
    if (argc != 2) return 2;
    if (string(argv[1]) == "selftest") { rng.s = 12345; return selftest(); }
    rng.s = stoull(argv[1]) | 1;
    const char* traceEnv = getenv("CHAIN_TRACE");
    (void)traceEnv;
    Puzzle p;
    double seconds;
    int effort, plateau;
    while (cin >> seconds >> effort >> plateau && readPuzzle(cin, p)) {
        auto e = make_unique<Dual>(p);
        if (traceEnv) e->chainLog.open(string(traceEnv) + to_string(rng.s % 1000000) + ".txt", ios::app);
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
        // Protocol keeps six standard rows so the driver parses unchanged.
        for (int i = 0; i < 6; ++i) cout << "S std" << i << " 0 0 0 0 0\n";
        // Windows: tried, paired, first-root candidates, second-root candidates, reuse combos.
        cout << "S dual " << e->stWindows << ' ' << e->stPairs << ' ' << e->stACand << ' ' << e->stBCand << ' ' << e->stReuse << '\n';
        // Outcomes: net-short combos, growth combos, evaluated, pack failures, gains.
        cout << "S outcome " << e->stNetShort << ' ' << e->stGrowCombo << ' ' << e->stEval << ' ' << e->stPackFail << ' ' << e->stGains << '\n';
        // Moves: plateau, growth, accepted, saved, orphan roots (then skipped windows).
        cout << "S moves " << e->stPlateau << ' ' << e->stGrow << ' ' << e->accepted << ' ' << e->stSaved << ' ' << e->stOrphans << ' ' << e->stSkip << '\n';
        cout << "S closure " << e->stClosFail << ' ' << e->stBack << ' ' << e->scheduled << ' ' << e->stPackFail << ' '
             << e->accepted << '\n';
        cout << "E\n";
        for (auto s : e->bestProg) cout << char(s[0]) << ' ' << s[1] << ' ' << s[2] << ' ' << s[3] << '\n';
        cout.flush();
    }
}
