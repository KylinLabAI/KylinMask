#!/usr/bin/env python3
"""Fail-closed shape-coverage gate: discovered surface -> emitted pipeline step.

This is the second axis, alongside channel reconciliation. Channel audits ask
"does every declared channel have a step?"; this gate asks "does every observed
surface have the steps its shape obliges?". A legal asset name plus a green
pipeline is not a pass.

Inputs (all read-only, no network, no build):

* ``--shape``        the discovery record (``ci/repo-shape.json``)
* ``--generated-dir`` directory holding the generated YAML pipeline(s)
* ``--build-py``     the generated ``scripts/build.py``

Both evidence sources are parsed structurally: pipeline YAML is loaded with
``yaml.safe_load_all`` and only values of command-bearing keys (``run`` /
``commands`` / ``script`` / ``cmd`` / ``command`` / ``entrypoint``) count;
``scripts/build.py`` is parsed with ``ast`` and only string arguments to actual
command-executing calls count. Comments, prose, ``name:`` labels, docstrings and
``help=`` text never count as evidence. Exit codes:

* ``0`` obligations fully covered (or a valid, unexpired named exemption)
* ``1`` coverage gap, declaration conflict, or an expired/incomplete exemption
* ``2`` missing or unparseable input

There is intentionally no warning mode, no ``--allow-missing``, no
``--skip-shape`` and no environment-variable bypass.
"""

from __future__ import annotations

import argparse
import ast
import datetime as _dt
import json
import re
import sys
from pathlib import Path

GATE_STEM = "audit_shape_coverage.py"
EXEMPTION_REQUIRED = ("surface", "owner", "reason", "signed_at",
                      "expires_at", "linked_plan")
EXEMPTION_MAX_DAYS = 90
# One core slice per registered platform. The platform matrix authority is the
# Engine §3 capability table; this tuple is the shape gate's expected PUBLISH-TIME
# delivery set, not a second definition of the capability matrix. It deliberately
# does NOT contain `android-x64`: that slug is a CI slice, never a publish asset
# (Engine §3.2). Adding it here would create a release slot no device needs.
CORE_PLATFORMS = ("darwin-x64", "darwin-arm64", "windows-x64", "linux-x64",
                  "ios-arm64", "android-arm64", "ohos-arm64")
# Engine §3.1 environment-policy CI-slice set (decided in §3.2). This is NOT a
# copy of the capability matrix: it is the expected slice policy that the
# generated build.py's own CI_SLICE_SLUGS must agree with (double reconciliation).
EXPECTED_CI_SLICES = ("ios-sim-arm64", "ios-sim-x64", "android-x64")
LANG_CALL_RE = re.compile(r"package\s+--lang\s+([a-z][a-z0-9-]*)")
PLATFORM_CALL_RE = re.compile(r"build\s+--platform\s+([a-z0-9-]+)")
CI_SLICE_CMD_RE = re.compile(r"package\s+--platform\s+(\S+)\s+--slices")
LITERAL_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
GHA_EXPR_RE = re.compile(r"\$\{\{[^{}]*\}\}")


def _normalise_gha(command: str) -> str:
    """Collapse a quoted GitHub Actions expression into one token.

    Templates write ``--platform "${{ matrix.platform }}"``; the quotes and the
    inner whitespace must not break command-shape matching, or a correctly
    generated GitHub pipeline would be reported as missing its slice step.
    """
    collapsed = GHA_EXPR_RE.sub(
        lambda match: "${{" + re.sub(r"\s+", "", match.group(0)[3:-2]) + "}}",
        command)
    return re.sub(r'"\s*(\$\{\{[^{}]*\}\})\s*"', r"\1", collapsed)
# Only these YAML keys hold executable commands. GHA uses `run:`; Woodpecker
# uses `commands:`. A `name:`/`description:`/`help:` value is documentation,
# never evidence of a step.
COMMAND_KEYS = frozenset({"run", "commands", "script", "cmd", "command",
                          "entrypoint"})
# Only calls that actually EXECUTE something may contribute build.py evidence.
# log()/print()/add_argument(help=...) are prose, not emitted steps.
EXEC_CALL_NAMES = frozenset({
    "run", "run_cmd", "run_step", "check_call", "check_output", "Popen",
    "call", "system", "exec_command", "sh", "execute",
})

