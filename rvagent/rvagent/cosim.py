"""Run a program on the RTL (Verilator or QuestaSim) and compare its retire trace + final state
against the reference ISS. This is the scoreboard: first divergence wins."""
import os
import subprocess
import hashlib
import shutil
from .iss import ISS, NW
from .isa import disasm, decode

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def parse_trace(path):
    ret, regs, dmem, end = [], {}, {}, None
    with open(path) as f:
        for ln in f:
            t = ln.split()
            if not t:
                continue
            if t[0] == "R":
                ret.append((int(t[1], 16), int(t[2], 16), int(t[3]), int(t[4], 16)))
            elif t[0] == "G":
                regs[int(t[1])] = int(t[2], 16)
            elif t[0] == "X":
                dmem[int(t[1])] = int(t[2], 16)
            elif t[0] == "E":
                end = t[1]
    return ret, regs, dmem, end


class Verilator(object):
    """Builds one simulator binary per RTL variant (cached by content hash)."""

    def __init__(self, rtl_dir, work, tb=None):
        self.rtl_dir, self.work = rtl_dir, work
        self.tb = tb or os.path.join(ROOT, "sv", "rv_tb.sv")
        self.exe = None

    def build(self):
        files = [os.path.join(self.rtl_dir, f) for f in ("axi4_slave.sv", "riscv_core.sv", "soc_top.sv")]
        h = hashlib.md5()
        for p in files + [self.tb]:
            h.update(open(p, "rb").read())
        tag = h.hexdigest()[:10]
        obj = os.path.join(self.work, "obj_" + tag)
        exe = os.path.join(obj, "rvsim")
        if not os.path.exists(exe):
            vr = os.environ.get("VERILATOR_ROOT", "")
            vbin = os.path.join(vr, "bin", "verilator_bin") if vr else "verilator"
            cmd = [vbin, "--binary", "--timing", "-Wno-fatal", "-Wno-lint", "-O2",
                   "-CFLAGS", "-std=c++20 -fcoroutines -O1", "--top-module", "rv_tb",
                   "-Mdir", obj] + files + [self.tb, "-o", "rvsim"]
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               universal_newlines=True, env=dict(os.environ, VERILATOR_ROOT=vr))
            if r.returncode != 0 or not os.path.exists(exe):
                raise RuntimeError("verilator build failed:\n" + r.stdout[-3000:])
        self.exe = exe
        return exe

    def run_batch(self, items, listfile, maxcyc=60000):
        """items: [(hexfile, tracefile)]; one simulator launch for all programs."""
        if not self.exe:
            self.build()
        with open(listfile, "w") as f:
            for h, t in items:
                f.write("%s %s\n" % (h, t))
        subprocess.run([self.exe, "+list=" + listfile, "+maxcyc=%d" % maxcyc], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True)
        return [parse_trace(t) if os.path.exists(t) else None for (_, t) in items]

    def run(self, hexfile, tracefile, maxcyc=60000):
        if not self.exe:
            self.build()
        r = subprocess.run([self.exe, "+prog=" + hexfile, "+trace=" + tracefile,
                            "+maxcyc=%d" % maxcyc], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, universal_newlines=True)
        if not os.path.exists(tracefile):
            raise RuntimeError("simulator produced no trace:\n" + r.stdout[-2000:])
        return parse_trace(tracefile)


def reference(words):
    iss = ISS(words)
    rets, halted = iss.run()
    exp = [(r.pc, r.insn, r.rd, r.val) for r in rets]
    return rets, exp, iss, halted


