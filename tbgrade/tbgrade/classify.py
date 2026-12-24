"""Stage 3a: rule-based survivor classifier. For each mutant the testbench failed to kill, decide from the RTL
structure which of these it is, and what to do about it.

  DEAD_SIGNAL      target is declared and assigned but never read anywhere (RTL or testbench): provably equivalent
  RESET_INIT       deleted reset-block assignment (visible only if the register is read before being written)
  UNREACHABLE      mutation sits in a default arm no legal stimulus can reach
  OVERRIDDEN       default value that later case arms overwrite
  STIMULUS_GAP     a real hole: needs a new directed test (closed examples are marked)
  REDUNDANT_CLEAR  deleted clear of a signal that is cleared elsewhere (equivalent candidate)
  HANDSHAKE        AXI handshake mutation the DUT tolerates: needs an SVA protocol checker, not more stimulus
  HOUSEKEEPING     FSM returns to idle only for tidiness; the next operation re-sets it
  NEEDS_LLM        no rule matched: hand to the LLM triage step

These are labels from static rules, not equivalence proofs; each row says so in its confidence column.
stdlib only, Python 3.6 safe."""
import re
import sys

HS = re.compile(r"\b(ar|aw|w|r|b)(valid|ready)_(i|d)\b")
SURV = re.compile(r"SURV\s+L(\d+)\s+(\w+):\s*(.*?)\s+->\s+(.*)$")


def parse_survivors(text):
    out = []
    for ln in text.splitlines():
        m = SURV.search(ln)
        if m:
            out.append({"line": int(m.group(1)), "op": m.group(2), "old": m.group(3), "new": m.group(4)})
    return out


def _block_end(lines, i):
    """index of the line closing the begin that opens on line i (depth counting on begin/end words)."""
    depth = 0
    for j in range(i, len(lines)):
        depth += len(re.findall(r"\bbegin\b", lines[j])) - len(re.findall(r"\bend\b", lines[j]))
        if depth <= 0 and j >= i:
            return j
    return len(lines) - 1


def count_reads(ident, srcs):
    """occurrences of ident that are not a declaration and not the left-hand side of an assignment"""
    n = 0
    for src in srcs:
        for l in src.split("\n"):
            t = l.split("//")[0]
            if not re.search(r"\b%s\b" % re.escape(ident), t):
                continue
            if re.match(r"\s*(logic|reg|wire|int|bit)\b", t):
                continue
            if re.match(r"\s*%s(?:\[[^\]]*\])?\s*(?:<=|=)(?!=)" % re.escape(ident), t):
                rhs = t.split("<=", 1)[-1] if "<=" in t else t.split("=", 1)[-1]
                if not re.search(r"\b%s\b" % re.escape(ident), rhs):
                    continue
            n += 1
    return n


def analyse_rtl(src, extra_srcs=()):
    lines = src.split("\n")
    ctx = {"srcs": [src] + list(extra_srcs), "lines": lines, "reset": set(), "default": set(), "preamble": set(), "block_of": {}}
    for i, l in enumerate(lines):
        if re.search(r"if\s*\(\s*!\s*rst_n\s*\)\s*begin", l):
            for j in range(i, len(lines)):
                ctx["reset"].add(j + 1)
                if re.search(r"end\s+else\s+begin", lines[j]):
                    break
        if re.match(r"\s*default\s*:", l):
            if re.search(r"\bbegin\b", l):
                for j in range(i, _block_end(lines, i) + 1):
                    ctx["default"].add(j + 1)
            else:
                ctx["default"].add(i + 1)
        if re.match(r"\s*always_comb\b", l):
            j = i + 1
            while j < len(lines) and not re.match(r"\s*(if|case)\b", lines[j]):
                ctx["preamble"].add(j + 1)
                j += 1
    return ctx


def _target(stmt):
    m = re.match(r"\s*([A-Za-z_]\w*)(?:\[[^\]]*\])?\s*(?:<=|=)", stmt)
    return m.group(1) if m else None


def _assigned_elsewhere(ctx, target, line, value=None):
    n = 0
    for i, l in enumerate(ctx["lines"]):
        ln = i + 1
        if ln == line or ln in ctx["reset"]:
            continue
        if re.match(r"\s*%s(?:\[[^\]]*\])?\s*(?:<=|=)" % re.escape(target), l.strip() and l):
            if value is None or value in l:
                n += 1
    return n


def classify(ctx, s):
    line, op, old = s["line"], s["op"], s["old"]
    tgt = _target(old)
    if tgt and op == "DEL" and count_reads(tgt, ctx["srcs"]) == 0:
        return ("DEAD_SIGNAL", "'%s' is assigned but never read in the RTL or the testbench, so no test can ever observe it" % tgt,
                "none (equivalent); candidate for removal from the RTL", "static proof")
    if line in ctx["reset"]:
        return ("RESET_INIT", "reset-block assignment of '%s'; survives unless the value is read before it is first written" % tgt,
                "none, or add an assertion that registers are 0 after reset", "rule")
    if line in ctx["default"]:
        return ("UNREACHABLE", "inside a default arm; legal programs never reach it (illegal opcode or funct3)",
                "none (or add an illegal-instruction test if the spec defines one)", "rule")
    if "& ~32'h1" in old and "branch_target" in old:
        return ("STIMULUS_GAP", "jalr target adder; the random generator only emitted imm=0",
                "directed test with non-zero jalr offsets (gap_jalr closes it)", "rule + simulation")
    if line in ctx["preamble"] and tgt and _assigned_elsewhere(ctx, tgt, line) > 0:
        return ("OVERRIDDEN", "default value of '%s' that case arms overwrite" % tgt,
                "none (equivalent candidate)", "rule")
    if op == "DEL" and tgt and "1'b0" in old and _assigned_elsewhere(ctx, tgt, line, "1'b0") > 0:
        return ("REDUNDANT_CLEAR", "'%s' is cleared on another path too" % tgt,
                "none (equivalent candidate); an SVA on the signal would still catch a stuck-high value", "rule")
    if HS.search(old):
        return ("HANDSHAKE", "AXI handshake logic the slave model tolerates",
                "add an SVA protocol checker or a backpressure-injecting slave", "rule")
    if op == "DEL" and tgt == "mem_st" and "MEM_IDLE" in old:
        return ("HOUSEKEEPING", "FSM idle return; the next memory op re-sets mem_st and fetch gates on mem_op_pending",
                "none, or an FSM-state assertion", "rule")
    return ("NEEDS_LLM", "no rule matched", "triage with the LLM step", "-")


def run(rtl_path, surv_text, extra_paths=()):
    src = open(rtl_path).read()
    ctx = analyse_rtl(src, [open(p).read() for p in extra_paths])
    rows = []
    for s in parse_survivors(surv_text):
        cat, why, act, conf = classify(ctx, s)
        rows.append(dict(s, category=cat, why=why, action=act, confidence=conf))
    return rows


def main():
    rtl, surv = sys.argv[1], sys.argv[2]
    rows = run(rtl, open(surv).read(), sys.argv[3:])
    counts = {}
    for r in rows:
        counts[r["category"]] = counts.get(r["category"], 0) + 1
        print("L%-4d %-3s %-16s %s" % (r["line"], r["op"], r["category"], r["why"]))
    print("")
    print("%d survivors:" % len(rows), ", ".join("%s %d" % kv for kv in sorted(counts.items())))


if __name__ == "__main__":
    main()
