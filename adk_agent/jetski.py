"""
Jetski & Antigravity Multi-Agent Orchestration Module.

Provides pure Python utilities for:
1. Discovering active Jetski language server ports and classifying them.
2. Inspecting orchestration environment variables with guaranteed CSRF token redaction.
3. Parsing recent conversation history from Jetski's global SQLite state database.
4. Sending messages to live conversations via the agentapi CLI using explicit inline environment dictionaries.
5. Formatting subagent prompts into strict relay envelopes.

No third-party dependencies — standard library only.
"""

import os
import re
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def redact_token(text: str, token: Optional[str] = None) -> str:
    """
    Ensure CSRF tokens or sensitive credentials do not appear in text outputs.

    Replaces all occurrences of the active CSRF token (and common token patterns)
    with a safe [REDACTED] placeholder.
    """
    if not text:
        return text

    # If explicit token passed or found in environment, redact exact string
    active_token = token or os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    result = text
    if active_token and len(active_token) > 4:
        result = result.replace(active_token, "[REDACTED]")

    # Redact common env var pattern assignments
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


def read_env() -> Dict[str, Any]:
    """
    Read Jetski / Antigravity orchestration environment variables.

    Returns a dictionary of environment variables with the CSRF token
    guaranteed to be redacted.
    """
    raw_token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    return {
        "ANTIGRAVITY_LS_ADDRESS": os.environ.get("ANTIGRAVITY_LS_ADDRESS"),
        "ANTIGRAVITY_CSRF_TOKEN": "[REDACTED]" if raw_token else None,
        "ANTIGRAVITY_PROJECT_ID": os.environ.get("ANTIGRAVITY_PROJECT_ID"),
        "ANTIGRAVITY_CONVERSATION_ID": os.environ.get("ANTIGRAVITY_CONVERSATION_ID"),
        "is_csrf_token_set": bool(raw_token),
        "is_ls_address_set": bool(os.environ.get("ANTIGRAVITY_LS_ADDRESS")),
    }


def classify_server_response(output_or_error: str) -> Tuple[str, str]:
    """
    Classify a server probe response based on verified error signatures.

    Signatures:
      - 'error reading server preface: EOF' -> Not a gRPC endpoint
      - 'invalid CSRF token'                -> Wrong server for current token or invalid token
      - 'project_id is required...' or
        'projectsStore is nil...'           -> Working Jetski language server (authenticated)
    """
    text = output_or_error.strip()

    if any(k in text for k in ["project_id is required", "projectsStore is nil", "projectEnvConfig was provided"]):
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


def discover_ports(
    agentapi_bin: str = "agentapi",
    probe_timeout_seconds: float = 3.5
) -> List[Dict[str, Any]]:
    """
    Discover candidate Jetski/Antigravity listening ports and classify each one.

    Uses `lsof` to find candidate listening TCP ports matching IDE processes,
    then probes each candidate with `agentapi` to identify the active gRPC server.
    """
    candidates: List[int] = []
    env_port: Optional[int] = None

    # If env var LS address is known, prioritize its port
    env_addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "")
    if ":" in env_addr:
        try:
            env_port = int(env_addr.split(":")[-1])
            candidates.append(env_port)
        except ValueError:
            pass

    # 1. Run lsof to discover listening TCP ports
    try:
        res = subprocess.run(
            ["lsof", "-nP", "-iTCP", "-sTCP:LISTEN"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False
        )
        for line in res.stdout.splitlines():
            if re.search(r"language_|jetski|antigrav|Electron", line, re.IGNORECASE):
                m = re.search(r":(\d+)\s+\(LISTEN\)", line)
                if m:
                    candidates.append(int(m.group(1)))
    except Exception:
        pass

    # Preserve order with env_port first if present, then sorted others
    seen = set()
    ordered_ports: List[int] = []
    if env_port and env_port in candidates:
        ordered_ports.append(env_port)
        seen.add(env_port)
    for p in sorted(candidates):
        if p not in seen:
            ordered_ports.append(p)
            seen.add(p)

    if not ordered_ports:
        return []

    # Check if agentapi is available
    has_agentapi = bool(shutil.which(agentapi_bin))

    results: List[Dict[str, Any]] = []
    csrf_token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "")

    for port in ordered_ports:
        addr = f"localhost:{port}"
        if not has_agentapi:
            results.append({
                "address": addr,
                "port": port,
                "status": "unprobed",
                "classification": "agentapi binary not found in PATH",
                "is_working": False
            })
            continue

        cmd = [agentapi_bin, "new-conversation", "probe"]
        env = os.environ.copy()
        env["ANTIGRAVITY_LS_ADDRESS"] = addr
        if csrf_token:
            env["ANTIGRAVITY_CSRF_TOKEN"] = csrf_token

        try:
            probe_res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=probe_timeout_seconds,
                env=env,
                check=False
            )
            combined = f"{probe_res.stdout}\n{probe_res.stderr}"
            # Filter gRPC debug lines
            clean_lines = [
                l for l in combined.splitlines()
                if not l.startswith("ERROR: logging") and not l.startswith("WARNING")
            ]
            clean_text = "\n".join(clean_lines).strip()
            status, classification = classify_server_response(clean_text)
            is_working = (status == "working")

            results.append({
                "address": addr,
                "port": port,
                "status": status,
                "classification": classification,
                "is_working": is_working
            })
        except subprocess.TimeoutExpired:
            results.append({
                "address": addr,
                "port": port,
                "status": "timeout",
                "classification": f"Probe timed out after {probe_timeout_seconds}s",
                "is_working": False
            })
        except Exception as e:
            results.append({
                "address": addr,
                "port": port,
                "status": "error",
                "classification": f"Probe error: {str(e)}",
                "is_working": False
            })

    # Sort results so working servers appear first, followed by port number
    results.sort(key=lambda x: (not x.get("is_working", False), x.get("port", 0)))
    return results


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


def wrap_relay(prompt: str, role: str = "Engineer") -> str:
    """
    Wrap a subagent task prompt in the strict relay envelope.

    The envelope instructs the receiving active conversation to spawn a subagent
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
