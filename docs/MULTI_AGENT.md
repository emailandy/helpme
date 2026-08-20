# Jetski Multi-Agent Orchestration Runbook

This guide documents the architecture, lifecycle, and operational runbook for delegating subagent tasks from the **Claude Opus / Fable Coding Assistant** to **Jetski / Antigravity** autonomous multi-agent environments.

---

## ⚠️ Core Invariants & Security Boundaries

1. **Port & Token Lifecycle**: Listening ports (`ANTIGRAVITY_LS_ADDRESS`) and session tokens (`ANTIGRAVITY_CSRF_TOKEN`) are generated dynamically and **rotate on every IDE restart**.
2. **Token Secrecy**: Never print, log, or commit the raw CSRF token. The assistant and tools redact all tokens automatically.
3. **The `new-conversation` External Limitation**: Direct CLI execution of `agentapi new-conversation` fails from external shells (`projectsStore is nil`). Subagent delegation must proceed via the **relay envelope pattern** to an active conversation.
4. **Shared Working Tree**: Subagents share your repository working tree without sandbox isolation. Always branch before spawning, run one subagent at a time, and remain read-only while a subagent runs.

---

## 🛠️ The 8-Phase Delegation Workflow

```
┌────────────────────────────────────────────────────────────────────────┐
│ Phase 1: Port Discovery (lsof + probe)                                 │
│ ➔ Discover listening TCP ports & classify gRPC server                  │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Phase 2: Session Token Capture (env | grep csrf)                       │
│ ➔ Minted per IDE session in memory, not stored on disk                 │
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

### Phase 1: Find the Listening Port (`ANTIGRAVITY_LS_ADDRESS`)

Jetski launches multiple language server processes across distinct local TCP ports. To identify candidate ports:

```bash
lsof -nP -iTCP -sTCP:LISTEN | grep -iE "language_|jetski|antigrav|Electron"
```

Because several internal services listen concurrently, candidate addresses are probed with `agentapi` to classify their role:

#### Error Signature & Classification Reference

| Probe Output / Error String | Classification | Root Cause & Action |
| :--- | :--- | :--- |
| `connection error: desc = "error reading server preface: EOF"` | `not_grpc` | HTTP/TLS inspector or UI port. Not the language server endpoint. |
| `rpc error: code = Unauthenticated desc = invalid CSRF token` | `invalid_token` | Valid gRPC port, but belongs to another session or token does not match. |
| `rpc error: code = Unknown desc = project_id is required when providing project_env_config` or `projectsStore is nil...` | `working` | **CORRECT SERVER**. Authentication passed and gRPC interface is responding. |
| `connection error: desc = "transport: Error while dialing: dial tcp ...: connect: connection refused"` | `unreachable` | Process terminated or port closed. |

The `jetski_doctor` tool runs this discovery and classification automatically.

---

### Phase 2: Obtain the Session CSRF Token (`ANTIGRAVITY_CSRF_TOKEN`)

- **How it is minted**: Generated in-memory when the Jetski IDE initializes.
- **Where it lives**: Exists only in the environment of processes spawned by the IDE. It is **never written to disk** and cannot be extracted from the stripped `agentapi` binary.
- **How to read it**: Open a terminal window inside the Jetski IDE and inspect environment variables:
  ```bash
  env | grep -i csrf
  ```
- **Redaction Invariant**: All tools (`jetski_doctor`, `jetski_conversations`, `jetski_spawn`) redact this token to prevent accidental disclosure.

---

### Phase 3: The `send-message` Subprocess Environment Quirk

`agentapi send-message` does **not** reliably read exported shell variables in detached subshells.

- ❌ **Fails**:
  ```bash
  export ANTIGRAVITY_LS_ADDRESS=localhost:65084
  export ANTIGRAVITY_CSRF_TOKEN=...
  agentapi send-message <id> "hello"
  ```
- ✅ **Works**: Passing variables explicitly inline:
  ```bash
  env ANTIGRAVITY_LS_ADDRESS=localhost:65084 ANTIGRAVITY_CSRF_TOKEN=... agentapi send-message <id> "hello"
  ```
- In Python, always pass an explicit `env` mapping into `subprocess.run`:
  ```python
  env = os.environ.copy()
  env["ANTIGRAVITY_LS_ADDRESS"] = "localhost:65084"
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
The `projectsStore` object only exists inside processes spawned directly by the IDE host process. This is an intentional security boundary. Attempts to bypass this via alternative flags, setting `ANTIGRAVITY_PROJECT_ID`, `env -i`, or modifying the working directory fail identically.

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
Because standard UUIDs contain four hyphens (e.g. `c3379bef-12c9-4569-a86e-730451a8ac52`), splitting on `-` blindly will mangle the UUID.

**Correct parsing rule**:
1. Locate prefix `agent-finished-`.
2. Strip the trailing 13-digit millisecond epoch timestamp (`rsplit("-", 1)` or regex `r"^(.+)-(\d{10,16})$"`).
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

> **Why "Do not summarize or alter it" is load-bearing:**
> A relay agent that paraphrases prompt instructions frequently drops statistical bars, named traps, or scope caps. Verbatim forwarding preserves all engineering invariants.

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
