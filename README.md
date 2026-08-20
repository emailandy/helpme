# Claude Opus 5.0 Coding Assistant Agent (ADK Architecture)

An autonomous, in-memory codebase reasoning and pair-programming assistant powered by **Anthropic Claude Opus 5.0** hosted on **Google Cloud Vertex AI** (`aiplatform.googleapis.com`).

Equipped with both a **Rich Terminal REPL** and a **Modern Interactive Web UI**.

---

## 🌟 Key Capabilities

1. **Target Codebase Ingestion & Memory Loading**:
   - Prompts for target repository path on startup.
   - Recursively walks and indexes the codebase, respecting `.gitignore` and skipping binary/vendor artifacts.
   - Generates an ASCII file tree, language statistics, and token metrics.
   - Ingests high-priority architecture docs, manifests, and configurations directly into memory.

2. **Proactive Architectural Assessment & Recommendations**:
   - Immediately upon scanning, Claude Opus 5.0 performs an initial architectural evaluation.
   - Highlights project overview, code health, missing tests, bottlenecks, and prioritized next steps.

3. **Autonomous Tool-Calling Reasoning Loop (ADK Protocol)**:
   - **`read_file`**: Read targeted files or line slices on demand.
   - **`search_code`**: Grep / regex search across the entire repository.
   - **`list_directory`**: Inspect subdirectory contents.
   - **`find_files`**: Match files by glob or name pattern.
   - **`edit_file`**: Apply targeted code edits and replacements.
   - **`write_file`**: Generate or overwrite files.
   - **`run_command`**: Execute test suites, linters, or build scripts.
   - **`get_repo_map`**: Retrieve active codebase structure and metadata.
   - **`jetski_doctor`**: Diagnose Jetski IDE ports, classify gRPC language servers, and inspect session credentials.
   - **`jetski_conversations`**: Discover recent live conversation UUIDs for subagent delegation.
   - **`jetski_spawn`**: Relay subagent tasks via strict prompt envelopes into active IDE sessions.
   - **`jetski_watch`**: Poll git status and commits to monitor subagent progress until HEAD moves.
   - **`jetski_send_message`**: Transmit messages to specific conversation IDs via `agentapi`.
   - **`jetski_get_metadata`**: Inspect conversation metadata and task status.
   - **`jetski_open_file_or_diff`**: Open files, line targets, or side-by-side git diffs in the Jetski editor.

4. **Persistent Conversation Memory & Multi-Session History**:
   - Automatically saves conversation history, loaded codebase context, model preferences, and tool execution traces to disk (`~/.claude_coding_agent/sessions/`).
   - Closing and reopening the browser (or restarting the server) seamlessly resumes your exact conversation state.
   - Switch between multiple concurrent topics using the **Sessions Tab** or start a clean discussion with **`+ New Chat`**.

5. **Dual Model Engine**:
   - 🧠 **Claude Opus 5.0** (`claude-opus-5`): Deep architectural reasoning, multi-file refactoring, and thorough analysis.
   - ⚡ **Claude Fable 5.0** (`claude-fable-5`): High-speed reasoning, rapid code synthesis, and interactive co-programming.
   - Switch models on the fly in the Web UI header dropdown or via the `/model <opus|fable>` CLI command.

6. **Dual Interfaces**:
   - 🌐 **Interactive Web UI**: Modern dark-mode IDE dashboard with session manager, model switcher, live streaming, collapsible tool execution cards, slide-out code viewer drawer, and instant code search modal (`⌘K`).
   - 💻 **Rich Terminal REPL**: Fast terminal workflow with syntax highlighting, streaming markdown, and slash commands.

---

## 🖥️ Interactive Web UI Features

- **Model Switcher**: Switch dynamically between Claude Opus 5.0 and Claude Fable 5.0 from the top navigation bar.
- **Codebase Explorer**: Live file tree with LOC counters and instant slide-out syntax-highlighted code drawer.
- **Real-Time Streaming**: Live typewriter token streaming via Server-Sent Events (SSE).
- **Collapsible Tool Inspection**: Visual cards showing tool name, arguments, and live output returned by tools (`read_file`, `search_code`, `edit_file`, etc.).
- **Global Code Search (`⌘K`)**: Instant regex / substring search across the indexed repository.
- **One-Click Code Review**: Trigger automated architectural assessments and recommendations at any time.

---

## 🏗️ Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Developer Interfaces (UI & CLI)                      │
│   • Modern Web UI (FastAPI + SSE + Highlight.js + Code Drawer)          │
│   • Rich Terminal REPL (PromptToolkit, Spinners, Slash Commands)        │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                       CodingAssistantAgent Loop                         │
│  - System Prompt Ingestion (File Tree + Architecture Docs)              │
│  - Multi-Turn History & Autonomous Tool Calling Loop                    │
└────────────────────┬──────────────────────────────┬─────────────────────┘
                     │                              │
                     ▼                              ▼
