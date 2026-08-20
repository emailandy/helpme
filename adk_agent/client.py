"""
Vertex AI Anthropic Claude Client.
Handles rawPredict and streamRawPredict communication, authentication,
tool calling payloads, thinking blocks, and Server-Sent Event (SSE) streaming.
"""

import json
import time
from typing import Any, Callable, Dict, Generator, List, Optional, Tuple
import httpx
from pydantic import BaseModel, Field

from adk_agent.config import AgentConfig
from adk_agent.auth import AuthManager


class ClaudeResponse(BaseModel):
    """Normalized response from Claude Opus model."""
    id: str = ""
    role: str = "assistant"
    content: List[Dict[str, Any]] = Field(default_factory=list)
    stop_reason: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0
    raw_response: Dict[str, Any] = Field(default_factory=dict)

    @property
    def text(self) -> str:
        """Extract concatenated text from all text blocks."""
        texts = []
        for block in self.content:
            if block.get("type") == "text":
                texts.append(block.get("text", ""))
        return "".join(texts)

    @property
    def thinking(self) -> str:
        """Extract concatenated thinking from thinking blocks."""
        chunks = []
        for block in self.content:
            if block.get("type") == "thinking":
                chunks.append(block.get("thinking", ""))
        return "".join(chunks)

    @property
    def tool_calls(self) -> List[Dict[str, Any]]:
        """Extract all tool_use blocks."""
        calls = []
        for block in self.content:
            if block.get("type") == "tool_use":
                calls.append({
                    "id": block.get("id", ""),
                    "name": block.get("name", ""),
                    "input": block.get("input", {})
                })
        return calls


