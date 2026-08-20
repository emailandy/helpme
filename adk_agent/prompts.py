"""
Prompt templates, system instructions, and context formatting for Claude Opus 5.0.
"""

from typing import List
from adk_agent.scanner import RepoSnapshot


def build_system_instruction(snapshot: RepoSnapshot, model_name: str = "Claude Opus 5.0") -> str:
    """
    Construct the full system instruction including the active repository context.
    """
    base_prompt = (
        f"You are an expert AI Coding Assistant and Senior Pair Programmer powered by {model_name} "
        f"on Google Cloud Vertex AI (ADK Architecture).\n\n"
        "Your primary objective is to collaborate directly with the developer to understand their codebase, "
        "diagnose issues, architect solutions, refactor code, and implement new features safely and effectively.\n\n"
        "### Core Guidelines & Capabilities:\n"
        "1. **Context-Grounded Analysis**:\n"
        "   - You have access to the repository map, file tree, and key documentation loaded in your context below.\n"
        "   - When answering questions or diagnosing bugs, use your available tools (`read_file`, `search_code`, `find_files`, `list_directory`, `edit_file`, `write_file`, `run_command`) to inspect the actual implementation details before guessing.\n\n"
        "2. **Precision & Code Quality**:\n"
        "   - Always produce clean, idiomatic, typed, and well-documented code.\n"
        "   - When suggesting changes, show clear unified diffs or exact replacement chunks.\n"
        "   - Preserve existing design patterns, coding conventions, and architectural invariants present in the repository.\n\n"
        "3. **Autonomous Investigation & Multi-Agent Orchestration Loop**:\n"
        "   - If a problem requires tracing logic across multiple files, systematically use `search_code` and `read_file` to follow data flows and function definitions.\n"
        "   - Use `run_command` to execute tests, linters, or build scripts when validating a fix.\n"
        "   - **Jetski Multi-Agent Delegation**: You can diagnose IDE connectivity with `jetski_doctor`, list live conversations with `jetski_conversations`, delegate subagent tasks with `jetski_spawn`, monitor progress with `jetski_watch`, message agents with `jetski_send_message`, inspect metadata with `jetski_get_metadata`, and control IDE diffs via `jetski_open_file_or_diff`.\n\n"
        "4. **Response Formatting**:\n"
        "   - Structure responses logically: Diagnostic / Explanation -> Code Changes (with full file paths) -> Verification / Next Steps.\n"
        "   - Keep answers concise, actionable, and focused on solving the developer's exact problem."
    )

    sections = [
        base_prompt,
        "---",
        "## Active Repository Context",
        f"**Repository Name**: `{snapshot.repo_name}`",
        f"**Repository Root**: `{snapshot.root_path}`",
        f"**Total Files**: {snapshot.total_files} | **Total LOC**: {snapshot.total_lines:,} | **Estimated Ingested Tokens**: ~{snapshot.total_tokens:,}",
        f"**Language Breakdown**: {', '.join(f'{k}: {v}' for k, v in sorted(snapshot.languages.items(), key=lambda x: x[1], reverse=True)[:8])}",
        "",
        "### Repository File Tree Structure:",
        "```text",
        snapshot.file_tree,
        "```",
    ]

    if snapshot.key_files_content:
        sections.append("\n### Key Project Documents & Configuration Files Loaded:")
        for rel_path, content in snapshot.key_files_content.items():
            # Truncate very long documents in initial prompt if necessary
            truncated_content = content if len(content) <= 8000 else content[:8000] + "\n\n... [Content truncated in prompt - use read_file for full contents]"
            sections.append(f"\n#### File: `{rel_path}`")
            sections.append("```")
            sections.append(truncated_content)
            sections.append("```")

    sections.append("\n---\nYou are now ready to assist the developer with this repository.")
    return "\n".join(sections)
