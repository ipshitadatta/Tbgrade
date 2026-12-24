"""Mutation score per testbench strength from the kill matrix; survivor classification."""
import collections
import glob
import json
import os


def load(resdir):
    return [json.load(open(p)) for p in sorted(glob.glob(os.path.join(resdir, "m*.json")))]


def score(valid, pred):
    k = sum(1 for r in valid if any(pred(t) for t in r["kills"]))
    return k, len(valid)


def report(resdir):
    rs = load(resdir)
    still = [r for r in rs if r["status"] == "stillborn"]
    valid = [r for r in rs if r["status"] == "ok"]
    suites = collections.OrderedDict([
        ("original TB (10-insn ADDI/ADD, x1..x7 compare)", lambda t: t == "orig_x1x7"),
        ("original program + full retire/memory cosim", lambda t: t == "orig_cosim"),
        ("10 random programs + cosim", lambda t: t.startswith("rand") and int(t[4:]) < 10),
        ("60 random programs + cosim", lambda t: t.startswith("rand")),
        ("60 random + 6 coverage-directed", lambda t: t.startswith(("rand", "dir"))),
    ])
    out = {"total": len(rs), "stillborn": len(still), "valid": len(valid), "suites": {}}
    for name, pred in suites.items():
        k, n = score(valid, pred)
        out["suites"][name] = {"killed": k, "of": n, "score": round(100.0 * k / n, 1)}
    allp = lambda t: t.startswith(("rand", "dir", "orig"))
    surv = [r for r in valid if not any(allp(t) for t in r["kills"])]
    late = [r for r in surv if r.get("late_kill_after")]
    out["survivors"] = len(surv)
    out["late_killed_by_1500_extra"] = len(late)
    out["never_killed"] = [{"id": r["id"], "desc": r["desc"]} for r in surv if not r.get("late_kill_after")]
    out["late"] = [{"id": r["id"], "after": r["late_kill_after"], "desc": r["desc"]} for r in late]
    by_op = collections.defaultdict(lambda: [0, 0])
    for r in valid:
        by_op[r["op"]][1] += 1
        if any(allp(t) for t in r["kills"]):
            by_op[r["op"]][0] += 1
    out["by_operator"] = dict(by_op)
    # greedy minimal suite preserving the 60+6 score (preview of stage 2)
    allk = [r for r in valid if any(t.startswith(("rand", "dir")) for t in r["kills"])]
    names = sorted({t for r in allk for t in r["kills"] if t.startswith(("rand", "dir"))})
    left, chosen = set(r["id"] for r in allk), []
    kmap = {n: set(r["id"] for r in allk if n in r["kills"]) for n in names}
    while left:
        best = max(names, key=lambda n: len(kmap[n] & left))
        if not kmap[best] & left:
            break
        chosen.append(best)
        left -= kmap[best]
    out["greedy_min_suite"] = {"tests": chosen, "size": len(chosen), "of": len(names)}
    return out