def sanitize_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Sanitize and validate messages before sending to Anthropic/Vertex AI.
    Ensures:
    1. Text content blocks MUST contain non-empty, non-whitespace text.
    2. Thinking blocks are stripped from past history turns (Anthropic Vertex AI does not allow thinking blocks re-sent in history).
    3. Tool use and tool results have required keys and non-empty content.
    4. Every tool_result block in message N matches a tool_use block in message N-1 (orphaned tool_results are converted to text blocks).
    5. Roles strictly alternate (user -> assistant -> user -> assistant).
    6. Consecutive messages of the same role are merged.
    7. First and last messages have role 'user'.
    """
    raw_sanitized: List[Dict[str, Any]] = []

    for msg in messages:
        role = msg.get("role", "user")
        raw_content = msg.get("content", [])

        if isinstance(raw_content, str):
            if raw_content.strip():
                raw_sanitized.append({
                    "role": role,
                    "content": [{"type": "text", "text": raw_content}]
                })
            continue

        if not isinstance(raw_content, list):
            continue

        clean_blocks: List[Dict[str, Any]] = []
        for block in raw_content:
            if not isinstance(block, dict):
                continue

            b_type = block.get("type")

            if b_type == "text":
                txt = block.get("text", "")
                if isinstance(txt, str) and txt.strip():
                    clean_blocks.append({"type": "text", "text": txt})

            elif b_type == "tool_use":
                call_id = block.get("id", "")
                tool_name = block.get("name", "")
                if call_id and tool_name:
                    clean_blocks.append({
                        "type": "tool_use",
                        "id": call_id,
                        "name": tool_name,
                        "input": block.get("input", {}) if isinstance(block.get("input"), dict) else {}
                    })

            elif b_type == "tool_result":
                call_id = block.get("tool_use_id", "")
                content_val = block.get("content", "")
                if isinstance(content_val, list):
                    clean_blocks.append({
                        "type": "tool_result",
                        "tool_use_id": call_id,
                        "content": content_val
                    })
                else:
                    c_str = str(content_val) if content_val is not None else ""
                    if not c_str.strip():
                        c_str = "(empty output)"
                    clean_blocks.append({
                        "type": "tool_result",
                        "tool_use_id": call_id,
                        "content": c_str
                    })

            # Thinking blocks from past assistant turns are omitted in history
            # to comply with Vertex AI Anthropic schema rules.

        if clean_blocks:
            raw_sanitized.append({
                "role": role,
                "content": clean_blocks
            })

    if not raw_sanitized:
        return []

    # Enforce strictly alternating roles (merge consecutive identical roles)
    merged: List[Dict[str, Any]] = []
    for msg in raw_sanitized:
        if merged and merged[-1]["role"] == msg["role"]:
            merged[-1]["content"].extend(msg["content"])
        else:
            merged.append({"role": msg["role"], "content": list(msg["content"])})

    # Ensure first message is user
    while merged and merged[0]["role"] != "user":
        merged.pop(0)

    # Validate tool_use and tool_result pairing across turns
    # Every tool_result in message N MUST have a corresponding tool_use in message N-1.
    # If not, convert orphaned tool_result to a text block so Vertex AI never errors.
    final_messages: List[Dict[str, Any]] = []
    for msg in merged:
        role = msg["role"]
        content = msg["content"]

        if role == "user":
            prev_tool_ids = set()
            if final_messages and final_messages[-1]["role"] == "assistant":
                for b in final_messages[-1]["content"]:
                    if b.get("type") == "tool_use":
                        prev_tool_ids.add(b.get("id"))

            validated_content = []
            for b in content:
                if b.get("type") == "tool_result":
                    tid = b.get("tool_use_id")
                    if tid in prev_tool_ids:
                        validated_content.append(b)
                    else:
                        val = b.get("content", "")
                        text_repr = json.dumps(val) if isinstance(val, (dict, list)) else str(val)
                        validated_content.append({
                            "type": "text",
                            "text": f"[Previous Tool Result]:\n{text_repr}"
                        })
                else:
                    validated_content.append(b)

            if validated_content:
                final_messages.append({"role": "user", "content": validated_content})

        elif role == "assistant":
            final_messages.append(msg)

    # Ensure last message is user
    if final_messages and final_messages[-1]["role"] != "user":
        final_messages.append({"role": "user", "content": [{"type": "text", "text": "Please continue."}]})

    return final_messages


class ClaudeVertexClient:
    """Client for interacting with Anthropic Claude on Google Cloud Vertex AI."""

    def __init__(self, config: AgentConfig, auth_manager: Optional[AuthManager] = None):
        self.config = config
        self.auth_manager = auth_manager or AuthManager(explicit_token=config.auth_token)
        self._http_client = httpx.Client(timeout=120.0)

    def _get_headers(self, force_refresh_token: bool = False) -> Dict[str, str]:
        token = self.auth_manager.get_token(force_refresh=force_refresh_token)
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json, text/event-stream"
        }

    def _build_payload(
        self,
        messages: List[Dict[str, Any]],
        system_instruction: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        stream: bool = False
    ) -> Dict[str, Any]:
        clean_msgs = sanitize_messages(messages)
        payload: Dict[str, Any] = {
            "anthropic_version": self.config.anthropic_version,
            "max_tokens": self.config.max_tokens,
            "messages": clean_msgs,
        }
        if self.config.temperature is not None:
            payload["temperature"] = self.config.temperature
        if stream:
            payload["stream"] = True
        if system_instruction:
            payload["system"] = system_instruction
        if tools:
            payload["tools"] = tools
        return payload

    def generate(
        self,
        messages: List[Dict[str, Any]],
        system_instruction: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        max_retries: int = 3
    ) -> ClaudeResponse:
        """
        Execute non-streaming prediction via rawPredict.
        """
        url = self.config.raw_predict_url
        payload = self._build_payload(messages, system_instruction, tools, stream=False)

        for attempt in range(max_retries):
            force_refresh = (attempt > 0)
            headers = self._get_headers(force_refresh_token=force_refresh)

            try:
                response = self._http_client.post(url, headers=headers, json=payload)

                if response.status_code == 401 and attempt < max_retries - 1:
                    # Token expired, retry with refreshed token
                    continue

                if response.status_code != 200:
                    error_detail = response.text
                    try:
                        err_json = response.json()
                        error_detail = json.dumps(err_json, indent=2)
                    except Exception:
                        pass
                    raise RuntimeError(
                        f"Vertex AI request failed with HTTP {response.status_code}:\n{error_detail}"
                    )

                data = response.json()
                usage = data.get("usage", {})
                return ClaudeResponse(
                    id=data.get("id", ""),
                    role=data.get("role", "assistant"),
                    content=data.get("content", []),
                    stop_reason=data.get("stop_reason"),
                    input_tokens=usage.get("input_tokens", 0),
                    output_tokens=usage.get("output_tokens", 0),
                    raw_response=data
                )
            except httpx.RequestError as e:
                if attempt == max_retries - 1:
                    raise RuntimeError(f"Network error communicating with Vertex AI: {str(e)}") from e
                time.sleep(1.0 * (attempt + 1))

        raise RuntimeError("Failed to generate response after maximum retries.")

    def stream_generate(
        self,
        messages: List[Dict[str, Any]],
        system_instruction: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        on_text_delta: Optional[Callable[[str], None]] = None,
        on_thinking_delta: Optional[Callable[[str], None]] = None,
        max_retries: int = 3
    ) -> ClaudeResponse:
        """
        Execute streaming prediction via streamRawPredict, invoking on_text_delta
        as tokens arrive, capturing thinking blocks and signatures, and returning the aggregated ClaudeResponse.
        Automatically retries with refreshed credentials if HTTP 401 is encountered.
        """
        url = self.config.stream_predict_url
        payload = self._build_payload(messages, system_instruction, tools, stream=True)

        for attempt in range(max_retries):
            force_refresh = (attempt > 0)
            headers = self._get_headers(force_refresh_token=force_refresh)

            content_blocks: List[Dict[str, Any]] = []
            current_block: Optional[Dict[str, Any]] = None
            stop_reason: Optional[str] = None
            msg_id = ""
            input_tokens = 0
            output_tokens = 0

            try:
                with self._http_client.stream("POST", url, headers=headers, json=payload) as response:
                    if response.status_code == 401 and attempt < max_retries - 1:
                        # Token expired, retry with refreshed credentials
                        continue

                    if response.status_code != 200:
                        error_text = response.read().decode("utf-8", errors="replace")
                        raise RuntimeError(
                            f"Vertex AI stream failed with HTTP {response.status_code}:\n{error_text}"
                        )

                    for line in response.iter_lines():
                        line = line.strip()
                        if not line or not line.startswith("data:"):
                            continue

                        data_str = line[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue

                        try:
                            event = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        event_type = event.get("type")

                        if event_type == "message_start":
                            msg = event.get("message", {})
                            msg_id = msg.get("id", "")
                            usage = msg.get("usage", {})
                            input_tokens = usage.get("input_tokens", 0)

                        elif event_type == "content_block_start":
                            index = event.get("index", 0)
                            block_info = event.get("content_block", {})
                            block_type = block_info.get("type", "text")

                            current_block = {
                                "type": block_type,
                                "index": index
                            }
                            if block_type == "text":
                                current_block["text"] = block_info.get("text", "")
                            elif block_type == "thinking":
                                current_block["thinking"] = block_info.get("thinking", "")
                                current_block["signature"] = block_info.get("signature", "")
                            elif block_type == "tool_use":
                                current_block["id"] = block_info.get("id", "")
                                current_block["name"] = block_info.get("name", "")
                                current_block["input_json_str"] = ""

                        elif event_type == "content_block_delta":
                            delta = event.get("delta", {})
                            delta_type = delta.get("type")

                            if delta_type == "text_delta" and current_block:
                                text_chunk = delta.get("text", "")
                                current_block["text"] = current_block.get("text", "") + text_chunk
                                if on_text_delta:
                                    on_text_delta(text_chunk)

                            elif delta_type == "thinking_delta" and current_block:
                                thinking_chunk = delta.get("thinking", "")
                                current_block["thinking"] = current_block.get("thinking", "") + thinking_chunk
                                if on_thinking_delta:
                                    on_thinking_delta(thinking_chunk)

                            elif delta_type == "signature_delta" and current_block:
                                sig_chunk = delta.get("signature", "")
                                current_block["signature"] = current_block.get("signature", "") + sig_chunk

                            elif delta_type == "input_json_delta" and current_block:
                                partial_json = delta.get("partial_json", "")
                                current_block["input_json_str"] = current_block.get("input_json_str", "") + partial_json

                        elif event_type == "content_block_stop":
                            if current_block:
                                if current_block.get("type") == "tool_use":
                                    json_str = current_block.pop("input_json_str", "{}")
                                    try:
                                        current_block["input"] = json.loads(json_str) if json_str else {}
                                    except Exception:
                                        current_block["input"] = {}
                                elif current_block.get("type") == "text":
                                    if not current_block.get("text", "").strip():
                                        current_block = None

                                if current_block:
                                    current_block.pop("index", None)
                                    content_blocks.append(current_block)
                                    current_block = None

                        elif event_type == "message_delta":
                            delta = event.get("delta", {})
                            if "stop_reason" in delta:
                                stop_reason = delta["stop_reason"]
                            usage = event.get("usage", {})
                            output_tokens = usage.get("output_tokens", output_tokens)

                        elif event_type == "message_stop":
                            pass

                # In case current_block wasn't closed
                if current_block:
                    if current_block.get("type") == "tool_use":
                        json_str = current_block.pop("input_json_str", "{}")
                        try:
                            current_block["input"] = json.loads(json_str) if json_str else {}
                        except Exception:
                            current_block["input"] = {}
                    elif current_block.get("type") == "text":
                        if not current_block.get("text", "").strip():
                            current_block = None

                    if current_block:
                        current_block.pop("index", None)
                        content_blocks.append(current_block)

                return ClaudeResponse(
                    id=msg_id,
                    role="assistant",
                    content=content_blocks,
                    stop_reason=stop_reason,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens
                )

            except httpx.RequestError as e:
                if attempt == max_retries - 1:
                    raise RuntimeError(f"Network error communicating with Vertex AI: {str(e)}") from e
                time.sleep(1.0 * (attempt + 1))

        raise RuntimeError("Failed to stream response after maximum retries.")