def compare(words, dut):
    """dut = (ret, regs, dmem, end). Returns None if clean, else a mismatch dict."""
    rets, exp, iss, halted = reference(words)
    ret, regs, dmem, end = dut
    if end != "HALT":
        # find how far the DUT got
        n = min(len(ret), len(exp))
        for i in range(n):
            if ret[i] != exp[i]:
                return _mm("retire", i, exp[i], ret[i], words)
        return {"kind": "hang", "index": len(ret), "exp": None, "got": None,
                "text": "DUT did not reach HALT (retired %d of %d)" % (len(ret), len(exp)),
                "op": None}
    for i in range(min(len(ret), len(exp))):
        if ret[i] != exp[i]:
            return _mm("retire", i, exp[i], ret[i], words)
    if len(ret) != len(exp):
        return {"kind": "length", "index": min(len(ret), len(exp)), "exp": None, "got": None,
                "text": "retired %d insns, expected %d" % (len(ret), len(exp)), "op": None}
    for i in range(1, 32):
        if regs.get(i) != iss.x[i]:
            return {"kind": "regfile", "index": i, "exp": iss.x[i], "got": regs.get(i),
                    "text": "x%d final 0x%08x expected 0x%08x" % (i, regs.get(i) or 0, iss.x[i]),
                    "op": None}
    for i in range(NW):
        if dmem.get(i) != iss.dmem[i]:
            # attribute to the last store that touched the word
            culprit = None
            for r in rets:
                if r.d["op"] in ("sb", "sh", "sw") and ((r.addr >> 2) & 255) == i:
                    culprit = r
            return {"kind": "memory", "index": i, "exp": iss.dmem[i], "got": dmem.get(i),
                    "text": "dmem[%d] = 0x%08x expected 0x%08x%s" % (
                        i, dmem.get(i) or 0, iss.dmem[i],
                        (" (last store: pc=0x%x %s)" % (culprit.pc, disasm(culprit.insn))) if culprit else ""),
                    "op": culprit.d["op"] if culprit else None,
                    "pc": culprit.pc if culprit else None}
    return None


def _mm(kind, i, exp, got, words):
    pc, insn = exp[0], exp[1]
    return {"kind": kind, "index": i, "exp": exp, "got": got, "op": decode(insn)["op"], "pc": pc,
            "text": "retire #%d pc=0x%x %s : expected rd=x%d val=0x%08x, got pc=0x%x rd=x%d val=0x%08x" % (
                i, pc, disasm(insn), exp[2], exp[3], got[0], got[2], got[3])}


class Questa(object):
    """Same interface as Verilator, for grendel (module load questa). UNTESTED here: no QuestaSim in
    the development sandbox; the testbench uses only plain SystemVerilog (no UVM)."""

    def __init__(self, rtl_dir, work, tb=None):
        self.rtl_dir, self.work = rtl_dir, work
        self.tb = tb or os.path.join(ROOT, "sv", "rv_tb.sv")
        self.lib = None

    def build(self):
        files = [os.path.join(self.rtl_dir, f) for f in ("axi4_slave.sv", "riscv_core.sv", "soc_top.sv")]
        h = hashlib.md5()
        for p in files + [self.tb]:
            h.update(open(p, "rb").read())
        lib = os.path.join(self.work, "qlib_" + h.hexdigest()[:10])
        if not os.path.exists(lib):
            subprocess.check_call(["vlib", lib], stdout=subprocess.DEVNULL)
            r = subprocess.run(["vlog", "-sv", "-work", lib] + files + [self.tb], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True)
            if r.returncode != 0:
                shutil.rmtree(lib, ignore_errors=True)
                raise RuntimeError("vlog failed:\n" + r.stdout[-3000:])
        self.lib = lib
        return lib

    def run_batch(self, items, listfile, maxcyc=60000):
        if not self.lib:
            self.build()
        with open(listfile, "w") as f:
            for h, t in items:
                f.write("%s %s\n" % (h, t))
                if os.path.exists(t):
                    os.remove(t)
        subprocess.run(["vsim", "-c", "-work", self.lib, "rv_tb", "-do", "run -all; quit -f",
                        "+list=" + listfile, "+maxcyc=%d" % maxcyc], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True)
        return [parse_trace(t) if os.path.exists(t) else None for (_, t) in items]

    def run(self, hexfile, tracefile, maxcyc=60000):
        if not self.lib:
            self.build()
        if os.path.exists(tracefile):
            os.remove(tracefile)
        r = subprocess.run(["vsim", "-c", "-work", self.lib, "rv_tb", "-do", "run -all; quit -f",
                            "+prog=" + hexfile, "+trace=" + tracefile, "+maxcyc=%d" % maxcyc],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        if not os.path.exists(tracefile):
            raise RuntimeError("vsim produced no trace:\n" + r.stdout[-2000:])
        return parse_trace(tracefile)
