"""
Agent Tool Definitions and Registry for Claude Opus 5.0 Function Calling.
"""

import os
import re
import fnmatch
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from adk_agent.scanner import RepoSnapshot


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

    def _tool_jetski_new_task(
        self,
        prompt: str,
        title: Optional[str] = None,
        model: Optional[str] = None,
        profile: Optional[str] = None
    ) -> str:
        """Spawn and assign an autonomous agent task in Jetski via agentapi CLI."""
        cmd = ["agentapi", "new-conversation"]
        if model:
            cmd.append(f"--model={model}")
        if title:
            cmd.append(f"--title={title}")
        if profile:
            cmd.append(f"--profile={profile}")
        cmd.append(prompt)

        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60,
                check=False
            )
            # Filter gRPC debug banners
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
                clean_err = "\n".join(err_lines).strip()
                return f"Error spawning Jetski task (exit {res.returncode}):\n{clean_err or clean_out}"

            return f"Successfully created Jetski task:\n{clean_out or 'Task conversation started.'}"
        except Exception as e:
            return f"Error invoking agentapi new-conversation: {str(e)}"

    def _tool_jetski_send_message(
        self,
        recipient_id: str,
        content: str,
        title: Optional[str] = None
    ) -> str:
        """Send a message/instruction to another Jetski agent or conversation."""
        cmd = ["agentapi", "send-message"]
        if title:
            cmd.append(f"--title={title}")
        cmd.extend([recipient_id, content])

        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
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
                clean_err = "\n".join(err_lines).strip()
                return f"Error sending message to Jetski conversation {recipient_id} (exit {res.returncode}):\n{clean_err or clean_out}"

            return f"Successfully sent message to Jetski agent {recipient_id}:\n{clean_out or 'Message delivered.'}"
        except Exception as e:
            return f"Error invoking agentapi send-message: {str(e)}"

    def _tool_jetski_get_metadata(self, conversation_id: str) -> str:
        """Fetch metadata for a Jetski agent conversation."""
        cmd = ["agentapi", "get-conversation-metadata", conversation_id]
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=20,
                check=False
            )
            out_lines = [
                line for line in res.stdout.splitlines()
                if not line.startswith("ERROR: logging") and not line.startswith("WARNING")
            ]
            clean_out = "\n".join(out_lines).strip()
            if res.returncode != 0:
                return f"Error retrieving metadata for {conversation_id} (exit {res.returncode}):\n{clean_out}"
            return clean_out or f"No metadata returned for {conversation_id}"
        except Exception as e:
            return f"Error retrieving Jetski metadata: {str(e)}"

    def _tool_jetski_open_file_or_diff(
        self,
        file_path: str,
        line_number: Optional[int] = None,
        diff_file_path: Optional[str] = None
    ) -> str:
        """Open a file, line position, or side-by-side diff comparison in Jetski IDE."""
        target = self._resolve_path(file_path)
        if diff_file_path:
            diff_target = self._resolve_path(diff_file_path)
            cmd = ["jetski", "-d", str(target), str(diff_target)]
        elif line_number is not None:
            cmd = ["jetski", "-g", f"{target}:{line_number}"]
        else:
            cmd = ["jetski", "-r", str(target)]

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

