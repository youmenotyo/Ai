"""Mini UACIS Discord bot: Discord + Gemini integration.

Commands:
  /ping    - confirms the bot responds and shows latency
  /ask     - sends a prompt to Gemini (Google Search always enabled)
  /model   - shows the configured model and settings (ephemeral)
  /status  - shows Discord and Gemini configuration, availability, and test state (ephemeral)

Discord code depends only on the provider interface (providers/base.py).
The Gemini SDK is used only through providers/gemini.py.
"""

import logging

import discord
from discord import app_commands

import config
from providers.base import ProviderError
from providers.gemini import GeminiAdapter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("mini-uacis")

# Discord rejects messages over 2000 characters. A safety margin is kept.
DISCORD_MESSAGE_LIMIT = 1900
PROMPT_MAX_LENGTH = 4000
MAX_RESPONSE_MESSAGES = 8
TRUNCATION_NOTICE = (
    "[Response truncated: the full answer was longer than the messages shown above.]"
)

# Bot messages never ping users, roles, or @everyone/@here, even if the
# AI-generated text contains mention syntax.
NO_MENTIONS = discord.AllowedMentions.none()


def split_message(text: str, limit: int = DISCORD_MESSAGE_LIMIT) -> list[str]:
    """Split text into chunks no longer than limit, preferring line/word breaks.

    Empty chunks are never returned, because Discord rejects empty messages.
    """
    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit  # no good break point: hard split
        piece = remaining[:cut].strip()
        if piece:
            chunks.append(piece)
        remaining = remaining[cut:].lstrip()
    if remaining.strip():
        chunks.append(remaining.strip())
    return chunks


def fit_response(text: str) -> list[str]:
    """Return at most MAX_RESPONSE_MESSAGES messages, with a notice if truncated."""
    chunks = split_message(text)
    if len(chunks) <= MAX_RESPONSE_MESSAGES:
        return chunks
    kept = chunks[: MAX_RESPONSE_MESSAGES - 1]
    kept.append(TRUNCATION_NOTICE)
    return kept


def build_provider() -> tuple[GeminiAdapter | None, str | None]:
    """Create the Gemini adapter. Returns (adapter, None) or (None, safe reason)."""
    try:
        api_key = config.load_gemini_api_key()
    except config.ConfigError:
        return None, "GEMINI_API_KEY is not set"
    try:
        settings = config.load_gemini_settings()
    except config.ConfigError as exc:
        # Names the invalid variable only, never its value.
        return None, str(exc)
    try:
        return GeminiAdapter(api_key=api_key, settings=settings), None
    except ProviderError as exc:
        return None, str(exc)
    except Exception as exc:  # noqa: BLE001 - reason shown without details
        log.error("Gemini adapter initialization failed (%s).", type(exc).__name__)
        return None, "Gemini client could not be initialized"


def latency_text() -> str:
    """Return latency in ms, or 'unknown' when not yet connected (latency is NaN)."""
    value = bot.latency
    if value != value or value == float("inf"):  # NaN or inf
        return "unknown"
    return f"{round(value * 1000)} ms"


class MiniUacisBot(discord.Client):
    def __init__(self) -> None:
        # Slash commands do not require message content intent.
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

        self.provider, self.provider_unavailable_reason = build_provider()
        if self.provider is None:
            # Logs only the safe reason already shown in /status. Never logs secrets.
            log.warning(
                "Gemini provider unavailable: %s. The bot will run without AI features.",
                self.provider_unavailable_reason,
            )
        # Becomes True only after a successful /ask in this process.
        self.provider_tested = False

    async def setup_hook(self) -> None:
        # Register slash commands globally. Global sync can take a short
        # time to appear in Discord clients.
        await self.tree.sync()
        log.info("Slash commands synchronized.")

    async def on_ready(self) -> None:
        log.info("Connected to Discord as %s (id %s).", self.user, self.user.id)


bot = MiniUacisBot()


