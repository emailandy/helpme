#!/usr/bin/env python3
"""
Generate a Jetski sidecar manifest for this checkout, on this machine.

WHY THIS IS GENERATED AND NOT CHECKED IN
----------------------------------------
A sidecar manifest must reference absolute paths (interpreter + entrypoint),
and those differ on every machine and every checkout. A committed manifest
would encode one developer's layout and silently break for everyone else.
So the manifest is generated locally at install time and written OUTSIDE the
repository, into the user's Jetski config directory.

WHAT THIS DOES NOT DO
---------------------
This does not enable subagent spawning by itself, and it never touches
credentials. It does not read, derive, or persist ANTIGRAVITY_CSRF_TOKEN or
any other secret. The sidecar supervisor provisions the runtime environment
(including ANTIGRAVITY_SIDECAR_WEB_PORT) to the processes it launches; that
provisioning is the framework's job, not ours.

Usage:
    python3 adk_agent/scripts/install_sidecar.py            # write manifest
    python3 adk_agent/scripts/install_sidecar.py --dry-run  # preview only
    python3 adk_agent/scripts/install_sidecar.py --uninstall
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict

SIDECAR_ID = "claude-coding-agent"
DISPLAY_NAME = "Claude Coding Agent"
DEFAULT_PORT = 8000


def repo_root() -> Path:
    """Absolute path to the repository root (two levels up from this file)."""
    return Path(__file__).resolve().parent.parent.parent


def sidecar_config_dir() -> Path:
    """
    User-level sidecar manifest directory.

    Honours GEMINI_CONFIG_HOME / XDG_CONFIG_HOME where set so the location is
    correct on machines that relocate their config trees.
    """
    if (override := os.environ.get("GEMINI_CONFIG_HOME")):
        return Path(override) / "sidecars"
    return Path.home() / ".gemini" / "config" / "sidecars"


def resolve_interpreter(root: Path) -> tuple[str, str]:
    """
    Pick the Python interpreter for the sidecar, preferring a project venv.

    Returns (absolute_path, human_readable_reason).

    The supervisor launches sidecars with an environment we do not control, so
    a bare "python3" is unreliable -- it may resolve to a system Python without
    this project's dependencies. An absolute path removes that ambiguity, which
    matches how the built-in manifests reference their binaries.
    """
    for candidate in (root / ".venv" / "bin" / "python3",
                      root / ".venv" / "bin" / "python",
                      root / "venv" / "bin" / "python3"):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate), f"project virtualenv ({candidate.parent.parent.name})"

    if sys.executable:
        return sys.executable, "interpreter running this installer"

    if (found := shutil.which("python3")):
        return found, "python3 from PATH"

    raise RuntimeError("could not resolve a Python interpreter")


def build_manifest(root: Path, interpreter: str, port: int = DEFAULT_PORT) -> Dict[str, Any]:
    """
    Construct the manifest.

    Schema mirrors the shipped built-in manifests under
    ~/.gemini/jetski/builtin/sidecars/*/sidecar.json, plus `ui_config.baseUrl`.

    baseUrl is REQUIRED for UI sidecars. The supervisor rejects and DELETES
    manifests without it -- its own diagnostic reads:

        sidecar %q: uiConfig requires a baseUrl
        (the client drops UI sidecars without one)

    The supervisor sets the process CWD to the sidecar's own folder, so the
    entrypoint is passed as an absolute path to remain correct regardless.
    """
    return {
        "command": interpreter,
        "args": [str(root / "run_ui.py"), "--no-browser"],
        "restart_policy": "always",
        "display_name": DISPLAY_NAME,
        "description": (
            "Claude Opus 5.0 coding assistant with repository ingestion, "
            "streaming chat, and codebase search."
        ),
        "has_web_ui": True,
        "env": {
            # Unbuffered so supervisor-captured logs appear immediately.
            "PYTHONUNBUFFERED": "1",
            # Guarantee `import adk_agent...` resolves regardless of the cwd
            # the supervisor chooses.
            "PYTHONPATH": str(root),
        },
        "ui_config": {
            "display_name": DISPLAY_NAME,
            # Required -- see docstring. The app honours the supervisor's
            # ANTIGRAVITY_SIDECAR_WEB_PORT at runtime; this is the fallback
            # origin the aux pane proxies to.
            "baseUrl": f"http://127.0.0.1:{port}",
            "views": [
                {"path": "/", "entrypoint": "SIDECAR_UI_ENTRYPOINT_AUX_PANE"}
            ],
        },
    }


def preflight(root: Path) -> list[str]:
    """Return a list of human-readable problems; empty means good to go."""
    problems: list[str] = []

    entry = root / "run_ui.py"
    if not entry.is_file():
        problems.append(f"entrypoint not found: {entry}")

    if not (root / "adk_agent").is_dir():
        problems.append(f"package directory not found: {root / 'adk_agent'}")

    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description="Install the Jetski sidecar manifest.")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the manifest and target path; write nothing")
    ap.add_argument("--uninstall", action="store_true",
                    help="remove a previously installed manifest")
    ap.add_argument("--force", action="store_true",
                    help="overwrite an existing manifest without prompting")
    args = ap.parse_args()

    root = repo_root()
    target_dir = sidecar_config_dir() / SIDECAR_ID
    target = target_dir / "sidecar.json"

    if args.uninstall:
        if target.exists():
            target.unlink()
            try:
                target_dir.rmdir()
            except OSError:
                pass  # non-empty; leave it
            print(f"✓ removed {target}")
        else:
            print(f"nothing to remove at {target}")
        return 0

    if (problems := preflight(root)):
        print("✗ cannot install:", file=sys.stderr)
        for p in problems:
            print(f"    - {p}", file=sys.stderr)
        return 1

    interpreter, reason = resolve_interpreter(root)
    manifest = build_manifest(root, interpreter)
    rendered = json.dumps(manifest, indent=2)

    print(f"repository : {root}")
    print(f"interpreter: {interpreter}")
    print(f"             ({reason})")
    print(f"target     : {target}\n")
    print(rendered + "\n")

    if args.dry_run:
        print("(--dry-run: nothing written)")
        return 0

    if target.exists() and not args.force:
        reply = input(f"{target} exists. Overwrite? [y/N] ").strip().lower()
        if reply not in ("y", "yes"):
            print("aborted.")
            return 1

    target_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(rendered + "\n", encoding="utf-8")
    print(f"✓ wrote {target}")
    print(
        "\nThe sidecar supervisor watches this directory continuously, so no\n"
        "restart is needed -- it should start the command within seconds.\n\n"
        "Verify it launched:\n"
        f"    ls ~/.gemini/antigravity/sidecar_data/{SIDECAR_ID}/logs/\n"
        "    pgrep -fl run_ui.py\n\n"
        "Then check the integration:\n"
        "    ./adk_agent/scripts/jetski_preflight.sh\n\n"
        "If the manifest DISAPPEARS, the supervisor rejected it. The most\n"
        "common cause is a malformed ui_config -- `baseUrl` is mandatory for\n"
        "UI sidecars and its absence causes silent deletion. Any validation\n"
        "reason is reported in the supervisor log, not on stdout.\n\n"
        "Note the two servers are distinct: the Antigravity hub\n"
        "(--subclient_type hub --enable_sidecars) owns the projects store and\n"
        "sidecar supervision; the per-window Jetski language servers\n"
        "(--subclient_type ide) do not, which is why agentapi calls aimed at\n"
        "them return 'projectsStore is nil'."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
