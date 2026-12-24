#!/usr/bin/env python3
"""Create work/base = the committed RV32I core with the 3 real bugs fixed (so the baseline passes)."""
import os
import sys
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(here, "..", "rvagent"))
from rvagent.patch import apply_patch, all_ref_fixes
src = os.path.join(here, "..", "rvagent", "build")
if not os.path.isdir(src):
    sys.exit("run ../rvagent/scripts/prep_rtl.py first")
apply_patch(src, os.path.join(here, "work", "base"), all_ref_fixes())
print("work/base ready")