try:
    import yaml
except ImportError:  # pragma: no cover - fail closed, never guess
    yaml = None


def _load_shape(path: Path) -> dict:
    if not path.is_file():
        raise ValueError("missing discovery record: %s" % path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("cannot parse discovery record %s: %s" % (path, exc))
    if not isinstance(data, dict) or not isinstance(data.get("surfaces"), dict):
        raise ValueError("discovery record has no surfaces object")
    surfaces = data["surfaces"]
    required = {"client", "sdk_core", "bindings", "server"}
    missing = required - set(surfaces)
    if missing:
        raise ValueError("discovery record is missing surfaces: %s"
                         % ", ".join(sorted(missing)))
    for key in ("client", "sdk_core", "server"):
        if not isinstance(surfaces[key], bool):
            raise ValueError("surface %r must be a boolean" % key)
    bindings = surfaces["bindings"]
    if (not isinstance(bindings, list)
            or not all(isinstance(item, str) for item in bindings)):
        raise ValueError("surface 'bindings' must be a list of strings")
    shape = data.get("shape")
    if not isinstance(shape, str) or not shape or shape == "unknown":
        raise ValueError("discovery record has no resolved shape (got %r); "
                         "an unknown shape must not be gated as green" % shape)
    for key in ("unknowns", "exemptions", "evidence"):
        if key in data and not isinstance(data[key], (list, dict)):
            raise ValueError("discovery record field %r has an invalid type" % key)
    return data


# A command-bearing key is only EXECUTABLE when it belongs to a real step in a
# `steps` container (GHA `jobs.<job>.steps[]`, Woodpecker `steps:`), and only
# when no statically-false condition disables that step or its parent job.
STEP_CONTAINERS = frozenset({"steps"})
FALSE_CONDITIONS = frozenset({"false", "0", "no", "off", "never"})


def _false_condition(cond) -> bool:
    """A condition that is statically false, including GHA `${{ false }}`."""
    if cond is False or (cond == 0 and isinstance(cond, int)):
        return True
    if isinstance(cond, str):
        text = cond.strip().lower()
        if text in FALSE_CONDITIONS:
            return True
        # GitHub Actions wraps expressions in `${{ ... }}`; a bare literal
        # `false` inside is just as disabled as an unquoted YAML `false`.
        expr = re.fullmatch(r"\$\{\{\s*([^{}]*?)\s*\}\}", text)
        if expr and expr.group(1).strip("'\"") in FALSE_CONDITIONS:
            return True
        return False
    if isinstance(cond, dict):
        return _false_condition(cond.get("evaluate"))
    if isinstance(cond, list):
        # Woodpecker `when:` may be a LIST of condition dicts. Any statically
        # false member means the step never runs.
        return any(_false_condition(item) for item in cond)
    return False


def _disabled(node) -> bool:
    """True when a job/step is statically never executed."""
    if not isinstance(node, dict):
        return False
    return any(_false_condition(node[key]) for key in ("if", "when")
               if key in node)


def _collect_steps(node, out: list) -> None:
    """`steps` is a list of step dicts (GHA) or a name->step dict (Woodpecker)."""
    if isinstance(node, dict):
        items = list(node.values())
    elif isinstance(node, list):
        items = node
    else:
        items = []
    for step in items:
        if not isinstance(step, dict) or _disabled(step):
            continue
        for key, value in step.items():
            if key in COMMAND_KEYS:
                _collect_command_value(value, out)
            elif key in STEP_CONTAINERS:
                _collect_steps(value, out)


def _collect_commands(node, out: list) -> None:
    """Walk a PARSED YAML document; keep only commands of ENABLED real steps.

    A `run:` / `commands:` value outside a step container is metadata, not an
    executed command; a disabled step never runs. Both must be excluded or a
    single dead step could satisfy every shape obligation and turn the gate
    green with zero real coverage.
    """
    if isinstance(node, dict):
        if _disabled(node):
            return
        for key, value in node.items():
            if key in STEP_CONTAINERS:
                _collect_steps(value, out)
            elif key not in COMMAND_KEYS:
                _collect_commands(value, out)
    elif isinstance(node, list):
        for item in node:
            _collect_commands(item, out)


def _collect_command_value(node, out: list) -> None:
    """A command value may be a scalar, a list, or a block scalar with newlines."""
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, list):
        for item in node:
            _collect_command_value(item, out)
    elif isinstance(node, dict):
        for value in node.values():
            _collect_command_value(value, out)


