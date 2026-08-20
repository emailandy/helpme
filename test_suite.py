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
    assert "jetski_new_task" in tool_names
    assert "jetski_send_message" in tool_names
    assert "jetski_get_metadata" in tool_names
    assert "jetski_open_file_or_diff" in tool_names
    print("✓ Jetski tool definitions present in registry")

    # Test jetski_get_metadata
    meta_out = executor.execute("jetski_get_metadata", {"conversation_id": "2b3c7886-2489-4c83-ba74-aac2bfe6f03a"})
    assert "conversationMetadata" in meta_out or "workspaces" in meta_out
    print("✓ jetski_get_metadata verified via agentapi")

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
    # Check that thinking block was stripped from assistant turns:
    assert len(cleaned[1]["content"]) == 1
    assert cleaned[1]["content"][0]["type"] == "text"
    assert len(cleaned[3]["content"]) == 1
    assert cleaned[3]["content"][0]["type"] == "tool_use"
    print("✓ Message sanitization verified")

    print("\n🎉 All smoke tests passed successfully!")


if __name__ == "__main__":
    test_scanner_and_tools()
