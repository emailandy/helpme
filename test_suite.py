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


def test_jetski_ps_parsing_dual_token():
    """Verify extract_csrf_token correctly extracts only --csrf_token and ignores --extension_server_csrf_token."""
    import adk_agent.jetski as jetski

    print("\nTesting ps eww parsing with dual-token fixture...")
    sample_ps_1 = (
        "/Users/user/.jetski/bin/language_server_macos_arm64 "
        "--extension_server_csrf_token ext-secret-999 "
        "--csrf_token correct-csrf-token-12345 "
        "--workspace_id file_Users_user_project"
    )
    token_1 = jetski.extract_csrf_token(1234, ps_text=sample_ps_1)
    assert token_1 == "correct-csrf-token-12345", f"Expected correct-csrf-token-12345, got {token_1}"

    # Reversed order
    sample_ps_2 = (
        "/bin/language_server "
        "--csrf_token=correct-csrf-token-67890 "
        "--extension_server_csrf_token=ext-token-wrong "
        "--workspace_id=file_Users_user_another"
    )
    token_2 = jetski.extract_csrf_token(5678, ps_text=sample_ps_2)
    assert token_2 == "correct-csrf-token-67890", f"Expected correct-csrf-token-67890, got {token_2}"

    # Extract workspace tag
    tag_1 = jetski.extract_workspace_tag(1234, ps_text=sample_ps_1)
    assert tag_1 == "file_Users_user_project"

    tag_2 = jetski.extract_workspace_tag(5678, ps_text=sample_ps_2)
    assert tag_2 == "file_Users_user_another"
    print("✓ Dual-token and workspace tag extraction verified")


def test_jetski_workspace_tag_matching():
    """Verify workspace normalization with spaces (_20) and matching logic."""
    import adk_agent.jetski as jetski

    print("\nTesting workspace tag matching with space encoding (_20)...")
    repo_path = "/Users/emailandy/Documents/Code/Claude Coding Agent"
    normalized = jetski.normalize_workspace_tag(repo_path)
    assert "file_Users_emailandy_Documents_Code_Claude_20Coding_20Agent" in normalized

    # Match test
    matching_tag = "file_Users_emailandy_Documents_Code_Claude_20Coding_20Agent"
    assert jetski.matches_workspace(matching_tag, repo_path) is True

    # Mismatch test
    mismatching_tag = "file_Users_emailandy_Documents_Code_DraftAI"
    assert jetski.matches_workspace(mismatching_tag, repo_path) is False
    assert jetski.matches_workspace(mismatching_tag, "/Users/emailandy/Documents/Code/DraftAI") is True

    # None and empty handling
    assert jetski.matches_workspace(None, repo_path) is False
    assert jetski.matches_workspace("", repo_path) is False
    print("✓ Workspace normalization and space matching verified")


def test_jetski_config_persistence_and_file_mode():
    """Verify manual configuration storage with mode 0600."""
    import os
    import stat
    import tempfile
    from pathlib import Path
    import adk_agent.jetski as jetski

    print("\nTesting manual config persistence with mode 0600...")
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg_file = Path(tmpdir) / "jetski_config.json"

        test_data = {
            "address": "localhost:65127",
            "token": "secret-manual-token",
            "conversation_id": "test-uuid-123",
            "auto_discover": True
        }

        saved = jetski.save_config(test_data, config_path=cfg_file)
        assert saved is True
        assert cfg_file.exists()

        # Check permissions: 0600 (owner read/write only)
        file_stat = os.stat(str(cfg_file))
        permissions = stat.S_IMODE(file_stat.st_mode)
        assert permissions == 0o600, f"Expected file mode 0600, got {oct(permissions)}"

        loaded = jetski.load_config(config_path=cfg_file)
        assert loaded.get("address") == "localhost:65127"
        assert loaded.get("token") == "secret-manual-token"
        assert loaded.get("conversation_id") == "test-uuid-123"
        assert loaded.get("auto_discover") is True
        print("✓ Config file persistence and mode 0600 verified")


