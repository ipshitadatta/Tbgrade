import os
import random
import shutil
import sys
import unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rvagent.isa import *
from rvagent.iss import ISS
from rvagent.gen import Gen, li
from rvagent.coverage import Coverage, universe
from rvagent.directed import directed_programs
from rvagent.asm import assemble
from rvagent.patch import apply_patch, REF_FIXES
from rvagent.llm import extract_json

HAVE_VER = bool(os.environ.get("VERILATOR_ROOT"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class T(unittest.TestCase):
    def test_roundtrip(self):
        for op in R_OPS:
            d = decode(enc_r(op, 3, 4, 5))
            self.assertEqual((d["op"], d["rd"], d["rs1"], d["rs2"]), (op, 3, 4, 5))
        for imm in (-2048, -1, 0, 2047):
            self.assertEqual(decode(enc_i("addi", 1, 2, imm))["imm"], imm)
            self.assertEqual(decode(enc_s("sw", 1, 2, imm))["imm"], imm)
        for imm in (-4096, -2, 0, 4094):
            self.assertEqual(decode(enc_b("beq", 1, 2, imm))["imm"], imm)

    def test_li(self):
        for v in (0, 1, 0x7FF, 0x800, 0xFFFFF800, 0x80000000, 0xDEADBEEF, 0xFFFFFFFF):
            x = ISS(li(5, v) + [HALT]); x.run()
            self.assertEqual(x.x[5], v)

    def test_iss_semantics(self):
        w = assemble(["li x1, 0x80000000", "srai x2, x1, 4", "srli x3, x1, 4", "slt x4, x1, x0",
                      "sltu x5, x1, x0", "li x6, 0x80", "sb x6, 3(x31)", "lb x7, 3(x31)", "lbu x8, 3(x31)"])
        i = ISS(w); i.run()
        self.assertEqual((i.x[2], i.x[3], i.x[4], i.x[5]), (0xF8000000, 0x08000000, 1, 0))
        self.assertEqual((i.x[7], i.x[8]), (0xFFFFFF80, 0x80))

    def test_programs_halt(self):
        for s in range(50):
            self.assertTrue(ISS(Gen(s).program()).run()[1])

    def test_directed_closes_templatable_bins(self):
        cov = Coverage()
        for s in range(10):
            cov.sample(ISS(Gen(s).program()).run()[0])
        progs, missing = directed_programs(cov.holes(), 1)
        for p in progs:
            r, h = ISS(p).run(); self.assertTrue(h); cov.sample(r)
        left = [x for x in cov.holes() if not x.startswith("dep:")]
        self.assertEqual(left, [])
        self.assertTrue(all(m.startswith("dep:") for m in missing))

    def test_patch_requires_unique_match(self):
        with self.assertRaises(ValueError):
            apply_patch(os.path.join(ROOT, "ref_rtl"), "/tmp/rv_patch_t",
                        [{"file": "riscv_core.sv", "old": "this text does not exist", "new": "x"}])

    def test_extract_json(self):
        self.assertEqual(extract_json("blah ```json\n{\"a\": [1,2]}\n``` tail")["a"], [1, 2])

    @unittest.skipUnless(HAVE_VER, "needs Verilator (set VERILATOR_ROOT)")
    def test_cosim_original_fails_fixed_passes(self):
        from rvagent.cosim import Verilator
        from rvagent.agent import sweep
        from rvagent.patch import all_ref_fixes
        work = "/tmp/rv_work_t"; shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
        fails, _ = sweep(Verilator(os.path.join(ROOT, "build"), work), 30, work)
        self.assertGreater(len(fails), 20)                   # the committed core really is buggy
        fixed = apply_patch(os.path.join(ROOT, "build"), os.path.join(work, "fx"), all_ref_fixes())
        fails, passes = sweep(Verilator(fixed, work), 60, work)
        self.assertEqual(len(fails), 0)


if __name__ == "__main__":
    unittest.main()
