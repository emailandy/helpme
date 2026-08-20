"""
Configuration settings for the ADK Coding Assistant Agent.
Supports Claude Opus 5.0 and Claude Fable 5.0 on Vertex AI.
"""

import os
from pathlib import Path
from typing import Dict, Optional, Any
from pydantic import BaseModel, Field
from dotenv import load_dotenv

# Load .env if present
load_dotenv()

# Supported models registry
AVAILABLE_MODELS: Dict[str, Dict[str, Any]] = {
    "claude-opus-5": {
        "id": "claude-opus-5",
        "name": "Claude Opus 5.0",
        "tag": "Opus 5.0",
        "description": "Deep architectural reasoning, complex multi-file refactoring, and code analysis",
        "speed": "Standard",
        "badge_color": "cyan"
    },
    "claude-fable-5": {
        "id": "claude-fable-5",
        "name": "Claude Fable 5.0",
        "tag": "Fable 5.0",
        "description": "Fast agile reasoning, rapid code synthesis, and interactive co-programming",
        "speed": "Fast",
        "badge_color": "purple"
    }
}

MODEL_ALIASES: Dict[str, str] = {
    "opus": "claude-opus-5",
    "opus5": "claude-opus-5",
    "opus-5": "claude-opus-5",
    "claude-opus": "claude-opus-5",
    "claude-opus-5": "claude-opus-5",
    "fable": "claude-fable-5",
    "fable5": "claude-fable-5",
    "fable-5": "claude-fable-5",
    "claude-fable": "claude-fable-5",
    "claude-fable-5": "claude-fable-5",
}


def normalize_model_id(input_name: str) -> str:
    """Resolve alias or name to valid model ID."""
    clean = input_name.strip().lower()
    return MODEL_ALIASES.get(clean, input_name.strip())


class AgentConfig(BaseModel):
    """Configuration for Vertex AI Claude Agent."""

    # Vertex AI Endpoint Settings
    endpoint: str = Field(
        default_factory=lambda: os.getenv("VERTEX_ENDPOINT", "aiplatform.googleapis.com"),
        description="GCP Vertex AI API endpoint hostname."
    )
    location_id: str = Field(
        default_factory=lambda: os.getenv("VERTEX_LOCATION_ID", "global"),
        description="Vertex AI location/region (e.g. 'global', 'us-east5', 'us-central1')."
    )
    project_id: str = Field(
        default_factory=lambda: os.getenv("VERTEX_PROJECT_ID", "nodepeel"),
        description="Google Cloud Project ID."
    )
    model_id: str = Field(
        default_factory=lambda: normalize_model_id(os.getenv("VERTEX_MODEL_ID", "claude-opus-5")),
        description="Claude model identifier on Vertex AI (e.g. 'claude-opus-5' or 'claude-fable-5')."
    )
    method: str = Field(
        default_factory=lambda: os.getenv("VERTEX_METHOD", "rawPredict"),
        description="Prediction method ('rawPredict' or 'streamRawPredict')."
    )
    anthropic_version: str = Field(
        default_factory=lambda: os.getenv("ANTHROPIC_VERSION", "vertex-2023-10-16"),
        description="Anthropic version header for Vertex AI."
    )

    # Model Generation Parameters
    max_tokens: int = Field(
        default_factory=lambda: int(os.getenv("MAX_TOKENS", "16384")),
        description="Maximum tokens to generate in response (allows ample budget for thinking blocks and output)."
    )
    temperature: Optional[float] = Field(
        default_factory=lambda: float(os.getenv("TEMPERATURE")) if os.getenv("TEMPERATURE") else None,
        description="Sampling temperature (omit for models like claude-opus-5/claude-fable-5 where temperature is deprecated)."
    )

    # Direct Authentication Token Override (Optional)
    auth_token: Optional[str] = Field(
        default_factory=lambda: os.getenv("VERTEX_AUTH_TOKEN") or os.getenv("ANTHROPIC_AUTH_TOKEN") or os.getenv("GCLOUD_AUTH_TOKEN"),
        description="Optional explicit Bearer token override."
    )

    # Repository Ingestion Settings
    repo_path: Optional[str] = Field(
        default_factory=lambda: os.getenv("REPO_PATH"),
        description="Target repository directory path to scan and index."
    )
    max_file_size_kb: int = Field(
        default_factory=lambda: int(os.getenv("MAX_FILE_SIZE_KB", "150")),
        description="Maximum size in KB for individual code files to load into memory."
    )
    max_total_context_tokens: int = Field(
        default_factory=lambda: int(os.getenv("MAX_TOTAL_CONTEXT_TOKENS", "120000")),
        description="Maximum token budget for repository snapshot in context."
    )
    enable_streaming: bool = Field(
        default_factory=lambda: os.getenv("ENABLE_STREAMING", "true").lower() in ("true", "1", "yes"),
        description="Whether to stream response tokens in real-time."
    )

    def set_model(self, new_model_id: str) -> str:
        """Switch the active model identifier."""
        resolved = normalize_model_id(new_model_id)
        self.model_id = resolved
        return resolved

    @property
    def model_metadata(self) -> Dict[str, Any]:
        """Get descriptive metadata for current model."""
        return AVAILABLE_MODELS.get(self.model_id, {
            "id": self.model_id,
            "name": self.model_id,
            "tag": self.model_id,
            "description": "Custom model",
            "speed": "Standard",
            "badge_color": "blue"
        })

    @property
    def raw_predict_url(self) -> str:
        """Construct the full Vertex AI rawPredict URL."""
        return (
            f"https://{self.endpoint}/v1/projects/{self.project_id}/"
            f"locations/{self.location_id}/publishers/anthropic/models/{self.model_id}:rawPredict"
        )

    @property
    def stream_predict_url(self) -> str:
        """Construct the full Vertex AI streamRawPredict URL."""
        return (
            f"https://{self.endpoint}/v1/projects/{self.project_id}/"
            f"locations/{self.location_id}/publishers/anthropic/models/{self.model_id}:streamRawPredict"
        )