def _pipeline_commands(generated_dir: Path) -> list:
    """Executable command strings from generated pipeline YAML.

    Comments are discarded by the YAML parser, so a line like
    ``# package --lang python`` can never satisfy an obligation. A file that
    cannot be parsed is a hard input error (exit 2), never a silent skip.
    """
    if not generated_dir.is_dir():
        raise ValueError("generated directory not found: %s" % generated_dir)
    if yaml is None:
        raise ValueError("PyYAML is required to parse pipeline YAML structure")
    commands = []
    for path in sorted(generated_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".yml", ".yaml"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            documents = list(yaml.safe_load_all(text))
        except (OSError, yaml.YAMLError) as exc:
            raise ValueError("cannot parse pipeline %s: %s" % (path, exc))
        for document in documents:
            _collect_commands(document, commands)
    return commands


def _callee_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _call_strings(node: ast.Call) -> list:
    """Positional string arguments to an EXECUTING call only.

    Keyword arguments are excluded: ``add_argument(help="package --lang x")``
    is documentation, not a step. Docstrings and module-level constants are not
    inside any Call and therefore never reach here.
    """
    out = []

    def _collect(value):
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            out.append(value.value)
        elif isinstance(value, (ast.List, ast.Tuple, ast.Set)):
            for element in value.elts:
                _collect(element)
        elif isinstance(value, ast.JoinedStr):
            for part in value.values:
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    out.append(part.value)
        elif isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add):
            _collect(value.left)
            _collect(value.right)

    for arg in node.args:
        _collect(arg)
    return out


def _build_py_calls(path: Path) -> set:
    """Real ``--lang`` / ``--platform`` execution sites in build.py, AST only."""
    if not path.is_file():
        raise ValueError("generated build script not found: %s" % path)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, UnicodeDecodeError) as exc:
        raise ValueError("cannot parse build script %s: %s" % (path, exc))
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _callee_name(node) not in EXEC_CALL_NAMES:
            continue
        for value in _call_strings(node):
            found.update(LANG_CALL_RE.findall(value))
            found.update(PLATFORM_CALL_RE.findall(value))
    return found


def _build_py_ci_slices(path: Path):
    """Read CI_SLICE_SLUGS from the GENERATED build.py (the generator's own
    slice set) so this gate reconciles against produced bytes, not a copy."""
    if not path.is_file():
        return None
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return None
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(t, ast.Name) and t.id == "CI_SLICE_SLUGS"
               for t in node.targets):
            try:
                return tuple(ast.literal_eval(node.value))
            except (ValueError, TypeError, SyntaxError):
                return None
    return None


def _pipeline_slice_rows(generated_dir: Path) -> set:
    """Structural `platform:` values from parsed pipeline YAML.

    Parsed values only: a YAML comment naming `android-x64` can never satisfy
    the obligation (same fail-closed rule as _pipeline_commands).
    """
    if yaml is None or not generated_dir.is_dir():
        return set()
    found = set()

    def walk(node, in_matrix=False):
        if isinstance(node, dict):
            if _disabled(node):
                return
            # Only strategy.matrix.include rows count. An arbitrary `platform:`
            # key (Woodpecker labels, env, action `with:`) must never satisfy a
            # slice obligation.
            if in_matrix:
                include = node.get("include")
                if isinstance(include, list):
                    for row in include:
                        if (isinstance(row, dict)
                                and isinstance(row.get("platform"), str)):
                            found.add(row["platform"])
            for key, value in node.items():
                walk(value, in_matrix or key == "matrix")
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for path in sorted(generated_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".yml", ".yaml"):
            continue
        try:
            documents = list(yaml.safe_load_all(
                path.read_text(encoding="utf-8", errors="replace")))
        except (OSError, yaml.YAMLError):
            continue
        for document in documents:
            walk(document)
    return found


def _today() -> _dt.date:
    return _dt.date.today()


