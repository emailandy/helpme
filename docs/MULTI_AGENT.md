# Jetski Multi-Agent Orchestration Runbook

This guide documents the architecture, lifecycle, and operational runbook for delegating subagent tasks from the **Claude Opus / Fable Coding Assistant** to **Jetski / Antigravity** autonomous multi-agent environments.

---

## ⚠️ Core Invariants & Security Boundaries

1. **One Language Server Per Workspace**: There is **one language server process per active IDE workspace window**, each listening on its own set of TCP ports with its own independent CSRF token.
2. **Auto-Discovery & Workspace Matching**: The assistant automatically scans running language server processes (`lsof` and `ps eww`), extracts the `--csrf_token` and workspace tag (`file_Users_...`), and matches the target workspace directory.
3. **Strict Credential Precedence**:
   1. `env`: Explicit environment variables (`ANTIGRAVITY_LS_ADDRESS`, `ANTIGRAVITY_CSRF_TOKEN`)
   2. `manual`: Persisted manual overrides in `~/.claude_coding_agent/jetski_config.json` (mode `0600`)
   3. `auto`: Auto-discovered language server matching the active repository root
   4. `auto` (fallback): Any working language server (with a prominent `workspace_match: False` warning)
   5. `none`: When no working language server is reachable or auto-discovery is disabled
4. **Token Secrecy**: Raw CSRF tokens must **never** be logged, returned to the web frontend, or exposed in error messages. All tools and API endpoints redact tokens automatically.
5. **The `new-conversation` External Limitation**: Direct CLI execution of `agentapi new-conversation` fails from external shells (`projectsStore is nil`). Subagent delegation must proceed via the **relay envelope pattern** to an active conversation.
6. **Shared Working Tree**: Subagents share your repository working tree without sandbox isolation. Always branch before spawning, run one subagent at a time, and remain read-only while a subagent runs.

---

## 🛠️ The 8-Phase Delegation Workflow

```
┌────────────────────────────────────────────────────────────────────────┐
│ Phase 1: Auto-Discovery & Port Classification (lsof + ps + probe)       │
│ ➔ Group listening ports by PID, extract CSRF token and workspace tag   │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Phase 2: Workspace Matching & Credential Resolution                    │
│ ➔ Resolve with strict precedence: env > manual > auto (match) > none   │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Phase 3: Explicit Subprocess Environment Passing                       │
│ ➔ Pass inline env dict (subprocess env={...}) to agentapi CLI          │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Phase 4: Understanding the new-conversation Boundary                  │
│ ➔ External CLI lacks projectsStore; relay through live conversation    │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Phase 5: Discovering Live Conversations (state.vscdb)                  │
│ ➔ Parse ItemTable keys: strip trailing 13-digit epoch first!           │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Phase 6: Subagent Spawning via Relay Envelope                          │
│ ➔ Send strict verbatim prompt envelope to live conversation            │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Phase 7: Watching Progress with jetski_watch                          │
│ ➔ Poll git status & git log; detect commits (honest: no stall detect)  │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Phase 8: Verification & Merge                                          │
│ ➔ Run test suite verification gate before merging subagent branches   │
└────────────────────────────────────────────────────────────────────────┘
```

---

### Phase 1: Auto-Discovery & Port Classification

Jetski launches a dedicated language server process for each open workspace. Each language server listens on multiple internal ports:
- HTTP/TLS web inspector and preface ports (returns `error reading server preface: EOF` to gRPC probes)
- Authenticated gRPC language server endpoint (returns `trajectory not found: <id>` or `project_id is required` when probed with `agentapi get-conversation-metadata probe123`)

The auto-discovery engine:
1. Runs `lsof -nP -iTCP -sTCP:LISTEN` to locate all `language_` listening PIDs and ports.
2. Runs `ps eww <pid>` to parse `--csrf_token` (specifically ignoring `--extension_server_csrf_token`) and `--workspace_id` (e.g. `file_Users_emailandy_Documents_Code_Claude_20Coding_20Agent`).
3. Probes candidate ports with `agentapi get-conversation-metadata probe123` to identify the authenticated gRPC endpoint.

