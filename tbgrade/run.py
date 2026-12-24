#!/usr/bin/env python3
"""TBGrade stage 1.   python3 run.py grade --base DIR [--shard I/N] [--budget SEC]   |   python3 run.py report"""
import argparse
import json
import os
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tbgrade.mutate import generate
from tbgrade.grade import build_tests, grade_mutant

ap = argparse.ArgumentParser()
ap.add_argument("cmd", choices=["grade", "report", "list", "smoke"])
ap.add_argument("--base", default="work/base")
ap.add_argument("--work", default="work")
ap.add_argument("--shard", default="0/1")
ap.add_argument("--budget", type=int, default=520)
ap.add_argument("--extra", type=int, default=1500, help="extra random programs for survivors")
ap.add_argument("--seed", type=int, default=1)
ap.add_argument("--n", type=int, default=0, help="grade only the first N mutants (0=all)")
a = ap.parse_args()
os.makedirs(os.path.join(a.work, "res"), exist_ok=True)
src = open(os.path.join(a.base, "riscv_core.sv")).read()
muts = generate(src, seed=a.seed)
if a.n:
    muts = muts[:a.n]
if a.cmd == "list":
    for m in muts:
        print(m.id, m.desc())
elif a.cmd == "grade":
    i, n = [int(x) for x in a.shard.split("/")]
    tests = build_tests()
    tmpw = os.path.join(a.work, "s%d" % i)
    os.makedirs(tmpw, exist_ok=True)
    t0 = time.time()
    for m in muts:
        if m.id % n != i:
            continue
        out = os.path.join(a.work, "res", "m%03d.json" % m.id)
        if os.path.exists(out):
            continue
        if time.time() - t0 > a.budget:
            print("budget reached; rerun to resume"); break
        r = grade_mutant(m, a.base, tmpw, tests, a.extra)
        json.dump(r, open(out, "w"))
        print("m%03d %-9s %s" % (m.id, r["status"], r["desc"][:70]), flush=True)
elif a.cmd == "smoke":
    # unmutated fixed core must pass every test; the buggy committed core must fail most of them
    from tbgrade.grade import run_tests
    from tbgrade.sim import make_sim
    tests = build_tests()
    os.makedirs(os.path.join(a.work, "smoke"), exist_ok=True)
    sim = make_sim(a.base, os.path.join(a.work, "smoke"))
    kd = run_tests(sim, tests, os.path.join(a.work, "smoke"))
    bad = [k for k, v in kd.items() if v]
    print("fixed core: %d of %d tests flagged a mismatch (expected 0)" % (len(bad), len(tests)))
    buggy = os.path.join(a.work, "..", "..", "rvagent", "build")
    if os.path.isdir(buggy):
        sim2 = make_sim(buggy, os.path.join(a.work, "smoke"))
        kd2 = run_tests(sim2, tests, os.path.join(a.work, "smoke"), "b")
        print("committed (buggy) core: %d of %d tests flagged a mismatch (expected most)" % (
            sum(1 for v in kd2.values() if v), len(tests)))
    print("SMOKE OK" if not bad else "SMOKE FAILED: " + ",".join(bad[:5]))
elif a.cmd == "report":
    import json
    from tbgrade.report import report
    r = report(os.path.join(a.work, "res"))
    json.dump(r, open("report.json", "w"), indent=1)
    print("mutants %d | stillborn %d | valid %d" % (r["total"], r["stillborn"], r["valid"]))
    for k, v in r["suites"].items():
        print("%-52s %3d/%d  %5.1f%%" % (k, v["killed"], v["of"], v["score"]))
    print("survivors: %d  (late-killed by extra random: %d)" % (r["survivors"], r["late_killed_by_1500_extra"]))
    for x in r["never_killed"]:
        print("  SURV", x["desc"][:110])
