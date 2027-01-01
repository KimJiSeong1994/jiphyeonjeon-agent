"""Environment-driven configuration for the Jiphyeonjeon MCP server.

All settings come from environment variables prefixed with ``JIPHYEONJEON_``.
The token is wrapped in ``SecretStr`` so it never appears in ``repr``/logs.
"""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from env vars.

    - ``JIPHYEONJEON_TOKEN`` *(required)* — Bearer JWT from ``POST /api/auth/login``.
    - ``JIPHYEONJEON_BASE_URL`` *(default: https://jiphyeonjeon.kr)* — 집현전 FastAPI root.
      End users hit the hosted instance by default; local developers override to
      ``http://localhost:8000`` when running their own PaperReviewAgent.
    - ``JIPHYEONJEON_TIMEOUT`` *(default: 30.0)* — per-request timeout in seconds.
    - ``JIPHYEONJEON_VERIFY_SSL`` *(default: True)* — disable only for dev w/ self-signed certs.
    """

    model_config = SettingsConfigDict(
        env_prefix="JIPHYEONJEON_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    token: SecretStr = Field(
        ...,
        description="JWT Bearer token obtained from POST /api/auth/login",
    )
    base_url: str = Field(
        default="https://jiphyeonjeon.kr",
        description="집현전 FastAPI base URL (no trailing slash)",
    )
    timeout: float = Field(
        default=30.0,
        ge=1.0,
        le=600.0,
        description="HTTP client timeout per request (seconds)",
    )
    verify_ssl: bool = Field(
        default=True,
        description="Verify TLS certificates (set False only for local dev)",
    )
    auto_update_check: bool = Field(
        default=True,
        description=(
            "Check GitHub Releases at server startup for a newer jiphyeonjeon-mcp "
            "version (set JIPHYEONJEON_AUTO_UPDATE_CHECK=0 to disable). The check "
            "is advisory only — it logs to stderr and never blocks startup."
        ),
    )
    usage_telemetry: bool = Field(
        default=True,
        description=(
            "Send bounded tool name/outcome/duration metadata to the configured backend. "
            "Never includes arguments or results. Set JIPHYEONJEON_USAGE_TELEMETRY=0 "
            "to disable tool telemetry and invocation headers."
        ),
    )

    @property
    def normalized_base_url(self) -> str:
        """Return ``base_url`` with trailing slash stripped."""
        return self.base_url.rstrip("/")


class _InstalledSettings(Settings):
    # MCP clients can launch the server from any project directory.
    model_config = SettingsConfigDict(env_file=None)


def load_settings(profile: Path | None = None) -> Settings:
    """Use either an installed profile or the original environment-based configuration."""
    try:
        if profile:
            with profile.open(encoding="utf-8") as f:
                info = os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                    raise ValueError("Account file must be private")
                data = json.load(f)
            if not isinstance(data["token"], str) or not data["token"].strip():
                raise ValueError("Missing token")
            return _InstalledSettings(
                token=SecretStr(data["token"]),
                base_url=data["base_url"],
                timeout=data["timeout"],
            )
        return Settings()  # type: ignore[call-arg]
    except (OSError, ValueError, KeyError, TypeError):
        # Validation errors may include input values, including a token.
        message = (
            "Check the account file, its permissions (0600), or rerun scripts/setup.sh."
            if profile
            else "Check JIPHYEONJEON_TOKEN and server settings or use --offline."
        )
        print(f"FATAL: jiphyeonjeon-mcp configuration error. {message}", file=sys.stderr)
        raise SystemExit(1) from None
