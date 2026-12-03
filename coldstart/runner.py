"""Compile designs and run CIRCT BMC for the init and no-init modes."""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .model import ERROR, FAIL, PASS, Case, Expect
from .noinit import NoInitError, add_zero_presets, strip_presets
from .report import DesignResult, RunOutcome
from .rewrite import RewriteError, apply_rewrites
from .toolchain import Toolchain


@dataclass
class CmdResult:
    code: int
    output: str
    duration_s: float


RunCmd = Callable[[list[str], int], CmdResult]


def run_subprocess(argv: list[str], timeout: int) -> CmdResult:
    start = time.monotonic()
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        output = _decode(exc.stdout) + _decode(exc.stderr)
        return CmdResult(
            code=124,
            output=f"timed out after {timeout}s\n{output}".strip(),
            duration_s=time.monotonic() - start,
        )
    except OSError as exc:
        return CmdResult(
            code=127,
            output=f"could not run {argv[0]}: {exc}",
            duration_s=time.monotonic() - start,
        )
    output = (proc.stdout + proc.stderr).strip()
    return CmdResult(
        code=proc.returncode,
        output=output,
        duration_s=time.monotonic() - start,
    )


def classify(output: str) -> str:
    if "Bound reached with no violations!" in output:
        return PASS
    if "Assertion can be violated!" in output:
        return FAIL
    return ERROR


