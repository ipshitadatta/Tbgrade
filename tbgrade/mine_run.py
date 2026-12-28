#!/usr/bin/env python3
"""Stage 3b driver.  python3 mine_run.py --survivors results/survivors_questa.txt [--cats HANDSHAKE,HOUSEKEEPING] [--tries 3]
Needs GEMINI_API_KEY (or ANTHROPIC_API_KEY). Writes results/mined_assertions.sv and results/mined_assertions.json."""
import argparse, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "rvagent"))
from tbgrade.classify import run as classify_run
from tbgrade.mutate import generate
from tbgrade.grade import build_tests
from tbgrade.assertmine import Runner, mine_one
from rvagent.llm import get_llm

ap = argparse.ArgumentParser()
ap.add_argument("--survivors", default="results/survivors_questa.txt")
ap.add_argument("--base", default="work/base")
ap.add_argument("--cats", default="HANDSHAKE")
ap.add_argument("--tries", type=int, default=3)
ap.add_argument("--limit", type=int, default=0)
a = ap.parse_args()

base = os.path.join(HERE, a.base)
extra = [os.path.join(HERE, "..", "rvagent", "sv", "rv_tb.sv")] + [os.path.join(base, f) for f in ("soc_top.sv", "axi4_slave.sv")]
rows = classify_run(os.path.join(base, "riscv_core.sv"), open(os.path.join(HERE, a.survivors)).read(), extra)
want = set(a.cats.split(","))
targets = [r for r in rows if r["category"] in want]
if a.limit:
    targets = targets[:a.limit]
muts = dict(((m.line, m.op), m) for m in generate(open(os.path.join(base, "riscv_core.sv")).read(), seed=1))
programs = [t[1] for t in build_tests()]
llm = get_llm()
runner = Runner(os.path.join(HERE, "work", "mine"))
out, acc = [], 0
print("%d target survivors (%s), LLM=%s" % (len(targets), a.cats, llm.name))
for r in targets:
    m = muts.get((r["line"], r["op"]))
    if m is None:
        continue
    print("L%d %s  %s" % (r["line"], r["op"], r["new"][:70]))
    res = mine_one(llm, runner, base, m, programs, tries=a.tries)
    acc += 1 if res["accepted"] else 0
    out.append({"line": r["line"], "op": r["op"], "mutant": m.desc(), "accepted": res["accepted"],
                "attempts": res["attempts"], "reason": res["reason"], "assertion": res["assertion"]})
os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
json.dump(out, open(os.path.join(HERE, "results", "mined_assertions.json"), "w"), indent=1)
with open(os.path.join(HERE, "results", "mined_assertions.sv"), "w") as f:
    for o in out:
        if o["accepted"]:
            f.write("// kills %s\n%s\n" % (o["mutant"], o["assertion"]))
print("accepted %d of %d" % (acc, len(out)))
