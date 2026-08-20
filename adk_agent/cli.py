"""
Interactive Terminal Interface (CLI & REPL) for the Claude Opus 5.0 Coding Assistant.
"""

import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.markdown import Markdown
from rich.syntax import Syntax
from rich.live import Live
from rich.text import Text
from prompt_toolkit import PromptSession
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.completion import PathCompleter

from adk_agent.config import AgentConfig
from adk_agent.agent import CodingAssistantAgent
from adk_agent.scanner import RepoSnapshot


class AgentCLI:
    """Rich interactive terminal interface for the Coding Assistant."""

    def __init__(self, config: Optional[AgentConfig] = None):
        self.console = Console()
        self.config = config or AgentConfig()
        self.agent = CodingAssistantAgent(self.config)
        self.prompt_session = PromptSession(
            history=InMemoryHistory(),
            auto_suggest=AutoSuggestFromHistory()
        )

    def print_banner(self):
        """Render welcome banner and connection info."""
        banner_text = (
            f"[bold cyan]⚡ CLAUDE OPUS 5.0 — CODING ASSISTANT AGENT (ADK)[/bold cyan]\n"
            f"[dim]Autonomous Codebase Ingestion • Semantic Reasoning • Co-Programming[/dim]\n\n"
            f"[bold green]Endpoint:[/bold green] {self.config.endpoint}   "
            f"[bold green]Location:[/bold green] {self.config.location_id}   "
            f"[bold green]Project:[/bold green] {self.config.project_id}\n"
            f"[bold green]Model:[/bold green] {self.config.model_id}   "
            f"[bold green]Max Tokens:[/bold green] {self.config.max_tokens}"
        )
        self.console.print(Panel(banner_text, border_style="cyan", padding=(1, 2)))

    def prompt_repository(self) -> str:
        """Prompt user for target repository path."""
        default_path = self.config.repo_path or os.getcwd()
        self.console.print(f"\n[bold yellow]📂 Target Codebase Setup[/bold yellow]")
        self.console.print(f"Please enter the path to the repository you want to work on [dim](Press Enter for: {default_path})[/dim]:")

        try:
            repo_input = self.prompt_session.prompt(
                "> ",
                completer=PathCompleter(expanduser=True)
            ).strip()
        except (KeyboardInterrupt, EOFError):
            self.console.print("\n[yellow]Exiting.[/yellow]")
            sys.exit(0)

        selected_path = repo_input if repo_input else default_path
        return os.path.expanduser(selected_path)

    def scan_and_display_repo(self, repo_path: str):
        """Scan repository and print summary table."""
        with self.console.status("[bold green]🔍 Scanning repository and loading codebase into memory...", spinner="dots"):
            try:
                snapshot = self.agent.load_repository(repo_path)
            except Exception as e:
                self.console.print(f"[bold red]❌ Failed to scan repository:[/bold red] {e}")
                sys.exit(1)

        # Summary Table
        table = Table(title="📊 Ingested Codebase Snapshot", border_style="green", header_style="bold green")
        table.add_column("Property", style="cyan", width=25)
        table.add_column("Details", style="white")

        table.add_row("Repository Name", snapshot.repo_name)
        table.add_row("Root Directory", snapshot.root_path)
        table.add_row("Total Files Indexed", str(snapshot.total_files))
        table.add_row("Total Lines of Code", f"{snapshot.total_lines:,}")
        table.add_row("Total Memory Footprint", f"{snapshot.total_bytes / 1024:.1f} KB (~{snapshot.total_tokens:,} tokens)")

        # Languages breakdown
        lang_str = ", ".join(f"{k} ({v})" for k, v in sorted(snapshot.languages.items(), key=lambda x: x[1], reverse=True)[:6])
        table.add_row("Languages Detected", lang_str or "Plain Text")

        # Key files
        key_files_str = "\n".join(snapshot.key_files_content.keys()) or "(None detected)"
        table.add_row("Key Config/Docs Ingested", key_files_str)

        self.console.print(table)
        self.console.print()

    def generate_initial_recommendations(self):
        """Generate initial architectural assessment and recommendations."""
        self.console.print(Panel("[bold cyan]🤖 Claude Opus 5.0 Initial Codebase Assessment & Recommendations[/bold cyan]", border_style="blue"))

        def on_tool_start(tool_name: str, tool_input: Dict[str, Any]):
            self.console.print(f"[dim yellow]⚙️  Executing tool: [bold]{tool_name}[/bold] {tool_input}[/dim yellow]")

        def on_tool_end(tool_name: str, output: str):
            preview = output[:120].replace("\n", " ") + ("..." if len(output) > 120 else "")
            self.console.print(f"[dim green]✓ Tool {tool_name} returned:[/dim green] [dim]{preview}[/dim]")

        accumulated_text = []

        def on_text_delta(chunk: str):
            accumulated_text.append(chunk)
            sys.stdout.write(chunk)
            sys.stdout.flush()

        try:
            self.console.print("[dim]Analyzing architecture, documentation, and codebase structure...[/dim]\n")
            if not self.config.enable_streaming:
                resp_text = self.agent.get_initial_recommendations(
                    on_tool_start=on_tool_start,
                    on_tool_end=on_tool_end
                )
                self.console.print(Markdown(resp_text))
            else:
                self.agent.get_initial_recommendations(
                    on_text_delta=on_text_delta,
                    on_tool_start=on_tool_start,
                    on_tool_end=on_tool_end
                )
                self.console.print("\n")
        except Exception as e:
            self.console.print(f"[bold red]❌ Error generating initial recommendations:[/bold red] {e}")

    def run_repl(self):
        """Run interactive REPL loop with the developer."""
        self.console.print(
            Panel(
                "[bold green]Ready for co-programming![/bold green]\n"
                "Type your questions, describe a bug, or request a refactor.\n"
                "Type [bold cyan]/help[/bold cyan] for command shortcuts, or [bold red]/exit[/bold red] to quit.",
                border_style="green"
            )
        )

        while True:
            try:
                user_input = self.prompt_session.prompt("\n👨‍💻 Developer > ").strip()
            except (KeyboardInterrupt, EOFError):
                self.console.print("\n[yellow]Goodbye![/yellow]")
                break

            if not user_input:
                continue

            # Handle slash commands
            if user_input.startswith("/"):
                cmd_parts = user_input.split(maxsplit=1)
                cmd = cmd_parts[0].lower()
                arg = cmd_parts[1] if len(cmd_parts) > 1 else ""

                if cmd in ("/exit", "/quit"):
                    self.console.print("[yellow]Exiting agent session. Happy coding![/yellow]")
                    break
                elif cmd == "/help":
                    self._show_help()
                    continue
                elif cmd == "/tree":
                    self._show_tree()
                    continue
                elif cmd == "/files":
                    self._show_files()
                    continue
                elif cmd == "/clear":
                    self.agent.clear_history()
                    self.console.print("[green]✓ Conversation history cleared. Repository memory preserved.[/green]")
                    continue
                elif cmd == "/stats":
                    self._show_stats()
                    continue
                elif cmd == "/repo":
                    new_path = arg or self.prompt_repository()
                    self.scan_and_display_repo(new_path)
                    self.generate_initial_recommendations()
                    continue
                elif cmd == "/review":
                    self.generate_initial_recommendations()
                    continue
                elif cmd == "/model":
                    from adk_agent.config import AVAILABLE_MODELS, normalize_model_id
                    if not arg:
                        self.console.print(f"[bold cyan]Active Model:[/bold cyan] {self.agent.config.model_metadata['name']} ({self.agent.config.model_id})")
                        self.console.print("[dim]Available models: opus (Claude Opus 5.0), fable (Claude Fable 5.0)[/dim]")
                        self.console.print("[dim]Usage: /model <opus|fable>[/dim]")
                    else:
                        new_id = self.agent.switch_model(arg)
                        meta = self.agent.config.model_metadata
                        self.console.print(f"[bold green]✓ Switched model to:[/bold green] {meta['name']} [dim]({new_id})[/dim]")
                    continue
                elif cmd == "/search":
                    if not arg:
                        self.console.print("[yellow]Usage: /search <query>[/yellow]")
                    else:
                        out = self.agent.tool_executor.execute("search_code", {"query": arg})
                        self.console.print(out)
                    continue
                else:
                    self.console.print(f"[yellow]Unknown command '{cmd}'. Type /help for options.[/yellow]")
                    continue

            # Handle regular prompt to Claude
            self._handle_user_turn(user_input)

    def _handle_user_turn(self, user_message: str):
        """Execute a turn with tool calling and markdown rendering."""
        self.console.print("\n[bold cyan]🤖 Claude Opus 5.0:[/bold cyan]")

        def on_tool_start(tool_name: str, tool_input: Dict[str, Any]):
            self.console.print(f"\n[dim yellow]⚙️  Executing tool: [bold]{tool_name}[/bold] {tool_input}[/dim yellow]")

        def on_tool_end(tool_name: str, output: str):
            preview = output[:120].replace("\n", " ") + ("..." if len(output) > 120 else "")
            self.console.print(f"[dim green]✓ Tool {tool_name} returned:[/dim green] [dim]{preview}[/dim]")

        accumulated = []

        def on_text_delta(chunk: str):
            accumulated.append(chunk)
            sys.stdout.write(chunk)
            sys.stdout.flush()

        try:
            if not self.config.enable_streaming:
                resp = self.agent.chat(
                    user_message,
                    on_tool_start=on_tool_start,
                    on_tool_end=on_tool_end
                )
                self.console.print(Markdown(resp))
            else:
                self.agent.chat(
                    user_message,
                    on_text_delta=on_text_delta,
                    on_tool_start=on_tool_start,
                    on_tool_end=on_tool_end
                )
                self.console.print("\n")
        except Exception as e:
            self.console.print(f"\n[bold red]❌ Error during turn:[/bold red] {e}")

    def _show_help(self):
        table = Table(title="🛠 Command Shortcuts", border_style="cyan")
        table.add_column("Command", style="bold cyan")
        table.add_column("Description", style="white")

        table.add_row("/repo <path>", "Switch or rescan a repository")
        table.add_row("/model <opus|fable>", "Switch active model between Opus 5 and Fable 5")
        table.add_row("/tree", "Display the repository directory structure")
        table.add_row("/files", "List all indexed files and sizes")
        table.add_row("/search <query>", "Search for symbols or text across the codebase")
        table.add_row("/review", "Run automated code review and recommendations")
        table.add_row("/clear", "Clear conversation history (retains repo context)")
        table.add_row("/stats", "Show token usage and session statistics")
        table.add_row("/help", "Show this help screen")
        table.add_row("/exit, /quit", "Exit the assistant")

        self.console.print(table)

    def _show_tree(self):
        if not self.agent.snapshot:
            self.console.print("[yellow]No repository loaded.[/yellow]")
            return
        self.console.print(Panel(self.agent.snapshot.file_tree, title="📁 Repository Tree", border_style="cyan"))

    def _show_files(self):
        if not self.agent.snapshot:
            self.console.print("[yellow]No repository loaded.[/yellow]")
            return

        table = Table(title="📄 Indexed Codebase Files", border_style="blue")
        table.add_column("Relative Path", style="cyan")
        table.add_column("Lines", justify="right", style="green")
        table.add_column("Size", justify="right", style="magenta")
        table.add_column("Tokens", justify="right", style="yellow")
        table.add_column("Type", style="dim")

        for rel, finfo in sorted(self.agent.snapshot.all_files.items()):
            table.add_row(
                rel,
                f"{finfo.line_count:,}",
                f"{finfo.size_bytes / 1024:.1f} KB",
                f"~{finfo.estimated_tokens:,}",
                "Key Doc" if finfo.is_key_file else finfo.extension
            )

        self.console.print(table)

    def _show_stats(self):
        table = Table(title="📈 Session Token & Tool Metrics", border_style="magenta")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="bold green")

        table.add_row("Total Input Tokens", f"{self.agent.total_input_tokens:,}")
        table.add_row("Total Output Tokens", f"{self.agent.total_output_tokens:,}")
        table.add_row("Total Tool Executions", str(self.agent.total_tool_calls))
        table.add_row("Conversation Turns", str(len(self.agent.messages)))

        self.console.print(table)

    def start(self, initial_repo_path: Optional[str] = None):
        """Entrypoint for starting the interactive agent CLI."""
        self.print_banner()
        repo_path = initial_repo_path or self.prompt_repository()
        self.scan_and_display_repo(repo_path)
        self.generate_initial_recommendations()
        self.run_repl()
