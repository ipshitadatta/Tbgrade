"""Spec-accurate RV32I reference model (golden). Stands in for Spike: same ISA semantics,
byte-addressable memory, retire trace. Memory geometry mirrors the SoC's 256-word slaves."""
from .isa import decode, M32, sx, HALT

NW = 256
DMEM_INIT = lambda i: (0xDEAD0000 + i) & M32   # axi4_slave resets word i to 0xDEAD0000+i


class Retire(object):
    __slots__ = ("pc", "insn", "rd", "val", "d", "a", "b", "taken", "addr", "word_before")

    def __init__(self):
        self.word_before = None


class ISS(object):
    def __init__(self, image):
        self.imem = list(image) + [0x13] * (NW - len(image))
        self.dmem = [DMEM_INIT(i) for i in range(NW)]
        self.x = [0] * 32
        self.pc = 0

    def _ld(self, addr, nbytes, signed):
        w = self.dmem[(addr >> 2) & (NW - 1)]
        sh = (addr & 3) * 8
        v = (w >> sh) & ((1 << (8 * nbytes)) - 1)
        return (sx(v, 8 * nbytes) & M32) if signed else v

    def _st(self, addr, nbytes, val):
        i = (addr >> 2) & (NW - 1)
        sh = (addr & 3) * 8
        mask = ((1 << (8 * nbytes)) - 1) << sh
        self.dmem[i] = (self.dmem[i] & ~mask & M32) | ((val << sh) & mask)

    def step(self):
        pc = self.pc
        insn = self.imem[(pc >> 2) & (NW - 1)]
        d = decode(insn)
        op = d["op"]
        r = Retire()
        r.pc, r.insn, r.d = pc, insn, d
        a = self.x[d["rs1"]]
        b = self.x[d["rs2"]]
        r.a, r.b, r.taken, r.addr = a, b, None, None
        imm = d["imm"] & M32
        nxt = (pc + 4) & M32
        res = None
        sa, sb = sx(a, 32), sx(b, 32)
        if op == "add": res = a + b
        elif op == "sub": res = a - b
        elif op == "sll": res = a << (b & 31)
        elif op == "slt": res = int(sa < sb)
        elif op == "sltu": res = int(a < b)
        elif op == "xor": res = a ^ b
        elif op == "srl": res = a >> (b & 31)
        elif op == "sra": res = sa >> (b & 31)
        elif op == "or": res = a | b
        elif op == "and": res = a & b
        elif op == "addi": res = a + imm
        elif op == "slti": res = int(sa < sx(imm, 32))
        elif op == "sltiu": res = int(a < imm)
        elif op == "xori": res = a ^ imm
        elif op == "ori": res = a | imm
        elif op == "andi": res = a & imm
        elif op == "slli": res = a << d["imm"]
        elif op == "srli": res = a >> d["imm"]
        elif op == "srai": res = sa >> d["imm"]
        elif op == "lui": res = d["imm"] << 12
        elif op == "auipc": res = pc + (d["imm"] << 12)
        elif op == "jal": res = pc + 4; nxt = (pc + d["imm"]) & M32
        elif op == "jalr": res = pc + 4; nxt = ((a + imm) & ~1) & M32
        elif op in ("beq", "bne", "blt", "bge", "bltu", "bgeu"):
            t = {"beq": a == b, "bne": a != b, "blt": sa < sb, "bge": sa >= sb,
                 "bltu": a < b, "bgeu": a >= b}[op]
            r.taken = bool(t)
            if t:
                nxt = (pc + d["imm"]) & M32
        elif op in ("lb", "lh", "lw", "lbu", "lhu"):
            addr = (a + imm) & M32
            r.addr = addr
            r.word_before = self.dmem[(addr >> 2) & (NW - 1)]
            n = {"lb": 1, "lbu": 1, "lh": 2, "lhu": 2, "lw": 4}[op]
            res = self._ld(addr, n, op in ("lb", "lh", "lw"))
        elif op in ("sb", "sh", "sw"):
            addr = (a + imm) & M32
            r.addr = addr
            self._st(addr, {"sb": 1, "sh": 2, "sw": 4}[op], b)
        else:
            raise ValueError("ISS: unsupported insn 0x%08x at pc 0x%x" % (insn, pc))
        writes = op not in ("beq", "bne", "blt", "bge", "bltu", "bgeu", "sb", "sh", "sw")
        if writes and d["rd"] != 0:
            self.x[d["rd"]] = res & M32
            r.rd, r.val = d["rd"], res & M32
        else:
            r.rd, r.val = 0, 0
        self.pc = nxt
        return r

    def run(self, max_steps=5000):
        """Run to the HALT self-loop. Returns (retire list including the HALT retire, halted?)."""
        out = []
        for _ in range(max_steps):
            r = self.step()
            out.append(r)
            if r.insn == HALT:
                return out, True
        return out, False
