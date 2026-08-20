"""
Core Agent Orchestration Loop for Claude Opus 5.0 and Claude Fable 5.0.
Coordinates repository scanning, multi-turn reasoning, tool execution, and persistent session memory.
"""

from typing import Any, Callable, Dict, List, Optional
from adk_agent.config import AgentConfig
from adk_agent.auth import AuthManager
from adk_agent.scanner import RepoScanner, RepoSnapshot
from adk_agent.tools import TOOL_DEFINITIONS, ToolExecutor
from adk_agent.client import ClaudeVertexClient, ClaudeResponse
from adk_agent.prompts import build_system_instruction
from adk_agent.memory import SessionManager, SessionData


class CodingAssistantAgent:
    """
    Autonomous Pair Programming and Coding Assistant Agent with persistent memory.
    """

    def __init__(self, config: Optional[AgentConfig] = None, save_dir: Optional[str] = None):
        self.config = config or AgentConfig()
        self.auth_manager = AuthManager(explicit_token=self.config.auth_token)
        self.client = ClaudeVertexClient(self.config, self.auth_manager)
        self.scanner = RepoScanner(
            max_file_size_kb=self.config.max_file_size_kb,
            max_total_context_tokens=self.config.max_total_context_tokens
        )
        self.snapshot: Optional[RepoSnapshot] = None
        self.tool_executor: Optional[ToolExecutor] = None
        self.system_instruction: str = ""

        # Session & Disk Memory Persistence
        self.session_manager = SessionManager(storage_dir=save_dir)
        self.session: SessionData = self.session_manager.get_or_create_active_session(
            default_repo_path=self.config.repo_path,
            default_model_id=self.config.model_id
        )

        # Restore state from saved session
        self.messages: List[Dict[str, Any]] = list(self.session.messages)
        self.total_input_tokens: int = self.session.metrics.get("input_tokens", 0)
        self.total_output_tokens: int = self.session.metrics.get("output_tokens", 0)
        self.total_tool_calls: int = self.session.metrics.get("tool_calls", 0)

        if self.session.model_id:
            self.config.set_model(self.session.model_id)

        # Restore repository if previously indexed
        target_repo = self.session.repo_path or self.config.repo_path
        if target_repo:
            try:
                self.load_repository(target_repo, clear_messages=False)
            except Exception:
                pass

    def _persist_session(self):
        """Save active session state to disk."""
        self.session.messages = list(self.messages)
        self.session.model_id = self.config.model_id
        if self.snapshot:
            self.session.repo_path = self.snapshot.root_path
        self.session.metrics = {
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "tool_calls": self.total_tool_calls,
            "message_count": len(self.messages)
        }
        self.session_manager.save_session(self.session)

    def load_repository(self, repo_path: str, clear_messages: bool = False) -> RepoSnapshot:
        """
        Scan and ingest a repository into agent memory.
        """
        self.snapshot = self.scanner.scan(repo_path)
        self.tool_executor = ToolExecutor(self.snapshot)
        model_name = self.config.model_metadata.get("name", "Claude Opus 5.0")
        self.system_instruction = build_system_instruction(self.snapshot, model_name=model_name)

        if clear_messages:
            self.messages = []

        self._persist_session()
        return self.snapshot

    def switch_model(self, model_id: str) -> str:
        """
        Switch the active model (e.g. 'claude-opus-5' or 'claude-fable-5').
        """
        resolved_id = self.config.set_model(model_id)
        if self.snapshot:
            model_name = self.config.model_metadata.get("name", resolved_id)
            self.system_instruction = build_system_instruction(self.snapshot, model_name=model_name)
        self._persist_session()
        return resolved_id

    def rescan_repository(self) -> RepoSnapshot:
        """
        Rescan current repository to detect file changes.
        """
        if not self.snapshot:
            raise ValueError("No repository currently loaded.")
        return self.load_repository(self.snapshot.root_path, clear_messages=False)

    def new_session(self, title: str = "New Conversation") -> SessionData:
        """Create and activate a brand new conversation session."""
        repo_path = self.snapshot.root_path if self.snapshot else self.config.repo_path
        self.session = self.session_manager.create_new_session(
            repo_path=repo_path,
            model_id=self.config.model_id,
            title=title
        )
        self.messages = []
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_tool_calls = 0
        self._persist_session()
        return self.session

    def switch_session(self, session_id: str) -> Optional[SessionData]:
        """Switch to an existing saved session."""
        loaded = self.session_manager.switch_active_session(session_id)
        if loaded:
            self.session = loaded
            self.messages = list(loaded.messages)
            self.total_input_tokens = loaded.metrics.get("input_tokens", 0)
            self.total_output_tokens = loaded.metrics.get("output_tokens", 0)
            self.total_tool_calls = loaded.metrics.get("tool_calls", 0)
            if loaded.model_id:
                self.config.set_model(loaded.model_id)
            if loaded.repo_path and (not self.snapshot or self.snapshot.root_path != loaded.repo_path):
                try:
                    self.load_repository(loaded.repo_path, clear_messages=False)
                except Exception:
                    pass
            return loaded
        return None

    def clear_history(self):
        """Clear conversation turn history for current session."""
        self.messages = []
        self._persist_session()

    def chat(
        self,
        user_message: str,
        on_text_delta: Optional[Callable[[str], None]] = None,
        on_tool_start: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        on_tool_end: Optional[Callable[[str, str], None]] = None,
        max_tool_turns: int = 10
    ) -> str:
        """
        Execute multi-turn conversational reasoning with autonomous tool execution.
        """
        if not self.snapshot or not self.tool_executor:
            raise ValueError("Please load a repository first before chatting.")

        # Append user message
        self.messages.append({
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": user_message
                }
            ]
        })

        final_response_text = ""

        for turn in range(max_tool_turns):
            if self.config.enable_streaming:
                response = self.client.stream_generate(
                    messages=self.messages,
                    system_instruction=self.system_instruction,
                    tools=TOOL_DEFINITIONS,
                    on_text_delta=on_text_delta
                )
            else:
                response = self.client.generate(
                    messages=self.messages,
                    system_instruction=self.system_instruction,
                    tools=TOOL_DEFINITIONS
                )
                if on_text_delta and response.text:
                    on_text_delta(response.text)

            self.total_input_tokens += response.input_tokens
            self.total_output_tokens += response.output_tokens

            # Append assistant message to history
            self.messages.append({
                "role": "assistant",
                "content": response.content
            })

            final_response_text = response.text

            # If the model hit max_tokens during internal thinking without generating text,
            # automatically continue to synthesize the response text
            if response.stop_reason == "max_tokens" and not response.text.strip() and not response.tool_calls:
                continue_response = self.client.stream_generate(
                    messages=self.messages,
                    system_instruction=self.system_instruction,
                    tools=TOOL_DEFINITIONS,
                    on_text_delta=on_text_delta
                ) if self.config.enable_streaming else self.client.generate(
                    messages=self.messages,
                    system_instruction=self.system_instruction,
                    tools=TOOL_DEFINITIONS
                )
                self.total_input_tokens += continue_response.input_tokens
                self.total_output_tokens += continue_response.output_tokens
                response = continue_response
                final_response_text = response.text
                self.messages[-1] = {
                    "role": "assistant",
                    "content": response.content
                }

            tool_calls = response.tool_calls
            if not tool_calls:
                # No more tools requested, conversation turn complete
                break

            # Execute tool calls
            tool_results_content = []
            for tc in tool_calls:
                self.total_tool_calls += 1
                call_id = tc["id"]
                tool_name = tc["name"]
                tool_input = tc["input"]

                if on_tool_start:
                    on_tool_start(tool_name, tool_input)

                # Execute tool against workspace
                output = self.tool_executor.execute(tool_name, tool_input)

                if on_tool_end:
                    on_tool_end(tool_name, output)

                tool_results_content.append({
                    "type": "tool_result",
                    "tool_use_id": call_id,
                    "content": output
                })

            # Send tool results back to Claude
            self.messages.append({
                "role": "user",
                "content": tool_results_content
            })

        # Save session to disk after completion
        self._persist_session()
        return final_response_text

    def get_initial_recommendations(
        self,
        on_text_delta: Optional[Callable[[str], None]] = None,
        on_tool_start: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        on_tool_end: Optional[Callable[[str, str], None]] = None
    ) -> str:
        """
        Generate proactive architectural summary and recommendations for the scanned codebase.
        """
        prompt = (
            "You have just loaded and scanned this repository. Please provide:\n"
            "1. **Architecture & Project Overview**: Concise summary of what this project does, its core components, entry points, and design patterns.\n"
            "2. **Code Health & Observations**: Notable strengths, missing tests, potential pitfalls, or architectural bottlenecks.\n"
            "3. **Recommended Next Steps & Action Items**: 3-5 prioritized recommendations we should implement together.\n\n"
            "Feel free to use `read_file` or `search_code` if you need to inspect key files before finalizing your analysis."
        )
        return self.chat(
            prompt,
            on_text_delta=on_text_delta,
            on_tool_start=on_tool_start,
            on_tool_end=on_tool_end
        )
