"""Gemini adapter using the Google Gen AI SDK (Interactions API).

All Gemini-specific code lives in this file. The SDK call is synchronous,
so it runs in a worker thread via asyncio.to_thread to keep Discord's
event loop responsive.

Retry policy: none. A request whose outcome is uncertain is not retried.
"""

import asyncio
import logging
import os
from dataclasses import dataclass

from google import genai

from providers.base import ProviderError, ProviderResult

log = logging.getLogger("mini-uacis.gemini")

# Exact target identifier from the specification. Never substituted.
DEFAULT_MODEL = "models/gemini-4-hydrogen"
DEFAULT_THINKING_LEVEL = "high"
DEFAULT_MAX_OUTPUT_TOKENS = 65536
DEFAULT_TIMEOUT_SECONDS = 120.0


@dataclass(frozen=True)
class GeminiSettings:
    model: str = DEFAULT_MODEL
    thinking_level: str = DEFAULT_THINKING_LEVEL
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS


def _extract_text(interaction) -> str:
    """Pull final text out of an Interaction without exposing raw objects.

    Prefers the final step's text content, then the interaction's output
    text. Raises ProviderError if nothing usable is present.
    """
    steps = getattr(interaction, "steps", None) or []
    for step in reversed(steps):
        for block in getattr(step, "content", None) or []:
            text = getattr(block, "text", None)
            if isinstance(text, str) and text.strip():
                return text.strip()

    output_text = getattr(interaction, "output_text", None)
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()

    raise ProviderError("The AI provider returned an empty or unreadable response.")


class GeminiAdapter:
    """Implements the AIProvider interface using Gemini Interactions API."""

    name = "Google Gemini"

    def __init__(self, api_key: str, settings: GeminiSettings | None = None) -> None:
        if not api_key:
            raise ProviderError("Gemini API key is not configured.")
        self._settings = settings or GeminiSettings()
        # The key is passed to the SDK client and never stored elsewhere.
        self._client = genai.Client(api_key=api_key)

    @property
    def model(self) -> str:
        return self._settings.model

    @property
    def thinking_level(self) -> str:
        return self._settings.thinking_level

    @property
    def max_output_tokens(self) -> int:
        return self._settings.max_output_tokens

    def _create_interaction_sync(self, prompt: str):
        """Blocking SDK call. Executed inside a worker thread."""
        tools = [{"type": "google_search"}]
        generation_config = {
            "max_output_tokens": self._settings.max_output_tokens,
            "thinking_level": self._settings.thinking_level,
        }
        return self._client.interactions.create(
            model=self._settings.model,
            input=prompt,
            tools=tools,
            generation_config=generation_config,
            timeout=self._settings.timeout_seconds,
        )

    async def ask(self, prompt: str) -> ProviderResult:
        """Send a prompt with Google Search enabled. Never retries."""
        try:
            interaction = await asyncio.to_thread(self._create_interaction_sync, prompt)
        except asyncio.TimeoutError as exc:
            log.warning("Gemini request timed out.")
            raise ProviderError("The AI provider took too long to respond. Please try again later.") from None
        except Exception as exc:  # noqa: BLE001 - normalized below, details not exposed
            # Log only the exception class name, never its message, which
            # may contain request details.
            log.error("Gemini request failed (%s).", type(exc).__name__)
            raise ProviderError(
                "The AI provider could not complete the request. Please try again later."
            ) from None

        text = _extract_text(interaction)
        return ProviderResult(text=text, model=self._settings.model)
