#!/usr/bin/env python3
"""TBGrade for UVM/UVMF projects.
  python3 uvm_run.py smoke  CFG.json      baseline: compile + every test must pass on the unmutated design
  python3 uvm_run.py list   CFG.json      list the mutants
  python3 uvm_run.py grade  CFG.json [--shard I/N] [--budget SEC] [--jobs N]     (resumable)
  python3 uvm_run.py report CFG.json      mutation score, per-test unique kills, survivors (+ survivors file for classify.py)
See examples/uvm_demo/uvm.json for the config format."""
import argparse, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from tbgrade import uvm

ap = argparse.ArgumentParser()
ap.add_argument("cmd", choices=["smoke", "list", "grade", "report"])
ap.add_argument("cfg")
ap.add_argument("--shard", default="0/1")
ap.add_argument("--budget", type=int, default=0)
ap.add_argument("--jobs", type=int, default=1)
a = ap.parse_args()
cfg = uvm.load_cfg(a.cfg)
if a.cmd == "smoke":
    ok, lines = uvm.baseline(cfg)
    print("\n".join(lines))
    print("SMOKE OK" if ok else "SMOKE FAILED: fix the baseline before grading (every test must pass on the unmutated design)")
    sys.exit(0 if ok else 1)
elif a.cmd == "list":
    for m in uvm.mutants(cfg):
        print(m.id, m.desc())
elif a.cmd == "grade":
    i, n = [int(x) for x in a.shard.split("/")]
    uvm.grade(cfg, (i, n), a.budget, a.jobs)
else:
    r = uvm.report(cfg)
    os.makedirs("results", exist_ok=True)
    json.dump(r, open(os.path.join("results", "uvm_%s.json" % cfg["name"]), "w"), indent=1)
    with open(os.path.join("results", "survivors_uvm_%s.txt" % cfg["name"]), "w") as f:
        for s in r["survivors"]:
            f.write("  SURV %s\n" % s["desc"])
    print("mutants %d | stillborn %d | valid %d | killed %d | score %.1f%%" % (r["total"], r["stillborn"], r["valid"], r["killed"], r["score"]))
    print("per test (kills / unique kills):")
    for n, v in r["per_test"].items():
        print("  %-30s %3d / %3d" % (n, v["kills"], v["unique"]))
    if r["tests_with_no_unique_kill"]:
        print("tests that add no unique kill: " + ", ".join(r["tests_with_no_unique_kill"]))
    print("by operator: " + ", ".join("%s %d/%d" % (k, v[0], v[1]) for k, v in sorted(r["by_operator"].items())))
    print("survivors: %d  (written to results/survivors_uvm_%s.txt)" % (len(r["survivors"]), cfg["name"]))
    for s in r["survivors"][:40]:
        print("  SURV", s["desc"][:110])
