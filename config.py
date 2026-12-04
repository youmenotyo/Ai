"""Configuration loading and validation.

Values come from environment variables. Locally, a .env file is loaded
via python-dotenv. On Replit, values come from Replit Secrets directly.
Secrets are never printed or logged by this module. Error messages name
the variable only, never its value.
"""

import os

from dotenv import load_dotenv

from providers.gemini import (
    DEFAULT_MAX_CONCURRENT_REQUESTS,
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_THINKING_LEVEL,
    DEFAULT_TIMEOUT_SECONDS,
    GeminiSettings,
)

load_dotenv()

MAX_OUTPUT_TOKENS_LIMIT = 65536  # single-segment limit for the target model
MAX_CONCURRENT_LIMIT = 10


class ConfigError(Exception):
    """Raised when required configuration is missing or invalid."""


def _get_required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"Missing required environment variable: {name}")
    return value


def load_discord_token() -> str:
    """Return the Discord bot token, or raise ConfigError if it is missing."""
    return _get_required("DISCORD_TOKEN")


def is_discord_token_configured() -> bool:
    """Report whether a Discord token is set, without revealing its value."""
    return bool(os.environ.get("DISCORD_TOKEN", "").strip())


def load_gemini_api_key() -> str:
    """Return the Gemini API key, or raise ConfigError if it is missing.

    Called only when constructing the Gemini adapter. The value must never
    be printed, logged, or sent to Discord.
    """
    return _get_required("GEMINI_API_KEY")


def is_gemini_api_key_configured() -> bool:
    """Report whether a Gemini key is set, without revealing its value."""
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


# Thinking levels verified against the installed google-genai 3.7.0 Interactions
# literal and Google's Hydrogen documentation. "minimal" is excluded because
# Hydrogen returns HTTP 400 for it.
SUPPORTED_THINKING_LEVELS = ("low", "medium", "high", "xhigh")


def _thinking_level() -> str:
    """Return a supported thinking level, normalized to lowercase.

    Invalid values raise ConfigError at startup. They are never replaced.
    """
    raw = os.environ.get("GEMINI_THINKING_LEVEL", "").strip()
    if not raw:
        return DEFAULT_THINKING_LEVEL
    value = raw.lower()
    if value not in SUPPORTED_THINKING_LEVELS:
        raise ConfigError(
            "GEMINI_THINKING_LEVEL must be one of: " + ", ".join(SUPPORTED_THINKING_LEVELS)
        )
    return value


def _env_text(name: str, default: str) -> str:
    """Optional text setting. Empty or unset means the documented default."""
    return os.environ.get(name, "").strip() or default


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number") from None
    if not minimum <= value <= maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}")
    return value


def _env_float(name: str, default: float, minimum: float, maximum: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number") from None
    if not minimum <= value <= maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}")
    return value


def load_gemini_settings() -> GeminiSettings:
    """Build Gemini settings from environment variables, falling back to defaults.

    Invalid values raise ConfigError at startup. They are never silently
    replaced with a different value.
    """
    return GeminiSettings(
        model=_env_text("GEMINI_MODEL", DEFAULT_MODEL),
        thinking_level=_thinking_level(),
        max_output_tokens=_env_int(
            "GEMINI_MAX_OUTPUT_TOKENS", DEFAULT_MAX_OUTPUT_TOKENS, 1, MAX_OUTPUT_TOKENS_LIMIT
        ),
        timeout_seconds=_env_float(
            "GEMINI_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS, 1.0, 600.0
        ),
        max_concurrent_requests=_env_int(
            "GEMINI_MAX_CONCURRENT_REQUESTS",
            DEFAULT_MAX_CONCURRENT_REQUESTS,
            1,
            MAX_CONCURRENT_LIMIT,
        ),
    )
