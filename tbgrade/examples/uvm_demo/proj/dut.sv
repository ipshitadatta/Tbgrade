module alu(input logic clk, input logic [7:0] a, b, output logic [7:0] y);
  always_ff @(posedge clk) begin
    if (a > b) y <= a - b;
    else y <= a + b;
  end
endmodule
