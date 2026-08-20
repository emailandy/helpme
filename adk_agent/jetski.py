"""
Jetski & Antigravity Multi-Agent Orchestration Module.

Provides pure Python utilities for:
1. Discovering active Jetski language server processes and listening ports.
2. Auto-discovering and extracting workspace tags and session CSRF tokens from process command lines.
3. Matching language server workspaces against active repository paths with robust normalization.
4. Credential resolution with strict precedence: env > manual config > auto (matched) > auto (mismatch) > none.
5. Persisting manual overrides to ~/.claude_coding_agent/jetski_config.json with 0600 file permissions.
6. Guaranteed CSRF token redaction across all logs, strings, and API payloads.
7. Parsing recent conversation history from Jetski's global SQLite state database (state.vscdb).
8. Delegating subagent tasks via explicit inline subprocess environment passing and relay envelopes.

No third-party dependencies — standard library only.
"""

import json
import os
import re
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote


def redact_token(text: str, token: Optional[str] = None) -> str:
    """
    Ensure CSRF tokens or sensitive credentials do not appear in text outputs.

    Replaces all occurrences of the active CSRF token (and common token patterns)
    with a safe [REDACTED] placeholder.
    """
    if not text:
        return text

    tokens_to_redact = set()
    if token and len(token) > 4:
        tokens_to_redact.add(token)

    env_token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    if env_token and len(env_token) > 4:
        tokens_to_redact.add(env_token)

    result = text
    for tok in tokens_to_redact:
        result = result.replace(tok, "[REDACTED]")

    # Redact common CLI flags and env var pattern assignments
    result = re.sub(
        r'(--(?:extension_server_)?csrf_token\s+)[a-zA-Z0-9_-]+',
        r'\1[REDACTED]',
        result,
        flags=re.IGNORECASE
    )
    result = re.sub(
        r'(--(?:extension_server_)?csrf_token=)[a-zA-Z0-9_-]+',
        r'\1[REDACTED]',
        result,
        flags=re.IGNORECASE
    )
    result = re.sub(
        r'(ANTIGRAVITY_CSRF_TOKEN\s*[:=]\s*["\']?)[a-zA-Z0-9_-]+(["\']?)',
        r'\1[REDACTED]\2',
        result,
        flags=re.IGNORECASE
    )
    result = re.sub(
        r'("csrf_token"\s*:\s*")[^"]+(")',
        r'\1[REDACTED]\2',
        result,
        flags=re.IGNORECASE
    )
    return result


def get_config_path() -> Path:
    """Return the path to the persisted Jetski configuration file."""
    return Path.home() / ".claude_coding_agent" / "jetski_config.json"


