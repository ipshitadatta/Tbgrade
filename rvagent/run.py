#!/usr/bin/env python3
"""RVAgent CLI.  python3 run.py {sweep,fix,hunt,bench,cover} --help"""
import argparse
import json
import os
import sys
from rvagent.cosim import Verilator, Questa
from rvagent.agent import sweep, cluster, fix_loop, hunt
from rvagent.coverage import Coverage
from rvagent.gen import Gen
from rvagent.iss import ISS
from rvagent.llm import get_llm, StubLLM, LLMError
from rvagent.patch import REF_FIXES, apply_patch
from rvagent.mutants import M
from rvagent.bench import run_bench


def sim_cls(name):
    return {"verilator": Verilator, "questa": Questa}[name]


def llm_from(a):
    if a.llm == "scripted":
        print("NOTE: --llm scripted = canned reference fixes for dry-running the loop. NOT an LLM result.")
        return StubLLM(
            fixes_by_keyword={"op=srai": REF_FIXES["srai_logical"], "op=lb": REF_FIXES["subword_load_offset"],
                              "op=lh": REF_FIXES["subword_load_offset"],
                              "kind=memory": REF_FIXES["subword_store_strobes"]},
            hunt_programs=[{"hypothesis": "JALR must clear bit0 of the target",
                            "asm": ["auipc x5, 0", "addi x5, x5, 13", "jalr x6, 0(x5)", "addi x7, x0, 1"]}])
    return get_llm(None if a.llm == "auto" else a.llm)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sweep", "fix", "hunt", "bench", "cover"])
    ap.add_argument("--rtl", default="build", help="dir with axi4_slave.sv riscv_core.sv soc_top.sv (NUM_REGS=256)")
    ap.add_argument("--work", default="work")
    ap.add_argument("--sim", default="verilator", choices=["verilator", "questa"])
    ap.add_argument("--llm", default="auto", help="auto|gemini|anthropic|scripted")
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--cap", type=int, default=400)
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    S = sim_cls(a.sim)
    mk = lambda d: S(d, a.work)
    if a.cmd == "cover":
        cov = Coverage()
        for s in range(a.n):
            cov.sample(ISS(Gen(s).program()).run()[0])
        print("%d random programs: %.1f%% of %d bins" % (a.n, cov.pct(), len(cov.U)))
        print("holes:", cov.holes()[:30])
    elif a.cmd == "sweep":
        sim = mk(a.rtl)
        fails, passes = sweep(sim, a.n, a.work)
        print("%d pass / %d fail of %d" % (passes, len(fails), a.n))
        for k, items in cluster(fails):
            print("  %-22s %4d   e.g. %s" % ("/".join(map(str, k)), len(items), items[0][1]["text"]))
    elif a.cmd == "fix":
        final, hist = fix_loop(mk, a.rtl, llm_from(a), a.work, n_regress=a.n)
        json.dump(hist, open(os.path.join(a.work, "fix_history.json"), "w"), indent=1)
        print("final RTL:", final)
    elif a.cmd == "hunt":
        r = hunt(mk(a.rtl), a.rtl, llm_from(a), a.work)
        print("%d tests run, %d invalid, %d exposed a mismatch" % (r["tests_run"], r["invalid"], len(r["found"])))
    elif a.cmd == "bench":
        run_bench(mk, a.rtl, M, a.work, cap=a.cap)


if __name__ == "__main__":
    main()
