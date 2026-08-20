"""
Agent Tool Definitions and Registry for Claude Opus 5.0 Function Calling.
"""

import os
import re
import fnmatch
import shutil
import time
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from adk_agent.scanner import RepoSnapshot
import adk_agent.jetski as jetski


# Tool definitions conforming to Anthropic Claude Tool Schema
TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "read_file",
        "description": "Read the contents of a file in the repository. Supports line range slicing.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the file (relative to repository root or absolute)."
                },
                "start_line": {
                    "type": "integer",
                    "description": "Optional 1-indexed starting line number."
                },
                "end_line": {
                    "type": "integer",
                    "description": "Optional 1-indexed ending line number (inclusive)."
                }
            },
            "required": ["file_path"]
        }
    },
    {
        "name": "search_code",
        "description": "Search for code patterns, symbols, functions, or text across the entire repository.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search pattern, keyword, or regex to look for."
                },
                "is_regex": {
                    "type": "boolean",
                    "description": "Whether to treat query as a regular expression. Defaults to false."
                },
                "case_sensitive": {
                    "type": "boolean",
                    "description": "Whether the search is case-sensitive. Defaults to false."
                },
                "file_pattern": {
                    "type": "string",
                    "description": "Optional glob filter for file paths, e.g. '*.py' or 'src/*'."
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "list_directory",
        "description": "List files and subdirectories in a specific folder within the repository.",
        "input_schema": {
            "type": "object",
            "properties": {
                "dir_path": {
                    "type": "string",
                    "description": "Subdirectory path relative to repo root (e.g. 'src/services' or '.' for root)."
                }
            },
            "required": ["dir_path"]
        }
    },
    {
        "name": "find_files",
        "description": "Find files in the repository matching a name pattern or extension.",
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Glob pattern to match file names (e.g., '*test*.py', 'config.json')."
                }
            },
            "required": ["pattern"]
        }
    },
    {
        "name": "write_file",
        "description": "Create a new file or completely overwrite an existing file with new content.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the file to create or overwrite."
                },
                "content": {
                    "type": "string",
                    "description": "The complete text content to write."
                }
            },
            "required": ["file_path", "content"]
        }
    },
    {
        "name": "edit_file",
        "description": "Make a precise replacement of a specific code snippet inside an existing file.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the file to edit."
                },
                "target_snippet": {
                    "type": "string",
                    "description": "The exact existing text chunk to replace."
                },
                "replacement_snippet": {
                    "type": "string",
                    "description": "The new text to replace the target chunk with."
                }
            },
            "required": ["file_path", "target_snippet", "replacement_snippet"]
        }
    },
    {
        "name": "run_command",
        "description": "Run a shell command within the repository root (e.g. running tests, linters, git status).",
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "The shell command to execute."
                },
                "timeout_seconds": {
                    "type": "integer",
                    "description": "Maximum execution time in seconds. Defaults to 30."
                }
            },
            "required": ["command"]
        }
    },
    {
        "name": "get_repo_map",
        "description": "Get the high-level repository directory map, metrics, and loaded files summary.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "jetski_doctor",
        "description": "Diagnose the Jetski IDE environment, probe listening ports, check orchestration environment variables (ANTIGRAVITY_LS_ADDRESS, ANTIGRAVITY_CSRF_TOKEN with redaction), and identify the working language server address. Returns actionable remediation steps if the IDE is not running.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "jetski_conversations",
        "description": "List recent Jetski conversation UUIDs from the state database (state.vscdb) with last-activity timestamps in local time, sorted newest first, marking the newest as the likely live conversation for subagent delegation.",
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Optional maximum number of conversations to return (defaults to 10)."
                }
            },
            "required": []
        }
    },
    {
        "name": "jetski_spawn",
        "description": "Spawn a new isolated autonomous Jetski subagent conversation using the Jetski CLI (agentapi new-conversation).",
        "input_schema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "The exact actionable prompt/instructions for the subagent. Will not be summarized or altered."
                },
                "title": {
                    "type": "string",
                    "description": "Optional short title for the subagent task conversation."
                },
                "model": {
                    "type": "string",
                    "description": "Optional model tier to run the task with: 'flash_lite', 'flash', or 'pro'."
                },
                "role": {
                    "type": "string",
                    "description": "Subagent role or profile name (e.g. 'Engineer', 'reviewer', 'coder'). Defaults to 'Engineer'."
                },
                "project_id": {
                    "type": "string",
                    "description": "Optional Jetski project UUID. Defaults to resolved workspace project or 'outside-of-project'."
                }
            },
            "required": ["prompt"]
        }
    },
    {
        "name": "jetski_relay_injection",
        "description": "Gated fallback: Relay an instruction into an EXISTING active conversation via send-message instead of creating an isolated subagent. Requires explicit allow_relay: true.",
        "input_schema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "The prompt to relay into the existing conversation."
                },
                "allow_relay": {
                    "type": "boolean",
                    "description": "Must be set to true to confirm injecting into an existing conversation rather than isolated spawning."
                },
                "title": {
                    "type": "string",
                    "description": "Optional short title for the relayed task notification."
                },
                "role": {
                    "type": "string",
                    "description": "Subagent role name (e.g. 'Engineer'). Defaults to 'Engineer'."
                },
                "conversation_id": {
                    "type": "string",
                    "description": "Optional target conversation UUID. Defaults to newest live conversation found."
                }
            },
            "required": ["prompt", "allow_relay"]
        }
    },
    {
        "name": "jetski_watch",
        "description": "Poll the repository for git status changes and new commits to monitor subagent execution progress. Stops when HEAD changes (subagent committed) or when timeout expires. HONESTY NOTICE: Detects commits and status changes, NOT task stalls. A human must supervise if an agent loops without committing.",
        "input_schema": {
            "type": "object",
            "properties": {
                "timeout_minutes": {
                    "type": "number",
                    "description": "Maximum monitoring duration in minutes (defaults to 15)."
                },
                "interval_seconds": {
                    "type": "number",
                    "description": "Polling interval in seconds (defaults to 45)."
                }
            },
            "required": []
        }
    },
    {
        "name": "jetski_send_message",
        "description": "Send a message or follow-up instruction to another Jetski agent or conversation (agentapi send-message) to communicate with each other.",
        "input_schema": {
            "type": "object",
            "properties": {
                "recipient_id": {
                    "type": "string",
                    "description": "The Jetski conversation ID of the agent to send the message to."
                },
                "content": {
                    "type": "string",
                    "description": "The message text or instruction content to transmit."
                },
                "title": {
                    "type": "string",
                    "description": "Optional notification title."
                }
            },
            "required": ["recipient_id", "content"]
        }
    },
    {
        "name": "jetski_get_metadata",
        "description": "Inspect conversation metadata and status for a Jetski task (agentapi get-conversation-metadata).",
        "input_schema": {
            "type": "object",
            "properties": {
                "conversation_id": {
                    "type": "string",
                    "description": "The Jetski conversation ID to inspect."
                }
            },
            "required": ["conversation_id"]
        }
    },
    {
        "name": "jetski_open_file_or_diff",
        "description": "Control the Jetski editor to open a file at a specific line or open a side-by-side diff comparison in the IDE.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the primary file to open or compare."
                },
                "line_number": {
                    "type": "integer",
                    "description": "Optional 1-indexed line number to jump to."
                },
                "diff_file_path": {
                    "type": "string",
                    "description": "Optional second file path to open in a side-by-side diff comparison."
                }
            },
            "required": ["file_path"]
        }
    },
    {
        "name": "jetski_new_task",
        "description": "Spawn and assign an autonomous agent task in Jetski using the Jetski CLI (agentapi new-conversation). Can delegate subtasks to other agents in the workspace.",
        "input_schema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "The clear, actionable task instructions or prompt for the Jetski agent."
                },
                "title": {
                    "type": "string",
                    "description": "Optional short descriptive title for the task conversation."
                },
                "model": {
                    "type": "string",
                    "description": "Optional model tier to run the task with: 'flash_lite', 'flash', or 'pro'."
                },
                "profile": {
                    "type": "string",
                    "description": "Optional agent profile name, e.g. 'reviewer' or 'coder'."
                }
            },
            "required": ["prompt"]
        }
    }
]