def _exemptions(shape: dict, findings: list) -> dict:
    """Return {surface: exemption}; an expired or incomplete one is absent."""
    result = {}
    raw = shape.get("exemptions", [])
    if not isinstance(raw, list):
        findings.append("exemptions must be an array")
        return result
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            findings.append("exemption[%d] is not an object" % index)
            continue
        missing = [key for key in EXEMPTION_REQUIRED if not entry.get(key)]
        if missing:
            findings.append("exemption for %r is missing %s"
                            % (entry.get("surface", "?"), ", ".join(missing)))
            continue
        try:
            signed = _dt.date.fromisoformat(str(entry["signed_at"]))
        except ValueError:
            findings.append("exemption for %r has an invalid signed_at: %r"
                            % (entry["surface"], entry["signed_at"]))
            continue
        if signed > _today():
            findings.append("exemption for %r is signed in the future (%s)"
                            % (entry["surface"], signed.isoformat()))
            continue
        try:
            expires = _dt.date.fromisoformat(str(entry["expires_at"]))
        except ValueError:
            findings.append("exemption for %r has an invalid expires_at: %r"
                            % (entry["surface"], entry["expires_at"]))
            continue
        if expires <= signed:
            findings.append("exemption for %r expires before it was signed"
                            % entry["surface"])
            continue
        # A far-future expiry would be a permanent bypass in disguise.
        if (expires - signed).days > EXEMPTION_MAX_DAYS:
            findings.append("exemption for %r spans %d days (max %d)"
                            % (entry["surface"], (expires - signed).days,
                               EXEMPTION_MAX_DAYS))
            continue
        if expires < _today():
            findings.append("exemption for %r expired on %s"
                            % (entry["surface"], expires.isoformat()))
            continue
        result[str(entry["surface"])] = entry
    return result