#### Error Signature & Classification Reference

| Probe Output / Error String | Classification | Root Cause & Action |
| :--- | :--- | :--- |
| `connection error: desc = "error reading server preface: EOF"` | `not_grpc` | HTTP/TLS inspector or UI port. Not the gRPC language server endpoint. |
| `rpc error: code = Unauthenticated desc = invalid CSRF token` | `invalid_token` | Valid gRPC port, but belongs to another session or token does not match. |
| `trajectory not found: probe123` or `project_id is required...` | `working` | **AUTHENTICATED SERVER**. Authentication passed and gRPC interface is responding. |
| `connection error: desc = "transport: Error while dialing: dial tcp ...: connect: connection refused"` | `unreachable` | Process terminated or port closed. |

---

### Phase 2: Workspace Matching & Precedence Resolution

When executing tools or sending messages, credentials are automatically resolved using `resolve_credentials(repo_root)`:

1. **Environment Variables**: `ANTIGRAVITY_LS_ADDRESS` and `ANTIGRAVITY_CSRF_TOKEN` if present.
2. **Manual Configuration**: `~/.claude_coding_agent/jetski_config.json` with mode `0600`.
3. **Auto-Discovery (Matched Workspace)**: Discovered language server whose workspace tag matches the active repo directory (e.g. `file_Users_emailandy_Documents_Code_Claude_20Coding_20Agent`).
4. **Auto-Discovery (Fallback)**: Any reachable language server, flagged with `workspace_match: False`.
5. **None**: When no working language server is available.

---

### Phase 3: The `send-message` Subprocess Environment Quirk

`agentapi send-message` does **not** reliably read exported shell variables in detached subshells.

- ❌ **Fails**:
  ```bash
  export ANTIGRAVITY_LS_ADDRESS=localhost:65127
  export ANTIGRAVITY_CSRF_TOKEN=...
  agentapi send-message <id> "hello"
  ```
- ✅ **Works**: Passing variables explicitly inline:
  ```bash
  env ANTIGRAVITY_LS_ADDRESS=localhost:65127 ANTIGRAVITY_CSRF_TOKEN=... agentapi send-message <id> "hello"
  ```
- In Python, always pass an explicit `env` mapping into `subprocess.run`:
  ```python
  env = os.environ.copy()
  env["ANTIGRAVITY_LS_ADDRESS"] = "localhost:65127"
  env["ANTIGRAVITY_CSRF_TOKEN"] = "<token>"
  subprocess.run(["agentapi", "send-message", conv_id, text], env=env)
  ```

---

### Phase 4: The `new-conversation` Limitation & Why Relay is Required

Direct execution of `agentapi new-conversation` from an external terminal or process fails with:
```
projectsStore is nil, but projectEnvConfig was provided
```

#### Why Direct Spawning Fails
The `projectsStore` object only exists inside processes spawned directly by the IDE host process. This is an intentional security boundary.

#### The Verified Solution: Relay Delegation
Instead of spawning directly from the outside, the assistant sends a message via `send-message` to an **already-live conversation tab in the IDE**. That live conversation possesses the active `projectsStore` and spawns the subagent on your behalf.

---

### Phase 5: Locating a Live Conversation (`state.vscdb`)

A **stale or dormant conversation** accepts incoming messages, returns exit code 0, echoes the prompt, and **does nothing**. To ensure the relay executes, you must identify an active, live conversation.

- **SQLite Database Path**:
  `~/Library/Application Support/Jetski/User/globalStorage/state.vscdb`
- **Query**:
  ```sql
  SELECT key FROM ItemTable WHERE key LIKE '%agent-finished%';
  ```

#### ⚠️ UUID Parsing Caution
Keys in `ItemTable` are formatted as:
```
antigravity.notification.agent-finished-<uuid>-<epoch_ms>
```
Because standard UUIDs contain multiple hyphens (e.g. `c3379bef-12c9-4569-a86e-730451a8ac52`), splitting on `-` blindly will mangle the UUID.