class ToolExecutor:
    """Executes agent tools safely against the scanned repository."""

    def __init__(self, snapshot: RepoSnapshot):
        self.snapshot = snapshot
        self.root_path = Path(snapshot.root_path).resolve()

    def _resolve_path(self, rel_or_abs: str) -> Path:
        """Resolve a given path securely within the repository root."""
        p = Path(rel_or_abs)
        if p.is_absolute():
            resolved = p.resolve()
        else:
            resolved = (self.root_path / p).resolve()
        return resolved

    def execute(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        """Dispatch and execute tool call."""
        handler = getattr(self, f"_tool_{tool_name}", None)
        if not handler:
            return f"Error: Tool '{tool_name}' is not recognized."
        try:
            return handler(**arguments)
        except Exception as e:
            return f"Error executing tool '{tool_name}': {type(e).__name__}: {str(e)}"

    def _tool_read_file(self, file_path: str, start_line: Optional[int] = None, end_line: Optional[int] = None) -> str:
        target = self._resolve_path(file_path)
        if not target.exists() or not target.is_file():
            return f"Error: File '{file_path}' does not exist."

        try:
            with open(target, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()

            total_lines = len(lines)
            if start_line is not None or end_line is not None:
                s = max(1, start_line or 1) - 1
                e = min(total_lines, end_line or total_lines)
                sliced_lines = lines[s:e]
                formatted = "".join(f"{s + idx + 1:4d} | {line}" for idx, line in enumerate(sliced_lines))
                return f"File: {file_path} (Lines {s+1} to {e} of {total_lines}):\n\n{formatted}"
            else:
                formatted = "".join(f"{idx + 1:4d} | {line}" for idx, line in enumerate(lines))
                return f"File: {file_path} ({total_lines} lines):\n\n{formatted}"
        except Exception as e:
            return f"Error reading '{file_path}': {str(e)}"

    def _tool_search_code(
        self,
        query: str,
        is_regex: bool = False,
        case_sensitive: bool = False,
        file_pattern: Optional[str] = None
    ) -> str:
        matches = []
        flags = 0 if case_sensitive else re.IGNORECASE

        try:
            pattern = re.compile(query if is_regex else re.escape(query), flags)
        except re.error as e:
            return f"Invalid regex pattern '{query}': {str(e)}"

        for rel_path, file_info in self.snapshot.all_files.items():
            if file_pattern and not fnmatch.fnmatch(rel_path, file_pattern):
                continue

            content = file_info.content
            if content is None:
                # Read on demand if not cached
                try:
                    with open(file_info.abs_path, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                except Exception:
                    continue

            for line_idx, line in enumerate(content.splitlines(), start=1):
                if pattern.search(line):
                    matches.append(f"{rel_path}:{line_idx}: {line.strip()}")
                    if len(matches) >= 50:
                        break
            if len(matches) >= 50:
                break

        if not matches:
            return f"No matches found for query '{query}'."

        result = f"Found {len(matches)} match(es):\n" + "\n".join(matches)
        if len(matches) >= 50:
            result += "\n\n(Results capped at 50 matches)"
        return result

    def _tool_list_directory(self, dir_path: str = ".") -> str:
        target = self._resolve_path(dir_path)
        if not target.exists() or not target.is_dir():
            return f"Error: Directory '{dir_path}' does not exist."

        entries = []
        try:
            for item in sorted(target.iterdir()):
                rel = str(item.relative_to(self.root_path))
                if item.is_dir():
                    entries.append(f"📁 {item.name}/ ({rel})")
                else:
                    size = item.stat().st_size
                    entries.append(f"📄 {item.name} ({size} bytes)")
            return f"Contents of '{dir_path}':\n" + "\n".join(entries)
        except Exception as e:
            return f"Error listing directory '{dir_path}': {str(e)}"

    def _tool_find_files(self, pattern: str) -> str:
        matched = []
        for rel_path in self.snapshot.all_files.keys():
            if fnmatch.fnmatch(rel_path, pattern) or fnmatch.fnmatch(Path(rel_path).name, pattern):
                matched.append(rel_path)

        if not matched:
            return f"No files matched pattern '{pattern}'."
        return f"Matched {len(matched)} file(s):\n" + "\n".join(sorted(matched))

    def _tool_write_file(self, file_path: str, content: str) -> str:
        target = self._resolve_path(file_path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(content)

            # Update in-memory snapshot
            rel_path = str(target.relative_to(self.root_path))
            line_count = content.count("\n") + (1 if content else 0)
            from adk_agent.scanner import FileInfo
            self.snapshot.all_files[rel_path] = FileInfo(
                rel_path=rel_path,
                abs_path=str(target),
                extension=target.suffix.lower(),
                size_bytes=len(content.encode("utf-8")),
                line_count=line_count,
                content=content,
                estimated_tokens=max(1, len(content) // 4)
            )
            return f"Successfully wrote {len(content)} bytes ({line_count} lines) to '{file_path}'."
        except Exception as e:
            return f"Error writing to file '{file_path}': {str(e)}"

    def _tool_edit_file(self, file_path: str, target_snippet: str, replacement_snippet: str) -> str:
        target = self._resolve_path(file_path)
        if not target.exists() or not target.is_file():
            return f"Error: File '{file_path}' does not exist."

        try:
            with open(target, "r", encoding="utf-8") as f:
                content = f.read()

            if target_snippet not in content:
                return (
                    f"Error: Target snippet not found in '{file_path}'. "
                    "Make sure the indentation, spacing, and characters match exactly."
                )

            count = content.count(target_snippet)
            if count > 1:
                return (
                    f"Error: Target snippet found {count} times in '{file_path}'. "
                    "Please provide a more specific, unique snippet to avoid ambiguous replacement."
                )

            new_content = content.replace(target_snippet, replacement_snippet, 1)
            with open(target, "w", encoding="utf-8") as f:
                f.write(new_content)

            # Update cache
            rel_path = str(target.relative_to(self.root_path))
            if rel_path in self.snapshot.all_files:
                finfo = self.snapshot.all_files[rel_path]
                finfo.content = new_content
                finfo.line_count = new_content.count("\n") + 1
                finfo.size_bytes = len(new_content.encode("utf-8"))

            return f"Successfully edited '{file_path}'. Replaced unique snippet."
        except Exception as e:
            return f"Error editing file '{file_path}': {str(e)}"

    def _tool_run_command(self, command: str, timeout_seconds: int = 30) -> str:
        # Prevent dangerous wipeouts
        blocked_prefixes = ["rm -rf /", "mkfs", "dd if="]
        if any(b in command for b in blocked_prefixes):
            return f"Error: Command '{command}' was blocked for safety reasons."

        try:
            result = subprocess.run(
                command,
                shell=True,
                cwd=str(self.root_path),
                capture_output=True,
                text=True,
                timeout=timeout_seconds
            )
            stdout = result.stdout.strip()
            stderr = result.stderr.strip()
            code = result.returncode

            out = []
            out.append(f"Exit Code: {code}")
            if stdout:
                out.append(f"STDOUT:\n{stdout}")
            if stderr:
                out.append(f"STDERR:\n{stderr}")
            if not stdout and not stderr:
                out.append("(No output)")

            return "\n\n".join(out)
        except subprocess.TimeoutExpired:
            return f"Command timed out after {timeout_seconds} seconds."
        except Exception as e:
            return f"Error executing command: {str(e)}"

    def _tool_get_repo_map(self) -> str:
        return (
            f"Repository Map:\n"
            f"{self.snapshot.get_summary_text()}\n\n"
            f"File Tree Structure:\n"
            f"{self.snapshot.file_tree}"
        )

    def _tool_jetski_doctor(self) -> str:
        """
        Probe ports, classify each by error strings, report set env vars (token redacted),
        and identify the working address. If IDE is not running, return remediation message.
        """
        try:
            env_data = jetski.read_env(str(self.root_path))
            candidate_ports = jetski.discover_ports(repo_root=str(self.root_path))

            lines = ["# 🩺 Jetski Environment Diagnostic Report\n"]

            # 1. Environment & Resolution
            lines.append("### Orchestration Resolution & Environment")
            lines.append("| Variable / Parameter | Status | Value |")
            lines.append("| :--- | :--- | :--- |")

            source_icon = {
                "env": "⚡ (Environment Variable)",
                "manual": "🛠️ (Manual Override)",
                "auto": "🤖 (Auto-Discovery)",
                "none": "❌ (None)"
            }.get(env_data.get("source"), "⚪")
            lines.append(f"| Credential Source | `{env_data.get('source')}` | {source_icon} |")

            if env_data.get("pid"):
                lines.append(f"| Language Server PID | ℹ️ | `{env_data.get('pid')}` |")

            ws_match_text = "✅ Matched current repository" if env_data.get("workspace_match") else "⚠️ Mismatched workspace"
            ws_tag = env_data.get("workspace") or "(none)"
            lines.append(f"| Workspace Tag | {ws_match_text} | `{ws_tag}` |")

            ls_addr = env_data.get("ANTIGRAVITY_LS_ADDRESS") or "(not set)"
            lines.append(f"| `ANTIGRAVITY_LS_ADDRESS` | {'✅ Set' if env_data.get('is_ls_address_set') else '⚠️ Not Set'} | `{ls_addr}` |")

            csrf_status = "✅ Set (Redacted)" if env_data.get("is_csrf_token_set") else "❌ Missing"
            lines.append(f"| `ANTIGRAVITY_CSRF_TOKEN` | {csrf_status} | `[REDACTED]` |")

            proj_id = env_data.get("ANTIGRAVITY_PROJECT_ID") or "(not set)"
            lines.append(f"| `ANTIGRAVITY_PROJECT_ID` | {'ℹ️ Set' if env_data.get('ANTIGRAVITY_PROJECT_ID') else '⚪ Optional'} | `{proj_id}` |")

            conv_id = env_data.get("ANTIGRAVITY_CONVERSATION_ID") or "(not set)"
            lines.append(f"| `ANTIGRAVITY_CONVERSATION_ID` | {'ℹ️ Set' if env_data.get('ANTIGRAVITY_CONVERSATION_ID') else '⚪ Optional'} | `{conv_id}` |")

            # 2. Port Discovery
            lines.append("\n### Candidate Listening Ports (lsof probe)")
            working_addr = None
            if candidate_ports:
                lines.append("| Address | Status | Classification |")
                lines.append("| :--- | :--- | :--- |")
                for p in candidate_ports:
                    status_icon = "🟢" if p.get("is_working") else ("🟡" if p.get("status") == "invalid_token" else "⚪")
                    lines.append(f"| `{p.get('address')}` | {status_icon} `{p.get('status')}` | {p.get('classification')} |")
                    if p.get("is_working") and not working_addr:
                        working_addr = p.get("address")
            else:
                lines.append("*(No candidate listening ports found matching IDE processes)*")

            # 3. Overall Health & Recommendation
            lines.append("\n### Diagnostic Summary")
            if working_addr:
                lines.append(f"✅ **Working Jetski Language Server**: `{working_addr}`")
                if not env_data.get("is_csrf_token_set"):
                    lines.append("⚠️ `ANTIGRAVITY_CSRF_TOKEN` is not set in current process environment.")
                else:
                    lines.append("✅ Authentication token verified and working.")
            else:
                lines.append("❌ **No active working language server identified.**")
                lines.append("\n**Remediation Instructions:**")
                lines.append("1. Verify the Jetski / Antigravity IDE is currently running on this machine.")
                lines.append("2. Open a terminal inside the IDE to obtain session credentials:")
                lines.append("   ```bash\n   env | grep -iE 'ANTIGRAVITY|CSRF'\n   ```")
                lines.append("3. Export `ANTIGRAVITY_LS_ADDRESS` and `ANTIGRAVITY_CSRF_TOKEN` into your environment.")
                lines.append("*(Note: Listening ports and CSRF tokens rotate on IDE restart).*")

            return "\n".join(lines)
        except Exception as e:
            return f"Error running jetski_doctor diagnostic: {str(e)}"

    def _tool_jetski_conversations(self, limit: int = 10) -> str:
        """
        List conversation UUIDs with last-activity timestamps in local time, newest first,
        marking the newest as the likely live one.
        """
        try:
            convs = jetski.list_conversations(limit=limit)
            if not convs:
                db_path = jetski.get_default_state_db_path()
                return (
                    f"No Jetski conversation history found in state database.\n"
                    f"Checked database path: {db_path or 'Standard Application Support paths'}\n\n"
                    f"If the IDE is running, start or focus a conversation tab in the Jetski IDE window."
                )

            lines = ["# 💬 Recent Jetski Conversations\n"]
            lines.append("| Status | Conversation ID | Last Activity (Local Time) |")
            lines.append("| :--- | :--- | :--- |")

            for idx, c in enumerate(convs):
                status = "🟢 **LIKELY LIVE**" if idx == 0 else "⚪ Dormant"
                lines.append(f"| {status} | `{c.get('id')}` | {c.get('last_finished_iso')} |")

            live_id = convs[0]["id"]
            lines.append(f"\n💡 **Recommendation**: Use `{live_id}` for subagent relay spawning via `jetski_spawn`.")
            return "\n".join(lines)
        except Exception as e:
            return f"Error retrieving Jetski conversations: {str(e)}"

    def _tool_jetski_spawn(
        self,
        prompt: str,
        title: Optional[str] = None,
        model: Optional[str] = None,
        role: str = "Engineer",
        project_id: Optional[str] = None,
    ) -> str:
        """
        Spawn an isolated autonomous subagent conversation using `agentapi new-conversation`.
        """
        try:
            notification_title = title or f"Autonomous Subagent Task ({role})"
            res = jetski.new_conversation(
                prompt=prompt,
                title=notification_title,
                model=model,
                profile=role,
                project_id=project_id,
                repo_root=str(self.root_path)
            )

            if not res.get("success"):
                err_msg = res.get("stderr") or res.get("stdout") or "Unknown error"
                return (
                    f"Failed to spawn isolated subagent conversation:\n"
                    f"{err_msg}\n\n"
                    f"Tip: Run `jetski_doctor` to verify your language server address and CSRF token."
                )

            conv_id = res.get("conversation_id", "")
            return (
                f"✅ **Isolated Subagent Spawned Successfully**\n\n"
                f"- **New Conversation ID**: `{conv_id or 'Created'}`\n"
                f"- **Role / Profile**: `{role}`\n"
                f"- **Model**: `{model or 'default'}`\n"
                f"- **Title**: {notification_title}\n\n"
                f"💡 Next step: Monitor subagent execution in this repo using `jetski_watch`."
            )
        except Exception as e:
            return f"Error executing jetski_spawn: {str(e)}"

    def _tool_jetski_relay_injection(
        self,
        prompt: str,
        allow_relay: bool = False,
        title: Optional[str] = None,
        role: str = "Engineer",
        conversation_id: Optional[str] = None
    ) -> str:
        """
        Gated legacy relay: inject prompt into an existing active conversation.
        """
        if not allow_relay:
            return (
                "⚠️ Relay injection blocked: `allow_relay` was not set to `true`.\n"
                "To create a new isolated subagent, use `jetski_spawn` instead. "
                "Relay injection is only intended for injecting instructions into an existing session."
            )
        try:
            target_id = conversation_id or jetski.get_live_conversation()
            if not target_id:
                return (
                    "Error: No active Jetski conversation found to relay through.\n"
                    "Please provide an explicit conversation_id or use `jetski_spawn` for isolated subagents."
                )

            wrapped_prompt = jetski.wrap_relay(prompt=prompt, role=role)
            notification_title = title or f"Delegated Subagent Task ({role})"

            res = jetski.send_message(
                conv_id=target_id,
                content=wrapped_prompt,
                title=notification_title,
                repo_root=str(self.root_path)
            )

            if not res.get("success"):
                err_msg = res.get("stderr") or res.get("stdout") or "Unknown error"
                return (
                    f"Failed to relay subagent spawn message to conversation `{target_id}`:\n"
                    f"{err_msg}\n\n"
                    f"Tip: Run `jetski_doctor` to verify your language server address and CSRF token."
                )

            return (
                f"✅ **Subagent Instruction Relayed to Existing Conversation**\n\n"
                f"- **Target Conversation ID**: `{target_id}`\n"
                f"- **Role**: `{role}`\n"
                f"- **Title**: {notification_title}\n\n"
                f"**Relayed Envelope:**\n"
                f"```text\n{wrapped_prompt}\n```\n\n"
                f"💡 Next step: Monitor subagent execution in this repo using `jetski_watch`."
            )
        except Exception as e:
            return f"Error executing jetski_relay_injection: {str(e)}"

    def _tool_jetski_watch(
        self,
        timeout_minutes: float = 15.0,
        interval_seconds: float = 45.0
    ) -> str:
        """
        Poll `git status --short` and `git log --oneline -1` in the target repo.
        Return a timestamped log. Stop when HEAD changes (agent committed) or on timeout.

        HONESTY NOTICE:
        This detects git commits and working tree modifications, NOT task stalls.
        If an agent runs in a reasoning loop or generates scratch files without committing,
        watch cannot detect that stall; human supervision is required.
        """
        start_time = time.time()
        max_duration = max(1.0, float(timeout_minutes) * 60.0)
        interval = max(1.0, float(interval_seconds))

        def get_git_head() -> Tuple[str, str]:
            try:
                r = subprocess.run(
                    ["git", "log", "--oneline", "-1"],
                    cwd=str(self.root_path),
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                    check=False
                )
                out = r.stdout.strip()
                if not out:
                    return ("", "(no commits)")
                parts = out.split(" ", 1)
                return (parts[0], parts[1] if len(parts) > 1 else "")
            except Exception as e:
                return ("", f"Error: {e}")

        def get_git_status() -> str:
            try:
                r = subprocess.run(
                    ["git", "status", "--short"],
                    cwd=str(self.root_path),
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                    check=False
                )
                return r.stdout.strip()
            except Exception as e:
                return f"Error: {e}"

        initial_hash, initial_msg = get_git_head()
        initial_status = get_git_status()

        log_entries: List[str] = []
        poll_count = 0
        agent_committed = False
        final_hash = initial_hash
        final_msg = initial_msg

        log_entries.append(
            f"[{datetime.now().strftime('%H:%M:%S')}] Started watch. Initial HEAD: `{initial_hash}` ({initial_msg})"
        )
        if initial_status:
            status_lines = len(initial_status.splitlines())
            log_entries.append(f"  Initial uncommitted changes: {status_lines} file(s)")

        while (time.time() - start_time) < max_duration:
            time.sleep(interval)
            poll_count += 1
            curr_hash, curr_msg = get_git_head()
            curr_status = get_git_status()
            now_str = datetime.now().strftime("%H:%M:%S")

            if curr_hash and curr_hash != initial_hash:
                agent_committed = True
                final_hash = curr_hash
                final_msg = curr_msg
                log_entries.append(
                    f"[{now_str}] 🎯 **HEAD CHANGED**: Commit landed `{curr_hash}` — {curr_msg}"
                )
                break

            status_summary = f"{len(curr_status.splitlines())} modified/untracked file(s)" if curr_status else "clean working tree"
            log_entries.append(f"[{now_str}] Poll #{poll_count}: HEAD unchanged (`{curr_hash}`), {status_summary}")

        elapsed_sec = int(time.time() - start_time)
        lines = ["# ⏱️ Jetski Subagent Watch Log\n"]
        lines.extend(log_entries)
        lines.append(f"\n**Elapsed Time**: {elapsed_sec}s / {int(max_duration)}s limit")

        if agent_committed:
            lines.append(f"\n🎉 **Subagent Completed**: Detected new commit `{final_hash}` ({final_msg}).")
        else:
            lines.append(f"\n⚠️ **Watch Concluded (Timeout / No Commit)**: HEAD remained at `{initial_hash}`.")
            lines.append(
                "\n> **Honesty Notice**: `jetski_watch` detects git commits and working tree status. "
                "It cannot detect if an agent is stalled, stuck in reasoning loops, or generating scratch files "
                "without committing. If the subagent did not commit, inspect its conversation tab in Jetski."
            )

        return "\n".join(lines)

    def _tool_jetski_send_message(
        self,
        recipient_id: str,
        content: str,
        title: Optional[str] = None
    ) -> str:
        """Send a message/instruction to another Jetski agent or conversation."""
        res = jetski.send_message(
            conv_id=recipient_id,
            content=content,
            title=title,
            repo_root=str(self.root_path)
        )
        if res.get("success"):
            return f"Successfully sent message to Jetski conversation {recipient_id}:\n{res.get('stdout') or 'Message delivered.'}"
        else:
            return f"Error sending message to Jetski conversation {recipient_id} (exit {res.get('exit_code')}):\n{res.get('stderr') or res.get('stdout')}"

    def _tool_jetski_new_task(
        self,
        prompt: str,
        title: Optional[str] = None,
        model: Optional[str] = None,
        profile: Optional[str] = None
    ) -> str:
        """
        Spawn an autonomous agent task in Jetski using `agentapi new-conversation`.
        """
        return self._tool_jetski_spawn(prompt=prompt, title=title, model=model, role=profile or "Engineer")

    def _tool_jetski_get_metadata(self, conversation_id: str) -> str:
        """Fetch metadata for a Jetski agent conversation."""
        creds = jetski.resolve_credentials(str(self.root_path))
        env = os.environ.copy()
        if creds.get("address"):
            env["ANTIGRAVITY_LS_ADDRESS"] = creds["address"]
        if creds.get("token"):
            env["ANTIGRAVITY_CSRF_TOKEN"] = creds["token"]

        active_token = env.get("ANTIGRAVITY_CSRF_TOKEN")
        cmd = ["agentapi", "get-conversation-metadata", conversation_id]
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=20,
                env=env,
                check=False
            )
            out_lines = [
                line for line in res.stdout.splitlines()
                if not line.startswith("ERROR: logging") and not line.startswith("WARNING")
            ]
            clean_out = "\n".join(out_lines).strip()
            if res.returncode != 0:
                err_lines = [
                    line for line in res.stderr.splitlines()
                    if not line.startswith("ERROR: logging") and not line.startswith("WARNING")
                ]
                clean_err = "\n".join(err_lines).strip() or clean_out
                return f"Error retrieving metadata for {conversation_id} (exit {res.returncode}):\n{jetski.redact_token(clean_err, active_token)}"
            return jetski.redact_token(clean_out or f"No metadata returned for {conversation_id}", active_token)
        except Exception as e:
            return f"Error retrieving Jetski metadata: {str(e)}"


    def _tool_jetski_open_file_or_diff(
        self,
        file_path: str,
        line_number: Optional[int] = None,
        diff_file_path: Optional[str] = None
    ) -> str:
        """Open a file, line position, or side-by-side diff comparison in Jetski IDE."""
        bin_name = shutil.which("jetski") or shutil.which("antigravity")
        if not bin_name:
            return "Error: Neither 'jetski' nor 'antigravity' executable was found in PATH."

        target = self._resolve_path(file_path)
        if diff_file_path:
            diff_target = self._resolve_path(diff_file_path)
            cmd = [bin_name, "-d", str(target), str(diff_target)]
        elif line_number is not None:
            cmd = [bin_name, "-g", f"{target}:{line_number}"]
        else:
            cmd = [bin_name, "-r", str(target)]

        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=10,
                check=False
            )
            if res.returncode != 0:
                return f"Error opening Jetski IDE target (exit {res.returncode}):\n{res.stderr.strip() or res.stdout.strip()}"
            return f"Successfully opened in Jetski: {'diff ' + str(target) + ' <-> ' + str(diff_target) if diff_file_path else str(target)}"
        except Exception as e:
            return f"Error opening in Jetski: {str(e)}"