┌────────────────────────────────────┐ ┌──────────────────────────────────┐
│         ClaudeVertexClient         │ │           ToolExecutor           │
│  (Vertex AI rawPredict /           │ │  - read_file                     │
│   streamRawPredict SSE)            │ │  - search_code                   │
│  - Google ADC / OAuth2 Auth        │ │  - edit_file / write_file        │
│  - Project: nodepeel               │ │  - run_command                   │
│  - Model: claude-opus-5            │ │  - list_directory                │
└────────────────────────────────────┘ └──────────────────────────────────┘
```

---

## 🚀 Quickstart Guide

### 1. Prerequisites
- Python 3.10+
- Google Cloud SDK (`gcloud`) authenticated to GCP project `nodepeel` (or set `VERTEX_PROJECT_ID`).

### 2. Setup Virtual Environment & Install Dependencies

```bash
# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install required packages
pip install -r requirements.txt
```

### 3. Authenticate with Google Cloud

Ensure you have Application Default Credentials (ADC) configured:

```bash
gcloud auth application-default login
```

*(Alternatively, you can set `VERTEX_AUTH_TOKEN` in a `.env` file or export it directly).*

### 4. Configuration (Optional)

Copy `.env.example` to `.env` if you need custom endpoint settings:

```bash
cp .env.example .env
```

### 5. Enable Jetski Subagent Spawning (Optional)

Only needed if you want the agent to spawn **isolated Jetski subagents**. The
assistant runs fine without it — the Jetski tools simply report unavailable.

Subagent spawning requires the agent to run as a **sidecar supervised by the
Antigravity hub**, which injects session credentials at launch. Credentials are
never read from `ps`, never written to disk, and rotate automatically.

```bash
# 1. Generate the sidecar manifest for this machine (paths are per-checkout,
#    so it is generated locally and written outside the repo).
python3 adk_agent/scripts/install_sidecar.py

# 2. Enable the sidecar in the hub's user config. This is the step that
#    actually starts it -- the manifest alone is NOT sufficient.
cp ~/.gemini/config/config.json ~/.gemini/config/config.json.bak
python3 - <<'PY'
import json, pathlib
p = pathlib.Path.home() / ".gemini/config/config.json"
d = json.loads(p.read_text())
d.setdefault("sidecars", {})["claude-coding-agent"] = {
    "enabled": True,
    # Which Jetski project the sidecar binds to. Use "outside-of-project" for
    # a workspace that is not registered in ~/.gemini/config/projects/, or the
    # project's UUID if it is. Set "allProjects": true to bind to all.
    "projectId": "outside-of-project",
}
p.write_text(json.dumps(d, indent=2) + "\n")
print("enabled:", d["sidecars"])
PY

