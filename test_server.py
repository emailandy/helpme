import tempfile
from fastapi.testclient import TestClient
from adk_agent.server import create_app
from adk_agent.config import AgentConfig


def test_web_server():
    print("Testing Web UI server initialization...")
    with tempfile.TemporaryDirectory() as tmpdir:
        config = AgentConfig()
        app = create_app(config=config, save_dir=tmpdir)
        client = TestClient(app)

        # 1. Test Static Index Page
        print("Testing GET / ...")
        resp = client.get("/")
        assert resp.status_code == 200
        assert "Claude Opus 5.0" in resp.text or "claude-opus-5" in resp.text or "Help me" in resp.text
        print("✓ Static index HTML served successfully")

        # 2. Test GET /api/status
        print("Testing GET /api/status ...")
        resp = client.get("/api/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ready"
        assert data["model_id"] == "claude-opus-5"
        assert "repo" in data
        print("✓ /api/status returned valid payload")

        # 3. Test POST /api/repo/scan
        print("Testing POST /api/repo/scan ...")
        resp = client.post("/api/repo/scan", json={"repo_path": "."})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["total_files"] > 0
        print(f"✓ /api/repo/scan indexed {data['total_files']} files")

        # 4. Test GET /api/repo/files
        print("Testing GET /api/repo/files ...")
        resp = client.get("/api/repo/files")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["files"]) > 0
        print(f"✓ /api/repo/files returned {len(data['files'])} file entries")

        # 5. Test GET /api/repo/file
        print("Testing GET /api/repo/file?path=run.py ...")
        resp = client.get("/api/repo/file?path=run.py")
        assert resp.status_code == 200
        data = resp.json()
        assert "main" in data["content"]
        print("✓ /api/repo/file fetched run.py correctly")

        # 6. Test POST /api/repo/search
        print("Testing POST /api/repo/search ...")
        resp = client.post("/api/repo/search", json={"query": "CodingAssistantAgent"})
        assert resp.status_code == 200
        data = resp.json()
        assert "Found" in data["result"]
        print("✓ /api/repo/search returned matches")

        # 7. Test POST /api/chat/clear
        print("Testing POST /api/chat/clear ...")
        resp = client.post("/api/chat/clear")
        assert resp.status_code == 200
        assert resp.json()["success"] is True
        print("✓ /api/chat/clear completed successfully")

        # 8. Test GET /api/models & POST /api/model
        print("Testing GET /api/models & POST /api/model ...")
        resp = client.get("/api/models")
        assert resp.status_code == 200
        models_data = resp.json()
        assert len(models_data["models"]) >= 2
        model_ids = [m["id"] for m in models_data["models"]]
        assert "claude-opus-5" in model_ids
        assert "claude-fable-5" in model_ids

        # Switch to fable
        resp = client.post("/api/model", json={"model_id": "claude-fable-5"})
        assert resp.status_code == 200
        assert resp.json()["model_id"] == "claude-fable-5"

        # Verify status reflects fable
        resp = client.get("/api/status")
        assert resp.json()["model_id"] == "claude-fable-5"
        print("✓ Model switching to Claude Fable 5.0 verified")

        # 9. Test Session & History Endpoints
        print("Testing Session & Persistent Memory Endpoints...")
        resp = client.get("/api/chat/history")
        assert resp.status_code == 200
        hist_data = resp.json()
        assert "session_id" in hist_data
        assert "messages" in hist_data

        # List sessions
        resp = client.get("/api/sessions")
        assert resp.status_code == 200
        sess_list = resp.json()
        assert len(sess_list["sessions"]) >= 1

        # Create new session
        resp = client.post("/api/sessions/new", json={"title": "Test Refactor Session"})
        assert resp.status_code == 200
        new_sess_data = resp.json()
        assert new_sess_data["success"] is True
        new_sess_id = new_sess_data["session_id"]
        assert new_sess_data["title"] == "Test Refactor Session"

        # Switch session
        resp = client.post("/api/sessions/switch", json={"session_id": new_sess_id})
        assert resp.status_code == 200
        assert resp.json()["session_id"] == new_sess_id
        print("✓ Session creation and switching verified")

        # Delete session
        resp = client.delete(f"/api/sessions/{new_sess_id}")
        assert resp.status_code == 200
        assert resp.json()["success"] is True
        print("✓ Session deletion verified")

        print("\n🎉 All Web UI server tests passed!")


if __name__ == "__main__":
    test_web_server()