@bot.tree.command(name="ping", description="Check that the bot is responding.")
async def ping(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(
        f"Pong! Latency: {latency_text()}", allowed_mentions=NO_MENTIONS
    )


@bot.tree.command(name="ask", description="Ask Gemini a question (Google Search enabled).")
@app_commands.describe(prompt="Your question for Gemini")
async def ask(
    interaction: discord.Interaction,
    prompt: app_commands.Range[str, 1, PROMPT_MAX_LENGTH],
) -> None:
    if bot.provider is None:
        await interaction.response.send_message(
            f"The AI provider is not available: {bot.provider_unavailable_reason}.",
            ephemeral=True,
            allowed_mentions=NO_MENTIONS,
        )
        return

    # Gemini calls can take longer than Discord's initial response window,
    # so acknowledge first and reply with follow-ups.
    await interaction.response.defer(thinking=True)

    try:
        result = await bot.provider.ask(prompt)
    except ProviderError as exc:
        # ProviderError messages are written to be safe for users.
        await interaction.followup.send(
            str(exc), ephemeral=True, allowed_mentions=NO_MENTIONS
        )
        return
    except Exception as exc:  # noqa: BLE001 - no details shown to users
        log.error("Unexpected /ask failure (%s).", type(exc).__name__)
        await interaction.followup.send(
            "An unexpected error occurred. Please try again later.",
            ephemeral=True,
            allowed_mentions=NO_MENTIONS,
        )
        return

    bot.provider_tested = True
    for chunk in fit_response(result.text):
        await interaction.followup.send(chunk, allowed_mentions=NO_MENTIONS)


@bot.tree.command(name="model", description="Show the configured AI model and settings.")
async def model(interaction: discord.Interaction) -> None:
    if bot.provider is None:
        await interaction.response.send_message(
            f"The AI provider is not available: {bot.provider_unavailable_reason}.",
            ephemeral=True,
            allowed_mentions=NO_MENTIONS,
        )
        return

    lines = [
        "**Mini UACIS model settings**",
        f"- Provider: {bot.provider.name}",
        f"- Model: {bot.provider.model}",
        f"- Thinking level: {bot.provider.thinking_level}",
        f"- Maximum output tokens: {bot.provider.max_output_tokens}",
        f"- Request timeout: {bot.provider.timeout_seconds:g} seconds",
        f"- Maximum concurrent requests: {bot.provider.max_concurrent_requests}",
        "- Google Search: always enabled",
    ]
    await interaction.response.send_message(
        "\n".join(lines), ephemeral=True, allowed_mentions=NO_MENTIONS
    )


@bot.tree.command(name="status", description="Show Discord and AI provider status.")
async def status(interaction: discord.Interaction) -> None:
    discord_state = "connected" if bot.is_ready() else "not ready"
    token_state = "configured" if config.is_discord_token_configured() else "missing"
    gemini_configured = "yes" if config.is_gemini_api_key_configured() else "no"

    if bot.provider is not None:
        gemini_available = "yes"
    else:
        gemini_available = f"no ({bot.provider_unavailable_reason})"

    gemini_tested = (
        "yes (a request succeeded in this session)"
        if bot.provider_tested
        else "not yet (no successful request in this session)"
    )

    lines = [
        "**Mini UACIS status**",
        "",
        "**Discord**",
        f"- Connection: {discord_state}",
        f"- Latency: {latency_text()}",
        f"- Token: {token_state}",
        f"- Servers joined: {len(bot.guilds)}",
        "",
        "**Gemini provider**",
        f"- Configured (key present): {gemini_configured}",
        f"- Available (client initialized): {gemini_available}",
        f"- Tested (successful request this session): {gemini_tested}",
    ]
    await interaction.response.send_message(
        "\n".join(lines), ephemeral=True, allowed_mentions=NO_MENTIONS
    )


def main() -> None:
    try:
        token = config.load_discord_token()
    except config.ConfigError as exc:
        # The message names the variable only, never its value.
        log.error("Configuration error: %s", exc)
        raise SystemExit(1) from exc

    bot.run(token, log_handler=None)


if __name__ == "__main__":
    main()
