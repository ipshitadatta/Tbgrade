#!/usr/bin/env python3
"""Final score after stages 1-3.   python3 final_score.py [--limit N]
1) takes the mutants that the 60 random + 6 directed + original tests never killed (from work/res)
2) re-grades ONLY those with the current test list (69 tests, includes gap_jalr)  -> newly killed by stimulus
3) merges accepted mined assertions (results/mined_assertions.json)               -> killed by assertion
Prints a breakdown and writes results/final_score.json.  Python 3.6+, stdlib only."""
import argparse, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "rvagent"))
from tbgrade.mutate import generate
from tbgrade.grade import build_tests, grade_mutant
from tbgrade.report import load

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="work/base")
ap.add_argument("--res", default="work/res")
ap.add_argument("--limit", type=int, default=0)
a = ap.parse_args()
base = os.path.join(HERE, a.base)
rs = load(os.path.join(HERE, a.res))
valid = [r for r in rs if r["status"] == "ok"]
tested = lambda t: t.startswith(("rand", "dir", "orig"))
surv = [r for r in valid if not any(tested(t) for t in r["kills"])]
if not valid:
    sys.exit("no graded mutants found in %s - pass --res <dir containing m000.json ...> (e.g. the folder where run.py grade ran)" % os.path.join(HERE, a.res))
print("valid %d | killed by the 66 earlier tests %d | survivors %d" % (len(valid), len(valid) - len(surv), len(surv)))
muts = dict((m.id, m) for m in generate(open(os.path.join(base, "riscv_core.sv")).read(), seed=1))
tests = build_tests()
work = os.path.join(HERE, "work", "final")
os.makedirs(work, exist_ok=True)
todo = surv[:a.limit] if a.limit else surv
new_kill = []
for r in todo:
    g = grade_mutant(muts[r["id"]], base, work, tests, 0)
    hit = [k for k in g.get("kills", []) if tested(k) or k.startswith("gap")]
    print("m%03d %-60s %s" % (r["id"], r["desc"][:60], ("KILLED by " + ",".join(hit[:3])) if hit else "survives"), flush=True)
    if hit:
        new_kill.append(r["id"])
ap_path = os.path.join(HERE, "results", "mined_assertions.json")
acc = []
if os.path.exists(ap_path):
    acc = [x for x in json.load(open(ap_path)) if x.get("accepted")]
acc_keys = set((x["line"], x["op"]) for x in acc)
left = [r for r in todo if r["id"] not in new_kill]
by_assert = [r["id"] for r in left if (r["line"], r["op"]) in acc_keys]
base_killed = len(valid) - len(surv)
total = base_killed + len(new_kill) + len(by_assert)
n = len(valid)
out = {"valid": n, "killed_by_66_tests": base_killed, "newly_killed_by_gap_tests": len(new_kill),
       "killed_by_mined_assertions": len(by_assert), "total_killed": total,
       "score_pct": round(100.0 * total / n, 1), "regraded": len(todo),
       "still_alive": [r["desc"] for r in left if r["id"] not in by_assert]}
json.dump(out, open(os.path.join(HERE, "results", "final_score.json"), "w"), indent=1)
print("")
print("killed by original+random+directed tests : %d / %d  (%.1f%%)" % (base_killed, n, 100.0 * base_killed / n))
print("+ newly killed by gap_jalr stimulus      : %d" % len(new_kill))
print("+ killed by mined assertions             : %d" % len(by_assert))
print("TOTAL                                    : %d / %d  (%.1f%%)" % (total, n, 100.0 * total / n))
print("still alive: %d" % len(out["still_alive"]))
