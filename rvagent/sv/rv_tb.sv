// rv_tb.sv - retire-trace testbench for the RV32I SoC core (cosim vs reference ISS).
// Plusargs:  +prog=<hex file, one 32-bit word per line>  +trace=<out file>  +maxcyc=<n>
// Passive observer: samples hierarchical signals at posedge (pre-NBA values), never drives the DUT.
// Trace lines:  R <pc> <insn> <rd> <val>   one per retired instruction
//               X <i> <val>                data-memory word dump at end ; G <i> <val> register dump
//               E HALT | E TIMEOUT
module rv_tb;
  logic clk, rst_n;
  initial clk = 1'b0;
  always #5 clk = ~clk;

  soc_top dut (.clk(clk), .rst_n(rst_n), .pc_out(), .reg_out(), .instr_valid());

  localparam int NW = 256;
  logic [31:0] image [0:NW-1];
  string       prog_f, trace_f;
  int          fd, maxcyc, cyc, nret;
  bit          done;

  // pending write-back sample (register file updates one edge after retire)
  bit          pend;
  logic [31:0] p_pc, p_insn;
  logic [4:0]  p_rd;
  bit          p_wr;

  function automatic bit writes_rd(input logic [6:0] op);
    return (op == 7'b0110011) || (op == 7'b0010011) || (op == 7'b0110111) ||
           (op == 7'b0010111) || (op == 7'b1101111) || (op == 7'b1100111) ||
           (op == 7'b0000011);
  endfunction

  task automatic finish_run(input string why);
    $fdisplay(fd, "E %s", why);
    for (int i = 1; i < 32; i++) $fdisplay(fd, "G %0d %08x", i, dut.core.regs[i]);
    for (int i = 0; i < NW; i++) $fdisplay(fd, "X %0d %08x", i, dut.slave_d.regs[i]);
    $fclose(fd);
    done = 1'b1;
  endtask

  task automatic run_one();
    for (int i = 0; i < NW; i++) image[i] = 32'h0000_0013;
    $readmemh(prog_f, image);
    fd = $fopen(trace_f, "w");
    done = 1'b0; pend = 1'b0; cyc = 0; nret = 0;
    rst_n = 1'b0;
    repeat (4) @(posedge clk);
    @(negedge clk);
    rst_n = 1'b1;
    // program image goes into the instruction slave right as reset releases (before any fetch)
    for (int i = 0; i < NW; i++) dut.slave_i.regs[i] = image[i];
    wait (done);
    @(negedge clk);
  endtask

  string list_f;
  int    lfd, nfields;
  initial begin
    if (!$value$plusargs("maxcyc=%d", maxcyc)) maxcyc = 200000;
    rst_n = 1'b0; done = 1'b1; pend = 1'b0;
    if ($value$plusargs("list=%s", list_f)) begin
      // one program per line: "<prog.hex> <trace.txt>"; DUT is reset and reloaded for each
      lfd = $fopen(list_f, "r");
      nfields = $fscanf(lfd, "%s %s\n", prog_f, trace_f);
      while (nfields == 2) begin
        run_one();
        nfields = $fscanf(lfd, "%s %s\n", prog_f, trace_f);
      end
      $fclose(lfd);
    end else begin
      if (!$value$plusargs("prog=%s", prog_f))   prog_f  = "prog.hex";
      if (!$value$plusargs("trace=%s", trace_f)) trace_f = "trace.txt";
      run_one();
    end
    $finish;
  end

  always @(posedge clk) begin
    if (rst_n === 1'b1 && !done) begin
      cyc = cyc + 1;
      // 1) complete the previous retire with the value now visible in the register file
      if (pend) begin
        $fdisplay(fd, "R %08x %08x %0d %08x", p_pc, p_insn, p_wr ? p_rd : 5'd0,
                  p_wr ? dut.core.regs[p_rd] : 32'h0);
        pend = 1'b0;
        if (p_insn == 32'h0000_006f) begin finish_run("HALT"); end
      end
      // 2) detect a retirement at this edge
      if (!done) begin
        if (dut.core.fetch_st == 2'd3 &&
            dut.core.opcode != 7'b0000011 && dut.core.opcode != 7'b0100011) begin
          pend = 1'b1; p_pc = dut.core.pc; p_insn = dut.core.fetch_instr;
          p_rd = dut.core.rd; p_wr = writes_rd(dut.core.opcode) && (dut.core.rd != 5'd0);
          nret = nret + 1;
        end else if (dut.core.mem_st == 3'd3 && dut.core.bvalid_d) begin   // MEM_B : store done
          pend = 1'b1; p_pc = dut.core.pc; p_insn = dut.core.fetch_instr;
          p_rd = 5'd0; p_wr = 1'b0; nret = nret + 1;
        end else if (dut.core.mem_st == 3'd5 && dut.core.rvalid_d) begin   // MEM_R : load done
          pend = 1'b1; p_pc = dut.core.pc; p_insn = dut.core.fetch_instr;
          p_rd = dut.core.rd; p_wr = (dut.core.rd != 5'd0); nret = nret + 1;
        end
        if (cyc >= maxcyc) begin finish_run("TIMEOUT"); end
      end
    end
  end
endmodule