def load_config(config_path: Optional[Path] = None) -> Dict[str, Any]:
    """
    Load persisted Jetski manual configuration.

    Fields:
      - address: Optional[str] (e.g. 'localhost:65127')
      - token: Optional[str] (CSRF token)
      - conversation_id: Optional[str] (Relay conversation UUID)
      - auto_discover: bool (default True)
    """
    target = config_path or get_config_path()
    if not target.exists() or not target.is_file():
        return {"auto_discover": True}
    try:
        with open(target, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {"auto_discover": True}
        if "auto_discover" not in data:
            data["auto_discover"] = True
        return data
    except Exception:
        return {"auto_discover": True}


def save_config(config_data: Dict[str, Any], config_path: Optional[Path] = None) -> bool:
    """
    Save manual configuration to disk with strict 0600 permissions.
    """
    target = config_path or get_config_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        # Open with 0600 file permissions (read/write only by owner)
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        fd = os.open(str(target), flags, 0o600)
        try:
            with open(fd, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=2)
        except Exception:
            os.close(fd)
            raise
        # Enforce chmod 0600 explicitly in case the file already existed
        os.chmod(str(target), 0o600)
        return True
    except Exception:
        return False


def extract_csrf_token(pid: int, ps_text: Optional[str] = None) -> Optional[str]:
    """
    Extract the CSRF token from the language server process command line args.

    Splits the ps output on whitespace and extracts the argument immediately
    following the literal '--csrf_token'. Does NOT match '--extension_server_csrf_token'.
    """
    if ps_text is None:
        try:
            res = subprocess.run(
                ["ps", "eww", str(pid)],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False
            )
            ps_text = res.stdout
        except Exception:
            return None

    tokens = ps_text.split()
    for idx, tok in enumerate(tokens):
        if tok == "--csrf_token" and idx + 1 < len(tokens):
            val = tokens[idx + 1].strip()
            if not val.startswith("--"):
                return val
        elif tok.startswith("--csrf_token="):
            return tok.split("=", 1)[1].strip()
    return None


def extract_workspace_tag(pid: int, ps_text: Optional[str] = None) -> Optional[str]:
    """
    Extract the workspace tag from the language server process command line.
    """
    if ps_text is None:
        try:
            res = subprocess.run(
                ["ps", "eww", str(pid)],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False
            )
            ps_text = res.stdout
        except Exception:
            return None

    tokens = ps_text.split()
    for idx, tok in enumerate(tokens):
        if tok == "--workspace_id" and idx + 1 < len(tokens):
            val = tokens[idx + 1].strip()
            if not val.startswith("--"):
                return val
        elif tok.startswith("--workspace_id="):
            return tok.split("=", 1)[1].strip()

    # Fallback to regex pattern matching workspace tags (e.g. file_Users_...)
    m = re.search(r"\b(file_[A-Za-z0-9_]+)\b", ps_text)
    if m:
        return m.group(1)
    return None


def normalize_workspace_tag(repo_root: str) -> str:
    """
    Convert a filesystem path into the workspace tag format used by Jetski.
    Example: /Users/emailandy/Documents/Code/Claude Coding Agent -> file_Users_emailandy_Documents_Code_Claude_20Coding_20Agent
    """
    try:
        resolved = str(Path(repo_root).resolve())
    except Exception:
        resolved = repo_root
    return "file" + resolved.replace("/", "_").replace(" ", "_20")


def matches_workspace(workspace_tag: Optional[str], repo_root: str) -> bool:
    """
    Check if a workspace tag corresponds to the specified repo_root directory.
    Matches exact normalized path or normalized basename substring.
    """
    if not workspace_tag or not repo_root:
        return False

    clean_tag = workspace_tag.strip()
    expected_tag = normalize_workspace_tag(repo_root).strip()

    if clean_tag == expected_tag:
        return True

    # Check normalized basename matching
    try:
        root_path = Path(repo_root).resolve()
        base_name = root_path.name
        normalized_base = base_name.replace(" ", "_20").replace("/", "_")
        if normalized_base and normalized_base in clean_tag:
            return True
    except Exception:
        pass

    return False


def classify_server_response(output_or_error: str) -> Tuple[str, str]:
    """
    Classify a server probe response based on verified error signatures.

    Signatures:
      - 'trajectory not found'              -> Working Jetski language server (authenticated)
      - 'error reading server preface: EOF' -> Not a gRPC endpoint
      - 'invalid CSRF token'                -> Wrong server for current token or invalid token
      - 'project_id is required...' or
        'projectsStore is nil...'           -> Working Jetski language server (authenticated)
    """
    text = output_or_error.strip()

    if any(k in text for k in ["trajectory not found", "project_id is required", "projectsStore is nil", "projectEnvConfig was provided"]):
        return (
            "working",
            "Working Jetski language server (authenticated gRPC endpoint)"
        )
    if "invalid CSRF token" in text or "Unauthenticated" in text:
        return (
            "invalid_token",
            "Wrong server for this token or invalid CSRF token"
        )
    if "error reading server preface: EOF" in text or "server preface" in text:
        return (
            "not_grpc",
            "Not a gRPC endpoint (HTTP/TLS web or inspector server)"
        )
    if any(k in text.lower() for k in ["connection refused", "unavailable", "timed out", "dial tcp"]):
        return (
            "unreachable",
            "Connection failed or server unreachable"
        )

    return (
        "unknown",
        f"Unclassified response: {redact_token(text[:120])}"
    )


def probe_port(
    port: int,
    csrf_token: Optional[str] = None,
    agentapi_bin: str = "agentapi",
    timeout_seconds: float = 3.5
) -> Dict[str, Any]:
    """
    Probe a candidate port using agentapi get-conversation-metadata probe123
    and classify the response.
    """
    addr = f"localhost:{port}"
    if not shutil.which(agentapi_bin):
        return {
            "address": addr,
            "port": port,
            "status": "unprobed",
            "classification": "agentapi binary not found in PATH",
            "is_working": False
        }

    cmd = [agentapi_bin, "get-conversation-metadata", "probe123"]
    env = os.environ.copy()
    env["ANTIGRAVITY_LS_ADDRESS"] = addr
    if csrf_token:
        env["ANTIGRAVITY_CSRF_TOKEN"] = csrf_token

    try:
        probe_res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            env=env,
            check=False
        )
        combined = f"{probe_res.stdout}\n{probe_res.stderr}"
        clean_lines = [
            l for l in combined.splitlines()
            if not l.startswith("ERROR: logging") and not l.startswith("WARNING")
        ]
        clean_text = "\n".join(clean_lines).strip()
        status, classification = classify_server_response(clean_text)
        is_working = (status == "working")

        return {
            "address": addr,
            "port": port,
            "status": status,
            "classification": classification,
            "is_working": is_working
        }
    except subprocess.TimeoutExpired:
        return {
            "address": addr,
            "port": port,
            "status": "timeout",
            "classification": f"Probe timed out after {timeout_seconds}s",
            "is_working": False
        }
    except Exception as e:
        return {
            "address": addr,
            "port": port,
            "status": "error",
            "classification": f"Probe error: {str(e)}",
            "is_working": False
        }


