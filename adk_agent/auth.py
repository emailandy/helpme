"""
Authentication manager for Google Cloud Vertex AI and Anthropic endpoints.
"""

import os
import subprocess
import time
from typing import Optional, Tuple


class AuthManager:
    """Manages Bearer access tokens for Vertex AI requests."""

    def __init__(self, explicit_token: Optional[str] = None):
        self._explicit_token = explicit_token
        self._cached_token: Optional[str] = None
        self._token_expiry: float = 0.0

    def get_token(self, force_refresh: bool = False) -> str:
        """
        Get a valid Google Cloud OAuth2 Bearer token.
        Tries:
        1. Explicitly configured token / environment variable
        2. Google Application Default Credentials (ADC) via google-auth
        3. gcloud CLI (gcloud auth print-access-token)
        """
        if self._explicit_token:
            return self._explicit_token.strip()

        if force_refresh:
            self._cached_token = None
            self._token_expiry = 0.0

        # Check cached token validity (with 60s safety buffer)
        if not force_refresh and self._cached_token and time.time() < (self._token_expiry - 60):
            return self._cached_token

        # Try Google Application Default Credentials (ADC)
        token, expiry = self._get_token_from_google_auth()
        if token:
            self._cached_token = token
            self._token_expiry = expiry or (time.time() + 3500)
            return token

        # Try gcloud CLI
        token = self._get_token_from_gcloud()
        if token:
            self._cached_token = token
            self._token_expiry = time.time() + 3500
            return token

        raise RuntimeError(
            "Could not obtain Google Cloud authentication token.\n\n"
            "Please ensure you are authenticated using one of the following methods:\n"
            "  1. Run `gcloud auth application-default login`\n"
            "  2. Or set `VERTEX_AUTH_TOKEN` in your environment or `.env` file\n"
            "  3. Or run `gcloud auth login`"
        )

    def _get_token_from_google_auth(self) -> Tuple[Optional[str], Optional[float]]:
        """Attempt token generation via google-auth library."""
        try:
            import google.auth
            from google.auth.transport.requests import Request

            credentials, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"]
            )
            credentials.refresh(Request())
            if credentials.token:
                expiry = getattr(credentials, "expiry", None)
                expiry_ts = expiry.timestamp() if expiry else None
                return credentials.token, expiry_ts
        except Exception:
            pass
        return None, None

    def _get_token_from_gcloud(self) -> Optional[str]:
        """Attempt token generation via gcloud CLI command."""
        commands = [
            ["gcloud", "auth", "print-access-token"],
            ["gcloud", "auth", "application-default", "print-access-token"],
        ]
        for cmd in commands:
            try:
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False
                )
                if res.returncode == 0:
                    # Filter out warning banners
                    lines = [
                        line.strip() for line in res.stdout.splitlines()
                        if line.strip() and not line.startswith("Created") and not line.startswith("WARNING")
                    ]
                    if lines:
                        token = lines[-1]
                        if len(token) > 20 and not token.startswith("error"):
                            return token
            except Exception:
                continue
        return None
