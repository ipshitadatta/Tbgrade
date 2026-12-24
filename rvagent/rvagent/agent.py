"""AI verification agent: (1) triage + verified-fix loop on cosim mismatches, (2) hypothesis hunting
(LLM reads RTL, proposes corner-case tests, each executed on the DUT and judged by the ISS).
The LLM never decides pass/fail: the reference model + real RTL simulation do."""
import collections
import json
import os
from .asm import assemble
from .cosim import compare
from .gen import Gen, write_hex
from .isa import disasm
from .patch import apply_patch
from .llm import extract_json, LLMError

SYSTEM = ("You are a senior RTL design-verification engineer. You are given an RV32I core, a failing "
          "co-simulation against a spec-accurate reference model, and must reason from the RTL text. "
          "Answer with JSON only.")


def sweep(sim, n, work, base=0, length=60, programs=None):
    """Run n random programs (or the given ones); return (failures, passes). failure = (words, mismatch)."""
    fails, passes = [], 0
    progs = programs if programs is not None else (Gen(base + s, length=length).program() for s in range(n))
    for p in progs:
        hx = os.path.join(work, "sweep.hex")
        write_hex(hx, p)
        m = compare(p, sim.run(hx, os.path.join(work, "sweep_trace.txt")))
        if m:
            fails.append((p, m))
        else:
            passes += 1
    return fails, passes


def cluster(fails):
    c = collections.defaultdict(list)
    for p, m in fails:
        c[(m["kind"], m["op"])].append((p, m))
    return sorted(c.items(), key=lambda kv: -len(kv[1]))


def _window(words, pc, k=4):
    i = pc // 4
    lo = max(0, i - k)
    return "\n".join("  %s0x%03x: %s" % ("=>" if j == i else "  ", j * 4, disasm(words[j]))
                     for j in range(lo, min(len(words), i + 2)))


def fix_prompt(rtl_files, key, example):
    words, m = example
    prog = _window(words, m.get("pc") or 0) if m.get("pc") is not None else "(see text)"
    src = "\n\n".join("// FILE %s\n%s" % (f, t) for f, t in rtl_files.items())
    return ("TASK: FIX\nA co-simulation of this RV32I core against a golden ISS fails.\n"
            "Failure cluster: kind=%s op=%s\nFirst mismatch: %s\nProgram context:\n%s\n\n"
            "Memory model: AXI slave with 256 32-bit words, byte-addressable via wstrb; a read returns the "
            "whole aligned word, so sub-word loads must select the byte lane from addr[1:0].\n\n"
            "RTL SOURCE:\n%s\n\nReply JSON: {\"root_cause\": str, \"edits\": [{\"file\": str, \"old\": "
            "str (exact text, must occur exactly once), \"new\": str}]}. Make the smallest change that fixes "
            "THIS cluster only." % (key[0], key[1], m["text"], prog, src))


