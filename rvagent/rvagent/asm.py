"""Tiny RV32I assembler for LLM-written test snippets. Supports registers xN, li/mv/nop pseudo-ops,
0x/decimal immediates, and numeric branch/jump offsets (no labels; offsets are in bytes)."""
import re
from .isa import (enc_r, enc_i, enc_s, enc_b, enc_u, enc_j, R_OPS, I_ALU, I_SHIFT, LOADS, STORES,
                  BRANCHES, NOP, HALT)
from .gen import li

_MEM = re.compile(r"^(-?\w+)\((x\d+)\)$")


def _reg(s):
    s = s.strip().lower()
    if not re.match(r"^x([0-9]|[12][0-9]|3[01])$", s):
        raise ValueError("bad register %r" % s)
    return int(s[1:])


def _imm(s):
    return int(s.strip(), 0)


def assemble_line(line):
    line = line.split("#")[0].split("//")[0].strip()
    if not line:
        return []
    op, _, rest = line.partition(" ")
    op = op.lower()
    a = [x.strip() for x in rest.split(",")] if rest.strip() else []
    if op == "nop":
        return [NOP]
    if op == "li":
        return li(_reg(a[0]), _imm(a[1]))
    if op == "mv":
        return [enc_i("addi", _reg(a[0]), _reg(a[1]), 0)]
    if op in R_OPS:
        return [enc_r(op, _reg(a[0]), _reg(a[1]), _reg(a[2]))]
    if op in I_ALU or op in I_SHIFT:
        return [enc_i(op, _reg(a[0]), _reg(a[1]), _imm(a[2]))]
    if op in LOADS:
        m = _MEM.match(a[1])
        return [enc_i(op, _reg(a[0]), _reg(m.group(2)), _imm(m.group(1)))]
    if op in STORES:
        m = _MEM.match(a[1])
        return [enc_s(op, _reg(a[0]), _reg(m.group(2)), _imm(m.group(1)))]
    if op in BRANCHES:
        return [enc_b(op, _reg(a[0]), _reg(a[1]), _imm(a[2]))]
    if op in ("lui", "auipc"):
        return [enc_u(op, _reg(a[0]), _imm(a[1]))]
    if op == "jal":
        return [enc_j(_reg(a[0]), _imm(a[1]))]
    if op == "jalr":
        if len(a) == 2:
            m = _MEM.match(a[1])
            return [enc_i("jalr", _reg(a[0]), _reg(m.group(2)), _imm(m.group(1)))]
        return [enc_i("jalr", _reg(a[0]), _reg(a[1]), _imm(a[2]))]
    raise ValueError("unknown mnemonic %r" % op)


def assemble(lines, with_prologue=True):
    """Assemble to a runnable program: sets x31 = data base, appends HALT. Raises ValueError."""
    from .gen import BASE_REG, BASE_VAL
    out = li(BASE_REG, BASE_VAL) if with_prologue else []
    for ln in lines:
        out += assemble_line(ln)
    return out + [HALT]
