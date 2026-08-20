"""
Unit & Smoke Test Suite for ADK Claude Coding Assistant Agent.
"""

import os
from pathlib import Path
from adk_agent.config import AgentConfig
from adk_agent.scanner import RepoScanner
from adk_agent.tools import ToolExecutor, TOOL_DEFINITIONS
from adk_agent.prompts import build_system_instruction
from adk_agent.agent import CodingAssistantAgent


def test_scanner_and_tools():
    print("Testing RepoScanner on current directory...")
    scanner = RepoScanner()
    snapshot = scanner.scan(".")

    print(f"✓ Scanned repo: {snapshot.repo_name}")
    print(f"✓ Total files: {snapshot.total_files}")
    print(f"✓ Total LOC: {snapshot.total_lines}")
    print(f"✓ Total estimated tokens: {snapshot.total_tokens}")
    print(f"✓ Key files: {list(snapshot.key_files_content.keys())}")
    assert snapshot.total_files > 0, "Should have indexed files"
    assert "README.md" in snapshot.all_files or "requirements.txt" in snapshot.all_files

    print("\nTesting ToolExecutor...")
    executor = ToolExecutor(snapshot)

    # Test list_directory
    list_out = executor.execute("list_directory", {"dir_path": "."})
    print("✓ list_directory output length:", len(list_out))
    assert "adk_agent" in list_out

    # Test find_files
    find_out = executor.execute("find_files", {"pattern": "*.py"})
    print("✓ find_files output:\n", find_out)
    assert "run.py" in find_out

    # Test read_file
    read_out = executor.execute("read_file", {"file_path": "run.py", "start_line": 1, "end_line": 15})
    print("✓ read_file output:\n", read_out)
    assert "def main" in read_out or "argparse" in read_out

    # Test search_code
    search_out = executor.execute("search_code", {"query": "ClaudeVertexClient"})
    print("✓ search_code output:\n", search_out)
    assert "ClaudeVertexClient" in search_out

    # Test get_repo_map
    map_out = executor.execute("get_repo_map", {})
    assert "Repository Map:" in map_out

    # Test Jetski tool definitions
    tool_names = [t["name"] for t in TOOL_DEFINITIONS]
    for expected_tool in [
        "jetski_doctor",
        "jetski_conversations",
        "jetski_spawn",
        "jetski_watch",
        "jetski_send_message",
        "jetski_get_metadata",
        "jetski_open_file_or_diff",
    ]:
        assert expected_tool in tool_names, f"Tool '{expected_tool}' missing from TOOL_DEFINITIONS"
        assert hasattr(executor, f"_tool_{expected_tool}"), f"Method '_tool_{expected_tool}' missing on ToolExecutor"
    print("✓ All Jetski tool definitions present in registry and dispatchable")

    # Test build_system_instruction
    sys_prompt = build_system_instruction(snapshot)
    print("\n✓ System instruction generated (length):", len(sys_prompt))
    assert "Active Repository Context" in sys_prompt
    assert "Jetski Multi-Agent Delegation" in sys_prompt

    print("\nTesting Agent initialization...")
    import tempfile
    with tempfile.TemporaryDirectory() as tmpdir:
        agent = CodingAssistantAgent(save_dir=tmpdir)
        loaded_snap = agent.load_repository(".", clear_messages=True)
        assert loaded_snap.total_files == snapshot.total_files
        assert len(agent.messages) == 0

    print("\nTesting Message Sanitization with Clean History...")
    from adk_agent.client import sanitize_messages
    sample_msgs = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": [
            {"type": "thinking", "thinking": "Let me think"},
            {"type": "text", "text": "Hello!"}
        ]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "123", "content": "result"}]},
        {"role": "assistant", "content": [
            {"type": "thinking", "thinking": "Valid thought", "signature": "sig_valid"},
            {"type": "tool_use", "id": "456", "name": "read_file", "input": {"file_path": "a.py"}}
        ]}
    ]
    cleaned = sanitize_messages(sample_msgs)
    assert len(cleaned) == 5  # user -> assistant -> user -> assistant -> user (continuation)
    assert len(cleaned[1]["content"]) == 1
    assert cleaned[1]["content"][0]["type"] == "text"
    assert len(cleaned[3]["content"]) == 1
    assert cleaned[3]["content"][0]["type"] == "tool_use"
    print("✓ Message sanitization verified")


