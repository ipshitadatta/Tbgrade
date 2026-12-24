#!/usr/bin/env python3
"""Evaluate slimmed suites on the 15 hand-written hidden bugs (never used to build the suites)."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "rvagent"))
from tbgrade.grade import build_tests, run_tests
from tbgrade.sim import make_sim
from rvagent.mutants import M
from rvagent.patch import apply_patch

base = "work/base"; work = "work/ho2"; os.makedirs(work, exist_ok=True)
tests = [t for t in build_tests() if t[0].startswith(("rand", "dir"))]
s = json.load(open("results/slim.json"))
rep = json.load(open("results/report.json"))
suites = {"full (66 tests)": [t[0] for t in tests],
          "naive greedy (%d tests)" % rep["greedy_min_suite"]["size"]: rep["greedy_min_suite"]["tests"],
          "robust (%d tests)" % s["robust_size"]: s["robust_suite"]}
res = {}
for name, m in M.items():
    d = apply_patch(base, os.path.join(work, "rtl_" + name), m["edits"])
    sim = make_sim(d, work); sim.build()
    kd = run_tests(sim, tests, work, name)
    killers = set(k for k, v in kd.items() if v)
    res[name] = {sn: bool(killers & set(ts)) for sn, ts in suites.items()}
    res[name]["n_killers_full"] = len(killers)
    print(name, res[name], flush=True)
tot = {sn: sum(1 for r in res.values() if r[sn]) for sn in suites}
print("DETECTED of %d:" % len(res), tot)
json.dump({"per_bug": res, "detected": tot, "n": len(res)}, open("results/heldout2.json", "w"), indent=1)