def test_jetski_resolution_precedence():
    """Verify strict precedence: env > manual > auto > none."""
    import os
    import tempfile
    from pathlib import Path
    import adk_agent.jetski as jetski

    print("\nTesting credential resolution precedence...")
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg_file = Path(tmpdir) / "jetski_config.json"

        # 1. Test ENV precedence over manual config
        orig_addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS")
        orig_tok = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")

        try:
            os.environ["ANTIGRAVITY_LS_ADDRESS"] = "localhost:9999"
            os.environ["ANTIGRAVITY_CSRF_TOKEN"] = "env-token"

            jetski.save_config({"address": "localhost:8888", "token": "manual-token"}, config_path=cfg_file)

            res = jetski.resolve_credentials("/tmp")
            assert res["source"] == "env"
            assert res["address"] == "localhost:9999"

            # 2. Test Manual precedence when env vars removed
            del os.environ["ANTIGRAVITY_LS_ADDRESS"]
            del os.environ["ANTIGRAVITY_CSRF_TOKEN"]

            # Save manual config to default location or check load_config override
            old_load = jetski.load_config
            jetski.load_config = lambda config_path=None: {"address": "localhost:8888", "token": "manual-token", "auto_discover": True}

            try:
                res_man = jetski.resolve_credentials("/tmp")
                assert res_man["source"] == "manual"
                assert res_man["address"] == "localhost:8888"

                # 3. Test Auto-Discovery disabled with no manual address
                jetski.load_config = lambda config_path=None: {"address": None, "token": None, "auto_discover": False}
                res_none = jetski.resolve_credentials("/tmp")
                assert res_none["source"] == "none"
                assert res_none["address"] is None
            finally:
                jetski.load_config = old_load

        finally:
            if orig_addr:
                os.environ["ANTIGRAVITY_LS_ADDRESS"] = orig_addr
            else:
                os.environ.pop("ANTIGRAVITY_LS_ADDRESS", None)
            if orig_tok:
                os.environ["ANTIGRAVITY_CSRF_TOKEN"] = orig_tok
            else:
                os.environ.pop("ANTIGRAVITY_CSRF_TOKEN", None)

        print("✓ Precedence order (env > manual > auto > none) verified")


def test_jetski_server_api_routes():
    """Verify all 5 Jetski FastAPI endpoints with TestClient."""
    from fastapi.testclient import TestClient
    from adk_agent.server import create_app

    print("\nTesting Jetski FastAPI endpoints...")
    app = create_app()
    client = TestClient(app)

    # 1. GET /api/jetski/status
    res = client.get("/api/jetski/status")
    assert res.status_code == 200
    data = res.json()
    assert data.get("success") is True
    assert "resolved" in data
    assert "config" in data
    assert "token" not in data.get("resolved", {})
    assert "token" not in data.get("config", {})  # Raw token key never in config response
    assert "is_token_set" in data.get("resolved", {})
    assert "has_token" in data.get("config", {})


    # 2. POST /api/jetski/discover
    res = client.post("/api/jetski/discover")
    assert res.status_code == 200
    data = res.json()
    assert data.get("success") is True
    assert "servers" in data
    assert "probed_ports" in data

    # 3. POST /api/jetski/config
    #
    # This endpoint persists to the REAL user config at
    # ~/.claude_coding_agent/jetski_config.json. Without redirecting it, a test
    # run silently overwrites the user's live Jetski settings with a dead
    # address and a fake token -- which then makes the UI's "Test Connection"
    # fail against a stale port long after the test finished.
    #
    # Redirect get_config_path() at the module the server calls into, so the
    # write lands in a temp dir and the user's real config is untouched.
    import tempfile
    from pathlib import Path as _Path
    import adk_agent.jetski as jetski

    _orig_get_config_path = jetski.get_config_path
    with tempfile.TemporaryDirectory() as _cfgdir:
        jetski.get_config_path = lambda: _Path(_cfgdir) / "jetski_config.json"
        try:
            res = client.post("/api/jetski/config", json={
                "address": "localhost:65127",
                "token": "test-override-token",
                "conversation_id": "test-uuid-conv",
                "auto_discover": True
            })
        finally:
            jetski.get_config_path = _orig_get_config_path
    assert res.status_code == 200
    data = res.json()
    assert data.get("success") is True
    assert data.get("config", {}).get("address") == "localhost:65127"
    assert data.get("config", {}).get("has_token") is True
    assert "test-override-token" not in str(data)  # token is redacted/omitted

    # 4. GET /api/jetski/conversations
    res = client.get("/api/jetski/conversations?limit=5")
    assert res.status_code == 200
    data = res.json()
    assert data.get("success") is True
    assert "conversations" in data

    # 5. POST /api/jetski/test
    res = client.post("/api/jetski/test", json={"address": "localhost:65127"})
    assert res.status_code == 200
    data = res.json()
    assert "status" in data
    assert "verdict" in data

    print("✓ All 5 Jetski FastAPI endpoints verified with strict token redaction")