**Correct parsing rule**:
1. Locate prefix `agent-finished-`.
2. Strip the trailing 10–16 digit millisecond epoch timestamp (`re.match(r"^(.+)-(\d{10,16})$")`).
3. The entire preceding substring is the true conversation UUID.
4. Sort by timestamp descending; the conversation with the newest timestamp is the likely live one.

---

### Phase 6: Subagent Spawning via Relay Envelope

The `jetski_spawn` tool wraps the task instructions into a strict relay envelope:

```
Please spawn a subagent (<role>, model=pro, profile=coder, inherit=true) with EXACTLY the prompt below. Do not summarize or alter it.
=== BEGIN SUBAGENT PROMPT ===
<prompt>
=== END SUBAGENT PROMPT ===
```

---

### Phase 7: Monitoring Progress with `jetski_watch`

The `jetski_watch` tool polls the repository at regular intervals (default: every 45s up to 15m):
- Checks `git log --oneline -1` for HEAD commit transitions.
- Checks `git status --short` for uncommitted working tree modifications.
- Terminates immediately when a new commit lands.

> **Honesty Notice & Limitation**:
> `jetski_watch` detects git commits and working tree status changes. It **cannot** detect if an agent has stalled in an infinite reasoning loop or created untracked scratch files without committing. Human supervision is recommended for long-running tasks.

---

### Phase 8: Filesystem Isolation & Working Tree Hygiene

Subagents share the repository filesystem without container sandboxing:

1. **One Agent at a Time**: Never run concurrent subagents against the same working tree.
2. **Branch Before Spawning**: Create a dedicated git branch (`git checkout -b feat/task-name`) before invoking `jetski_spawn`.
3. **Stay Read-Only**: The parent assistant must not edit repository files while a delegated subagent is executing.
4. **Verification Gate**: Enforce clean test suite runs before merging subagent work.

---

## 🌐 Web UI & REST API Endpoints

The web interface includes a dedicated **Jetski Settings Drawer**:
- **Connection Indicator**: Green (matched), Amber (mismatched/unauthenticated), Red (disconnected).
- **Workspace Mismatch Banner**: Alerts when the active language server belongs to a different folder.
- **Probed Ports Table**: Real-time listing of language server processes and candidate ports.
- **Manual Overrides**: Configure custom server address, write-only CSRF token, and relay target saved to `~/.claude_coding_agent/jetski_config.json` with permissions `0600`.
- **Live Connection Test**: Interactive probe verifying authentication against the active server.

### REST Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/jetski/status` | Current resolution state, source, PID, token status (redacted), and active repo |
| `POST` | `/api/jetski/discover` | Triggers a fresh scan and port classification across all language servers |
| `POST` | `/api/jetski/config` | Saves or clears manual overrides in `jetski_config.json` (mode 0600) |
| `GET` | `/api/jetski/conversations` | Lists recent conversation UUIDs from `state.vscdb`, newest first |
| `POST` | `/api/jetski/test` | Sends an authentication probe to verify connectivity to a target address |

---

## 🧰 Native Tool Reference

| Tool Name | Purpose | Primary Arguments |
| :--- | :--- | :--- |
| `jetski_doctor` | Probes listening ports, verifies env vars (token redacted), and names the active server. | *(None)* |
| `jetski_conversations` | Lists recent conversation UUIDs from `state.vscdb` with local timestamps (newest first). | `limit` (int, optional) |
| `jetski_spawn` | Wraps prompt in the relay envelope and sends it to a live conversation to spawn a subagent. | `prompt`, `role`, `title`, `conversation_id` |
| `jetski_watch` | Polls repo git status and commits until HEAD changes or timeout expires. | `timeout_minutes`, `interval_seconds` |
| `jetski_send_message` | Sends a direct message or follow-up instruction to a specific conversation ID. | `recipient_id`, `content`, `title` |
| `jetski_get_metadata` | Retrieves conversation metadata for a given conversation UUID. | `conversation_id` |
| `jetski_open_file_or_diff`| Opens a file, line position, or side-by-side git diff directly in the Jetski editor. | `file_path`, `line_number`, `diff_file_path` |
