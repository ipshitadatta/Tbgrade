"""Stage 3b: assertion mining. For a mutant the testbench cannot see (e.g. an AXI handshake mutation), ask an LLM for ONE
SystemVerilog assertion that would catch it. The simulator, not the LLM, decides whether it counts:

  ACCEPT only if  (1) it compiles, (2) it NEVER fires on the original design across every test, and
                  (3) it fires on the mutant on at least one test.

A rejected attempt is fed back to the LLM (compile error, false alarm on the original, or silent on the mutant),
up to --tries attempts. Backends: Verilator (--assert, bind) or QuestaSim (TBGRADE_SIM=questa).
stdlib only, Python 3.6 safe."""
import hashlib
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "rvagent"))
from rvagent.cosim import ROOT as RV_ROOT          # noqa: E402
from rvagent.gen import write_hex                  # noqa: E402

FILES = ("axi4_slave.sv", "riscv_core.sv", "soc_top.sv")
TAG = "TBG_SVA_FAIL"

SYSTEM = ("You write SystemVerilog Assertions (SVA) for RTL verification. Reply with exactly one ```systemverilog code "
          "block and nothing else.")

PROMPT = """TASK: WRITE ONE ASSERTION
A mutation was injected into the RTL below and the existing testbench could not detect it. Write ONE concurrent SVA
assertion that is TRUE on the original design for every legal run, and FALSE on the mutated design.

Original line {line}: {old}
Mutated line {line}:  {new}

RTL context (original design, lines {lo}-{hi}):
{excerpt}

Signals you may use (declare them as `input logic` with EXACTLY these names; widths as in the RTL):
{signals}

Format rules (all required):
- module name tbg_chk; first two ports `input logic clk, input logic rst_n`, then only the signals you use
- exactly one assertion: `name: assert property (@(posedge clk) disable iff (!rst_n) <property>) else $display("{tag} name");`
- end the file with the line `bind riscv_core tbg_chk u_tbg_chk(.*);`
- no other behaviour: no $finish, no force, no initial blocks, no assumptions

How to find an assertion that actually fires on the mutant:
1. Work out the FIRST cycle where the mutated design's state or outputs differ from the original. Assert something about THAT state.
2. Prefer protocol rules and invariants over cycle-exact checks. Examples: AXI valid must stay high until ready
   (`(valid && !ready) |=> valid`); a ready/valid must be low when no transaction is outstanding; two state flags must
   never both be high (`a |-> !b`); an output that is cleared on handshake must be low the cycle after.
3. If the mutant makes a signal stay high or go low when it should not, assert the invariant that the original
   guarantees at that point, using internal state signals (fetch_st, fetch_valid, mem_st, ...) as context.
4. The assertion must be true on the ORIGINAL for every legal run, so it must not depend on the testbench's timing.
{feedback}"""


def signal_table(src):
    """name -> declaration width string for ports and `logic` signals of the core."""
    sig = {}
    for l in src.split("\n"):
        t = l.split("//")[0]
        m = re.match(r"\s*(?:input|output)?\s*(?:logic|wire|reg)\s*(\[[^\]]+\])?\s*([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*[;,)]?\s*$", t)
        if m:
            for n in re.split(r"\s*,\s*", m.group(2).strip().rstrip(";,)")):
                if n and n not in ("begin", "end"):
                    sig[n] = (m.group(1) or "").strip()
    return sig


def extract_code(reply):
    m = re.search(r"```(?:systemverilog|verilog|sv)?\s*(.*?)```", reply, re.S)
    return (m.group(1) if m else reply).strip() + "\n"