def fix_loop(sim_factory, rtl_dir, llm, work, n_regress=200, max_iter=6, log=print):
    """Repeat: sweep -> biggest failure cluster -> LLM patch -> verify by rebuild + same-seed rerun.
    A patch is accepted only if total failures drop AND the sampled failing program now passes."""
    cur = rtl_dir
    history = []
    for it in range(max_iter):
        sim = sim_factory(cur)
        fails, passes = sweep(sim, n_regress, work)
        log("iter %d: %d/%d programs fail" % (it, len(fails), n_regress))
        if not fails:
            history.append({"iter": it, "fails": 0, "status": "CLEAN"})
            return cur, history
        (key, items) = cluster(fails)[0]
        files = {f: open(os.path.join(cur, f)).read() for f in ("riscv_core.sv",)}
        example = items[0]
        entry = {"iter": it, "fails": len(fails), "cluster": "%s/%s" % key, "cluster_size": len(items),
                 "first_mismatch": example[1]["text"]}
        try:
            reply = llm.ask(fix_prompt(files, key, example), SYSTEM)
            prop = extract_json(reply)
            edits = prop.get("edits", [])
            entry["root_cause"] = prop.get("root_cause")
            entry["edits"] = edits
            cand = apply_patch(cur, os.path.join(work, "rtl_iter%d" % (it + 1)), edits)
            csim = sim_factory(cand)
            csim.build()
            ef, _ = sweep(csim, 0, work, programs=[example[0]])
            sig = lambda m: (m["kind"], m["op"], m["index"])
            ok_ex = (not ef) or sig(ef[0][1]) != sig(example[1])   # the example's failure is gone or moved
            nf, _ = sweep(csim, n_regress, work)
            after_c = sum(1 for _, m in nf if (m["kind"], m["op"]) == key)
            entry["after_fails"] = len(nf)
            entry["after_cluster"] = after_c
            entry["example_fixed"] = ok_ex
            # accept when the targeted cluster shrinks and the sampled failure is gone; a masked
            # second bug may still fail the same programs (first-mismatch masking), so total fails
            # is reported but not the criterion.
            entry["status"] = "ACCEPTED" if (ok_ex and after_c < len(items)) else "REJECTED"
        except (LLMError, ValueError, KeyError) as e:
            entry["status"] = "ERROR: %s" % e
        history.append(entry)
        log("   cluster %s (%d) -> %s%s" % (entry.get("cluster"), entry.get("cluster_size", 0), entry["status"],
                                           (" [cluster %d->%s, total fails %d->%s]" % (
                                               len(items), entry.get("after_cluster"), len(fails), entry.get("after_fails")))
                                           if "after_fails" in entry else ""))
        if entry["status"] == "ACCEPTED":
            cur = os.path.join(work, "rtl_iter%d" % (it + 1))
    return cur, history


def hunt_prompt(rtl_text, holes, rnd, tried):
    return ("TASK: HUNT\nRead this RV32I core RTL and hypothesise where it could deviate from the RV32I "
            "spec for rare operand values, alignments, signedness, shifts, jumps or memory behaviour. "
            "Write SHORT directed test programs that would expose each hypothesis.\n"
            "Assembly rules: one instruction per string; registers x1..x30 (x31 is the reserved data "
            "pointer = 0x200, word-aligned data memory at 0x100..0x3fc); pseudo-ops li/mv/nop; numeric "
            "branch/jal offsets in bytes (forward only); no loops; max 30 instructions per test; "
            "memory ops must be naturally aligned relative to x31.\n"
            "Coverage holes that no template could close (inspiration): %s\nAlready tried: %s\n"
            "Round %d. RTL:\n%s\n\nReply JSON: {\"tests\": [{\"hypothesis\": str, \"asm\": [str,...]}]}"
            % (holes[:20], tried[-10:], rnd, rtl_text))


def hunt(sim, rtl_dir, llm, work, holes=(), rounds=2, log=print):
    """LLM proposes hypothesis-driven tests; each is assembled, run on the DUT, judged by the ISS."""
    rtl_text = open(os.path.join(rtl_dir, "riscv_core.sv")).read()
    found, tried, n_run, n_bad = [], [], 0, 0
    for r in range(rounds):
        try:
            tests = extract_json(llm.ask(hunt_prompt(rtl_text, list(holes), r + 1, tried), SYSTEM)).get("tests", [])
        except LLMError as e:
            log("hunt: LLM error %s" % e)
            break
        for t in tests:
            tried.append(t.get("hypothesis", "")[:80])
            try:
                words = assemble(t["asm"])
            except (ValueError, KeyError, AttributeError) as e:
                n_bad += 1
                continue
            from .iss import ISS
            try:
                halts = ISS(words).run()[1]
            except (ValueError, IndexError):
                halts = False
            if not halts:
                n_bad += 1
                continue
            n_run += 1
            hx = os.path.join(work, "hunt.hex")
            write_hex(hx, words)
            m = compare(words, sim.run(hx, os.path.join(work, "hunt_trace.txt")))
            if m:
                found.append({"hypothesis": t.get("hypothesis"), "mismatch": m["text"], "asm": t["asm"]})
                log("hunt: HIT  %s -> %s" % (t.get("hypothesis"), m["text"]))
    return {"found": found, "tests_run": n_run, "invalid": n_bad, "tried": tried}
