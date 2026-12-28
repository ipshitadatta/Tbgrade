"""Proves the assertion runner: known assertions must give 0 firings on the original and >0 on their mutant.
Run from tbgrade/ after setup.sh:  export PYTHONPATH=$PWD/../rvagent:$PWD TBGRADE_SIM=questa; python3 check_harness.py"""
import os, sys, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "rvagent"))
from tbgrade.mutate import generate
from tbgrade.grade import build_tests
from tbgrade.assertmine import Runner
base = os.path.join(HERE, "work/base")
src = open(os.path.join(base, "riscv_core.sv")).read()
muts = dict(((m.line, m.op), m) for m in generate(src, seed=1))
programs = [t[1] for t in build_tests()]
runner = Runner(os.path.join(HERE, "work", "chk"))
CASES = [
 (268, "NEG", "axi_hold", "input logic arvalid_i, input logic arready_i", "(arvalid_i && !arready_i) |=> arvalid_i"),
 (278, "DEL", "rr_inv",   "input logic fetch_valid, input logic rready_i", "fetch_valid |-> !rready_i"),
]
for line, op, name, ports, prop in CASES:
    m = muts[(line, op)]
    mdir = os.path.join(HERE, "work", "chk", "m%d" % line)
    shutil.rmtree(mdir, ignore_errors=True); shutil.copytree(base, mdir)
    open(os.path.join(mdir, "riscv_core.sv"), "w").write(m.text)
    chk = os.path.join(HERE, "work", "chk", name + ".sv")
    open(chk, "w").write("module tbg_chk(input logic clk, input logic rst_n, %s);\n %s: assert property (@(posedge clk) disable iff (!rst_n) %s) else $display(\"TBG_SVA_FAIL %s\");\nendmodule\nbind riscv_core tbg_chk u_tbg_chk(.*);\n" % (ports, name, prop, name))
    print(name, "original:", runner.fires(base, chk, programs))
    print(name, "mutant :", runner.fires(mdir, chk, programs))