def test_jetski_key_parsing_and_database():
    """Test state-DB key parsing and conversation listing with fixtures."""
    import sqlite3
    import tempfile
    import adk_agent.jetski as jetski

    print("\nTesting state-DB key parsing logic...")
    # Test UUID with multiple hyphens + trailing 13-digit millisecond epoch
    k1 = "antigravity.notification.agent-finished-c3379bef-12c9-4569-a86e-730451a8ac52-1787233099868"
    parsed1 = jetski.parse_db_key(k1)
    assert parsed1 is not None, "Failed to parse valid agent-finished key"
    uuid1, epoch1, iso1 = parsed1
    assert uuid1 == "c3379bef-12c9-4569-a86e-730451a8ac52", f"UUID mangled by naive split: {uuid1}"
    assert epoch1 == 1787233099868
    assert "2026" in iso1

    k2 = "antigravity.notification.agent-finished-9e4f409a-896e-4822-b53c-717520c4e65b-1786032196967"
    parsed2 = jetski.parse_db_key(k2)
    assert parsed2 is not None
    assert parsed2[0] == "9e4f409a-896e-4822-b53c-717520c4e65b"
    assert parsed2[1] == 1786032196967

    # Non-matching keys
    assert jetski.parse_db_key("antigravity.session.workspace-info") is None
    assert jetski.parse_db_key("agent-finished-invalid") is None
    print("✓ Database key parsing verified (UUID hyphen preservation intact)")

    print("Testing list_conversations with fixture SQLite DB...")
    with tempfile.NamedTemporaryFile(suffix=".vscdb") as tmp:
        conn = sqlite3.connect(tmp.name)
        cur = conn.cursor()
        cur.execute("CREATE TABLE ItemTable (key TEXT, value TEXT);")
        # Insert out of order with duplicates
        cur.execute("INSERT INTO ItemTable VALUES (?, ?);", (
            "antigravity.notification.agent-finished-old-conv-1111-1111-1111-1700000000000", "true"
        ))
        cur.execute("INSERT INTO ItemTable VALUES (?, ?);", (
            "antigravity.notification.agent-finished-live-conv-2222-2222-2222-1780000000000", "true"
        ))
        cur.execute("INSERT INTO ItemTable VALUES (?, ?);", (
            "antigravity.notification.agent-finished-live-conv-2222-2222-2222-1790000000000", "true"  # newer for same ID
        ))
        cur.execute("INSERT INTO ItemTable VALUES (?, ?);", (
            "antigravity.notification.agent-finished-mid-conv-3333-3333-3333-1750000000000", "true"
        ))
        conn.commit()
        conn.close()

        convs = jetski.list_conversations(db_path=tmp.name)
        assert len(convs) == 3, f"Expected 3 deduplicated conversations, got {len(convs)}"
        assert convs[0]["id"] == "live-conv-2222-2222-2222"
        assert convs[0]["timestamp_ms"] == 1790000000000
        assert convs[1]["id"] == "mid-conv-3333-3333-3333"
        assert convs[2]["id"] == "old-conv-1111-1111-1111"
        print("✓ list_conversations deduplication and newest-first sorting verified")


def test_jetski_token_redaction():
    """Verify raw CSRF tokens are strictly redacted and never leaked."""
    import os
    import adk_agent.jetski as jetski
    from adk_agent.scanner import RepoScanner
    from adk_agent.tools import ToolExecutor

    print("\nTesting CSRF token redaction invariants...")
    raw_secret_token = "secret-session-token-998877-aabb"
    orig_token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    os.environ["ANTIGRAVITY_CSRF_TOKEN"] = raw_secret_token

    try:
        # 1. Direct redact_token helper
        test_str = f"Connecting with ANTIGRAVITY_CSRF_TOKEN={raw_secret_token} on port 5555"
        redacted = jetski.redact_token(test_str, token=raw_secret_token)
        assert raw_secret_token not in redacted, "Raw token was not redacted by redact_token"
        assert "[REDACTED]" in redacted

        # 2. read_env()
        env_info = jetski.read_env()
        assert raw_secret_token not in str(env_info), "Raw token leaked in read_env() dictionary"
        assert env_info["ANTIGRAVITY_CSRF_TOKEN"] == "[REDACTED]"
        assert env_info["is_csrf_token_set"] is True

        # 3. Tool execution output
        scanner = RepoScanner()
        snap = scanner.scan(".")
        executor = ToolExecutor(snap)
        doctor_out = executor.execute("jetski_doctor", {})
        assert raw_secret_token not in doctor_out, "Raw token leaked in jetski_doctor output"
        assert "[REDACTED]" in doctor_out
        print("✓ CSRF token redaction invariant verified across all surfaces")
    finally:
        if orig_token:
            os.environ["ANTIGRAVITY_CSRF_TOKEN"] = orig_token
        else:
            os.environ.pop("ANTIGRAVITY_CSRF_TOKEN", None)


