// Plain RTL: the power-up value is a normal declaration initializer.
// Expected: PASS with init, FAIL without.
module decade_counter(input logic clk, input logic en);
  logic [3:0] cnt = 4'd0;

  always_ff @(posedge clk)
    if (en) cnt <= (cnt == 4'd9) ? 4'd0 : cnt + 4'd1;

  assert property (@(posedge clk) cnt <= 4'd9);
endmodule
