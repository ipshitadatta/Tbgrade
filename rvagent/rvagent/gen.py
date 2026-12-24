"""Constrained-random RV32I program generator. Programs always terminate: only forward
branches/jumps, end with HALT (jal x0,0). Pure stdlib, Python 3.6 safe."""
import random
from .isa import (enc_r, enc_i, enc_s, enc_b, enc_u, enc_j, R_OPS, I_ALU, I_SHIFT, LOADS,
                  STORES, BRANCHES, HALT, M32)

BASE_REG = 31          # data pointer, never overwritten by the random body
BASE_VAL = 0x200       # word 128 of the 256-word data slave
CORNERS = [0, 1, M32, 0x7FFFFFFF, 0x80000000, 0x55555555, 0xAAAAAAAA, 0x0000FFFF,
           0xFFFF0000, 0x000000FF, 0x80, 0x8000, 31, 0x12345678, 0xFFFFFF80, 0xFFFF8000]

DEFAULT_W = {"r": 22, "i": 14, "sh": 8, "lui": 3, "auipc": 3, "br": 12, "jal": 3, "jalr": 3,
             "ld": 16, "st": 16}


def li(rd, val):
    """Load 32-bit immediate: lui + addi (with the usual +0x800 rounding)."""
    val &= M32
    lo = val & 0xFFF
    if lo >= 0x800:
        lo -= 0x1000
    hi = ((val - lo) >> 12) & 0xFFFFF
    out = [enc_u("lui", rd, hi)]
    if lo:
        out.append(enc_i("addi", rd, rd, lo))
    return out


def prologue(rng, pool):
    p = li(BASE_REG, BASE_VAL)
    for r in pool:
        p += li(r, rng.choice(CORNERS) if rng.random() < 0.7 else rng.getrandbits(32))
    return p


class Gen(object):
    def __init__(self, seed, length=60, weights=None, pool_size=8):
        self.rng = random.Random(seed)
        self.length = length
        self.w = dict(DEFAULT_W)
        if weights:
            self.w.update(weights)
        self.pool = list(range(1, 1 + max(2, min(pool_size, 15))))

    def _reg(self):
        return self.rng.choice(self.pool)

    def _rd(self):
        return 0 if self.rng.random() < 0.06 else self._reg()

    def _imm12(self):
        c = self.rng.random()
        if c < 0.25:
            return self.rng.choice([0, 1, -1, 2047, -2048, 0x7FF, -0x800])
        return self.rng.randrange(-2048, 2048)

    def _alu(self):
        rng = self.rng
        k = rng.random()
        if k < 0.5:
            return enc_r(rng.choice(list(R_OPS)), self._rd(), self._reg(), self._reg())
        if k < 0.8:
            return enc_i(rng.choice(list(I_ALU)), self._rd(), self._reg(), self._imm12())
        return enc_i(rng.choice(list(I_SHIFT)), self._rd(), self._reg(),
                     rng.choice([0, 1, 31, rng.randrange(32)]))

    def _mem_off(self, align):
        return self.rng.randrange(-256, 508 // align) * align if align else 0

    def body(self):
        rng, w = self.rng, self.w
        keys = list(w)
        wts = [w[k] for k in keys]
        out = []
        while len(out) < self.length:
            c = rng.choices(keys, wts)[0] if hasattr(rng, "choices") else \
                keys[_wchoice(rng, wts)]
            if c == "r":
                out.append(enc_r(rng.choice(list(R_OPS)), self._rd(), self._reg(), self._reg()))
            elif c == "i":
                out.append(enc_i(rng.choice(list(I_ALU)), self._rd(), self._reg(), self._imm12()))
            elif c == "sh":
                out.append(enc_i(rng.choice(list(I_SHIFT)), self._rd(), self._reg(),
                                 rng.choice([0, 1, 31, rng.randrange(32)])))
            elif c == "lui":
                out.append(enc_u("lui", self._rd(), rng.getrandbits(20)))
            elif c == "auipc":
                out.append(enc_u("auipc", self._rd(), rng.getrandbits(20)))
            elif c == "br":
                k = rng.choice([1, 2])
                out.append(enc_b(rng.choice(list(BRANCHES)), self._reg(), self._reg(), 4 * (k + 1)))
                out += [self._alu() for _ in range(k)]
            elif c == "jal":
                out.append(enc_j(self._rd(), 8))
                out.append(self._alu())
            elif c == "jalr":
                t = 20
                out.append(enc_u("auipc", t, 0))
                out.append(enc_i("addi", t, t, 16))
                out.append(enc_i("jalr", self._rd(), t, 0))
                out.append(self._alu())
            elif c == "ld":
                op = rng.choice(list(LOADS))
                al = {"lb": 1, "lbu": 1, "lh": 2, "lhu": 2, "lw": 4}[op]
                out.append(enc_i(op, self._rd(), BASE_REG, self._mem_off(al)))
            elif c == "st":
                op = rng.choice(list(STORES))
                al = {"sb": 1, "sh": 2, "sw": 4}[op]
                out.append(enc_s(op, self._reg(), BASE_REG, self._mem_off(al)))
        return out

    def program(self):
        return prologue(self.rng, self.pool) + self.body() + [HALT]


def _wchoice(rng, wts):
    t = rng.random() * sum(wts)
    for i, x in enumerate(wts):
        t -= x
        if t <= 0:
            return i
    return len(wts) - 1


def write_hex(path, words):
    with open(path, "w") as f:
        for w in words:
            f.write("%08x\n" % w)
