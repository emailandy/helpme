"""
FastAPI Web Server for Claude Opus 5.0 Coding Assistant UI.
Provides REST and Server-Sent Events (SSE) endpoints for real-time interaction,
repository exploration, and autonomous tool calling.
"""

import json
import os
import asyncio
from pathlib import Path
from typing import Any, Dict, Optional
from fastapi import FastAPI, HTTPException, Request, BackgroundTasks
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from adk_agent.config import AgentConfig
from adk_agent.agent import CodingAssistantAgent
import adk_agent.jetski as jetski


# Request / Response Schemas
class ScanRequest(BaseModel):
    repo_path: str = Field(..., description="Target repository directory path")


class ChatRequest(BaseModel):
    message: str = Field(..., description="User prompt or query for Claude Opus 5.0")


class SearchRequest(BaseModel):
    query: str
    is_regex: bool = False
    case_sensitive: bool = False
    file_pattern: Optional[str] = None


class ModelSwitchRequest(BaseModel):
    model_id: str = Field(..., description="Target model ID or alias ('claude-opus-5', 'claude-fable-5', 'opus', 'fable')")


class SessionCreateRequest(BaseModel):
    title: Optional[str] = "New Conversation"


class SessionSwitchRequest(BaseModel):
    session_id: str


class JetskiConfigRequest(BaseModel):
    address: Optional[str] = None
    token: Optional[str] = None
    conversation_id: Optional[str] = None
    auto_discover: bool = True


class JetskiTestRequest(BaseModel):
    address: Optional[str] = None
    token: Optional[str] = None