def discover_language_servers() -> List[Dict[str, Any]]:
    """
    Discover candidate Jetski/Antigravity language server processes via lsof and ps.

    Returns a list of dicts:
      [
        {
          "pid": int,
          "ports": [int, ...],
          "workspace_tag": str | None,
          "csrf_token": str | None
        },
        ...
      ]
    """
    pid_ports: Dict[int, List[int]] = {}

    try:
        res = subprocess.run(
            ["lsof", "-nP", "-iTCP", "-sTCP:LISTEN"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False
        )
        for line in res.stdout.splitlines():
            if re.search(r"language_", line, re.IGNORECASE):
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        pid = int(parts[1])
                    except ValueError:
                        continue
                    m = re.search(r":(\d+)\s+\(LISTEN\)", line)
                    if m:
                        port = int(m.group(1))
                        if pid not in pid_ports:
                            pid_ports[pid] = []
                        if port not in pid_ports[pid]:
                            pid_ports[pid].append(port)
    except Exception:
        pass

    servers: List[Dict[str, Any]] = []
    for pid, ports in pid_ports.items():
        ports.sort()
        csrf_tok = extract_csrf_token(pid)
        ws_tag = extract_workspace_tag(pid)
        servers.append({
            "pid": pid,
            "ports": ports,
            "workspace_tag": ws_tag,
            "csrf_token": csrf_tok
        })

    return servers


def resolve_credentials(repo_root: Optional[str] = None) -> Dict[str, Any]:
    """
    Resolve Jetski credentials with strict precedence:
      1. Explicit environment variables (ANTIGRAVITY_LS_ADDRESS / ANTIGRAVITY_CSRF_TOKEN)
      2. Saved manual configuration (~/.claude_coding_agent/jetski_config.json)
      3. AUTO-DISCOVERY matching the current repo root
      4. Auto-discovery of any working server (flagged with workspace_match=False)
      5. None

    Returns dict:
      {
        "address": str | None,
        "token": str | None,
        "pid": int | None,
        "source": "env" | "auto" | "manual" | "none",
        "workspace": str | None,
        "workspace_match": bool,
        "is_token_set": bool,
        "probed_ports": List[Dict[str, Any]]
      }
    """
    target_root = repo_root or os.getcwd()
    probed_ports_all: List[Dict[str, Any]] = []

    # 1. Explicit Environment Variables
    env_addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS")
    env_token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    if env_addr:
        return {
            "address": env_addr,
            "token": env_token,
            "pid": None,
            "source": "env",
            "workspace": None,
            "workspace_match": True,
            "is_token_set": bool(env_token),
            "probed_ports": []
        }

    # 2. Saved Manual Config (if manual override is set)
    cfg = load_config()
    manual_addr = cfg.get("address")
    manual_token = cfg.get("token")
    auto_discover_enabled = cfg.get("auto_discover", True)

    if manual_addr:
        return {
            "address": manual_addr,
            "token": manual_token,
            "pid": None,
            "source": "manual",
            "workspace": None,
            "workspace_match": True,
            "is_token_set": bool(manual_token),
            "probed_ports": []
        }

    # If auto-discovery is disabled and no manual address, return none
    if not auto_discover_enabled:
        return {
            "address": None,
            "token": None,
            "pid": None,
            "source": "none",
            "workspace": None,
            "workspace_match": False,
            "is_token_set": False,
            "probed_ports": []
        }

    # 3 & 4. Auto-Discovery
    servers = discover_language_servers()

    matching_servers: List[Dict[str, Any]] = []
    other_servers: List[Dict[str, Any]] = []

    for s in servers:
        ws_tag = s.get("workspace_tag")
        if matches_workspace(ws_tag, target_root):
            matching_servers.append(s)
        else:
            other_servers.append(s)

    # 3. Try matching servers first
    for s in matching_servers:
        tok = s.get("csrf_token")
        for port in s.get("ports", []):
            res = probe_port(port, csrf_token=tok)
            probed_ports_all.append(res)
            if res.get("is_working"):
                return {
                    "address": res.get("address"),
                    "token": tok,
                    "pid": s.get("pid"),
                    "source": "auto",
                    "workspace": s.get("workspace_tag"),
                    "workspace_match": True,
                    "is_token_set": bool(tok),
                    "probed_ports": probed_ports_all
                }

    # 4. Fallback to other discovered servers (workspace mismatch)
    for s in other_servers:
        tok = s.get("csrf_token")
        for port in s.get("ports", []):
            res = probe_port(port, csrf_token=tok)
            probed_ports_all.append(res)
            if res.get("is_working"):
                return {
                    "address": res.get("address"),
                    "token": tok,
                    "pid": s.get("pid"),
                    "source": "auto",
                    "workspace": s.get("workspace_tag"),
                    "workspace_match": False,
                    "is_token_set": bool(tok),
                    "probed_ports": probed_ports_all
                }

    # 5. None
    return {
        "address": None,
        "token": None,
        "pid": None,
        "source": "none",
        "workspace": None,
        "workspace_match": False,
        "is_token_set": False,
        "probed_ports": probed_ports_all
    }


def read_env(repo_root: Optional[str] = None) -> Dict[str, Any]:
    """
    Read Jetski / Antigravity orchestration credentials with guaranteed token redaction.
    """
    creds = resolve_credentials(repo_root)
    raw_token = creds.get("token")
    return {
        "ANTIGRAVITY_LS_ADDRESS": creds.get("address"),
        "ANTIGRAVITY_CSRF_TOKEN": "[REDACTED]" if raw_token else None,
        "ANTIGRAVITY_PROJECT_ID": os.environ.get("ANTIGRAVITY_PROJECT_ID"),
        "ANTIGRAVITY_CONVERSATION_ID": os.environ.get("ANTIGRAVITY_CONVERSATION_ID"),
        "source": creds.get("source"),
        "pid": creds.get("pid"),
        "workspace": creds.get("workspace"),
        "workspace_match": creds.get("workspace_match", False),
        "is_csrf_token_set": bool(raw_token),
        "is_ls_address_set": bool(creds.get("address")),
        "probed_ports": creds.get("probed_ports", [])
    }


def discover_ports(
    agentapi_bin: str = "agentapi",
    probe_timeout_seconds: float = 3.5,
    repo_root: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Discover candidate Jetski/Antigravity listening ports and classify each one.
    """
    servers = discover_language_servers()
    all_results: List[Dict[str, Any]] = []
    seen_ports = set()

    for s in servers:
        tok = s.get("csrf_token")
        for port in s.get("ports", []):
            if port not in seen_ports:
                seen_ports.add(port)
                res = probe_port(
                    port,
                    csrf_token=tok,
                    agentapi_bin=agentapi_bin,
                    timeout_seconds=probe_timeout_seconds
                )
                all_results.append(res)

    # Sort results so working servers appear first, followed by port number
    all_results.sort(key=lambda x: (not x.get("is_working", False), x.get("port", 0)))
    return all_results


def parse_db_key(key: str) -> Optional[Tuple[str, int, str]]:
    """
    Parse a conversation notification key from state.vscdb.

    Key format: antigravity.notification.agent-finished-<uuid>-<epoch_ms>

    CRITICAL PARSING RULE:
    UUIDs contain multiple hyphens (e.g. c3379bef-12c9-4569-a86e-730451a8ac52).
    Do NOT split on '-' blindly. Strip the trailing 10-16 digit millisecond epoch
    first, then treat the entire preceding string after the prefix as the UUID.

    Returns:
        Tuple of (conversation_uuid, epoch_ms, iso_timestamp) or None if not matching.
    """
    prefix = "agent-finished-"
    idx = key.find(prefix)
    if idx < 0:
        return None

    payload = key[idx + len(prefix):]
    # Match UUID part and trailing numeric epoch timestamp
    m = re.match(r"^(.+)-(\d{10,16})$", payload)
    if not m:
        return None

    conv_uuid = m.group(1).strip()
    try:
        epoch_ms = int(m.group(2))
        epoch_sec = epoch_ms / 1000.0
        # Format in local timezone with ISO representation
        iso_str = datetime.fromtimestamp(epoch_sec, tz=timezone.utc).astimezone().isoformat()
        return (conv_uuid, epoch_ms, iso_str)
    except (ValueError, OSError, OverflowError):
        return None


def get_default_state_db_path() -> Optional[Path]:
    """
    Resolve the default SQLite state database path for Jetski or Antigravity.
    """
    candidates = [
        Path.home() / "Library/Application Support/Jetski/User/globalStorage/state.vscdb",
        Path.home() / "Library/Application Support/Antigravity/User/globalStorage/state.vscdb",
        Path.home() / ".config/Jetski/User/globalStorage/state.vscdb",
        Path.home() / ".config/Antigravity/User/globalStorage/state.vscdb",
        Path.home() / "AppData/Roaming/Jetski/User/globalStorage/state.vscdb",
    ]
    for c in candidates:
        if c.exists() and c.is_file():
            return c
    return None


def list_conversations(
    db_path: Optional[str] = None,
    limit: Optional[int] = None
) -> List[Dict[str, Any]]:
    """
    List conversation UUIDs from the state database, newest first.

    Returns:
        List of dicts: [{"id": uuid, "last_finished_iso": iso_str, "timestamp_ms": epoch_ms}, ...]
    """
    resolved_path = Path(db_path) if db_path else get_default_state_db_path()
    if not resolved_path or not resolved_path.exists():
        return []

    latest_by_id: Dict[str, Tuple[int, str]] = {}

    try:
        # Connect in read-only mode to prevent DB locking
        uri = f"file:{resolved_path.resolve()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2.0)
        cursor = conn.cursor()
        cursor.execute("SELECT key FROM ItemTable WHERE key LIKE '%agent-finished%';")
        rows = cursor.fetchall()
        conn.close()

        for (key,) in rows:
            parsed = parse_db_key(str(key))
            if parsed:
                conv_id, epoch_ms, iso_str = parsed
                if conv_id not in latest_by_id or epoch_ms > latest_by_id[conv_id][0]:
                    latest_by_id[conv_id] = (epoch_ms, iso_str)

    except Exception:
        return []

    # Sort descending by timestamp (newest first)
    sorted_convs = sorted(
        latest_by_id.items(),
        key=lambda item: item[1][0],
        reverse=True
    )

    if limit is not None and limit > 0:
        sorted_convs = sorted_convs[:limit]

    return [
        {
            "id": conv_id,
            "last_finished_iso": iso_str,
            "timestamp_ms": epoch_ms,
        }
        for conv_id, (epoch_ms, iso_str) in sorted_convs
    ]


def get_live_conversation(db_path: Optional[str] = None) -> Optional[str]:
    """
    Find the most recent conversation UUID, which is the likely live one.
    """
    convs = list_conversations(db_path=db_path, limit=1)
    if convs:
        return convs[0]["id"]
    return os.environ.get("ANTIGRAVITY_CONVERSATION_ID")


def send_message(
    conv_id: str,
    content: str,
    title: Optional[str] = None,
    ls_address: Optional[str] = None,
    csrf_token: Optional[str] = None,
    repo_root: Optional[str] = None,
    agentapi_bin: str = "agentapi",
    timeout_seconds: float = 30.0
) -> Dict[str, Any]:
    """
    Send a message to a Jetski conversation using the agentapi CLI.

    Passes ANTIGRAVITY_LS_ADDRESS and ANTIGRAVITY_CSRF_TOKEN in an explicit
    subprocess environment dictionary to ensure reliable transport.
    """
    if not shutil.which(agentapi_bin):
        return {
            "success": False,
            "recipient_id": conv_id,
            "stdout": "",
            "stderr": f"Error: '{agentapi_bin}' executable not found in PATH.",
            "exit_code": 127
        }

    # Resolve credentials if not provided explicitly
    if not ls_address or not csrf_token:
        resolved = resolve_credentials(repo_root)
        if not ls_address:
            ls_address = resolved.get("address")
        if not csrf_token:
            csrf_token = resolved.get("token")

    cmd = [agentapi_bin, "send-message"]
    if title:
        cmd.append(f"--title={title}")
    cmd.extend([conv_id, content])

    # Build explicit environment dictionary
    env = os.environ.copy()
    if ls_address:
        env["ANTIGRAVITY_LS_ADDRESS"] = ls_address
    if csrf_token:
        env["ANTIGRAVITY_CSRF_TOKEN"] = csrf_token

    active_token = env.get("ANTIGRAVITY_CSRF_TOKEN")

    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            env=env,
            check=False
        )

        clean_stdout = "\n".join(
            l for l in res.stdout.splitlines()
            if not l.startswith("ERROR: logging") and not l.startswith("WARNING")
        ).strip()

        clean_stderr = "\n".join(
            l for l in res.stderr.splitlines()
            if not l.startswith("ERROR: logging") and not l.startswith("WARNING")
        ).strip()

        return {
            "success": (res.returncode == 0),
            "recipient_id": conv_id,
            "stdout": redact_token(clean_stdout, active_token),
            "stderr": redact_token(clean_stderr, active_token),
            "exit_code": res.returncode
        }
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "recipient_id": conv_id,
            "stdout": "",
            "stderr": f"Command timed out after {timeout_seconds} seconds.",
            "exit_code": -1
        }
    except Exception as e:
        return {
            "success": False,
            "recipient_id": conv_id,
            "stdout": "",
            "stderr": redact_token(f"Subprocess execution error: {str(e)}", active_token),
            "exit_code": -1
        }


def resolve_project_id(repo_root: Optional[str] = None, projects_dir: Optional[Path] = None) -> str:
    """
    Resolve the Jetski project ID from the environment or projects store.
    Defaults to 'outside-of-project' if no matching project UUID is found.
    """
    if env_proj := os.environ.get("ANTIGRAVITY_PROJECT_ID"):
        return env_proj

    pdir = projects_dir or (Path.home() / ".gemini" / "config" / "projects")
    if pdir.is_dir() and repo_root:
        target_path = Path(repo_root).resolve()
        for f in pdir.glob("*.json"):
            if f.name == "outside-of-project.json":
                continue
            try:
                with open(f, "r", encoding="utf-8") as pf:
                    data = json.load(pf)
                resources = data.get("projectResources", {}).get("resources", []) or data.get("workspaces", [])
                for res in resources:
                    ws_uri = (res.get("folderUri")
                              or res.get("gitFolder", {}).get("folderUri")
                              or res.get("uri", ""))
                    if ws_uri.startswith("file://"):
                        ws_path = Path(unquote(ws_uri[7:])).resolve()
                        if target_path == ws_path or target_path in ws_path.parents or ws_path in target_path.parents:
                            return data.get("id", "outside-of-project")
            except Exception:
                pass

    return "outside-of-project"


def new_conversation(
    prompt: str,
    title: Optional[str] = None,
    model: Optional[str] = None,
    profile: Optional[str] = None,
    project_id: Optional[str] = None,
    ls_address: Optional[str] = None,
    csrf_token: Optional[str] = None,
    repo_root: Optional[str] = None,
    agentapi_bin: str = "agentapi",
    timeout_seconds: float = 30.0
) -> Dict[str, Any]:
    """
    Start a new isolated Jetski subagent conversation using the agentapi CLI.

    Passes ANTIGRAVITY_LS_ADDRESS, ANTIGRAVITY_CSRF_TOKEN, and ANTIGRAVITY_PROJECT_ID
    in an explicit subprocess environment dictionary.
    """
    if not shutil.which(agentapi_bin):
        return {
            "success": False,
            "conversation_id": "",
            "stdout": "",
            "stderr": f"Error: '{agentapi_bin}' executable not found in PATH.",
            "exit_code": 127
        }

    # Resolve credentials if not provided explicitly
    if not ls_address or not csrf_token:
        resolved = resolve_credentials(repo_root)
        if not ls_address:
            ls_address = resolved.get("address")
        if not csrf_token:
            csrf_token = resolved.get("token")

    resolved_project_id = project_id or resolve_project_id(repo_root)

    cmd = [agentapi_bin, "new-conversation"]
    if model:
        cmd.append(f"--model={model}")
    if title:
        cmd.append(f"--title={title}")
    if profile:
        cmd.append(f"--profile={profile}")
    cmd.append(prompt)

    # Build explicit environment dictionary
    env = os.environ.copy()
    if ls_address:
        env["ANTIGRAVITY_LS_ADDRESS"] = ls_address
    if csrf_token:
        env["ANTIGRAVITY_CSRF_TOKEN"] = csrf_token
    if resolved_project_id:
        env["ANTIGRAVITY_PROJECT_ID"] = resolved_project_id

    # Do not inherit unrelated caller session metadata for new isolated conversations
    env.pop("ANTIGRAVITY_SOURCE_METADATA", None)
    env.pop("ANTIGRAVITY_CONVERSATION_ID", None)

    active_token = env.get("ANTIGRAVITY_CSRF_TOKEN")

    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            env=env,
            check=False
        )

        clean_stdout = "\n".join(
            l for l in res.stdout.splitlines()
            if not l.startswith("ERROR: logging") and not l.startswith("WARNING")
        ).strip()

        clean_stderr = "\n".join(
            l for l in res.stderr.splitlines()
            if not l.startswith("ERROR: logging") and not l.startswith("WARNING")
        ).strip()

        conv_id = ""
        try:
            parsed = json.loads(clean_stdout)
            resp = parsed.get("response", {})
            conv_id = (
                resp.get("newConversation", {}).get("conversationId")
                or resp.get("conversationId")
                or resp.get("conversation_id")
                or ""
            )
        except Exception:
            pass

        if not conv_id:
            m = re.search(r'"conversation_?id"\s*:\s*"([a-f0-9-]+)"', clean_stdout, re.IGNORECASE)
            if m:
                conv_id = m.group(1)

        return {
            "success": (res.returncode == 0),
            "conversation_id": conv_id,
            "stdout": redact_token(clean_stdout, active_token),
            "stderr": redact_token(clean_stderr, active_token),
            "exit_code": res.returncode
        }
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "conversation_id": "",
            "stdout": "",
            "stderr": f"Command timed out after {timeout_seconds} seconds.",
            "exit_code": -1
        }
    except Exception as e:
        return {
            "success": False,
            "conversation_id": "",
            "stdout": "",
            "stderr": redact_token(f"Subprocess execution error: {str(e)}", active_token),
            "exit_code": -1
        }


def wrap_relay(prompt: str, role: str = "Engineer") -> str:
    """
    Wrap a subagent task prompt in the legacy relay envelope.

    The envelope instructs an existing conversation to spawn a subagent
    with the exact verbatim prompt without summarizing or altering it.
    """
    clean_role = role.strip() or "Engineer"
    clean_prompt = prompt.strip()
    return (
        f"Please spawn a subagent ({clean_role}, model=pro, profile=coder, inherit=true) with EXACTLY the prompt below. Do not summarize or alter it.\n"
        f"=== BEGIN SUBAGENT PROMPT ===\n"
        f"{clean_prompt}\n"
        f"=== END SUBAGENT PROMPT ==="
    )



