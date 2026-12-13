import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk.models import Gemini
from pydantic import BaseModel


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ENV_PATH = PROJECT_ROOT / "auditpilot" / ".env"
ROOT_ENV_PATH = PROJECT_ROOT / ".env"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

_DOTENV_INITIALIZED = False


class MissingCredentialsError(RuntimeError):
    """Raised when Gemini API or Vertex AI credentials are missing."""


class GeminiConfig(BaseModel):
    """Non-secret configuration status for Google Gemini integration."""

    model_name: str
    use_vertexai: bool
    has_api_key: bool
    has_vertex_project: bool
    is_configured: bool
    auth_mode: str


def _ensure_dotenv_loaded(env_path: Path | None = None) -> None:
    """Load environment variables from .env without overriding existing ones."""
    global _DOTENV_INITIALIZED
    if env_path is not None:
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)
        return

    if _DOTENV_INITIALIZED:
        return

    for candidate in (PACKAGE_ENV_PATH, ROOT_ENV_PATH):
        if candidate.exists():
            load_dotenv(dotenv_path=candidate, override=False)
    _DOTENV_INITIALIZED = True


def _is_truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def load_gemini_config(
    env_path: Path | None = None,
    *,
    load_env: bool = True,
) -> GeminiConfig:
    """Inspect environment configuration for Gemini without exposing secret values."""
    if load_env:
        _ensure_dotenv_loaded(env_path=env_path)

    model_name = (
        os.environ.get("AUDITPILOT_GEMINI_MODEL", "").strip()
        or DEFAULT_GEMINI_MODEL
    )
    has_api_key = bool(os.environ.get("GOOGLE_API_KEY", "").strip())
    use_vertexai = _is_truthy(
        os.environ.get("GOOGLE_GENAI_USE_ENTERPRISE")
        or os.environ.get("GOOGLE_GENAI_USE_VERTEXAI")
    )
    has_vertex_project = bool(
        os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
        and os.environ.get("GOOGLE_CLOUD_LOCATION", "").strip()
    )

    if use_vertexai:
        is_configured = has_vertex_project
        auth_mode = "vertex_ai"
    else:
        is_configured = has_api_key
        auth_mode = "gemini_api_key" if has_api_key else "unconfigured"

    return GeminiConfig(
        model_name=model_name,
        use_vertexai=use_vertexai,
        has_api_key=has_api_key,
        has_vertex_project=has_vertex_project,
        is_configured=is_configured,
        auth_mode=auth_mode,
    )


def get_configured_model_name() -> str:
    """Return the configured Gemini model name."""
    return load_gemini_config().model_name


def validate_gemini_credentials(config: GeminiConfig | None = None) -> GeminiConfig:
    """Ensure required Gemini or Vertex AI credentials exist before live calls."""
    resolved = config or load_gemini_config(load_env=False)
    if not resolved.is_configured:
        if resolved.use_vertexai:
            raise MissingCredentialsError(
                "Vertex AI mode is enabled, but GOOGLE_CLOUD_PROJECT and "
                "GOOGLE_CLOUD_LOCATION are not configured."
            )
        raise MissingCredentialsError(
            "Gemini API credentials are not configured. Set GOOGLE_API_KEY in "
            "auditpilot/.env or the environment (or enable Vertex AI)."
        )
    return resolved


def create_gemini_model(
    config: GeminiConfig | None = None,
    *,
    require_credentials: bool = True,
) -> Gemini:
    """Create a Google ADK Gemini model instance using environment configuration."""
    resolved = config or load_gemini_config()
    if require_credentials:
        validate_gemini_credentials(resolved)
    return Gemini(model=resolved.model_name)