def create_app(config: Optional[AgentConfig] = None, save_dir: Optional[str] = None) -> FastAPI:
    app = FastAPI(
        title="Claude Coding Assistant API (Opus 5 / Fable 5)",
        description="ADK-powered in-memory codebase assistant on Vertex AI",
        version="0.1.0"
    )

    # Enable CORS for local dev
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    agent_config = config or AgentConfig()
    agent = CodingAssistantAgent(agent_config, save_dir=save_dir)

    # Auto-scan if repo_path specified in config or current directory
    initial_repo = agent_config.repo_path or os.getcwd()
    try:
        agent.load_repository(initial_repo)
    except Exception:
        pass

    static_dir = Path(__file__).parent / "static"

    # API Endpoints
    @app.get("/api/status")
    async def get_status():
        """Retrieve current agent, model, and repository status."""
        from adk_agent.config import AVAILABLE_MODELS
        repo_data = None
        if agent.snapshot:
            repo_data = {
                "name": agent.snapshot.repo_name,
                "root_path": agent.snapshot.root_path,
                "total_files": agent.snapshot.total_files,
                "total_lines": agent.snapshot.total_lines,
                "total_bytes": agent.snapshot.total_bytes,
                "total_tokens": agent.snapshot.total_tokens,
                "languages": agent.snapshot.languages,
                "key_files": list(agent.snapshot.key_files_content.keys()),
            }

        return {
            "status": "ready",
            "model_id": agent_config.model_id,
            "model": agent_config.model_metadata,
            "available_models": list(AVAILABLE_MODELS.values()),
            "project_id": agent_config.project_id,
            "location_id": agent_config.location_id,
            "endpoint": agent_config.endpoint,
            "repo_loaded": agent.snapshot is not None,
            "repo": repo_data,
            "metrics": {
                "input_tokens": agent.total_input_tokens,
                "output_tokens": agent.total_output_tokens,
                "tool_calls": agent.total_tool_calls,
                "message_count": len(agent.messages)
            }
        }

    @app.get("/api/models")
    async def get_models():
        """Retrieve available models list."""
        from adk_agent.config import AVAILABLE_MODELS
        return {
            "current_model": agent_config.model_id,
            "models": list(AVAILABLE_MODELS.values())
        }

    @app.post("/api/model")
    async def switch_model(req: ModelSwitchRequest):
        """Switch active model between Opus 5 and Fable 5."""
        resolved = agent.switch_model(req.model_id)
        return {
            "success": True,
            "model_id": resolved,
            "model": agent_config.model_metadata
        }

    @app.post("/api/repo/scan")
    async def scan_repo(req: ScanRequest):
        """Scan a repository path and load it into memory."""
        try:
            snapshot = agent.load_repository(req.repo_path)
            return {
                "success": True,
                "repo_name": snapshot.repo_name,
                "root_path": snapshot.root_path,
                "total_files": snapshot.total_files,
                "total_lines": snapshot.total_lines,
                "total_bytes": snapshot.total_bytes,
                "total_tokens": snapshot.total_tokens,
                "languages": snapshot.languages,
                "file_tree": snapshot.file_tree,
                "key_files": list(snapshot.key_files_content.keys()),
            }
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

    @app.get("/api/repo/tree")
    async def get_repo_tree():
        """Get formatted file tree."""
        if not agent.snapshot:
            raise HTTPException(status_code=400, detail="No repository loaded.")
        return {
            "file_tree": agent.snapshot.file_tree,
            "root_path": agent.snapshot.root_path,
            "repo_name": agent.snapshot.repo_name
        }

    @app.get("/api/repo/files")
    async def get_repo_files():
        """Get list of indexed files with metadata."""
        if not agent.snapshot:
            raise HTTPException(status_code=400, detail="No repository loaded.")

        files = []
        for rel_path, finfo in sorted(agent.snapshot.all_files.items()):
            files.append({
                "rel_path": rel_path,
                "extension": finfo.extension,
                "size_bytes": finfo.size_bytes,
                "line_count": finfo.line_count,
                "is_key_file": finfo.is_key_file,
                "estimated_tokens": finfo.estimated_tokens
            })
        return {"files": files}

    @app.get("/api/repo/file")
    async def get_file_content(path: str):
        """Fetch content of a single file."""
        if not agent.snapshot:
            raise HTTPException(status_code=400, detail="No repository loaded.")

        target = Path(agent.snapshot.root_path) / path
        if not target.exists() or not target.is_file():
            raise HTTPException(status_code=404, detail=f"File '{path}' not found.")

        try:
            with open(target, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            return {
                "rel_path": path,
                "abs_path": str(target),
                "size_bytes": len(content.encode("utf-8")),
                "line_count": content.count("\n") + 1,
                "content": content
            }
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/repo/search")
    async def search_repo(req: SearchRequest):
        """Search code in repository."""
        if not agent.snapshot or not agent.tool_executor:
            raise HTTPException(status_code=400, detail="No repository loaded.")

        result = agent.tool_executor.execute("search_code", {
            "query": req.query,
            "is_regex": req.is_regex,
            "case_sensitive": req.case_sensitive,
            "file_pattern": req.file_pattern
        })
        return {"result": result}

    def _get_repo_info() -> Optional[Dict[str, Any]]:
        if not agent.snapshot:
            return None
        return {
            "root_path": agent.snapshot.root_path,
            "name": agent.snapshot.repo_name,
            "repo_name": agent.snapshot.repo_name,
            "total_files": agent.snapshot.total_files,
            "total_lines": agent.snapshot.total_lines,
            "total_bytes": agent.snapshot.total_bytes,
            "total_tokens": agent.snapshot.total_tokens,
            "languages": agent.snapshot.languages,
            "key_files": list(agent.snapshot.key_files_content.keys()),
        }

    @app.get("/api/chat/history")
    async def get_chat_history():
        """Retrieve conversation history and state for the active session."""
        return {
            "session_id": agent.session.session_id,
            "title": agent.session.title,
            "model_id": agent.session.model_id,
            "repo_path": agent.session.repo_path,
            "repo": _get_repo_info(),
            "messages": agent.messages,
            "metrics": agent.session.metrics
        }

    @app.get("/api/sessions")
    async def list_sessions():
        """List all saved conversation sessions."""
        return {
            "active_session_id": agent.session.session_id,
            "sessions": agent.session_manager.list_sessions()
        }

    @app.post("/api/sessions/new")
    async def create_new_session(req: SessionCreateRequest):
        """Create a fresh conversation session."""
        new_sess = agent.new_session(title=req.title or "New Conversation")
        return {
            "success": True,
            "session_id": new_sess.session_id,
            "title": new_sess.title,
            "model_id": new_sess.model_id,
            "repo_path": new_sess.repo_path,
            "repo": _get_repo_info(),
            "messages": new_sess.messages,
            "metrics": new_sess.metrics
        }

    @app.post("/api/sessions/switch")
    async def switch_session(req: SessionSwitchRequest):
        """Switch to a specific conversation session."""
        switched = agent.switch_session(req.session_id)
        if not switched:
            raise HTTPException(status_code=404, detail=f"Session '{req.session_id}' not found.")
        return {
            "success": True,
            "session_id": switched.session_id,
            "title": switched.title,
            "model_id": switched.model_id,
            "repo_path": switched.repo_path,
            "repo": _get_repo_info(),
            "messages": agent.messages,
            "metrics": agent.session.metrics
        }

    @app.delete("/api/sessions/{session_id}")
    async def delete_session(session_id: str):
        """Delete a saved conversation session."""
        success = agent.session_manager.delete_session(session_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
        if not agent.session_manager._active_session:
            agent.new_session()
        return {"success": True, "active_session_id": agent.session.session_id}

    @app.post("/api/chat/clear")
    async def clear_chat():
        """Clear conversation history for the active session."""
        agent.clear_history()
        return {"success": True, "message": "Conversation history cleared."}

    @app.post("/api/chat/stream")
    async def chat_stream(req: ChatRequest):
        """
        Execute real-time streaming chat with Claude Opus 5.0 and agent tools.
        Emits Server-Sent Events (SSE).
        """
        if not agent.snapshot:
            raise HTTPException(status_code=400, detail="Please scan a repository first.")

        async def event_generator():
            loop = asyncio.get_running_loop()
            queue = asyncio.Queue()

            def _emit(item: Dict[str, Any]):
                loop.call_soon_threadsafe(queue.put_nowait, item)

            def _on_text(chunk: str):
                _emit({"type": "text_delta", "delta": chunk})

            def _on_tool_start(name: str, tool_input: Dict[str, Any]):
                _emit({"type": "tool_start", "name": name, "input": tool_input})

            def _on_tool_end(name: str, output: str):
                _emit({"type": "tool_end", "name": name, "output": output})

            async def _run_agent_task():
                try:
                    await asyncio.to_thread(
                        agent.chat,
                        req.message,
                        on_text_delta=_on_text,
                        on_tool_start=_on_tool_start,
                        on_tool_end=_on_tool_end
                    )
                    _emit({"type": "done", "metrics": {
                        "input_tokens": agent.total_input_tokens,
                        "output_tokens": agent.total_output_tokens,
                        "tool_calls": agent.total_tool_calls
                    }})
                except Exception as ex:
                    import traceback
                    traceback.print_exc()
                    _emit({"type": "error", "error": str(ex)})

            # Start agent reasoning task in background
            task = asyncio.create_task(_run_agent_task())

            yield f"data: {json.dumps({'type': 'start'})}\n\n"

            while True:
                item = await queue.get()
                yield f"data: {json.dumps(item)}\n\n"

                if item.get("type") in ("done", "error"):
                    break

            await task

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no"
            }
        )

    @app.post("/api/chat/review")
    async def trigger_review():
        """
        Execute automated architectural review and recommendations stream.
        """
        if not agent.snapshot:
            raise HTTPException(status_code=400, detail="Please scan a repository first.")

        prompt = (
            "You have scanned this codebase. Provide a comprehensive architectural breakdown:\n"
            "1. **Architecture & Design**: Core components, workflows, entrypoints, and design patterns.\n"
            "2. **Code Health & Vulnerabilities**: Missing tests, security pitfalls, error handling gaps, or performance bottlenecks.\n"
            "3. **Prioritized Action Plan**: 3-5 high-impact recommendations we should implement together.\n\n"
            "Use your tools (read_file, search_code) to verify your findings if needed."
        )

        async def event_generator():
            loop = asyncio.get_running_loop()
            queue = asyncio.Queue()

            def _emit(item: Dict[str, Any]):
                loop.call_soon_threadsafe(queue.put_nowait, item)

            def _on_text(chunk: str):
                _emit({"type": "text_delta", "delta": chunk})

            def _on_tool_start(name: str, tool_input: Dict[str, Any]):
                _emit({"type": "tool_start", "name": name, "input": tool_input})

            def _on_tool_end(name: str, output: str):
                _emit({"type": "tool_end", "name": name, "output": output})

            async def _run_review_task():
                try:
                    await asyncio.to_thread(
                        agent.chat,
                        prompt,
                        on_text_delta=_on_text,
                        on_tool_start=_on_tool_start,
                        on_tool_end=_on_tool_end
                    )
                    _emit({"type": "done", "metrics": {
                        "input_tokens": agent.total_input_tokens,
                        "output_tokens": agent.total_output_tokens,
                        "tool_calls": agent.total_tool_calls
                    }})
                except Exception as ex:
                    import traceback
                    traceback.print_exc()
                    _emit({"type": "error", "error": str(ex)})

            task = asyncio.create_task(_run_review_task())

            yield f"data: {json.dumps({'type': 'start', 'is_review': True})}\n\n"

            while True:
                item = await queue.get()
                yield f"data: {json.dumps(item)}\n\n"

                if item.get("type") in ("done", "error"):
                    break

            await task

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no"
            }
        )

    # Jetski Orchestration API Endpoints
    @app.get("/api/jetski/status")
    async def get_jetski_status():
        """Retrieve current Jetski integration status, resolution, and candidate servers."""
        repo_root = agent.snapshot.root_path if agent.snapshot else os.getcwd()
        creds = jetski.resolve_credentials(repo_root)
        cfg = jetski.load_config()
        live_conv = jetski.get_live_conversation()

        safe_resolved = {
            "address": creds.get("address"),
            "source": creds.get("source"),
            "pid": creds.get("pid"),
            "workspace": creds.get("workspace"),
            "workspace_match": creds.get("workspace_match", False),
            "is_token_set": creds.get("is_token_set", False),
            "probed_ports": creds.get("probed_ports", [])
        }

        safe_config = {
            "address": cfg.get("address"),
            "has_token": bool(cfg.get("token")),
            "conversation_id": cfg.get("conversation_id"),
            "auto_discover": cfg.get("auto_discover", True)
        }

        return {
            "success": True,
            "resolved": safe_resolved,
            "config": safe_config,
            "active_repo_root": repo_root,
            "live_conversation_id": live_conv
        }

    @app.post("/api/jetski/discover")
    async def discover_jetski():
        """Force a fresh auto-discovery sweep across language servers and ports."""
        repo_root = agent.snapshot.root_path if agent.snapshot else os.getcwd()
        servers = jetski.discover_language_servers()
        probed = jetski.discover_ports(repo_root=repo_root)

        safe_servers = []
        for s in servers:
            ws_tag = s.get("workspace_tag")
            safe_servers.append({
                "pid": s.get("pid"),
                "workspace_tag": ws_tag,
                "workspace_match": jetski.matches_workspace(ws_tag, repo_root),
                "ports": s.get("ports", []),
                "has_token": bool(s.get("csrf_token"))
            })

        creds = jetski.resolve_credentials(repo_root)
        return {
            "success": True,
            "active_repo_root": repo_root,
            "servers": safe_servers,
            "probed_ports": probed,
            "recommended": {
                "address": creds.get("address"),
                "pid": creds.get("pid"),
                "source": creds.get("source"),
                "workspace_match": creds.get("workspace_match", False),
                "is_token_set": creds.get("is_token_set", False)
            }
        }

    @app.post("/api/jetski/config")
    async def update_jetski_config(req: JetskiConfigRequest):
        """Save manual configuration override to ~/.claude_coding_agent/jetski_config.json."""
        existing_cfg = jetski.load_config()

        new_cfg: Dict[str, Any] = {
            "auto_discover": req.auto_discover
        }

        if req.address is not None:
            new_cfg["address"] = req.address.strip() if req.address.strip() else None
        else:
            new_cfg["address"] = existing_cfg.get("address")

        if req.token is not None:
            new_cfg["token"] = req.token.strip() if req.token.strip() else None
        else:
            new_cfg["token"] = existing_cfg.get("token")

        if req.conversation_id is not None:
            new_cfg["conversation_id"] = req.conversation_id.strip() if req.conversation_id.strip() else None
        else:
            new_cfg["conversation_id"] = existing_cfg.get("conversation_id")

        saved = jetski.save_config(new_cfg)
        if not saved:
            raise HTTPException(status_code=500, detail="Failed to persist Jetski configuration to disk.")

        repo_root = agent.snapshot.root_path if agent.snapshot else os.getcwd()
        creds = jetski.resolve_credentials(repo_root)

        return {
            "success": True,
            "saved": True,
            "config": {
                "address": new_cfg.get("address"),
                "has_token": bool(new_cfg.get("token")),
                "conversation_id": new_cfg.get("conversation_id"),
                "auto_discover": new_cfg.get("auto_discover", True)
            },
            "resolved": {
                "address": creds.get("address"),
                "source": creds.get("source"),
                "pid": creds.get("pid"),
                "workspace": creds.get("workspace"),
                "workspace_match": creds.get("workspace_match", False),
                "is_token_set": creds.get("is_token_set", False)
            }
        }

    @app.get("/api/jetski/conversations")
    async def get_jetski_conversations(limit: int = 15):
        """List recent Jetski / Antigravity conversations from state.vscdb."""
        convs = jetski.list_conversations(limit=limit)
        return {
            "success": True,
            "total": len(convs),
            "conversations": [
                {
                    "id": c.get("id"),
                    "last_finished_iso": c.get("last_finished_iso"),
                    "timestamp_ms": c.get("timestamp_ms"),
                    "is_live": (idx == 0)
                }
                for idx, c in enumerate(convs)
            ]
        }

    @app.post("/api/jetski/test")
    async def test_jetski_connection(req: JetskiTestRequest):
        """Test connection and authentication to a language server address."""
        repo_root = agent.snapshot.root_path if agent.snapshot else os.getcwd()

        target_addr = req.address
        target_token = req.token

        if not target_addr:
            creds = jetski.resolve_credentials(repo_root)
            target_addr = creds.get("address")
            if not target_token:
                target_token = creds.get("token")

        if not target_addr:
            return {
                "success": False,
                "address": None,
                "status": "unconfigured",
                "classification": "No language server address configured or discovered.",
                "verdict": "❌ No language server address available to test."
            }

        port = None
        if ":" in target_addr:
            try:
                port = int(target_addr.split(":")[-1])
            except ValueError:
                pass
        elif target_addr.isdigit():
            port = int(target_addr)

        if port is None:
            return {
                "success": False,
                "address": target_addr,
                "status": "invalid_address",
                "classification": f"Invalid address format: '{target_addr}'",
                "verdict": "❌ Address format invalid. Expected localhost:<port> or <port>."
            }

        probe_result = jetski.probe_port(port, csrf_token=target_token)
        is_working = probe_result.get("is_working", False)
        status = probe_result.get("status", "unknown")
        classification = probe_result.get("classification", "")

        verdict_map = {
            "working": "✅ Connected successfully! Authenticated Jetski language server.",
            "invalid_token": "⚠️ Port reachable, but CSRF token was rejected or invalid.",
            "not_grpc": "⚪ Port reachable, but returned HTTP/inspector preface (not gRPC).",
            "unreachable": "❌ Connection refused or server unreachable on this port.",
            "timeout": "⏱️ Connection timed out while probing port.",
            "unprobed": "❌ agentapi binary not found in PATH."
        }
        verdict = verdict_map.get(status, f"Status: {status} ({classification})")

        return {
            "success": is_working,
            "address": probe_result.get("address"),
            "port": port,
            "status": status,
            "classification": classification,
            "verdict": verdict
        }

    # Static UI Files
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

        @app.get("/")
        async def serve_index():
            return FileResponse(static_dir / "index.html")

    return app
