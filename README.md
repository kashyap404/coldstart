# coldstart

Find FPGA designs that only work because the hardware powers up in a known
state.

`coldstart` runs CIRCT bounded model checking on the same RTL twice. One run
models the power-up values (normally zero). The other run lets every design
register start in any state. If a property passes in the first run and fails in
the second, the design depends on state it never sets itself.

The check stops at CIRCT's HW/Comb/Seq IR. It does not synthesize the design,
does not need a gate netlist, and does not require vendor tools.

## Why this matters

FPGA registers power up to a defined value, usually zero. A simulation that
starts from that value can pass for years while the design is still fragile:
change the reset, add a clock domain, or move to a different device and the
assumption no longer holds. CIRCT's formal backend can start registers in an
arbitrary state, which exposes those assumptions quickly.

The result is a counterexample at a concrete cycle, not a warning buried in a
lint report.

## Install

Requirements:

- Python 3.9 or newer
- `circt-verilog` and `circt-bmc` from CIRCT
- The Z3 shared library

Run from a checkout with no installation:

```sh
python -m coldstart check
```

Or install the command line entry point:

```sh
pip install .
coldstart check
```

CIRCT can be found through `--circt-bin`, `CIRCT_BIN`, `.tools/circt/bin`, or
`PATH`. Z3 can be found through `--z3-lib`, `Z3_LIB`, Homebrew, or the usual
system library paths. If something is missing, run:

```sh
coldstart doctor
```

The repository is tested with CIRCT `firtool-1.164.0`.

## Quick start

```sh
coldstart list
coldstart check
coldstart check --case pipe5 --show-cex
coldstart check --json build/report.json
coldstart check --jobs 4
```

`check` exits 0 when every design matches its manifest, 1 on a mismatch or
error, and 2 on a usage or toolchain problem. `--fail-on-flip` additionally
turns any init to no-init verdict change into a failure, which is useful as a
CI gate for new RTL.

## How it works

For each design, `coldstart`:

1. Compiles the RTL to HW IR with `circt-verilog --ir-hw`.
2. Produces an init IR and a no-init IR.
3. Runs `circt-bmc` on both with the same bound.
4. Compares the verdicts with the manifest's expected pair.

There are two ways to produce the no-init IR.

### Define mode

The design is compiled twice. The second compile adds a preprocessor define,
which is useful for RTL written for `coldstart`:

```systemverilog
`include "fpga_init.svh"
logic [3:0] cnt `INIT(4'd0);
```

`INIT(v)` expands to `= v` by default and to nothing under `-DNO_INIT`.

### Strip mode

The design is compiled once. `coldstart` then edits the HW IR directly:
registers without a preset get `preset 0` for the init run, and all preset
values in the selected modules are removed for the no-init run. This works on
RTL that was not written for `coldstart`, including third-party cores.

```json
"noinit": { "mode": "strip", "modules": ["ibex_fetch_fifo"] }
```

Use `exclude` instead of `modules` to protect checker state while stripping
everything else. Strip mode refuses designs that use `hw.initial`, and it
reports when no presets were found.

### Explicit rewrites

Some IR constructs cannot be lowered by `circt-bmc` yet. Rewrites are opt-in
per manifest and are always reported, so an approximation is never silent:

```json
"rewrite": ["async-resets-as-sync"]
```

`async-resets-as-sync` changes `reset async` to `reset sync` on `seq.firreg`.
This is exact for the cycle after each clock edge, which is what the bounded
check explores, but it is not a general asynchronous reset proof.

## Manifest

Cases live in a JSON manifest, `cases.json` by default. A case names its files,
top module, expected verdicts, and optional fixed variant:

```json
{
  "schema": "coldstart.cases.v2",
  "bound": 12,
  "timeout": 120,
  "include": ["rtl"],
  "noinit": { "mode": "define", "define": "NO_INIT" },
  "cases": [
    {
      "name": "pipe5",
      "file": "rtl/cases/pipe5.sv",
      "class": "structural",
      "property": "output valid implies the pipeline was fed",
      "expect": { "init": "PASS", "noinit": "FAIL" },
      "fixed": {
        "name": "pipe5_fixed",
        "files": ["rtl/por_reset.sv", "rtl/fixed/pipe5.sv"],
        "expect": { "init": "PASS", "noinit": "PASS" }
      }
    }
  ]
}
```

Per-case keys include `top`, `bound`, `timeout`, `include`, `defines`,
`rewrite`, `note`, and `noinit`. The fixed variant inherits the property,
includes, defines, rewrites, and no-init mode, and may override any of them.

