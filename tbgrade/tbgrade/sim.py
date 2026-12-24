"""Fast Verilator builder for mutants (low C++ optimisation: build time dominates)."""
import os
import sys
import subprocess
import hashlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "rvagent"))
from rvagent.cosim import Verilator, parse_trace


class FastVerilator(Verilator):
    def build(self):
        files = [os.path.join(self.rtl_dir, f) for f in ("axi4_slave.sv", "riscv_core.sv", "soc_top.sv")]
        h = hashlib.md5()
        for p in files + [self.tb]:
            h.update(open(p, "rb").read())
        obj = os.path.join(self.work, "obj_" + h.hexdigest()[:10])
        exe = os.path.join(obj, "rvsim")
        if not os.path.exists(exe):
            vr = os.environ.get("VERILATOR_ROOT", "")
            vbin = os.path.join(vr, "bin", "verilator_bin") if vr else "verilator"
            cmd = [vbin, "--binary", "--timing", "-Wno-fatal", "-Wno-lint", "-O0",
                   "-CFLAGS", "-std=c++20 -fcoroutines -O0", "--top-module", "rv_tb", "-Mdir", obj] + \
                  files + [self.tb, "-o", "rvsim"]
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               universal_newlines=True, env=dict(os.environ, VERILATOR_ROOT=vr))
            if r.returncode != 0 or not os.path.exists(exe):
                raise RuntimeError("build failed: " + r.stdout[-400:])
        self.exe = exe
        return exe


def make_sim(rtl_dir, work):
    """TBGRADE_SIM=questa -> QuestaSim (grendel); default verilator."""
    if os.environ.get("TBGRADE_SIM", "verilator") == "questa":
        from rvagent.cosim import Questa
        return Questa(rtl_dir, work)
    return FastVerilator(rtl_dir, work)
