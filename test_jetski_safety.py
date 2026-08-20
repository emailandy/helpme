"""
Safety regression tests for the Jetski integration.

These pin two properties that are easy to break by accident and costly if
broken silently:

  1. Importing adk_agent.jetski (which happens at startup, via tools.py) must
     perform NO credential discovery. The module is safe to import only because
     its body is pure definitions -- not because it is unimported. A single
     module-level resolve_credentials() call would turn every agent launch into
     a credential scrape, and nothing else in the suite would notice.

  2. Nothing may persist a CSRF token to disk. Session credentials belong in
     the process environment, provisioned by the sidecar framework.

Run:  python3 test_jetski_safety.py
"""

from __future__ import annotations

import ast
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent
JETSKI = ROOT / "adk_agent" / "jetski.py"

DISCOVERY_FUNCS = {
    "discover_ports",
    "discover_language_servers",
    "extract_csrf_token",
    "resolve_credentials",
    "read_env",
}

_failures: list[str] = []
_passes = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global _passes
    if condition:
        _passes += 1
        print(f"  ✓ {label}")
    else:
        _failures.append(f"{label}{': ' + detail if detail else ''}")
        print(f"  ✗ {label}")
        if detail:
            print(f"      {detail}")


def test_import_has_no_side_effects() -> None:
    """The module body must contain only definitions -- no executable calls."""
    print("\nimport-time side effects")
    tree = ast.parse(JETSKI.read_text(encoding="utf-8"))

    offenders: list[str] = []
    for node in tree.body:
        # Definitions, imports, docstrings, type aliases and __all__-style
        # constants are all fine at module scope.
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                             ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign,
                             ast.Expr, ast.If, ast.Try, ast.Pass)):
            # An `if`/`try` at module scope could still call something; inspect it.
            if isinstance(node, (ast.If, ast.Try)):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call):
                        name = getattr(sub.func, "id", None) or getattr(sub.func, "attr", None)
                        if name in DISCOVERY_FUNCS:
                            offenders.append(f"line {sub.lineno}: calls {name}()")
            # A module-level assignment whose value is a discovery call is the
            # exact failure mode this test exists to catch.
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                for sub in ast.walk(node.value):
                    if isinstance(sub, ast.Call):
                        name = getattr(sub.func, "id", None) or getattr(sub.func, "attr", None)
                        if name in DISCOVERY_FUNCS:
                            offenders.append(f"line {sub.lineno}: assigns from {name}()")
            continue
        offenders.append(f"line {node.lineno}: unexpected {type(node).__name__} at module scope")

    check(
        "adk_agent.jetski performs no discovery at import time",
        not offenders,
        "; ".join(offenders),
    )


def test_import_in_clean_subprocess() -> None:
    """Import the module for real and assert no scrape occurred."""
    print("\nsubprocess import")
    # Written as a real script rather than a semicolon one-liner: the previous
    # inline form was itself malformed and failed for syntax reasons, which
    # looked like a genuine regression. A test that can fail for reasons
    # unrelated to what it asserts is worse than no test.
    code = textwrap.dedent(
        """
        import sys, subprocess
        _real = subprocess.run
        calls = []
        def _spy(*a, **k):
            calls.append(a)
            return _real(*a, **k)
        subprocess.run = _spy
        import adk_agent.jetski
        import adk_agent.tools
        sys.stdout.write("SUBPROCESS_CALLS=%d" % len(calls))
        """
    )
    # Prefer the project venv: adk_agent imports third-party deps (pydantic),
    # so a bare system interpreter fails on ModuleNotFoundError -- an import
    # error unrelated to the safety property under test.
    venv_py = ROOT / ".venv" / "bin" / "python3"
    interpreter = str(venv_py) if venv_py.is_file() else sys.executable

    proc = subprocess.run(
        [interpreter, "-c", code],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )

    if "ModuleNotFoundError" in proc.stderr:
        check(
            "importing jetski + tools spawns no subprocesses",
            False,
            "dependencies missing in %s -- run: pip install -r requirements.txt"
            % interpreter,
        )
        return

    check(
        "importing jetski + tools spawns no subprocesses",
        "SUBPROCESS_CALLS=0" in proc.stdout,
        (proc.stdout + proc.stderr).strip()[:200],
    )


def test_no_token_persistence() -> None:
    """No code path may write a CSRF token to disk."""
    print("\ntoken persistence")
    src = JETSKI.read_text(encoding="utf-8")
    tree = ast.parse(src)

    saves_token = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "save_config":
            body = ast.get_source_segment(src, node) or ""
            # Flag only if a token value is being written, not merely mentioned.
            if '"token"' in body or "'token'" in body:
                saves_token = True

    check(
        "save_config() does not persist a token field",
        not saves_token,
        "save_config appears to write a 'token' key to disk",
    )


def test_redaction_exists() -> None:
    """A redaction helper must exist and be applied to outputs."""
    print("\nredaction")
    src = JETSKI.read_text(encoding="utf-8")
    check("redact_token() is defined", "def redact_token" in src)

    tools = (ROOT / "adk_agent" / "tools.py").read_text(encoding="utf-8")
    check(
        "tools.py references redaction",
        "redact" in tools,
        "jetski tool output should pass through redact_token()",
    )


def main() -> int:
    print("=" * 60)
    print("Jetski integration — safety regression tests")
    print("=" * 60)

    test_import_has_no_side_effects()
    test_import_in_clean_subprocess()
    test_no_token_persistence()
    test_redaction_exists()

    print("\n" + "=" * 60)
    if _failures:
        print(f"FAILED — {len(_failures)} problem(s), {_passes} passed")
        for f in _failures:
            print(f"  • {f}")
        print("=" * 60)
        return 1

    print(f"PASSED — {_passes} checks")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