Run `coldstart list --manifest path/to/cases.json` to see how the manifest was
parsed.

## Results

The bundled suite has seven designs and six fixed variants. With bound 12:

| Design | Class | Property | Init | No-init | Fixed |
|---|---|---|---|---|---|
| `pipe5` | structural | output valid implies the pipeline was fed | PASS | FAIL | PASS |
| `decade_counter` | unrecoverable | `cnt <= 9` | PASS | FAIL | PASS |
| `ring_fsm` | unrecoverable | state is exactly one-hot | PASS | FAIL | PASS |
| `fifo_count` | redundant state | `count == wr_ptr - rd_ptr` | PASS | FAIL | PASS |
| `gray_counter` | redundant state | `gray == enc(bin)` | PASS | FAIL | PASS |
| `grant_arbiter` | transient | grants are never both asserted | PASS | FAIL | PASS |
| `robust_counter` | control | `safe <= 9` | PASS | PASS | - |

`decade_counter` uses strip mode on plain RTL. The others use define mode.

## Ibex case study

`case_studies/ibex` checks the instruction fetch FIFO from
[Ibex](https://github.com/lowRISC/ibex) v2.1.0, pinned at commit
`38c070939183cc10940b66c8e9e04eeca6b65470`. The FIFO is a real third-party
block with no `coldstart` annotations.

The invariant is that `valid_q` is a contiguous prefix from bit 0: the FIFO
cannot have a hole or start midway through its storage. The property passes
when every register powers up at zero. With arbitrary register state it fails
at cycle 0 with `valid_q = 3'b110`.

```sh
python tools/fetch_ibex.py
python -m coldstart check --manifest case_studies/ibex/cases.json
```

The design is compiled with `-DSYNTHESIS` to remove simulation-only
hierarchical references. The checker is bound into `ibex_fetch_fifo` because
the FIFO's own assertions describe its environment rather than the invariant
above. One asynchronous reset is treated as synchronous and the report says so.

See [docs/ibex.md](docs/ibex.md) for the exact commands and the
counterexample.

## JSON report

`--json PATH` writes a stable report with schema `coldstart.report.v1`:

- tool and manifest versions
- CIRCT and Z3 versions
- per-design expected and observed verdicts
- `match` and `flip` flags
- defines, rewrites, preset counts, IR paths, and log tails
- summary counts

Use it to gate CI or to feed a dashboard without parsing the table.

## Limits

- **Bounded, not proven.** A pass means no violation up to the bound. It is
  not a proof that the design is initialization independent.
- **One clock.** Clock domain crossing needs a different model.
- **Clocked assertions.** A clocked assertion does not see state before the
  first clock edge. `grant_arbiter` uses a sticky monitor to make the pre-edge
  collision visible.
- **Synchronous resets only.** `circt-bmc` cannot lower asynchronous resets,
  so designs that use them need the documented rewrite.
- **Small SVA subset.** Implication (`|->`) and some temporal operators do not
  lower in this flow.
- **`case` statements.** They can lower to `comb.icmp ceq`, which the SMT path
  rejects. The FIFO case uses `if/else` in the original RTL.
- **IR editing is textual.** Strip mode operates on CIRCT's printed HW IR and
  rejects forms it cannot rewrite safely.

## Tests

```sh
python -m unittest discover -s tests -v
```

The suite covers manifest validation, preset stripping, zero-init injection,
rewrites, verdict parsing, toolchain discovery, and the full CLI against fake
CIRCT executables. The fake-tool tests need no CIRCT. The real suite and the
Ibex case study require CIRCT and Z3, using the commands above.

## Related work

This problem is not new. DVCon has a paper on [reset and initialization
checks](https://dvcon-proceedings.org/wp-content/uploads/reset-and-initialization-the-good-the-bad-and-the-ugly.pdf).
A 2002 ASIC paper uses [formal methods to find uninitialized
registers](https://doi.org/10.1109/asic.2002.1158031). [DenseChip
explains](https://densechip.com/topics/formal/fpv-foundations/reset-and-initial-state/free-initial-state-and-the-reset-sequence)
why the first state can be anything and why a reset assumption is needed.
[SymbiYosys](https://yosyshq.readthedocs.io/projects/ap011/en/latest/unexpected.html)
also starts from an arbitrary state and needs an explicit reset assumption.
[Verilator's `--x-initial`
option](https://veripool.org/guide/latest/exe_verilator.html) randomizes
uninitialized state in simulation, so it finds some of these bugs but does not
cover every state.

`coldstart` does not add a new solver. Its job is the two runs, the manifest,
and the comparison.
