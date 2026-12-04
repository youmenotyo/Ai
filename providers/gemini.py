"""Gemini adapter using the Google Gen AI SDK (Interactions API).

All Gemini-specific code lives in this file.

Concurrency and timeouts:
- At most `max_concurrent_requests` SDK calls run at once (asyncio.Semaphore).
- SDK calls run in a dedicated thread pool sized to the same limit.
- A slot is released only when its SDK call actually returns, even if the
  caller stopped waiting after a timeout. Abandoned calls therefore still
  count against the limit, so live threads never exceed it.
- The SDK's own timeout bounds how long any single call can hold a slot.

Retry policy: none. A request whose outcome is uncertain is not retried.
"""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from google import genai

from providers.base import ProviderError, ProviderResult

log = logging.getLogger("mini-uacis.gemini")

# Defaults. Overridable through environment variables (see config.py).
# DEFAULT_MODEL is the exact target identifier from the specification.
DEFAULT_MODEL = "models/gemini-4-hydrogen"
DEFAULT_THINKING_LEVEL = "high"
DEFAULT_MAX_OUTPUT_TOKENS = 65536
DEFAULT_TIMEOUT_SECONDS = 120.0
DEFAULT_MAX_CONCURRENT_REQUESTS = 2


@dataclass(frozen=True)
class GeminiSettings:
    model: str = DEFAULT_MODEL
    thinking_level: str = DEFAULT_THINKING_LEVEL
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_concurrent_requests: int = DEFAULT_MAX_CONCURRENT_REQUESTS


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
        if self._settings.max_concurrent_requests < 1:
            raise ProviderError("Gemini concurrency limit must be at least 1.")
        # The key is passed to the SDK client and never stored elsewhere.
        self._client = genai.Client(api_key=api_key)
        self._semaphore = asyncio.Semaphore(self._settings.max_concurrent_requests)
        self._executor = ThreadPoolExecutor(
            max_workers=self._settings.max_concurrent_requests,
            thread_name_prefix="gemini-sdk",
        )

    @property
    def model(self) -> str:
        return self._settings.model

    @property
    def thinking_level(self) -> str:
        return self._settings.thinking_level

    @property
    def max_output_tokens(self) -> int:
        return self._settings.max_output_tokens

    @property
    def timeout_seconds(self) -> float:
        return self._settings.timeout_seconds

    @property
    def max_concurrent_requests(self) -> int:
        return self._settings.max_concurrent_requests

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

    def _release_slot(self, worker: asyncio.Future) -> None:
        """Runs when the worker thread finishes, whether or not anyone waited."""
        self._semaphore.release()
        if not worker.cancelled():
            # Mark any exception as retrieved so asyncio does not log it.
            # The caller already reported the outcome, or stopped waiting.
            worker.exception()

    async def ask(self, prompt: str) -> ProviderResult:
        """Send a prompt with Google Search enabled. Never retries."""
        timeout = self._settings.timeout_seconds

        try:
            await asyncio.wait_for(self._semaphore.acquire(), timeout=timeout)
        except asyncio.TimeoutError:
            log.warning("Gemini concurrency limit reached; request not started.")
            raise ProviderError(
                "The AI provider is busy with other requests. Please try again in a moment."
            ) from None

        loop = asyncio.get_running_loop()
        try:
            worker = loop.run_in_executor(self._executor, self._create_interaction_sync, prompt)
        except BaseException:
            self._semaphore.release()
            raise
        # The slot is released when the thread really ends, not when we stop waiting.
        worker.add_done_callback(self._release_slot)

        try:
            # shield() keeps the worker running if wait_for times out, so the
            # thread is never cancelled while it is still executing.
            interaction = await asyncio.wait_for(asyncio.shield(worker), timeout=timeout)
        except asyncio.TimeoutError:
            log.warning("Gemini request timed out; its slot stays reserved until the SDK call returns.")
            raise ProviderError(
                "The AI provider took too long to respond. Please try again later."
            ) from None
        except Exception as exc:  # noqa: BLE001 - normalized below, details not exposed
            # Log only the exception class name, never its message, which
            # may contain request details.
            log.error("Gemini request failed (%s).", type(exc).__name__)
            raise ProviderError(
                "The AI provider could not complete the request. Please try again later."
            ) from None

        text = _extract_text(interaction)
        return ProviderResult(text=text, model=self._settings.model)
