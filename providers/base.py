"""Provider interface: provider-independent types.

Discord commands depend only on this module. They never import the
Gemini SDK. A future provider only needs to implement AIProvider and
return ProviderResult, so Discord code does not change.
"""

from dataclasses import dataclass
from typing import Protocol


class ProviderError(Exception):
    """A safe, user-presentable provider failure.

    The message must never contain API keys, raw SDK objects, or stack
    traces. Discord code may show it to users directly.
    """


@dataclass(frozen=True)
class ProviderResult:
    """Normalized response from any AI provider."""

    text: str
    model: str


class AIProvider(Protocol):
    """Minimal interface every provider adapter must implement."""

    name: str

    @property
    def model(self) -> str: ...

    async def ask(self, prompt: str) -> ProviderResult:
        """Send a prompt and return normalized text. Raises ProviderError."""
        ...
