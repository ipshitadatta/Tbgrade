#!/usr/bin/env python3
"""Copy the 3 RTL files into ./build and give both AXI slaves 256 words (program/data space).
Usage: python3 scripts/prep_rtl.py [rtl_dir]      default: ./ref_rtl (snapshot of the GitHub repo)"""
import os
import shutil
import sys
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "ref_rtl")
dst = os.path.join(here, "build")
shutil.rmtree(dst, ignore_errors=True)
os.makedirs(dst)
for f in ("axi4_slave.sv", "riscv_core.sv", "soc_top.sv"):
    shutil.copy(os.path.join(src, f), dst)
p = os.path.join(dst, "soc_top.sv")
s = open(p).read()
for n in ("slave_i", "slave_d"):
    old = "axi4_slave %s (" % n
    assert s.count(old) == 1, "unexpected soc_top.sv layout"
    s = s.replace(old, "axi4_slave #(.NUM_REGS(256)) %s (" % n)
open(p, "w").write(s)
print("prepared", dst)
