"""Stage 2: robust regression slimming, validated on mutants the slimmer never saw.

Naive greedy set cover keeps the fewest tests that kill every *known* mutant. That overfits:
the few tests it keeps are the ones that happened to kill the training mutants.
Robust slimming keeps (a) every mutant killed by >= K distinct tests (redundancy), and
(b) every ISA coverage bin the full suite reached. Both are evaluated by cross-validation."""
import random


def cover(kills, names, k=1, bins=None, bin_of=None):
    """kills: {mutant: set(test)}; returns a list of tests. Greedy until every mutant has
    min(k, available) chosen killers and (optionally) every reachable bin is hit."""
    need = {m: min(k, len(ts)) for m, ts in kills.items() if ts}
    got = {m: 0 for m in need}
    chosen, left_bins = [], set(bins or ())
    while True:
        open_m = [m for m in need if got[m] < need[m]]
        if not open_m and not left_bins:
            break
        best, bs = None, 0
        for t in names:
            if t in chosen:
                continue
            s = sum(1 for m in open_m if t in kills[m]) + (len(left_bins & bin_of[t]) if left_bins else 0)
            if s > bs:
                best, bs = t, s
        if best is None:
            break
        chosen.append(best)
        for m in open_m:
            if best in kills[m]:
                got[m] += 1
        if left_bins:
            left_bins -= bin_of[best]
    return chosen


def evaluate(kills, names, suite):
    s = set(suite)
    killable = [m for m, ts in kills.items() if ts]
    return sum(1 for m in killable if kills[m] & s), len(killable)


def cross_validate(kills, names, methods, splits=200, seed=1):
    """Random 50/50 mutant splits: slim on train, report retained kill rate on held-out mutants."""
    rng = random.Random(seed)
    ms = sorted(m for m, ts in kills.items() if ts)
    res = {n: {"size": [], "retained": []} for n in methods}
    for _ in range(splits):
        rng.shuffle(ms)
        tr, te = ms[:len(ms) // 2], ms[len(ms) // 2:]
        ktr = {m: kills[m] for m in tr}
        kte = {m: kills[m] for m in te}
        for n, fn in methods.items():
            suite = fn(ktr)
            k, tot = evaluate(kte, names, suite)
            res[n]["size"].append(len(suite))
            res[n]["retained"].append(100.0 * k / tot)
    out = {}
    for n, r in res.items():
        out[n] = {"avg_size": round(sum(r["size"]) / len(r["size"]), 1),
                  "avg_retained_pct": round(sum(r["retained"]) / len(r["retained"]), 1),
                  "worst_retained_pct": round(min(r["retained"]), 1)}
    return out
