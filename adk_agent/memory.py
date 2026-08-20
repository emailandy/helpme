"""
Persistent Memory and Session Storage for Claude Coding Assistant (ADK).
Saves and restores conversation history, loaded repository context, metrics,
and multi-turn reasoning traces to local disk.
"""

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class SessionData(BaseModel):
    """Data model for a persistent conversation session."""
    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = "New Conversation"
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    repo_path: Optional[str] = None
    model_id: str = "claude-opus-5"
    messages: List[Dict[str, Any]] = Field(default_factory=list)
    metrics: Dict[str, int] = Field(default_factory=lambda: {
        "input_tokens": 0,
        "output_tokens": 0,
        "tool_calls": 0,
        "message_count": 0
    })

    def update_title_from_first_message(self):
        """Generate a concise title from the first user message."""
        for msg in self.messages:
            if msg.get("role") == "user":
                content = msg.get("content", [])
                text = ""
                if isinstance(content, str):
                    text = content
                elif isinstance(content, list):
                    for b in content:
                        if isinstance(b, dict) and b.get("type") == "text":
                            text += b.get("text", "")
                text = text.strip()
                if text:
                    self.title = text[:40] + ("..." if len(text) > 40 else "")
                    break


class SessionManager:
    """Manages disk persistence and lifecycle of agent conversation sessions."""

    def __init__(self, storage_dir: Optional[str] = None):
        if storage_dir:
            self.storage_dir = Path(os.path.expanduser(storage_dir)).resolve()
        else:
            self.storage_dir = Path(os.path.expanduser("~/.claude_coding_agent/sessions")).resolve()

        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.active_session_file = self.storage_dir / ".active_session"
        self._active_session: Optional[SessionData] = None

    def _get_session_path(self, session_id: str) -> Path:
        return self.storage_dir / f"{session_id}.json"

    def get_or_create_active_session(
        self,
        default_repo_path: Optional[str] = None,
        default_model_id: str = "claude-opus-5"
    ) -> SessionData:
        """
        Retrieve the currently active session, or the latest saved session,
        or create a new session if none exists.
        """
        if self._active_session:
            return self._active_session

        # Check .active_session pointer file
        if self.active_session_file.exists():
            try:
                active_id = self.active_session_file.read_text(encoding="utf-8").strip()
                if active_id:
                    session = self.load_session(active_id)
                    if session:
                        self._active_session = session
                        return session
            except Exception:
                pass

        # Check most recent session file
        sessions = self.list_sessions()
        if sessions:
            latest_id = sessions[0]["session_id"]
            session = self.load_session(latest_id)
            if session:
                self._active_session = session
                self._set_active_pointer(latest_id)
                return session

        # Create brand new session
        new_session = SessionData(
            repo_path=default_repo_path,
            model_id=default_model_id
        )
        self.save_session(new_session)
        self._active_session = new_session
        self._set_active_pointer(new_session.session_id)
        return new_session

    def create_new_session(
        self,
        repo_path: Optional[str] = None,
        model_id: str = "claude-opus-5",
        title: str = "New Conversation"
    ) -> SessionData:
        """Create and activate a fresh session."""
        session = SessionData(
            repo_path=repo_path,
            model_id=model_id,
            title=title
        )
        self.save_session(session)
        self._active_session = session
        self._set_active_pointer(session.session_id)
        return session

    def load_session(self, session_id: str) -> Optional[SessionData]:
        """Load a session by its ID from disk."""
        target = self._get_session_path(session_id)
        if not target.exists():
            return None
        try:
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            return SessionData(**data)
        except Exception:
            return None

    def switch_active_session(self, session_id: str) -> Optional[SessionData]:
        """Switch current active session."""
        session = self.load_session(session_id)
        if session:
            self._active_session = session
            self._set_active_pointer(session_id)
            return session
        return None

    def save_session(self, session: SessionData):
        """Save session state to disk."""
        session.updated_at = time.time()
        session.metrics["message_count"] = len(session.messages)
        if session.title == "New Conversation":
            session.update_title_from_first_message()

        target = self._get_session_path(session.session_id)
        try:
            with open(target, "w", encoding="utf-8") as f:
                json.dump(session.model_dump(), f, indent=2)
            self._active_session = session
            self._set_active_pointer(session.session_id)
        except Exception as e:
            print(f"[Warning] Failed to save session: {e}")

    def delete_session(self, session_id: str) -> bool:
        """Delete a saved session."""
        target = self._get_session_path(session_id)
        if target.exists():
            try:
                target.unlink()
                if self._active_session and self._active_session.session_id == session_id:
                    self._active_session = None
                    if self.active_session_file.exists():
                        self.active_session_file.unlink()
                return True
            except Exception:
                return False
        return False

    def list_sessions(self) -> List[Dict[str, Any]]:
        """List all saved sessions sorted by last updated time."""
        results = []
        for file in self.storage_dir.glob("*.json"):
            try:
                with open(file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                results.append({
                    "session_id": data.get("session_id", file.stem),
                    "title": data.get("title", "Conversation"),
                    "repo_path": data.get("repo_path"),
                    "model_id": data.get("model_id", "claude-opus-5"),
                    "message_count": len(data.get("messages", [])),
                    "created_at": data.get("created_at", 0),
                    "updated_at": data.get("updated_at", 0),
                })
            except Exception:
                continue

        results.sort(key=lambda x: x["updated_at"], reverse=True)
        return results

    def _set_active_pointer(self, session_id: str):
        try:
            self.active_session_file.write_text(session_id, encoding="utf-8")
        except Exception:
            pass
