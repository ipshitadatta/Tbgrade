"""Hole-directed stimulus: turns a coverage-bin name into a short instruction snippet that hits it.
Templates are written from the bin definitions, so closure of template-able bins is by construction;
bins with no template are reported so an agent (LLM) can attempt them."""
import random
from .isa import (enc_r, enc_i, enc_s, enc_b, enc_u, enc_j, R_OPS, I_ALU, I_SHIFT, LOADS, STORES,
                  BRANCHES, HALT, M32)
from .gen import li, BASE_REG, BASE_VAL, prologue

VAL = {"zero": [0], "pos": [5, 0x1234, 0x40000000], "neg": [M32, 0xFFFFFF00, 0x80000001],
       "ext": [0x7FFFFFFF, 0x80000000]}
IMM = {"izero": [0], "ipos": [5, 0x7FF], "ineg": [-1, -2048, -7]}
SH = {"sh0": [0], "shmid": [5, 17], "sh31": [31]}
REL = {"eq": (7, 7), "slt_ult": (1, 2), "slt_ugt": (M32, 1), "sgt_ult": (1, M32), "sgt_ugt": (2, 1)}
A, B, D = 5, 6, 7        # scratch registers used by templates


def _taken(op, a, b):
    from .isa import sx
    sa, sb = sx(a, 32), sx(b, 32)
    return {"beq": a == b, "bne": a != b, "blt": sa < sb, "bge": sa >= sb,
            "bltu": a < b, "bgeu": a >= b}[op]


def synth(bin_name, rng):
    """Return list of instruction words (no prologue / HALT) or None if no template."""
    t = bin_name.split(":")
    k = t[0]
    pick = lambda xs: rng.choice(xs)
    if k == "op":
        op = t[1]
        return synth_op(op, rng)
    if k == "rr":
        return li(A, pick(VAL[t[2]])) + li(B, pick(VAL[t[3]])) + [enc_r(t[1], D, A, B)]
    if k == "same":
        return li(A, pick(VAL["pos"] + VAL["neg"])) + [enc_r(t[1], D, A, A)]
    if k == "rdrs1":
        return li(A, pick(VAL["pos"])) + li(B, 3) + [enc_r(t[1], A, A, B)]
    if k == "ri":
        return li(A, pick(VAL[t[2]])) + [enc_i(t[1], D, A, pick(IMM[t[3]]))]
    if k == "sh":
        return li(A, pick(VAL[t[2]])) + [enc_i(t[1], D, A, pick(SH[t[3]]))]
    if k == "rd0":
        op = t[1]
        if op in R_OPS:
            return li(A, 5) + li(B, 3) + [enc_r(op, 0, A, B)]
        if op in I_ALU or op in I_SHIFT:
            return li(A, 5) + [enc_i(op, 0, A, 3)]
        if op in ("lui", "auipc"):
            return [enc_u(op, 0, 0x12345)]
        if op in LOADS:
            return [enc_i(op, 0, BASE_REG, 0)]
    if k == "brt" or k == "br":
        op = t[1]
        if k == "br":
            a, b = REL[t[2]]
        else:
            want = (t[2] == "T")
            a, b = next((x, y) for (x, y) in REL.values() if _taken(op, x, y) == want)
        return li(A, a) + li(B, b) + [enc_b(op, A, B, 8), enc_i("addi", D, 0, 1)]
    if k == "ld":
        op, off, msb = t[1], int(t[2][3:]), int(t[3][3:])
        n = {"lb": 1, "lbu": 1, "lh": 2, "lhu": 2, "lw": 4}[op]
        v = ({1: 0x80, 2: 0x8000, 4: 0x80000000}[n] if msb else {1: 0x7F, 2: 0x7FFF, 4: 0x7FFFFFFF}[n])
        word = (v << (off * 8)) & M32
        return li(A, word) + [enc_s("sw", A, BASE_REG, 64), enc_i(op, D, BASE_REG, 64 + off)]
    if k == "st":
        op, off = t[1], int(t[2][3:])
        return li(A, 0xA5C3B21F) + [enc_s(op, A, BASE_REG, 96 + off)]
    if k == "rawm":
        s, l = t[1], t[2]
        return (li(A, 0x80F17F81) + [enc_s("sw", A, BASE_REG, 128)] + li(B, 0x5AC3E1D7) +
                [enc_s(s, B, BASE_REG, 128), enc_i(l, D, BASE_REG, 128)])
    if k == "jal":
        return [enc_j(0 if t[1] == "rd0" else D, 8), enc_i("addi", A, 0, 1)]
    if k == "jalr":
        tr = 8 if t[1] == "rd_eq_rs1" else 9
        rd = 0 if t[1] == "rd0" else (tr if t[1] == "rd_eq_rs1" else D)
        return [enc_u("auipc", tr, 0), enc_i("addi", tr, tr, 12), enc_i("jalr", rd, tr, 0)]
    return None   # dep:* and anything else: no template


def synth_op(op, rng):
    if op in R_OPS:
        return li(A, 0x1234) + li(B, 3) + [enc_r(op, D, A, B)]
    if op in I_ALU:
        return li(A, 0x1234) + [enc_i(op, D, A, 5)]
    if op in I_SHIFT:
        return li(A, 0x1234) + [enc_i(op, D, A, 3)]
    if op in ("lui", "auipc"):
        return [enc_u(op, D, 0x12345)]
    if op == "jal":
        return [enc_j(D, 8), enc_i("addi", A, 0, 1)]
    if op == "jalr":
        return [enc_u("auipc", 9, 0), enc_i("addi", 9, 9, 12), enc_i("jalr", D, 9, 0)]
    if op in BRANCHES:
        return li(A, 1) + li(B, 2) + [enc_b(op, A, B, 8), enc_i("addi", D, 0, 1)]
    if op in LOADS:
        return [enc_i(op, D, BASE_REG, 0)]
    if op in STORES:
        return li(A, 0x11223344) + [enc_s(op, A, BASE_REG, 32)]
    return None


def directed_programs(holes, seed, per_prog=24):
    """Pack hole snippets into programs. Returns (programs, untemplated_holes)."""
    rng = random.Random(seed)
    snippets, missing = [], []
    for h in holes:
        s = synth(h, rng)
        (snippets if s else missing).append(s or h)
    progs = []
    for i in range(0, len(snippets), per_prog):
        body = []
        for s in snippets[i:i + per_prog]:
            body += s
        progs.append(li(BASE_REG, BASE_VAL) + body + [HALT])
    return progs, missing


def jalr_imm_program():
    """Stimulus-gap closer found by TBGrade: the random generator only emitted jalr with imm=0, so a
    wrong jalr target adder (rs1 - imm) survived. jal x1,4 makes x1 = pc+4; jalr then jumps over
    marker instructions that a correct core never executes. Includes rd != x0 and an odd imm (bit 0
    must be cleared)."""
    from .isa import enc_i, enc_j
    body = []
    for imm in (8, 12, 16, 24):
        body += [enc_j(1, 4), enc_i("jalr", 0, 1, imm)]
        body += [enc_i("addi", 5, 5, 1)] * ((imm - 4) // 4)
        body += [enc_i("addi", 6, 6, 1)]
    body += [enc_j(1, 4), enc_i("jalr", 2, 1, 9), enc_i("addi", 5, 5, 1), enc_i("addi", 6, 6, 1)]
    return li(BASE_REG, BASE_VAL) + body + [HALT]