class Runner(object):
    """Builds the design + checker and counts assertion firings over a list of test programs."""

    def __init__(self, work, tb=None):
        self.work = work
        self.tb = tb or os.path.join(RV_ROOT, "sv", "rv_tb.sv")
        self.questa = os.environ.get("TBGRADE_SIM", "verilator") == "questa"
        os.makedirs(work, exist_ok=True)

    def _build(self, rtl_dir, chk_path):
        files = [os.path.join(rtl_dir, f) for f in FILES]
        h = hashlib.md5()
        for p in files + [self.tb, chk_path]:
            h.update(open(p, "rb").read())
        tag = h.hexdigest()[:10]
        if self.questa:
            lib = os.path.join(self.work, "qa_" + tag)
            if not os.path.exists(lib):
                subprocess.check_call(["vlib", lib], stdout=subprocess.DEVNULL)
                r = subprocess.run(["vlog", "-sv", "-work", lib] + files + [chk_path, self.tb], stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, universal_newlines=True)
                if r.returncode != 0:
                    shutil.rmtree(lib, ignore_errors=True)
                    raise RuntimeError("vlog failed:\n" + r.stdout[-1500:])
            return lib
        obj = os.path.join(self.work, "oa_" + tag)
        exe = os.path.join(obj, "rvsim")
        if not os.path.exists(exe):
            vr = os.environ.get("VERILATOR_ROOT", "")
            vbin = os.path.join(vr, "bin", "verilator_bin") if vr else "verilator"
            cmd = [vbin, "--binary", "--timing", "--assert", "-Wno-fatal", "-Wno-lint", "-O0",
                   "-CFLAGS", "-std=c++20 -fcoroutines -O0", "--top-module", "rv_tb", "-Mdir", obj] + \
                  files + [chk_path, self.tb, "-o", "rvsim"]
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                               env=dict(os.environ, VERILATOR_ROOT=vr))
            if r.returncode != 0 or not os.path.exists(exe):
                shutil.rmtree(obj, ignore_errors=True)
                raise RuntimeError("verilator failed:\n" + "\n".join(
                    l for l in r.stdout.split("\n") if "%Error" in l or "error" in l.lower())[-1500:])
        return exe

    def fires(self, rtl_dir, chk_path, programs):
        """programs: list of instruction-word lists. Returns (count, first_message)."""
        # Questa does not apply `bind` here, so instead instantiate the checker inside riscv_core (works on both sims).
        code = open(chk_path).read()
        code2 = "\n".join(l for l in code.split("\n") if not l.strip().startswith("bind "))
        itag = hashlib.md5(rtl_dir.encode() + code.encode()).hexdigest()[:8]
        inj = os.path.join(self.work, "inj_" + itag)
        if not os.path.exists(inj):
            shutil.copytree(rtl_dir, inj)
            cp = os.path.join(inj, "riscv_core.sv")
            core = open(cp).read()
            i = core.rstrip().rfind("endmodule")
            open(cp, "w").write(core[:i] + "  tbg_chk u_tbg_chk(.*);\n" + core[i:])
            open(os.path.join(inj, "tbg_chk_inj.sv"), "w").write(code2)
        chk_path = os.path.join(inj, "tbg_chk_inj.sv")
        rtl_dir = inj
        built = self._build(rtl_dir, chk_path)
        d = os.path.join(self.work, "run_" + hashlib.md5(rtl_dir.encode() + open(chk_path, "rb").read()).hexdigest()[:8])
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        lst = os.path.join(d, "list.txt")
        with open(lst, "w") as f:
            for i, w in enumerate(programs):
                hx = os.path.join(d, "p%d.hex" % i)
                write_hex(hx, w)
                f.write("%s %s\n" % (hx, os.path.join(d, "t%d.txt" % i)))
        if self.questa:
            cmd = ["vsim", "-c", "-work", built, "rv_tb", "-do", "run -all; quit -f", "+list=" + lst, "+maxcyc=30000"]
        else:
            cmd = [built, "+list=" + lst, "+maxcyc=30000"]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        hits = [l for l in r.stdout.split("\n") if TAG in l]
        return len(hits), (hits[0].strip() if hits else "")


def mine_one(llm, runner, base_dir, mutant, programs, tries=3, log=print):
    """Returns dict(accepted, assertion, attempts, reason)."""
    src = open(os.path.join(base_dir, "riscv_core.sv")).read()
    lines = src.split("\n")
    lo, hi = max(1, mutant.line - 12), min(len(lines), mutant.line + 12)
    excerpt = "\n".join("%4d  %s" % (i, lines[i - 1]) for i in range(lo, hi + 1))
    sigs = signal_table(src)
    sig_txt = ", ".join("%s%s" % (n, (" " + w) if w else "") for n, w in sorted(sigs.items()))
    mut_dir = os.path.join(runner.work, "mut_%d" % mutant.id)
    shutil.rmtree(mut_dir, ignore_errors=True)
    shutil.copytree(base_dir, mut_dir)
    open(os.path.join(mut_dir, "riscv_core.sv"), "w").write(mutant.text)
    feedback, result = "", {"accepted": False, "assertion": None, "attempts": 0, "reason": "no attempt"}
    for k in range(tries):
        prompt = PROMPT.format(line=mutant.line, old=mutant.old.strip(), new=mutant.new.strip(), lo=lo, hi=hi,
                               excerpt=excerpt, signals=sig_txt, tag=TAG, feedback=feedback)
        code = extract_code(llm.ask(prompt, SYSTEM))
        chk = os.path.join(runner.work, "chk_m%d_a%d.sv" % (mutant.id, k))
        open(chk, "w").write(code)
        result.update(attempts=k + 1, assertion=code)
        try:
            n_fix, msg = runner.fires(base_dir, chk, programs)
        except RuntimeError as e:
            result["reason"] = "does not compile: " + str(e)[:200]
            feedback = "\nYour previous attempt failed to compile:\n%s\nFix it." % str(e)[:800]
            log("  attempt %d: compile error" % (k + 1))
            continue
        if n_fix:
            result["reason"] = "false alarm on the original design (%d firings)" % n_fix
            feedback = ("\nYour previous attempt FIRES ON THE ORIGINAL DESIGN (%d times, first: %s). The assertion must hold "
                        "on the original. Weaken or correct it." % (n_fix, msg))
            log("  attempt %d: false alarm on original" % (k + 1))
            continue
        n_mut, msg = runner.fires(mut_dir, chk, programs)
        if n_mut == 0:
            result["reason"] = "never fires on the mutant (vacuous or too weak)"
            feedback = ("\nYour previous attempt never fires on the mutated design, so it does not detect this bug. "
                        "Write a stronger property that the mutation violates.")
            log("  attempt %d: silent on mutant" % (k + 1))
            continue
        result.update(accepted=True, reason="passes on original, fires %d times on mutant (%s)" % (n_mut, msg))
        log("  attempt %d: ACCEPTED" % (k + 1))
        return result
    return result