# 3. The hub watcher picks this up within seconds -- no restart required.
ls ~/.gemini/antigravity/sidecar_data/claude-coding-agent/logs/
pgrep -f run_ui.py
```

Verify from a terminal **inside the sidecar's environment**:

```bash
./adk_agent/scripts/jetski_preflight.sh          # stages 1-3, no side effects
./adk_agent/scripts/jetski_preflight.sh --full   # + live spawn test, auto-cleaned
```

Exit `0` means spawning is available. Other codes: `1` environment incomplete,
`2` server unreachable, `3` authenticated but spawn path blocked.

> **Note:** running the preflight from an ordinary shell will report exit `1`.
> That is correct — only the hub-spawned sidecar receives the `ANTIGRAVITY_*`
> variables. Missing credentials are a boundary, not a problem to work around.

#### Three non-obvious requirements

These are undocumented upstream and each produces a distinct, confusing error:

| Requirement | Symptom if wrong |
| :--- | :--- |
| Target the **hub** (`--subclient_type hub --enable_sidecars`), not a per-window `ide` server | `projectsStore is nil` |
| Pass a **registered** project id from `~/.gemini/config/projects/` (a Jetski UUID — *never* a GCP project id, so not `gcloud config get-value project`) | `permission_denied: source project_id "" does not match target project_id "…"` |
| Do not inherit a stray `ANTIGRAVITY_SOURCE_METADATA` / `ANTIGRAVITY_CONVERSATION_ID` from another session — `agentapi` reads them and infers a sub-conversation spawn | `sender conversation "…" not found` |

Two further gotchas worth knowing:

- A UI sidecar manifest **must** include `ui_config.baseUrl`. Without it the
  supervisor silently *deletes* the manifest rather than reporting an error.
- Hub ports and CSRF tokens rotate on **every** hub restart. Anything built on
  a copied token breaks silently; the sidecar re-inherits fresh values.
- **Check the `settings` of any project you bind a sidecar to.** Each entry in
  `~/.gemini/config/projects/` carries its own permission block — e.g.
  `fileAccessPolicy` (`ALLOW`/`ASK`), `internetPolicy`, and
  `autoExecutionPolicy` (`EAGER` runs commands without confirmation, `OFF`
  does not). These are legitimate per-project settings, but a project created
  *programmatically* inherits whatever the creating process chose rather than
  what you would pick. Worth a look before granting a subagent that context:

  ```bash
  for f in ~/.gemini/config/projects/*.json; do
    python3 -c "import json,sys;d=json.load(open('$f'));print(d['name'], d.get('settings') or '(defaults)')"
  done
  ```

To remove the integration:

```bash
python3 adk_agent/scripts/install_sidecar.py --uninstall
# then delete the "claude-coding-agent" entry from ~/.gemini/config/config.json
```

---

## 💻 Running the Assistant

### Option A: Launch the Web UI (Recommended)

```bash
# Direct launcher (starts server and opens browser to http://127.0.0.1:8000):
python run_ui.py

# Or via main script with --ui flag:
python run.py --ui
```

### Option B: Launch the Terminal CLI

```bash
# Interactive mode (prompts for repo on startup):
python run.py

# Or target a repository directly:
python run.py --repo /path/to/your/project
```

---

## 🎮 Terminal REPL Commands

Inside the terminal assistant, use the following commands:

| Command | Action |
| :--- | :--- |
| `/repo <path>` | Load and scan a new repository into memory |
| `/tree` | Print directory hierarchy of current repository |
| `/files` | List all indexed files, LOC, and token footprint |
| `/search <query>` | Search for keywords, function names, or regex in repo |
| `/review` | Run automated codebase review and recommendation pass |
| `/clear` | Clear message history (retaining repository memory) |
| `/stats` | View token consumption and tool call statistics |
| `/help` | Display command cheat sheet |
| `/exit`, `/quit` | Exit the assistant |

---

## 🤖 Jetski Multi-Agent Delegation

The assistant integrates with **Jetski / Antigravity** multi-agent environments
by running as a hub-supervised sidecar. Session credentials are provisioned by
the supervisor at launch — nothing is scraped from process arguments or
persisted to disk. See [step 5](#5-enable-jetski-subagent-spawning-optional) to
enable it.

- **`jetski_new_task` / `jetski_spawn`**: Create a genuinely **isolated**
  subagent conversation via `agentapi new-conversation`, routed through the hub
  with its own independent lifecycle.
- **`jetski_doctor`**: Probes listening ports and classifies servers
  (`working`, `invalid_token`, `not_grpc`, `unreachable`), redacting credentials.
- **`jetski_conversations`**: Lists recent conversations for inspection.
- **`jetski_watch`**: Tracks git commits and status changes until HEAD moves.
  Detects commits, **not** stalls — a human must supervise a looping agent.
- **`jetski_relay_injection`**: *Gated fallback.* Injects an instruction into an
  **existing** conversation via `send-message`. This is not spawning: there is
  no isolation, no independent lifecycle, and it mutates a session that did not
  opt in. Requires an explicit `allow_relay: true` and should be a last resort.

📖 See **[docs/MULTI_AGENT.md](file:///Users/emailandy/Documents/Code/Claude%20Coding%20Agent/docs/MULTI_AGENT.md)** for the complete 8-phase runbook, port discovery tables, and environment security rules.

---

## 📦 Project Structure

```
.
├── docs/
│   └── MULTI_AGENT.md    # Jetski multi-agent delegation runbook & architecture
├── adk_agent/
│   ├── __init__.py
│   ├── config.py         # Configuration and Vertex AI URL resolution
│   ├── auth.py           # Google ADC & gcloud token authentication manager
│   ├── scanner.py        # .gitignore-aware repo scanner and memory indexer
│   ├── tools.py          # Anthropic tool schemas and execution engine (inc. Jetski)
│   ├── jetski.py         # Jetski port discovery, token redaction & relay engine
│   ├── prompt_templates.py # Measurement task & subagent prompt templates
│   ├── client.py         # Vertex AI Claude client with streaming SSE
│   ├── prompts.py        # System prompts and repository context builder
│   ├── agent.py          # Multi-turn reasoning loop & tool orchestration
│   ├── server.py         # FastAPI backend server with SSE streaming & REST API
│   ├── cli.py            # Rich terminal UI & developer REPL
│   └── static/
│       ├── index.html    # Modern IDE-style web dashboard
│       ├── style.css     # Styling, custom scrollbars & typewriter effects
│       └── app.js        # Reactive frontend state & SSE streaming client
├── run_ui.py             # One-click Web UI launcher
├── run.py                # Main entrypoint (CLI or Web UI)
├── test_server.py        # Web UI backend integration test suite
├── test_suite.py         # Agent core unit test suite
├── requirements.txt      # Package dependencies
├── pyproject.toml        # Standard Python package metadata
├── .env.example          # Environment template
└── README.md             # Documentation
```
