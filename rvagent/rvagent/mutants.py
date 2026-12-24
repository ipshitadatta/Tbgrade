"""Hidden-bug mutants applied to the FIXED core (so the baseline passes). Some trigger on common
operands, some only on rare corners, and one needs a hypothesis about odd jump targets."""
M = {}


def _m(name, desc, old, new, hard):
    M[name] = {"desc": desc, "hard": hard, "edits": [{"file": "riscv_core.sv", "old": old, "new": new}]}


_m("bge_unsigned", "BGE compares unsigned",
   "3'b101: branch_taken = ($signed(rs1_val) >= $signed(rs2_val)); // BGE",
   "3'b101: branch_taken = (rs1_val >= rs2_val); // BGE", False)
_m("blt_le", "BLT also taken when operands equal",
   "3'b100: branch_taken = ($signed(rs1_val) < $signed(rs2_val)); // BLT",
   "3'b100: branch_taken = ($signed(rs1_val) <= $signed(rs2_val)); // BLT", False)
_m("bgeu_gt", "BGEU not taken when operands equal",
   "3'b111: branch_taken = (rs1_val >= rs2_val);        // BGEU",
   "3'b111: branch_taken = (rs1_val > rs2_val);        // BGEU", False)
_m("sll_4bit", "SLL uses only 4 shamt bits",
   "alu_result = rs1_val << rs2_val[4:0]; // SLL", "alu_result = rs1_val << rs2_val[3:0]; // SLL", False)
_m("sltiu_signed", "SLTIU compares signed",
   "3'b011: alu_result = (rs1_val < imm_i) ? 32'h1 : 32'h0; // SLTIU",
   "3'b011: alu_result = ($signed(rs1_val) < $signed(imm_i)) ? 32'h1 : 32'h0; // SLTIU", False)
_m("lbu_signext", "LBU sign-extends",
   "3'b100: regs[rd] <= {24'h0, ld_sh[7:0]};             // LBU",
   "3'b100: regs[rd] <= {{24{ld_sh[7]}}, ld_sh[7:0]};   // LBU", False)
_m("sra_shamt31", "SRA by 31 is logical",
   "alu_result = $signed(rs1_val) >>> rs2_val[4:0]; // SRA",
   "alu_result = (rs2_val[4:0] == 5'd31) ? (rs1_val >> 31) : ($signed(rs1_val) >>> rs2_val[4:0]); // SRA", True)
_m("slt_min_int", "SLT wrong when rs1 == 0x80000000",
   "10'b0000000_010: alu_result = ($signed(rs1_val) < $signed(rs2_val)) ? 32'h1 : 32'h0; // SLT",
   "10'b0000000_010: alu_result = (rs1_val == 32'h8000_0000) ? 32'h0 : (($signed(rs1_val) < $signed(rs2_val)) ? 32'h1 : 32'h0); // SLT", True)
_m("addi_ovf", "ADDI wrong for 0x7fffffff + 1",
   "3'b000: alu_result = rs1_val + imm_i;              // ADDI",
   "3'b000: alu_result = (rs1_val == 32'h7fff_ffff && imm_i == 32'd1) ? 32'h0 : rs1_val + imm_i;  // ADDI", True)
_m("sub_zero_one", "SUB wrong for 0 - 1",
   "10'b0100000_000: alu_result = rs1_val - rs2_val;   // SUB",
   "10'b0100000_000: alu_result = (rs1_val == 32'h0 && rs2_val == 32'h1) ? 32'h0 : rs1_val - rs2_val;   // SUB", True)
_m("srli_by0", "SRLI by 0 returns 0",
   "else           alu_result = rs1_val >> imm_i[4:0];            // SRLI",
   "else           alu_result = (imm_i[4:0] == 5'd0) ? 32'h0 : (rs1_val >> imm_i[4:0]);  // SRLI", True)
_m("lui_msb", "LUI 0x80000 yields 0",
   "7'b0110111: alu_result = imm_u;",
   "7'b0110111: alu_result = (imm_u == 32'h8000_0000) ? 32'h0 : imm_u;", True)
_m("lh_8000", "LH of 0x8000 not sign-extended",
   "3'b001: regs[rd] <= {{16{ld_sh[15]}}, ld_sh[15:0]};  // LH",
   "3'b001: regs[rd] <= (ld_sh[15:0] == 16'h8000) ? {16'h0, ld_sh[15:0]} : {{16{ld_sh[15]}}, ld_sh[15:0]};  // LH", True)
_m("sb_off3_lane", "SB at byte offset 3 hits wrong lane",
   "wstrb_d <= 4'b0001 << mem_addr[1:0]; end",
   "wstrb_d <= 4'b0001 << ((mem_addr[1:0] == 2'd3) ? 2'd2 : mem_addr[1:0]); end", True)
_m("jalr_bit0", "JALR does not clear target bit 0 (needs odd rs1+imm; no template)",
   "branch_target = (rs1_val + imm_i) & ~32'h1; end",
   "branch_target = (rs1_val + imm_i); end", True)
