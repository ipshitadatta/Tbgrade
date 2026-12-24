#!/usr/bin/env python3
"""python3 slim_run.py  -> results/slim.json  (offline, uses work/res kill matrix)"""
import json, os, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "rvagent"))
from tbgrade.slim import cover, cross_validate, evaluate
from tbgrade.grade import build_tests
from rvagent.coverage import Coverage
from rvagent.iss import ISS

rs = [json.load(open(p)) for p in sorted(glob.glob("work/res/m*.json"))]
valid = [r for r in rs if r["status"] == "ok"]
tests = build_tests()
names = [t[0] for t in tests if t[0].startswith(("rand", "dir"))]
kills = {r["id"]: set(t for t in r["kills"] if t in names) for r in valid}
bin_of = {}
for n, p, _ in tests:
    if n in names:
        c = Coverage(); c.sample(ISS(p).run()[0]); bin_of[n] = set(c.hit & c.U)
allbins = set().union(*bin_of.values())
methods = {
  "naive greedy (k=1)": lambda k: cover(k, names, 1),
  "redundant k=3": lambda k: cover(k, names, 3),
  "redundant k=3 + coverage bins": lambda k: cover(k, names, 3, allbins, bin_of),
  "random same-size baseline": None,
}
import random
def rnd_like(size):
    def f(k):
        r = random.Random(len(k)); return r.sample(names, size)
    return f
methods["random same-size baseline"] = rnd_like(12)
cv = cross_validate(kills, names, methods)
full = evaluate(kills, names, names)
fullsuite = {"tests": len(names), "kills": full[0], "of": full[1]}
final = {n: cover(kills, names, 3, allbins, bin_of) for n in ["robust"]}
out = {"full_suite": fullsuite, "cross_validation_200_splits": cv, "robust_suite": final["robust"],
       "robust_size": len(final["robust"]), "bins_total": len(allbins)}
os.makedirs("results", exist_ok=True)
json.dump(out, open("results/slim.json", "w"), indent=1)
print(json.dumps(out, indent=1))