def test_jetski_graceful_degradation():
    """Verify all utilities degrade gracefully when agentapi is missing or IDE is down."""
    import adk_agent.jetski as jetski
    from adk_agent.scanner import RepoScanner
    from adk_agent.tools import ToolExecutor

    print("\nTesting graceful degradation without agentapi or IDE...")
    # Missing binary probe
    missing_ports = jetski.discover_ports(agentapi_bin="/nonexistent/bin/agentapi")
    for p in missing_ports:
        assert p["is_working"] is False

    # Missing binary send_message
    res = jetski.send_message(
        conv_id="fake-id",
        content="test",
        agentapi_bin="/nonexistent/bin/agentapi"
    )
    assert res["success"] is False
    assert "not found" in res["stderr"].lower()

    # Missing database
    missing_convs = jetski.list_conversations(db_path="/nonexistent/path/state.vscdb")
    assert missing_convs == []

    # Tool execution with bad args
    scanner = RepoScanner()
    snap = scanner.scan(".")
    executor = ToolExecutor(snap)
    
    # Watch tool with fast timeout
    watch_out = executor.execute("jetski_watch", {"timeout_minutes": 0.001, "interval_seconds": 0.05})
    assert "Honesty Notice" in watch_out
    assert "Watch Log" in watch_out

    print("✓ Graceful degradation verified with zero uncaught exceptions")


def test_prompt_templates_and_relay():
    """Verify measurement task prompt template and relay envelope invariants."""
    import adk_agent.jetski as jetski
    from adk_agent.prompt_templates import (
        MEASUREMENT_TASK_TEMPLATE,
        build_measurement_prompt,
        SUBAGENT_RELAY_TEMPLATE
    )

    print("\nTesting prompt templates and subagent relay formatting...")
    # 1. Measurement task prompt invariants
    prompt = build_measurement_prompt(
        objective="Evaluate VOR heuristic improvement",
        task_details="Run 5 seeds against baseline",
        named_traps="   - adpAnchorWeight is 0, so applyAdpAnchor REPLACES projPoints before computeVOR",
        verify_command="npm run verify",
        test_count="21 invariant"
    )

    assert "A NEGATIVE RESULT IS A SUCCESS." in prompt
    assert "|t| > 2" in prompt
    assert "adpAnchorWeight is 0, so applyAdpAnchor REPLACES projPoints before computeVOR" in prompt
    assert "Reuse the existing harness; do NOT reimplement it" in prompt
    assert "Write at most ONE new file" in prompt or "write at most ONE new file" in prompt.lower()
    assert "Cite the data fingerprint on every result row" in prompt
    assert "npm run verify" in prompt
    assert "21 invariant" in prompt
    print("✓ Measurement task prompt template invariants verified")

    # 2. Relay envelope formatting
    wrapped = jetski.wrap_relay(prompt="Optimize algorithm A", role="Benchmarker")
    assert "Please spawn a subagent (Benchmarker, model=pro, profile=coder, inherit=true) with EXACTLY the prompt below. Do not summarize or alter it." in wrapped
    assert "=== BEGIN SUBAGENT PROMPT ===" in wrapped
    assert "Optimize algorithm A" in wrapped
    assert "=== END SUBAGENT PROMPT ===" in wrapped
    print("✓ Strict relay envelope verified")


if __name__ == "__main__":
    test_scanner_and_tools()
    test_jetski_key_parsing_and_database()
    test_jetski_token_redaction()
    test_jetski_graceful_degradation()
    test_prompt_templates_and_relay()
    print("\n🎉 ALL TESTS PASSED CLEANLY!")

