"""Apply a patch (list of {file, old, new}) to a COPY of the RTL. Each `old` must match exactly once.
Used for verified fixes, reference fixes and bug injection alike."""
import os
import shutil


def apply_patch(src_dir, dst_dir, edits):
    if os.path.exists(dst_dir):
        shutil.rmtree(dst_dir)
    shutil.copytree(src_dir, dst_dir)
    for e in edits:
        p = os.path.join(dst_dir, e["file"])
        s = open(p).read()
        n = s.count(e["old"])
        if n != 1:
            raise ValueError("patch for %s: 'old' text matched %d times (need exactly 1): %r" % (
                e["file"], n, e["old"][:80]))
        open(p, "w").write(s.replace(e["old"], e["new"]))
    return dst_dir


# Hand-written reference fixes for the three real bugs (used to validate the pipeline; the LLM
# proposes its own patches in the same format).
REF_FIXES = {
    "srai_logical": [{
        "file": "riscv_core.sv",
        "old": """            3'b101: alu_result = (funct7[5]) ?
                    $signed(rs1_val) >>> imm_i[4:0] :
                    rs1_val >> imm_i[4:0];                     // SRLI/SRAI""",
        "new": """            3'b101: begin
              if (funct7[5]) alu_result = $signed(rs1_val) >>> imm_i[4:0];  // SRAI
              else           alu_result = rs1_val >> imm_i[4:0];            // SRLI
            end"""}],
    "subword_load_offset": [
        {"file": "riscv_core.sv",
         "old": "  logic [31:0] mem_rdata;\n",
         "new": "  logic [31:0] mem_rdata;\n  logic [31:0] ld_sh;\n  assign ld_sh = rdata_d >> {araddr_d[1:0], 3'b000};\n"},
        {"file": "riscv_core.sv",
         "old": """                3'b000: regs[rd] <= {{24{rdata_d[7]}},  rdata_d[7:0]};  // LB
                3'b001: regs[rd] <= {{16{rdata_d[15]}}, rdata_d[15:0]}; // LH
                3'b010: regs[rd] <= rdata_d;                             // LW
                3'b100: regs[rd] <= {24'h0, rdata_d[7:0]};              // LBU
                3'b101: regs[rd] <= {16'h0, rdata_d[15:0]};             // LHU""",
         "new": """                3'b000: regs[rd] <= {{24{ld_sh[7]}},  ld_sh[7:0]};   // LB
                3'b001: regs[rd] <= {{16{ld_sh[15]}}, ld_sh[15:0]};  // LH
                3'b010: regs[rd] <= rdata_d;                          // LW
                3'b100: regs[rd] <= {24'h0, ld_sh[7:0]};             // LBU
                3'b101: regs[rd] <= {16'h0, ld_sh[15:0]};            // LHU"""}],
    "subword_store_strobes": [{
        "file": "riscv_core.sv",
        "old": """              wdata_d      <= mem_wdata;
              wstrb_d      <= 4'hF;""",
        "new": """              case (funct3[1:0])
                2'b00:   begin wdata_d <= {4{mem_wdata[7:0]}};  wstrb_d <= 4'b0001 << mem_addr[1:0]; end
                2'b01:   begin wdata_d <= {2{mem_wdata[15:0]}}; wstrb_d <= 4'b0011 << {mem_addr[1], 1'b0}; end
                default: begin wdata_d <= mem_wdata;            wstrb_d <= 4'hF; end
              endcase"""}],
}


def all_ref_fixes():
    out = []
    for v in REF_FIXES.values():
        out += v
    return out
