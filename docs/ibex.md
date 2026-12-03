# Ibex fetch FIFO case study

This case study checks a real third-party RTL block with `coldstart`. The
block is `ibex_fetch_fifo` from [Ibex](https://github.com/lowRISC/ibex), the
RISC-V core maintained by lowRISC.

## Pinned source

| Item | Value |
|---|---|
| Release | v2.1.0 |
| Commit | `38c070939183cc10940b66c8e9e04eeca6b65470` |
| Tarball SHA-256 | `0133b85df0a997c339e79302e1ab5ef27439434a20a5ee58f96c9adcd57e5cc7` |

The source is not vendored. Fetch it into the gitignored `.tools` directory:

```sh
python tools/fetch_ibex.py
```

The script verifies the checksum before extracting.

## What is checked

The FIFO accepts instruction words and stores them in order. Its `valid_q`
vector marks which storage entries are occupied. Because entries are filled
from index 0, `valid_q` must always be a contiguous prefix: `000`, `001`,
`011`, or `111` for the default depth of three.

The property is written as a bound checker:

```systemverilog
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
```

The checker is bound instead of using the FIFO's own assertions. Those
assertions are environment assumptions for simulation, and they are removed
by `-DSYNTHESIS`.

## Compile settings

The manifest sets two options:

```json
"defines": ["SYNTHESIS"],
"rewrite": ["async-resets-as-sync"]
```

`SYNTHESIS` removes simulation-only hierarchical references and coverage
macros. The reset rewrite is needed because `circt-bmc` rejects
`reset async`. Treating the reset as synchronous is exact for the cycle after
each clock edge, which is the model the bounded check explores. It is still an
approximation, and the tool prints a note for every run that uses it.

No init mode uses `strip` with `modules: ["ibex_fetch_fifo"]`. During the init
run, registers without a preset get `preset 0`, which models the usual FPGA
power-up value. During the no-init run, all presets in the FIFO are removed,
so every storage element starts in an arbitrary state.

## Run it

From the repository root:

```sh
python tools/fetch_ibex.py

python -m coldstart check \
  --manifest case_studies/ibex/cases.json \
  --show-cex
```

If CIRCT is not on `PATH`, add `--circt-bin` and `--z3-lib`:

```sh
python -m coldstart check \
  --manifest case_studies/ibex/cases.json \
  --circt-bin /path/to/circt/bin \
  --z3-lib /path/to/libz3.so \
  --show-cex
```

## Result

```text
design           class           init  no-init  flip  expected   status
---------------  --------------  ----  -------  ----  ---------  ------
ibex_fetch_fifo  third-party IP  PASS  FAIL     yes   PASS/FAIL  ok
```

The no-init counterexample starts at cycle 0:

```text
counterexample for ibex_fetch_fifo:
cycle 0:
  rst_ni = 0x1
  clear_i = 0x0
  in_valid_i = 0x0
  in_addr_i = 0x0
  in_rdata_i = 0x0
  in_err_i = 0x0
  out_ready_i = 0x0
  reg_0_state = 0x0
  instr_addr_q_state = 0x0
  valid_q_state = 0x6
  ...
Assertion can be violated!
```

`valid_q = 3'b110` has a hole: entry 0 is empty while entries 1 and 2 claim
to be occupied. The FIFO would report a stale entry as the oldest one.

The init run reaches the bound with no violation. This is a bounded result at
bound 3, not a proof that the FIFO is correct for all time.

## Why this case is useful

The FIFO was not written for `coldstart`. It has an asynchronous reset and
uses a packed two-dimensional array for storage. The case shows that the strip
mode and the reset rewrite can handle a real block without editing its source.

Larger Ibex blocks are not covered yet. `ibex_controller` additionally hits
CIRCT lowering limits around `hw.aggregate_constant`, `hw.bitcast`, and
`hw.struct_create`. Those are tool limitations, not limitations in the
coldstart idea, and would need a generic aggregate lowering step before the
controller could be checked.
