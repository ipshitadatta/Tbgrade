"""RV32I encode/decode helpers. Pure stdlib, Python 3.6 safe."""

M32 = 0xFFFFFFFF


def sx(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


R_OPS = {  # name: (funct7, funct3)
    "add": (0x00, 0), "sub": (0x20, 0), "sll": (0x00, 1), "slt": (0x00, 2),
    "sltu": (0x00, 3), "xor": (0x00, 4), "srl": (0x00, 5), "sra": (0x20, 5),
    "or": (0x00, 6), "and": (0x00, 7),
}
I_ALU = {"addi": 0, "slti": 2, "sltiu": 3, "xori": 4, "ori": 6, "andi": 7}
I_SHIFT = {"slli": (0x00, 1), "srli": (0x00, 5), "srai": (0x20, 5)}
LOADS = {"lb": 0, "lh": 1, "lw": 2, "lbu": 4, "lhu": 5}
STORES = {"sb": 0, "sh": 1, "sw": 2}
BRANCHES = {"beq": 0, "bne": 1, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}

ALL_OPS = (list(R_OPS) + list(I_ALU) + list(I_SHIFT) + ["lui", "auipc", "jal", "jalr"] +
           list(BRANCHES) + list(LOADS) + list(STORES))


def enc_r(op, rd, rs1, rs2):
    f7, f3 = R_OPS[op]
    return ((f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | 0x33) & M32


def enc_i(op, rd, rs1, imm):
    if op in I_SHIFT:
        f7, f3 = I_SHIFT[op]
        return ((f7 << 25) | ((imm & 31) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | 0x13) & M32
    if op in I_ALU:
        return (((imm & 0xFFF) << 20) | (rs1 << 15) | (I_ALU[op] << 12) | (rd << 7) | 0x13) & M32
    if op in LOADS:
        return (((imm & 0xFFF) << 20) | (rs1 << 15) | (LOADS[op] << 12) | (rd << 7) | 0x03) & M32
    if op == "jalr":
        return (((imm & 0xFFF) << 20) | (rs1 << 15) | (0 << 12) | (rd << 7) | 0x67) & M32
    raise ValueError(op)


def enc_s(op, rs2, rs1, imm):
    imm &= 0xFFF
    return (((imm >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (STORES[op] << 12) |
            ((imm & 31) << 7) | 0x23) & M32


def enc_b(op, rs1, rs2, imm):
    imm &= 0x1FFF
    return ((((imm >> 12) & 1) << 31) | (((imm >> 5) & 0x3F) << 25) | (rs2 << 20) | (rs1 << 15) |
            (BRANCHES[op] << 12) | (((imm >> 1) & 0xF) << 8) | (((imm >> 11) & 1) << 7) | 0x63) & M32


def enc_u(op, rd, imm20):
    return (((imm20 & 0xFFFFF) << 12) | (rd << 7) | (0x37 if op == "lui" else 0x17)) & M32


def enc_j(rd, imm):
    imm &= 0x1FFFFF
    return ((((imm >> 20) & 1) << 31) | (((imm >> 1) & 0x3FF) << 21) | (((imm >> 11) & 1) << 20) |
            (((imm >> 12) & 0xFF) << 12) | (rd << 7) | 0x6F) & M32


HALT = enc_j(0, 0)  # jal x0, 0  : self-loop, marks end of program
NOP = enc_i("addi", 0, 0, 0)


def decode(w):
    """Return dict(op, rd, rs1, rs2, imm) or op=None for non-RV32I-user encodings."""
    opc = w & 0x7F
    rd = (w >> 7) & 31
    f3 = (w >> 12) & 7
    rs1 = (w >> 15) & 31
    rs2 = (w >> 20) & 31
    f7 = (w >> 25) & 0x7F
    d = {"op": None, "rd": rd, "rs1": rs1, "rs2": rs2, "imm": 0, "f3": f3}
    imm_i = sx(w >> 20, 12)
    if opc == 0x33:
        for n, (a, b) in R_OPS.items():
            if a == f7 and b == f3:
                d["op"] = n
    elif opc == 0x13:
        if f3 in (1, 5):
            for n, (a, b) in I_SHIFT.items():
                if a == f7 and b == f3:
                    d["op"] = n
                    d["imm"] = rs2
        else:
            for n, b in I_ALU.items():
                if b == f3:
                    d["op"] = n
                    d["imm"] = imm_i
    elif opc == 0x03:
        for n, b in LOADS.items():
            if b == f3:
                d["op"] = n
                d["imm"] = imm_i
    elif opc == 0x23:
        for n, b in STORES.items():
            if b == f3:
                d["op"] = n
                d["imm"] = sx(((w >> 25) << 5) | ((w >> 7) & 31), 12)
    elif opc == 0x63:
        for n, b in BRANCHES.items():
            if b == f3:
                d["op"] = n
                d["imm"] = sx((((w >> 31) & 1) << 12) | (((w >> 7) & 1) << 11) |
                              (((w >> 25) & 0x3F) << 5) | (((w >> 8) & 0xF) << 1), 13)
    elif opc == 0x37:
        d["op"] = "lui"
        d["imm"] = (w >> 12) & 0xFFFFF
    elif opc == 0x17:
        d["op"] = "auipc"
        d["imm"] = (w >> 12) & 0xFFFFF
    elif opc == 0x6F:
        d["op"] = "jal"
        d["imm"] = sx((((w >> 31) & 1) << 20) | (((w >> 12) & 0xFF) << 12) |
                      (((w >> 20) & 1) << 11) | (((w >> 21) & 0x3FF) << 1), 21)
    elif opc == 0x67 and f3 == 0:
        d["op"] = "jalr"
        d["imm"] = imm_i
    return d


def disasm(w):
    d = decode(w)
    op = d["op"]
    if op is None:
        return ".word 0x%08x" % w
    if op in R_OPS:
        return "%s x%d, x%d, x%d" % (op, d["rd"], d["rs1"], d["rs2"])
    if op in I_ALU or op in I_SHIFT or op == "jalr":
        return "%s x%d, x%d, %d" % (op, d["rd"], d["rs1"], d["imm"])
    if op in LOADS:
        return "%s x%d, %d(x%d)" % (op, d["rd"], d["imm"], d["rs1"])
    if op in STORES:
        return "%s x%d, %d(x%d)" % (op, d["rs2"], d["imm"], d["rs1"])
    if op in BRANCHES:
        return "%s x%d, x%d, %+d" % (op, d["rs1"], d["rs2"], d["imm"])
    if op in ("lui", "auipc"):
        return "%s x%d, 0x%x" % (op, d["rd"], d["imm"])
    return "jal x%d, %+d" % (d["rd"], d["imm"])
