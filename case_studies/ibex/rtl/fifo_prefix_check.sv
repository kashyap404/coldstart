// Checker for the Ibex instruction fetch FIFO.
//
// The FIFO stores entries in order and exposes the oldest entry first. That
// makes valid_q a contiguous prefix: zero or more ones starting at bit 0.
// Power-up state that is not zero can break that prefix, which makes the FIFO
// hand out stale or skipped entries.
//
// The checker is bound into ibex_fetch_fifo instead of using the design's own
// assertions, because those are environment assumptions for simulation.
module fifo_prefix_check(
  input logic clk_i,
  input logic rst_ni,
  input logic [2:0] valid_q
);
  assert property (@(posedge clk_i) !rst_ni ||
    valid_q == 3'b000 || valid_q == 3'b001 ||
    valid_q == 3'b011 || valid_q == 3'b111);
endmodule

bind ibex_fetch_fifo fifo_prefix_check u_prefix_check(
  .clk_i(clk_i),
  .rst_ni(rst_ni),
  .valid_q(valid_q)
);
