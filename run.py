#!/usr/bin/env python3
"""
Main Entrypoint for the Claude Opus 5.0 Coding Assistant Agent (ADK).
"""

import argparse
import sys
from adk_agent.config import AgentConfig
from adk_agent.cli import AgentCLI


def main():
    parser = argparse.ArgumentParser(
        description="Claude Opus 5.0 Coding Assistant Agent (ADK on Vertex AI)"
    )
    parser.add_argument(
        "-r", "--repo",
        type=str,
        default=None,
        help="Path to the repository to scan and ingest into memory."
    )
    parser.add_argument(
        "-p", "--project",
        type=str,
        default=None,
        help="Google Cloud Project ID (defaults to 'nodepeel' or VERTEX_PROJECT_ID env)."
    )
    parser.add_argument(
        "-l", "--location",
        type=str,
        default=None,
        help="Vertex AI Location ID (defaults to 'global' or VERTEX_LOCATION_ID env)."
    )
    parser.add_argument(
        "-m", "--model",
        type=str,
        default=None,
        help="Model ID (defaults to 'claude-opus-5' or VERTEX_MODEL_ID env)."
    )
    parser.add_argument(
        "-e", "--endpoint",
        type=str,
        default=None,
        help="Vertex AI Endpoint (defaults to 'aiplatform.googleapis.com')."
    )
    parser.add_argument(
        "--ui",
        action="store_true",
        help="Launch the interactive Web UI instead of terminal CLI."
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for Web UI (default: 8000)."
    )

    args = parser.parse_args()

    # Build config overrides
    config_kwargs = {}
    if args.project:
        config_kwargs["project_id"] = args.project
    if args.location:
        config_kwargs["location_id"] = args.location
    if args.model:
        config_kwargs["model_id"] = args.model
    if args.endpoint:
        config_kwargs["endpoint"] = args.endpoint
    if args.repo:
        config_kwargs["repo_path"] = args.repo
    if args.no_stream:
        config_kwargs["enable_streaming"] = False

    config = AgentConfig(**config_kwargs)

    if args.ui:
        from adk_agent.server import create_app
        import uvicorn
        import webbrowser
        import threading
        import time

        app = create_app(config=config)
        url = f"http://127.0.0.1:{args.port}"
        print(f"\n🚀 Launching Claude Opus Web UI on {url} ...\n")
        threading.Thread(target=lambda: (time.sleep(1), webbrowser.open(url)), daemon=True).start()
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="info")
    else:
        cli = AgentCLI(config=config)
        cli.start(initial_repo_path=args.repo)


if __name__ == "__main__":
    main()
