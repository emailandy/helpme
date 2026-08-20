# Jetski Multi-Agent Orchestration Runbook

This guide documents the architecture, lifecycle, and operational runbook for delegating subagent tasks from the **Claude Opus / Fable Coding Assistant** to **Jetski / Antigravity** autonomous multi-agent environments.

---

## 🏗️ Verified Architecture & Subagent Spawning

Subagent spawning operates directly via the **Antigravity Hub language server** using the `agentapi new-conversation` command. 

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                            Antigravity Hub                                  │
│             (--subclient_type hub --enable_sidecars)                         │
│                                                                             │
│  • Manages projectsStore, sidecar supervision, and subagent lifecycles      │
│  • Injects ANTIGRAVITY_LS_ADDRESS, CSRF token, and assigned port            │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │ Launches & Supervised Via
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                      Claude Coding Agent Sidecar                            │
│                                                                             │
│  • Manifest: ~/.gemini/config/sidecars/claude-coding-agent/sidecar.json     │
│  • Preference: ~/.gemini/config/config.json ("sidecars" -> enabled: true)   │
│  • Web UI served on supervisor-injected port (ANTIGRAVITY_SIDECAR_WEB_PORT) │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │ Calls `agentapi new-conversation`
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                         Isolated Subagent Tasks                             │
│                                                                             │
│  • Provisioned with valid project UUID from ~/.gemini/config/projects/      │
│  • Full conversation database & brain directory created on disk             │
│  • Monitored via git status/log with `jetski_watch`                         │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 🔑 Three Prerequisites for Direct Spawning

Direct execution of `agentapi new-conversation` is fully supported from sidecars and external processes when the following three conditions are met:

### 1. Target the Hub Server (`--subclient_type hub --enable_sidecars`)
There are two distinct types of language server processes running on the host:
- **Per-Window IDE Servers** (`--subclient_type ide`): Handle editor LSP features and per-window UI. They do not own a `projectsStore` and will answer `projectsStore is nil`.
- **The Hub Server** (`--subclient_type hub --enable_sidecars`): Manages the global project store, conversation trajectories, and sidecar supervision. All `agentapi new-conversation` calls must route to the Hub's gRPC endpoint.

### 2. Pass a Registered Project ID
The Hub requires a valid project UUID from its internal store (`~/.gemini/config/projects/*.json`):
- For workspaces inside a registered project: Pass the matching project UUID (e.g. `1c5fa81e-bef0-4b09-8516-92713ee1aeaf`).
- For standalone folders: Pass the literal identifier `"outside-of-project"`.
- *Note: This is a Jetski internal project UUID, NEVER a Google Cloud (GCP) project ID.*

### 3. Clear Ambient Caller Session Metadata
When launching an isolated subagent conversation, ensure `ANTIGRAVITY_SOURCE_METADATA` and `ANTIGRAVITY_CONVERSATION_ID` are unset or removed from the subprocess environment if they belong to an unrelated session. If present, `agentapi` attempts to link the spawn as a child step of that conversation, failing with `sender conversation not found` if the parent ID is unknown to the Hub.

---

## ⚙️ Sidecar Configuration & Discovery

### Directory Layout

| Location | Path | Purpose |
| :--- | :--- | :--- |
| **User Manifests** | `~/.gemini/config/sidecars/<sidecar-id>/sidecar.json` | Watched manifest configuration. |
| **User Preference** | `~/.gemini/config/config.json` | Master preference file. Sidecars must be enabled here. |
| **Runtime Data & Logs**| `~/.gemini/antigravity/sidecar_data/<sidecar-id>/` | Runtime `data/` directory and timestamped logs. |
| **Projects Store** | `~/.gemini/config/projects/*.json` | Registered workspace projects and metadata. |

### Enabling User Sidecars

In `~/.gemini/config/config.json`, sidecars must be explicitly enabled under the top-level `"sidecars"` key:

```json
{
  "plugins": { ... },
  "userSettings": { ... },
  "sidecars": {
    "claude-coding-agent": {
      "enabled": true,
      "projectId": "outside-of-project"
    }
  }
}
```

> **Note on `--allow_all_sidecars`**:
> The supervisor binary contains the `--allow_all_sidecars` flag description regarding Trusted CLIs, but setting `"enabled": true` in `config.json` is sufficient to launch user sidecars under standard Hub operation without bypassing security gating.

---

## 🔒 Security Model & Credential Cleanliness

1. **Zero Credential Scraping**: The agent never reads CSRF tokens from `ps`, command lines, or disk files.
2. **Environment Inheritance**: When launched under the sidecar supervisor, the process automatically inherits `ANTIGRAVITY_CSRF_TOKEN`, `ANTIGRAVITY_LS_ADDRESS`, and `ANTIGRAVITY_SIDECAR_WEB_PORT`.
3. **Automatic Redaction**: All tool outputs, logs, and frontend payloads pass through `redact_token()` to guarantee tokens are never exposed.

---

## 🧰 Subagent Delegation Tools

### 1. `jetski_spawn` (Primary — Isolated Subagents)
Spawns an autonomous subagent conversation using `agentapi new-conversation`.

```python
jetski_spawn(
    prompt="Refactor the authentication middleware to use Bearer tokens.",
    title="Auth Refactor",
    model="flash",      # 'flash_lite', 'flash', or 'pro'
    role="Engineer"     # 'Engineer', 'reviewer', 'coder'
)
```

### 2. `jetski_relay_injection` (Gated Fallback — Existing Session Injection)
Gated fallback that injects an instruction prompt into an *existing* active conversation tab via `agentapi send-message`.
- Requires explicit `allow_relay: true`.
- Wraps the prompt in a verbatim relay envelope.

### 3. `jetski_watch` (Execution Monitoring)
Monitors subagent activity by polling repository git commits and working tree status until HEAD changes or timeout expires.
- *Detects git commits and short status changes. Human supervision is recommended if an agent runs in a long reasoning loop without committing.*

---

## 🚦 Health Check: `jetski_preflight.sh`

The test script [`adk_agent/scripts/jetski_preflight.sh`](file:///Users/emailandy/Documents/Code/Claude%20Coding%20Agent/adk_agent/scripts/jetski_preflight.sh) performs non-destructive verification:

```bash
# Standard 3-stage environment & authentication probe (creates no conversations)
./adk_agent/scripts/jetski_preflight.sh

# Full 4-stage probe including live spawn test (auto-cleans probe conversation)
./adk_agent/scripts/jetski_preflight.sh --full

# Live spawn test keeping the conversation for inspection
./adk_agent/scripts/jetski_preflight.sh --full --keep
```

Stages checked:
1. **Environment**: Confirms presence of `ANTIGRAVITY_LS_ADDRESS`, `ANTIGRAVITY_CSRF_TOKEN`, and `ANTIGRAVITY_PROJECT_ID`.
2. **Socket Reachability**: Probes TCP reachability to the Hub.
3. **Authentication Handshake**: Sends a sentinel probe via `agentapi get-conversation-metadata` to confirm token validity.
4. **Subagent Spawn Path** (`--full`): Verifies `agentapi new-conversation` creates an isolated conversation, and automatically deletes the temporary conversation unless `--keep` is passed.
