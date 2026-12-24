"""Grade a testbench by mutation: build each mutant, run every test, record the kill matrix.
Adapter here = RV32I cosim testbench (programs checked against the reference ISS)."""
import json
import os
import shutil
import sys
import time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "rvagent"))
from rvagent.gen import Gen, write_hex
from rvagent.cosim import compare, reference
from rvagent.coverage import Coverage
from rvagent.directed import directed_programs
from rvagent.iss import ISS
from rvagent.isa import enc_i, enc_r, HALT
from .sim import make_sim


def orig_program():
    """The 10-instruction ADDI/ADD program from the original soc_tb_top.sv."""
    return [0x00500093, 0x00a00113, 0x002081b3, 0x01418213, 0x004182b3, 0x06428313,
            0x006283b3, 0x00108093, 0x00208133, 0x00410193, HALT]


def build_tests(n_random=60, seed=7000):
    tests = [("orig_x1x7", orig_program(), "x1x7"), ("orig_cosim", orig_program(), "cosim")]
    cov = Coverage()
    rnd = []
    for s in range(n_random):
        p = Gen(seed + s, length=60).program()
        rnd.append(p)
        if s < 20:
            cov.sample(ISS(p).run()[0])
    for i, p in enumerate(rnd):
        tests.append(("rand%02d" % i, p, "cosim"))
    dprogs, _ = directed_programs(cov.holes(), seed)
    for i, p in enumerate(dprogs):
        tests.append(("dir%d" % i, p, "cosim"))
    from rvagent.directed import jalr_imm_program
    tests.append(("gap_jalr", jalr_imm_program(), "cosim"))
    return tests


def judge(words, mode, dut):
    """True if this test kills the mutant (mismatch, hang, or no trace)."""
    if dut is None:
        return True
    ret, regs, dmem, end = dut
    if mode == "x1x7":
        if end != "HALT":
            return True
        iss = ISS(words); iss.run()
        return any(regs.get(i) != iss.x[i] for i in range(1, 8))
    return compare(words, dut) is not None


def run_tests(sim, tests, work, tag="t"):
    """One simulator launch for the whole list. tests = [(name, words, mode)]. Returns {name: killed}."""
    d = os.path.join(work, "tests_" + tag)
    os.makedirs(d, exist_ok=True)
    items = []
    for i, (name, words, mode) in enumerate(tests):
        write_hex(os.path.join(d, "p%d.hex" % i), words)
        items.append((os.path.join(d, "p%d.hex" % i), os.path.join(d, "t%d.txt" % i)))
    try:
        duts = sim.run_batch(items, os.path.join(d, "list.txt"), maxcyc=30000)
    except RuntimeError:
        return dict((n, True) for (n, w, m) in tests)
    return dict((tests[i][0], judge(tests[i][1], tests[i][2], duts[i])) for i in range(len(tests)))


def grade_mutant(m, base_dir, work, tests, extra_seeds=0):
    res = {"id": m.id, "line": m.line, "op": m.op, "desc": m.desc()}
    d = os.path.join(work, "m%03d" % m.id)
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(base_dir, d)
    open(os.path.join(d, "riscv_core.sv"), "w").write(m.text)
    sim = make_sim(d, work)
    try:
        sim.build()
    except RuntimeError as e:
        res["status"] = "stillborn"
        shutil.rmtree(d, ignore_errors=True)
        return res
    res["status"] = "ok"
    kd = run_tests(sim, tests, work)
    res["kills"] = [name for (name, w, mode) in tests if kd[name]]
    if not any(k for k in res["kills"] if k.startswith(("rand", "dir", "orig_cosim"))) and extra_seeds:
        late = None
        for c0 in range(0, extra_seeds, 250):
            ex = [("x%d" % s, Gen(90000 + s, length=60).program(), "cosim")
                  for s in range(c0, min(extra_seeds, c0 + 250))]
            kd = run_tests(sim, ex, work, "x")
            hit = [i for i, (n, w, m) in enumerate(ex) if kd[n]]
            if hit:
                late = c0 + hit[0] + 1
                break
        res["late_kill_after"] = late
    shutil.rmtree(d, ignore_errors=True)
    return res