def audit(shape_path: Path, generated_dir: Path, build_py: Path,
           require_ci_slices: bool = False) -> tuple:
    """Return (findings, exemptions). ``findings`` empty means covered."""
    shape = _load_shape(shape_path)
    commands = _pipeline_commands(generated_dir)
    pipeline = "\n".join(commands)
    build_calls = _build_py_calls(build_py)
    findings: list = []
    exempt = _exemptions(shape, findings)

    # A discovery record with unresolved unknowns is NOT evidence of coverage.
    # If the binding detector crashed and the discovery tool collapsed the repo
    # into `client`, that failure must stay visible here instead of producing a
    # green gate with zero SDK obligations.
    unknowns = shape.get("unknowns") or []
    if unknowns:
        for item in unknowns:
            findings.append("unresolved discovery unknown: %s" % item)

    # The gate must itself be INVOKED as a command: a comment mentioning it, or
    # a step named after it, does not run the audit.
    if not any(GATE_STEM in command for command in commands):
        findings.append("pipeline does not invoke the shape gate (%s)" % GATE_STEM)

    surfaces = shape["surfaces"]
    emitted_langs = set()
    emitted_platforms = set()
    for command in commands:
        emitted_langs.update(LANG_CALL_RE.findall(command))
        emitted_platforms.update(PLATFORM_CALL_RE.findall(command))
    emitted_langs |= {t for t in build_calls if t and "-" not in t}
    emitted_platforms |= {t for t in build_calls if t and "-" in t}

    for binding in surfaces.get("bindings") or []:
        key = "binding:%s" % binding
        if binding in emitted_langs:
            continue
        if key in exempt or binding in exempt:
            continue
        findings.append("missing: package --lang %s (surface binding %s)"
                        % (binding, binding))

    if surfaces.get("sdk_core"):
        for platform in CORE_PLATFORMS:
            key = "core-slice:%s" % platform
            if platform in emitted_platforms:
                continue
            if key in exempt or platform in exempt:
                continue
            findings.append("missing: %s core slice (platform %s)"
                            % (platform, platform))
        for marker in ("build/dist/slices/", "_fragments/"):
            if marker not in pipeline and marker not in build_calls:
                key = "assembly:%s" % marker
                if key not in exempt:
                    findings.append("missing: %s assembly step" % marker)

    # A declared shape that contradicts discovery is a failure, not a warning.
    declared = shape.get("declared_shape")
    if declared and declared != shape.get("shape"):
        if "declared_shape" not in exempt:
            findings.append("declaration conflict: config declares %r but "
                            "discovery observed %r" % (declared, shape.get("shape")))

    # --- CI slice rows: double reconciliation (Engine §3.1 / §3.2) ----------
    # Reconcile the Engine policy set against the generator's own CI_SLICE_SLUGS
    # (read from the produced build.py), then require a real slice row for each.
    # Auto-enabled as soon as the generated script declares a slice set, so a
    # newer generator can never emit slices this gate forgets to check.
    declared_slices = _build_py_ci_slices(build_py)
    if require_ci_slices or declared_slices:
        slice_rows = _pipeline_slice_rows(generated_dir)
        if declared_slices is None:
            findings.append("missing: generated build.py declares no "
                            "CI_SLICE_SLUGS - cannot reconcile CI slice rows "
                            "(Engine §3.1)")
        elif set(declared_slices) != set(EXPECTED_CI_SLICES):
            findings.append("CI slice set in generated build.py %s disagrees "
                            "with Engine §3.1 policy set %s"
                            % (sorted(declared_slices),
                               sorted(EXPECTED_CI_SLICES)))
        # A matrix row alone is not enough: each slice needs a REAL package
        # command carrying --slices --allow-cross --strict. GitHub templates
        # pass a matrix variable rather than a literal slug, so a correctly
        # flagged generic slice command plus the structural row is accepted.
        slice_cmds = {}
        for command in commands:
            match = CI_SLICE_CMD_RE.search(command)
            if match:
                slice_cmds.setdefault(match.group(1), []).append(command)
        # Evidence comes from REAL slice invocations only. A literal slug
        # command (Woodpecker style) is attributed per slug; a matrix-variable
        # command (GitHub style) is accepted for every declared slice as long
        # as it carries --allow-cross --strict. An unrelated command that
        # merely contains the three flag substrings is never evidence.
        generic_ok = False
        for command in commands:
            match = CI_SLICE_CMD_RE.search(_normalise_gha(command))
            if not match:
                continue
            token = match.group(1)
            if GHA_EXPR_RE.search(token):
                if "--allow-cross" in command and "--strict" in command:
                    generic_ok = True
            elif LITERAL_SLUG_RE.match(token):
                slice_cmds.setdefault(token, []).append(command)
        for slug in EXPECTED_CI_SLICES:
            rows = slice_cmds.get(slug, [])
            if slug not in slice_rows and not rows:
                findings.append("missing: CI slice row for %s "
                                "(--slices --allow-cross --strict)" % slug)
                continue
            if rows and not any("--allow-cross" in c and "--strict" in c
                                for c in rows):
                findings.append("CI slice row for %s lacks "
                                "--allow-cross --strict" % slug)
            elif not rows and not generic_ok:
                findings.append("CI slice row for %s has no real "
                                "`package --slices --allow-cross --strict` "
                                "step" % slug)
        if not generic_ok and not slice_cmds:
            findings.append("missing: CI slice `package --slices` step with "
                            "--allow-cross --strict")

    for surface, exemption in sorted(exempt.items()):
        print("EXEMPTION surface=%s owner=%s reason=%s expires_at=%s"
              % (surface, exemption["owner"], exemption["reason"],
                 exemption["expires_at"]))
    return findings, exempt


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", required=True, help="ci/repo-shape.json")
    parser.add_argument("--generated-dir", required=True,
                        help="directory holding generated pipeline YAML")
    parser.add_argument("--build-py", required=True,
                        help="generated scripts/build.py")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="emit machine-readable findings")
    parser.add_argument("--require-ci-slices", action="store_true",
                        dest="require_ci_slices",
                        help="require the Engine §3.1 CI-slice rows even when "
                             "the generated build.py declares no slice set")
    args = parser.parse_args(argv)
    try:
        findings, exempt = audit(Path(args.shape), Path(args.generated_dir),
                                 Path(args.build_py),
                                 require_ci_slices=args.require_ci_slices)
    except ValueError as exc:
        print("shape gate cannot run: %s" % exc, file=sys.stderr)
        return 2
    if args.as_json:
        print(json.dumps({"ok": not findings, "findings": findings,
                          "exemptions": sorted(exempt)}, indent=2,
                         sort_keys=True))
    else:
        for finding in findings:
            print("FAIL %s" % finding)
        if not findings:
            print("shape coverage: complete (%d exemption(s))" % len(exempt))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