class Runner:
    def __init__(
        self,
        toolchain: Toolchain,
        build_dir: Path,
        *,
        timeout: int = 120,
        run_cmd: RunCmd = run_subprocess,
        progress: Callable[[str], None] | None = None,
    ) -> None:
        self.toolchain = toolchain
        self.build_dir = build_dir
        self.timeout = timeout
        self.run_cmd = run_cmd
        self.progress = progress

    def run_case(self, case: Case, bound: int, kind: str = "case") -> DesignResult:
        case_dir = self.build_dir / case.name
        case_dir.mkdir(parents=True, exist_ok=True)
        timeout = case.timeout or self.timeout

        if case.noinit.mode == "strip":
            init, noinit = self._run_strip(case, case_dir, bound, timeout)
        else:
            init = self._run_define(case, case_dir, bound, timeout, mode="init")
            noinit = self._run_define(
                case, case_dir, bound, timeout, mode="noinit"
            )

        match = init.verdict == case.expect.init and noinit.verdict == case.expect.noinit
        if ERROR in (init.verdict, noinit.verdict):
            match = False

        return DesignResult(
            case=case,
            kind=kind,
            bound=bound,
            init=init,
            noinit=noinit,
            expected=case.expect,
            match=match,
            flip=init.verdict != noinit.verdict,
        )

    def _run_define(
        self,
        case: Case,
        case_dir: Path,
        bound: int,
        timeout: int,
        *,
        mode: str,
    ) -> RunOutcome:
        raw_path = case_dir / f"raw-{mode}.mlir"
        ir_path = case_dir / f"{mode}.mlir"
        define = None if mode == "init" else case.noinit.define
        compile_log = case_dir / f"compile-{mode}.log"
        compile_result = self._compile(case, raw_path, define, timeout, compile_log)

        if compile_result.code != 0:
            return RunOutcome(
                verdict=ERROR,
                exit_code=compile_result.code,
                duration_s=round(compile_result.duration_s, 3),
                log=str(compile_log),
                ir=str(raw_path),
                output=compile_result.output,
                compile_log=str(compile_log),
                compile_output=compile_result.output,
                compile_ok=False,
            )

        try:
            rewrites = self._rewrite(case, raw_path, ir_path)
        except RewriteError as exc:
            log = case_dir / f"rewrite-{mode}.log"
            log.write_text(f"{exc}\n", encoding="utf-8")
            return RunOutcome(
                verdict=ERROR,
                exit_code=2,
                duration_s=0.0,
                log=str(log),
                ir=str(raw_path),
                output=str(exc),
                compile_log=str(compile_log),
                compile_output=compile_result.output,
                compile_ok=False,
            )

        outcome = self._run_bmc(case, ir_path, bound, timeout, mode)
        outcome.compile_log = str(compile_log)
        outcome.compile_output = compile_result.output
        outcome.compile_ok = True
        outcome.rewrites = rewrites
        return outcome

    def _run_strip(
        self, case: Case, case_dir: Path, bound: int, timeout: int
    ) -> tuple[RunOutcome, RunOutcome]:
        design_ir = case_dir / "design.mlir"
        compile_log = case_dir / "compile-design.log"
        compile_result = self._compile(case, design_ir, None, timeout, compile_log)

        if compile_result.code != 0:
            failure = RunOutcome(
                verdict=ERROR,
                exit_code=compile_result.code,
                duration_s=round(compile_result.duration_s, 3),
                log=str(compile_log),
                ir=str(design_ir),
                output=compile_result.output,
                compile_log=str(compile_log),
                compile_output=compile_result.output,
                compile_ok=False,
            )
            return failure, failure

        text = design_ir.read_text(encoding="utf-8")
        try:
            rewritten = apply_rewrites(text, case.rewrites)
            zeroed = add_zero_presets(
                rewritten.text,
                modules=case.noinit.modules,
                exclude=case.noinit.exclude,
            )
            stripped = strip_presets(
                zeroed.text,
                modules=case.noinit.modules,
                exclude=case.noinit.exclude,
            )
        except (NoInitError, RewriteError) as exc:
            log = case_dir / "noinit-strip.log"
            log.write_text(f"{exc}\n", encoding="utf-8")
            failure = RunOutcome(
                verdict=ERROR,
                exit_code=2,
                duration_s=0.0,
                log=str(log),
                ir=str(design_ir),
                output=str(exc),
                compile_log=str(compile_log),
                compile_output=compile_result.output,
                compile_ok=False,
            )
            return failure, failure

        init_ir = case_dir / "init.mlir"
        noinit_ir = case_dir / "noinit.mlir"
        init_ir.write_text(zeroed.text, encoding="utf-8")
        noinit_ir.write_text(stripped.text, encoding="utf-8")

        init = self._run_bmc(case, init_ir, bound, timeout, "init")
        noinit = self._run_bmc(case, noinit_ir, bound, timeout, "noinit")
        for outcome in (init, noinit):
            outcome.compile_log = str(compile_log)
            outcome.compile_output = compile_result.output
            outcome.compile_ok = True
            outcome.rewrites = rewritten.counts
        init.presets_added = zeroed.presets_added
        noinit.presets_removed = stripped.presets_removed
        return init, noinit

    def _rewrite(self, case: Case, source: Path, dest: Path) -> dict[str, int]:
        text = source.read_text(encoding="utf-8")
        result = apply_rewrites(text, case.rewrites)
        dest.write_text(result.text, encoding="utf-8")
        return result.counts

    def _compile(
        self,
        case: Case,
        out: Path,
        define: str | None,
        timeout: int,
        log_path: Path,
    ) -> CmdResult:
        out.parent.mkdir(parents=True, exist_ok=True)
        argv = [
            str(self.toolchain.circt_verilog),
            "--ir-hw",
            f"--top={case.top}",
        ]
        for include in case.include:
            argv += ["-I", str(include)]
        defines = list(case.defines)
        if define:
            defines.append(define)
        for item in defines:
            argv.append(f"-D{item}")
        argv += [str(path) for path in case.files]
        argv += ["-o", str(out)]
        return self._exec(argv, timeout, log_path)

    def _run_bmc(
        self,
        case: Case,
        ir_path: Path,
        bound: int,
        timeout: int,
        mode: str,
    ) -> RunOutcome:
        log_path = self.build_dir / case.name / f"bmc-{mode}.log"
        argv = [
            str(self.toolchain.circt_bmc),
            "-b",
            str(bound),
            f"--module={case.top}",
            "--run",
            f"--shared-libs={self.toolchain.z3_lib}",
            str(ir_path),
        ]
        result = self._exec(argv, timeout, log_path)
        return RunOutcome(
            verdict=classify(result.output),
            exit_code=result.code,
            duration_s=round(result.duration_s, 3),
            log=str(log_path),
            ir=str(ir_path),
            output=result.output,
        )

    def _exec(self, argv: list[str], timeout: int, log_path: Path) -> CmdResult:
        if self.progress:
            self.progress(" ".join(argv))
        result = self.run_cmd(argv, timeout)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(
            f"$ {' '.join(argv)}\n\n{result.output}\n", encoding="utf-8"
        )
        return result


def expected_matches(expect: Expect, init: str, noinit: str) -> bool:
    if ERROR in (init, noinit):
        return False
    return init == expect.init and noinit == expect.noinit


def _decode(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value
