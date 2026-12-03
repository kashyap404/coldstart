"""Load and validate case manifests."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .model import EXPECTED_VERDICTS, Case, Expect, Manifest, NoInitSpec
from .rewrite import SUPPORTED as SUPPORTED_REWRITES

SCHEMA_PREFIX = "coldstart.cases."
DEFAULT_SCHEMA = "coldstart.cases.v2"
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ManifestError(ValueError):
    """A manifest is missing, malformed, or refers to missing files."""


def load_manifest(path: str | Path) -> Manifest:
    manifest_path = Path(path).expanduser().resolve()
    if not manifest_path.is_file():
        raise ManifestError(f"manifest not found: {manifest_path}")

    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ManifestError(f"{manifest_path}: invalid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ManifestError(f"{manifest_path}: manifest must be a JSON object")

    allowed = {
        "schema",
        "bound",
        "timeout",
        "include",
        "noinit",
        "defines",
        "rewrite",
        "cases",
    }
    extra = set(raw) - allowed
    if extra:
        raise ManifestError(
            f"{manifest_path}: unexpected keys: {', '.join(sorted(extra))}"
        )

    schema = raw.get("schema", "coldstart.cases.v1")
    if not isinstance(schema, str) or not schema.startswith(SCHEMA_PREFIX):
        raise ManifestError(
            f"{manifest_path}: unsupported schema {schema!r}, expected "
            f"a value starting with {SCHEMA_PREFIX!r}"
        )

    base = manifest_path.parent
    bound = _positive_int(raw.get("bound", 12), "bound")
    timeout = _positive_int(raw.get("timeout", 120), "timeout")
    include = _paths(raw.get("include", []), base, "include", must_exist=True)
    default_noinit = _noinit_spec(raw.get("noinit"), NoInitSpec(), "noinit")
    defines = _defines(raw.get("defines", []), "defines")
    rewrites = _rewrites(raw.get("rewrite", []), "rewrite")

    cases_raw = raw.get("cases")
    if not isinstance(cases_raw, list) or not cases_raw:
        raise ManifestError(f"{manifest_path}: 'cases' must be a non-empty list")

    cases: list[Case] = []
    for index, item in enumerate(cases_raw):
        where = f"cases[{index}]"
        cases.append(
            _case(
                item,
                base=base,
                default_bound=bound,
                default_timeout=timeout,
                default_noinit=default_noinit,
                default_include=include,
                where=where,
                is_fixed=False,
                default_defines=defines,
                default_rewrites=rewrites,
            )
        )

    _unique_names(cases)
    return Manifest(
        path=manifest_path,
        schema=schema,
        bound=bound,
        timeout=timeout,
        include=include,
        noinit=default_noinit,
        cases=tuple(cases),
        defines=defines,
        rewrites=rewrites,
    )


def select_cases(cases: tuple[Case, ...], names: list[str] | None) -> list[Case]:
    if not names:
        return list(cases)
    by_name = {case.name: case for case in cases}
    missing = [name for name in names if name not in by_name]
    if missing:
        known = ", ".join(by_name) or "none"
        raise ManifestError(
            f"unknown case(s): {', '.join(missing)}. Known cases: {known}"
        )
    wanted = set(names)
    return [case for case in cases if case.name in wanted]


def _case(
    raw: Any,
    *,
    base: Path,
    default_bound: int,
    default_timeout: int,
    default_noinit: NoInitSpec,
    default_include: tuple[Path, ...],
    where: str,
    is_fixed: bool,
    default_property: str = "",
    default_defines: tuple[str, ...] = (),
    default_rewrites: tuple[str, ...] = (),
) -> Case:
    if not isinstance(raw, dict):
        raise ManifestError(f"{where}: expected a JSON object")

    allowed = {
        "name",
        "top",
        "file",
        "files",
        "class",
        "property",
        "expect",
        "bound",
        "timeout",
        "noinit",
        "include",
        "note",
        "fixed",
        "defines",
        "rewrite",
    }
    extra = set(raw) - allowed
    if extra:
        raise ManifestError(f"{where}: unexpected keys: {', '.join(sorted(extra))}")

    name = _string(raw.get("name"), f"{where}.name")
    top = raw.get("top", name)
    top = _string(top, f"{where}.top")

    if "file" in raw and "files" in raw:
        raise ManifestError(f"{where}: use either 'file' or 'files', not both")
    files_raw = raw.get("files", raw.get("file"))
    if files_raw is None:
        raise ManifestError(f"{where}: missing 'file' or 'files'")
    files = _paths(files_raw, base, f"{where}.files", must_exist=True)

    klass = raw.get("class", "fixed" if is_fixed else "case")
    klass = _string(klass, f"{where}.class")

    prop = raw.get("property", default_property)
    prop = _text(prop, f"{where}.property")

    expect = _expect(raw.get("expect"), f"{where}.expect")

    bound = _optional_positive_int(raw.get("bound"), f"{where}.bound")
    timeout = _optional_positive_int(raw.get("timeout"), f"{where}.timeout")
    noinit = _noinit_spec(raw.get("noinit"), default_noinit, f"{where}.noinit")
    include = _merge_paths(
        default_include,
        _paths(raw.get("include", []), base, f"{where}.include", must_exist=True),
    )
    defines = _merge_strings(
        default_defines, _defines(raw.get("defines", []), f"{where}.defines")
    )
    rewrites = _merge_strings(
        default_rewrites, _rewrites(raw.get("rewrite", []), f"{where}.rewrite")
    )

    note = raw.get("note", "")
    note = _text(note, f"{where}.note")

    fixed_raw = raw.get("fixed")
    fixed = None
    if fixed_raw is not None:
        if is_fixed:
            raise ManifestError(f"{where}: a fixed case cannot contain another fixed case")
        fixed = _case(
            fixed_raw,
            base=base,
            default_bound=bound if bound is not None else default_bound,
            default_timeout=timeout if timeout is not None else default_timeout,
            default_noinit=noinit,
            default_include=include,
            where=f"{where}.fixed",
            is_fixed=True,
            default_property=prop,
            default_defines=defines,
            default_rewrites=rewrites,
        )

    return Case(
        name=name,
        top=top,
        files=files,
        klass=klass,
        prop=prop,
        expect=expect,
        bound=bound,
        noinit=noinit,
        include=include,
        timeout=timeout,
        note=note,
        defines=defines,
        rewrites=rewrites,
        fixed=fixed,
    )


def _expect(raw: Any, where: str) -> Expect:
    if not isinstance(raw, dict):
        raise ManifestError(f"{where}: expected an object with init and noinit verdicts")
    verdicts = {}
    for key in ("init", "noinit"):
        value = raw.get(key)
        if value not in EXPECTED_VERDICTS:
            allowed = " or ".join(EXPECTED_VERDICTS)
            raise ManifestError(f"{where}.{key}: expected {allowed}, got {value!r}")
        verdicts[key] = value
    extra = set(raw) - {"init", "noinit"}
    if extra:
        raise ManifestError(f"{where}: unexpected keys: {', '.join(sorted(extra))}")
    return Expect(init=verdicts["init"], noinit=verdicts["noinit"])


def _noinit_spec(raw: Any, default: NoInitSpec, where: str) -> NoInitSpec:
    if raw is None:
        return default
    if not isinstance(raw, dict):
        raise ManifestError(f"{where}: expected an object")

    mode = raw.get("mode", default.mode)
    if mode not in ("define", "strip"):
        raise ManifestError(f"{where}.mode: expected 'define' or 'strip', got {mode!r}")

    allowed = {"mode", "define", "modules", "exclude"}
    extra = set(raw) - allowed
    if extra:
        raise ManifestError(f"{where}: unexpected keys: {', '.join(sorted(extra))}")

    define = raw.get("define", default.define)
    define = _string(define, f"{where}.define")
    if not _IDENT.match(define):
        raise ManifestError(f"{where}.define: not a valid macro name: {define!r}")

    modules = _string_list(raw.get("modules", []), f"{where}.modules")
    exclude = _string_list(raw.get("exclude", default.exclude), f"{where}.exclude")

    if mode == "define":
        if modules or exclude:
            raise ManifestError(
                f"{where}: 'modules' and 'exclude' only apply to strip mode"
            )
    else:
        if "define" in raw:
            raise ManifestError(f"{where}: 'define' only applies to define mode")
        overlap = set(modules) & set(exclude)
        if overlap:
            raise ManifestError(
                f"{where}: modules and exclude overlap: {', '.join(sorted(overlap))}"
            )

    return NoInitSpec(mode=mode, define=define, modules=modules, exclude=exclude)


def _paths(
    raw: Any, base: Path, where: str, *, must_exist: bool
) -> tuple[Path, ...]:
    values = _string_list(raw, where)
    paths = []
    for value in values:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = base / path
        path = path.resolve()
        if must_exist and not path.exists():
            raise ManifestError(f"{where}: path does not exist: {path}")
        paths.append(path)
    return tuple(paths)


def _merge_paths(first: tuple[Path, ...], second: tuple[Path, ...]) -> tuple[Path, ...]:
    merged: dict[Path, None] = {}
    for path in first + second:
        merged[path] = None
    return tuple(merged)


def _string(raw: Any, where: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ManifestError(f"{where}: expected a non-empty string")
    return raw.strip()


def _text(raw: Any, where: str) -> str:
    if not isinstance(raw, str):
        raise ManifestError(f"{where}: expected a string")
    return raw.strip()


def _defines(raw: Any, where: str) -> tuple[str, ...]:
    values = _string_list(raw, where)
    for value in values:
        name = value.split("=", 1)[0].strip()
        if not _IDENT.match(name):
            raise ManifestError(f"{where}: not a valid macro name: {value!r}")
    return values


def _rewrites(raw: Any, where: str) -> tuple[str, ...]:
    values = _string_list(raw, where)
    unknown = [value for value in values if value not in SUPPORTED_REWRITES]
    if unknown:
        raise ManifestError(
            f"{where}: unknown rewrite(s): {', '.join(unknown)}. "
            f"Supported rewrites: {', '.join(SUPPORTED_REWRITES)}"
        )
    return values


def _merge_strings(first: tuple[str, ...], second: tuple[str, ...]) -> tuple[str, ...]:
    merged: dict[str, None] = {}
    for value in first + second:
        merged[value] = None
    return tuple(merged)


def _string_list(raw: Any, where: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)) or not all(
        isinstance(item, str) for item in raw
    ):
        raise ManifestError(f"{where}: expected a string or a list of strings")
    seen: dict[str, None] = {}
    for item in raw:
        value = item.strip()
        if not value:
            raise ManifestError(f"{where}: empty string in list")
        seen[value] = None
    return tuple(seen)


def _positive_int(raw: Any, where: str) -> int:
    if not isinstance(raw, int) or isinstance(raw, bool) or raw < 1:
        raise ManifestError(f"{where}: expected a positive integer, got {raw!r}")
    return raw


def _optional_positive_int(raw: Any, where: str) -> int | None:
    if raw is None:
        return None
    return _positive_int(raw, where)


def _unique_names(cases: list[Case]) -> None:
    seen: dict[str, str] = {}
    for case in cases:
        for item in (case, case.fixed):
            if item is None:
                continue
            if item.name in seen:
                raise ManifestError(f"duplicate design name: {item.name}")
            seen[item.name] = item.name
