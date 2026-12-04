"""Configuration loading and validation.

Values come from environment variables. Locally, a .env file is loaded
via python-dotenv. On Replit, values come from Replit Secrets directly.
Secrets are never printed or logged by this module.
"""

import os

from dotenv import load_dotenv

load_dotenv()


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
