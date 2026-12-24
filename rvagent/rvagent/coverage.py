"""ISA-level functional coverage computed from the reference-model retire stream.
Bins are named strings so an agent can read the holes. NOTE: this is a model-level coverage
space (operand corners, hazards, memory alignment), not RTL code coverage."""
from .isa import R_OPS, I_ALU, I_SHIFT, LOADS, STORES, BRANCHES, ALL_OPS, sx, M32

VCLS = ["zero", "pos", "neg", "ext"]          # ext = 0x7fffffff / 0x80000000
SHCLS = ["sh0", "shmid", "sh31"]
ICLS = ["izero", "ipos", "ineg"]
BREL = ["eq", "slt_ult", "slt_ugt", "sgt_ult", "sgt_ugt"]
LOADSZ = {"lb": 1, "lbu": 1, "lh": 2, "lhu": 2, "lw": 4}
STSZ = {"sb": 1, "sh": 2, "sw": 4}


def vcls(v):
    v &= M32
    if v == 0:
        return "zero"
    if v in (0x7FFFFFFF, 0x80000000):
        return "ext"
    return "neg" if v >> 31 else "pos"


def brel(a, b):
    if a == b:
        return "eq"
    s = "slt" if sx(a, 32) < sx(b, 32) else "sgt"
    u = "ult" if a < b else "ugt"
    return "%s_%s" % (s, u)


def universe():
    u = set()
    for op in ALL_OPS:
        u.add("op:%s" % op)
    for op in R_OPS:
        for a in VCLS:
            for b in VCLS:
                u.add("rr:%s:%s:%s" % (op, a, b))
        u.add("same:%s" % op)
        u.add("rdrs1:%s" % op)
    for op in I_ALU:
        for a in VCLS:
            for i in ICLS:
                u.add("ri:%s:%s:%s" % (op, a, i))
    for op in I_SHIFT:
        for a in VCLS:
            for s in SHCLS:
                u.add("sh:%s:%s:%s" % (op, a, s))
    for op in list(R_OPS) + list(I_ALU) + list(I_SHIFT) + ["lui", "auipc"] + list(LOADS):
        u.add("rd0:%s" % op)
    for op in BRANCHES:
        u.add("brt:%s:T" % op)
        u.add("brt:%s:N" % op)
        for r in BREL:
            u.add("br:%s:%s" % (op, r))
    for op, n in LOADSZ.items():
        for off in range(0, 4, n):
            for m in ("msb0", "msb1"):
                u.add("ld:%s:off%d:%s" % (op, off, m))
    for op, n in STSZ.items():
        for off in range(0, 4, n):
            u.add("st:%s:off%d" % (op, off))
    for s in STORES:
        for l in LOADS:
            u.add("rawm:%s:%s" % (s, l))
    for k in ("jal:rd0", "jal:rdnz", "jalr:rd0", "jalr:rdnz", "jalr:rd_eq_rs1"):
        u.add(k)
    for p in ("alu", "load", "link", "upper"):
        for c in ("alu", "loadbase", "storedata", "storebase", "branch", "jalr"):
            u.add("dep:%s:%s" % (p, c))
    return u


def _cls_of(op):
    if op in R_OPS or op in I_ALU or op in I_SHIFT:
        return "alu"
    if op in LOADS:
        return "load"
    if op in ("jal", "jalr"):
        return "link"
    if op in ("lui", "auipc"):
        return "upper"
    return None


class Coverage(object):
    def __init__(self):
        self.U = universe()
        self.hit = set()

    def sample(self, retires):
        h = self.hit
        prev = None
        stores = {}   # word index -> store op (most recent)
        for r in retires:
            d = r.d
            op = d["op"]
            if op is None:
                continue
            h.add("op:%s" % op)
            rd, rs1, rs2 = d["rd"], d["rs1"], d["rs2"]
            if op in R_OPS:
                h.add("rr:%s:%s:%s" % (op, vcls(r.a), vcls(r.b)))
                if rs1 == rs2:
                    h.add("same:%s" % op)
                if rd == rs1 and rd != 0:
                    h.add("rdrs1:%s" % op)
            elif op in I_ALU:
                i = d["imm"]
                h.add("ri:%s:%s:%s" % (op, vcls(r.a), "izero" if i == 0 else ("ineg" if i < 0 else "ipos")))
            elif op in I_SHIFT:
                s = d["imm"]
                h.add("sh:%s:%s:%s" % (op, vcls(r.a), "sh0" if s == 0 else ("sh31" if s == 31 else "shmid")))
            if rd == 0 and ("rd0:%s" % op) in self.U:
                h.add("rd0:%s" % op)
            if op in BRANCHES:
                h.add("brt:%s:%s" % (op, "T" if r.taken else "N"))
                h.add("br:%s:%s" % (op, brel(r.a, r.b)))
            elif op in LOADS:
                n = LOADSZ[op]
                off = r.addr & 3
                v = (r.word_before >> (off * 8)) & ((1 << (8 * n)) - 1)
                h.add("ld:%s:off%d:msb%d" % (op, off, (v >> (8 * n - 1)) & 1))
                st = stores.get((r.addr >> 2) & 255)
                if st:
                    h.add("rawm:%s:%s" % (st, op))
            elif op in STORES:
                h.add("st:%s:off%d" % (op, r.addr & 3))
                stores[(r.addr >> 2) & 255] = op
            elif op == "jal":
                h.add("jal:rd0" if rd == 0 else "jal:rdnz")
            elif op == "jalr":
                h.add("jalr:rd0" if rd == 0 else "jalr:rdnz")
                if rd == rs1 and rd != 0:
                    h.add("jalr:rd_eq_rs1")
            # back-to-back RAW dependency
            if prev is not None:
                pc_ = _cls_of(prev.d["op"])
                if pc_ and prev.d["rd"] != 0:
                    pr = prev.d["rd"]
                    cur = None
                    if op in R_OPS or op in I_ALU or op in I_SHIFT:
                        cur = "alu" if pr in (rs1, rs2 if op in R_OPS else -1) else None
                    elif op in LOADS and pr == rs1:
                        cur = "loadbase"
                    elif op in STORES:
                        cur = "storebase" if pr == rs1 else ("storedata" if pr == rs2 else None)
                    elif op in BRANCHES and pr in (rs1, rs2):
                        cur = "branch"
                    elif op == "jalr" and pr == rs1:
                        cur = "jalr"
                    if cur:
                        h.add("dep:%s:%s" % (pc_, cur))
            prev = r

    def pct(self):
        return 100.0 * len(self.hit & self.U) / len(self.U)

    def holes(self):
        return sorted(self.U - self.hit)
