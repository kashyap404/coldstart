"""Build no-init and zero-init designs from HW IR.

CIRCT prints a register with a known power-up value as:

    %x = seq.firreg %next clock %clk preset 0 : i1

Removing the ``preset`` operand gives a register with an arbitrary starting
value. Adding ``preset 0`` to a register without one models the default
FPGA power-up value. Checker state can be protected with ``exclude`` or by
naming the modules to rewrite.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_MODULE = re.compile(r"^\s*hw\.module(\.extern)?\s+@([A-Za-z_][A-Za-z0-9_.$]*)")
_INITIAL = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\.initial\b")
_FIRREG = re.compile(r"\bseq\.firreg\b")
_COMPREG = re.compile(r"\bseq\.compreg\b")
_PRESET = re.compile(r"\s+preset\s+\S+")
_LEFTOVER = re.compile(r"\bpreset\s+\S+")


class NoInitError(ValueError):
    """The IR cannot be rewritten safely."""


@dataclass(frozen=True)
class StripResult:
    text: str
    modules: tuple[str, ...]
    presets_removed: int


@dataclass(frozen=True)
class ZeroResult:
    text: str
    modules: tuple[str, ...]
    presets_added: int


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    name: str
    extern: bool


def strip_presets(
    text: str,
    *,
    modules: tuple[str, ...] = (),
    exclude: tuple[str, ...] = (),
) -> StripResult:
    """Remove preset operands from registers in the selected modules."""

    lines = text.splitlines(keepends=True)
    spans, selected = _select(lines, modules, exclude)

    removed = 0
    changed: list[str] = []
    for span in spans:
        if span.name not in selected:
            continue

        touched = False
        for index in range(span.start, span.end + 1):
            line = lines[index]
            _reject_initial(span, index, line)
            if not _FIRREG.search(line):
                continue
            new_line, count = _PRESET.subn("", line)
            if count:
                lines[index] = new_line
                removed += count
                touched = True

        if touched:
            changed.append(span.name)
        _reject_leftover(span, lines)

    return StripResult(
        text="".join(lines), modules=tuple(changed), presets_removed=removed
    )


def add_zero_presets(
    text: str,
    *,
    modules: tuple[str, ...] = (),
    exclude: tuple[str, ...] = (),
) -> ZeroResult:
    """Give every selected register a preset of zero.

    This models the default FPGA power-up value. Registers that already have a
    preset keep it, so an explicit initializer still wins.
    """

    lines = text.splitlines(keepends=True)
    spans, selected = _select(lines, modules, exclude)

    added = 0
    changed: list[str] = []
    for span in spans:
        if span.name not in selected:
            continue

        touched = False
        for index in range(span.start, span.end + 1):
            line = lines[index]
            _reject_initial(span, index, line)
            if _COMPREG.search(line):
                raise NoInitError(
                    f"init mode: module {span.name} uses seq.compreg at line "
                    f"{index + 1}; add it to 'exclude' or use define mode"
                )
            if not _FIRREG.search(line) or _PRESET.search(line):
                continue
            body = line.rstrip("\n")
            head, sep, tail = body.rpartition(" : ")
            if not sep:
                raise NoInitError(
                    f"init mode: cannot find the type of the register at "
                    f"line {index + 1} in module {span.name}"
                )
            lines[index] = head + " preset 0" + sep + tail + "\n"
            added += 1
            touched = True

        if touched:
            changed.append(span.name)
        for index in range(span.start, span.end + 1):
            if _FIRREG.search(lines[index]) and not _PRESET.search(lines[index]):
                raise NoInitError(
                    f"init mode: register at line {index + 1} in module "
                    f"{span.name} still has no preset"
                )

    return ZeroResult(text="".join(lines), modules=tuple(changed), presets_added=added)


def _select(
    lines: list[str],
    modules: tuple[str, ...],
    exclude: tuple[str, ...],
) -> tuple[list[_Span], set[str]]:
    spans = _spans(lines)
    by_name = {span.name: span for span in spans if not span.extern}

    if modules:
        missing = [name for name in modules if name not in by_name]
        if missing:
            available = ", ".join(sorted(by_name)) or "none"
            raise NoInitError(
                f"module(s) not found: {', '.join(missing)}. "
                f"Modules in the IR: {available}"
            )
        return spans, set(modules)

    return spans, {name for name in by_name if name not in set(exclude)}


def _reject_initial(span: _Span, index: int, line: str) -> None:
    if _INITIAL.search(line):
        raise NoInitError(
            f"module {span.name} uses an initial block at line {index + 1}; "
            "add it to 'exclude' or use define mode"
        )


def _reject_leftover(span: _Span, lines: list[str]) -> None:
    for index in range(span.start, span.end + 1):
        if _LEFTOVER.search(lines[index]):
            raise NoInitError(
                f"module {span.name} still has a preset at line {index + 1}; "
                "the register may be split across lines"
            )


def _spans(lines: list[str]) -> list[_Span]:
    spans: list[_Span] = []
    index = 0
    while index < len(lines):
        match = _MODULE.match(lines[index])
        if not match:
            index += 1
            continue

        depth = 0
        end = index
        while end < len(lines):
            depth += _brace_delta(lines[end])
            if depth <= 0:
                break
            end += 1
        if depth != 0:
            raise NoInitError(
                f"unbalanced braces after module at line {index + 1}"
            )

        spans.append(
            _Span(
                start=index,
                end=end,
                name=match.group(2),
                extern=bool(match.group(1)),
            )
        )
        index = end + 1
    return spans


def _brace_delta(line: str) -> int:
    delta = 0
    in_string = False
    escaped = False
    for char in line:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            delta += 1
        elif char == "}":
            delta -= 1
    return delta
