#!/usr/bin/env python3
"""
Launcher for Claude Opus 5.0 Coding Assistant Web UI.
Starts the FastAPI server on http://127.0.0.1:8000 and opens the browser.
"""

import argparse
import os
import sys
import webbrowser
import threading
import time
import uvicorn

from adk_agent.config import AgentConfig
from adk_agent.server import create_app


def open_browser(url: str):
    time.sleep(1.2)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description="Launch Claude Opus 5.0 Coding Assistant Web UI")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Host address (default: 127.0.0.1)")
    # When launched by the Jetski sidecar supervisor, the port is assigned by the
    # framework via ANTIGRAVITY_SIDECAR_WEB_PORT and MUST be honoured -- the
    # supervisor proxies the aux pane to that exact port. An explicit --port
    # always wins so manual invocation is unaffected.
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("ANTIGRAVITY_SIDECAR_WEB_PORT") or 8000),
        help="Port number (default: $ANTIGRAVITY_SIDECAR_WEB_PORT, else 8000)",
    )
    parser.add_argument("-r", "--repo", type=str, default=None, help="Initial repository path to load")
    parser.add_argument("-p", "--project", type=str, default=None, help="GCP Project ID (default: 'nodepeel')")
    parser.add_argument("-m", "--model", type=str, default=None, help="Claude Model ID (default: 'claude-opus-5')")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open the web browser")

    args = parser.parse_args()

    config_kwargs = {}
    if args.repo:
        config_kwargs["repo_path"] = args.repo
    if args.project:
        config_kwargs["project_id"] = args.project
    if args.model:
        config_kwargs["model_id"] = args.model

    config = AgentConfig(**config_kwargs)
    app = create_app(config=config)

    url = f"http://{args.host}:{args.port}"
    print("\n" + "=" * 65)
    print(" 🚀 Claude Opus 5.0 Coding Assistant — Web UI (ADK)")
    print(f" 🌐 Running at: {url}")
    print(f" 🎯 Model: {config.model_id} | Project: {config.project_id}")
    print("=" * 65 + "\n")

    # Under the sidecar supervisor the UI is surfaced in the IDE aux pane, so
    # spawning a system browser would be wrong (and headless hosts have none).
    running_as_sidecar = bool(os.environ.get("ANTIGRAVITY_SIDECAR_WEB_PORT"))
    if running_as_sidecar:
        print(" 🔌 Sidecar mode detected — serving to IDE aux pane, not opening browser.")

    if not args.no_browser and not running_as_sidecar:
        threading.Thread(target=open_browser, args=(url,), daemon=True).start()

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