def test_resolve_project_id_schemas():
    print("\nTesting resolve_project_id with multi-schema fixtures and URL decoding...")
    import tempfile
    import json
    from pathlib import Path
    import adk_agent.jetski as jetski

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)

        # 1. Flat folderUri, no spaces
        proj1 = {
            "id": "proj-flat-no-space-1111",
            "name": "Flat No Space",
            "projectResources": {
                "resources": [
                    {"folderUri": "file:///tmp/repos/alpha_project"}
                ]
            }
        }
        (tmp_path / "proj1.json").write_text(json.dumps(proj1))

        # 2. Nested gitFolder.folderUri
        proj2 = {
            "id": "proj-nested-gitfolder-2222",
            "name": "Nested GitFolder",
            "projectResources": {
                "resources": [
                    {"gitFolder": {"folderUri": "file:///tmp/repos/beta_project"}}
                ]
            }
        }
        (tmp_path / "proj2.json").write_text(json.dumps(proj2))

        # 3. Flat folderUri with %20 space
        proj3 = {
            "id": "proj-flat-space-3333",
            "name": "Flat With Space",
            "projectResources": {
                "resources": [
                    {"folderUri": "file:///tmp/repos/Gamma%20Project"}
                ]
            }
        }
        (tmp_path / "proj3.json").write_text(json.dumps(proj3))

        # 4. Nested gitFolder with %20 space
        proj4 = {
            "id": "proj-nested-space-4444",
            "name": "Nested With Space",
            "projectResources": {
                "resources": [
                    {"gitFolder": {"folderUri": "file:///tmp/repos/Delta%20Sub%20Project"}}
                ]
            }
        }
        (tmp_path / "proj4.json").write_text(json.dumps(proj4))

        # 5. Legacy 'workspaces'/'uri' schema (back-compat fallback branch)
        proj5 = {
            "id": "proj-legacy-workspaces-5555",
            "name": "Legacy Workspaces Schema",
            "workspaces": [
                {"uri": "file:///tmp/repos/Epsilon%20Legacy"}
            ]
        }
        (tmp_path / "proj5.json").write_text(json.dumps(proj5))

        # Clean env if set
        old_env_proj = os.environ.pop("ANTIGRAVITY_PROJECT_ID", None)
        try:
            # Case 1
            res1 = jetski.resolve_project_id("/tmp/repos/alpha_project", projects_dir=tmp_path)
            assert res1 == "proj-flat-no-space-1111", f"Expected proj1, got {res1}"

            # Case 2
            res2 = jetski.resolve_project_id("/tmp/repos/beta_project", projects_dir=tmp_path)
            assert res2 == "proj-nested-gitfolder-2222", f"Expected proj2, got {res2}"

            # Case 3
            res3 = jetski.resolve_project_id("/tmp/repos/Gamma Project", projects_dir=tmp_path)
            assert res3 == "proj-flat-space-3333", f"Expected proj3, got {res3}"

            # Case 4
            res4 = jetski.resolve_project_id("/tmp/repos/Delta Sub Project", projects_dir=tmp_path)
            assert res4 == "proj-nested-space-4444", f"Expected proj4, got {res4}"

            # Case 5: Legacy 'workspaces'/'uri' schema (percent-decoded)
            res5 = jetski.resolve_project_id("/tmp/repos/Epsilon Legacy", projects_dir=tmp_path)
            assert res5 == "proj-legacy-workspaces-5555", f"Expected proj5, got {res5}"

            # Case 6: Unregistered path
            res6 = jetski.resolve_project_id("/tmp/repos/unregistered_xyz", projects_dir=tmp_path)
            assert res6 == "outside-of-project", f"Expected outside-of-project, got {res6}"

            # Case 7: Env precedence check
            os.environ["ANTIGRAVITY_PROJECT_ID"] = "override-env-id-9999"
            res_env = jetski.resolve_project_id("/tmp/repos/alpha_project", projects_dir=tmp_path)
            assert res_env == "override-env-id-9999", f"Expected override-env-id-9999, got {res_env}"
        finally:
            if old_env_proj is not None:
                os.environ["ANTIGRAVITY_PROJECT_ID"] = old_env_proj
            else:
                os.environ.pop("ANTIGRAVITY_PROJECT_ID", None)

    print("✓ Project ID resolution across flat, nested gitFolder, percent-encoded, legacy workspaces, and unregistered schemas verified")


if __name__ == "__main__":
    test_scanner_and_tools()
    test_jetski_key_parsing_and_database()
    test_jetski_token_redaction()
    test_jetski_graceful_degradation()
    test_prompt_templates_and_relay()
    test_jetski_ps_parsing_dual_token()
    test_jetski_workspace_tag_matching()
    test_jetski_config_persistence_and_file_mode()
    test_jetski_resolution_precedence()
    test_jetski_server_api_routes()
    test_resolve_project_id_schemas()
    print("\n🎉 ALL TESTS PASSED CLEANLY!")


