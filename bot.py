"""Mini UACIS Discord bot: Phase 1 (Discord core).

Commands implemented in this phase:
  /ping    - confirms the bot responds and shows latency
  /status  - shows Discord connection and configuration status (no secrets)
"""

import logging

import discord
from discord import app_commands

import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("mini-uacis")


class MiniUacisBot(discord.Client):
    def __init__(self) -> None:
        # Slash commands do not require message content intent.
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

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
    latency_ms = round(bot.latency * 1000)
    await interaction.response.send_message(
        f"Pong! Latency: {latency_ms} ms"
    )


@bot.tree.command(name="status", description="Show bot and configuration status.")
async def status(interaction: discord.Interaction) -> None:
    discord_state = "connected" if bot.is_ready() else "not ready"
    latency_ms = round(bot.latency * 1000)
    token_state = "configured" if config.is_discord_token_configured() else "missing"

    lines = [
        "**Mini UACIS status**",
        f"- Discord connection: {discord_state}",
        f"- Discord latency: {latency_ms} ms",
        f"- Discord token: {token_state}",
        f"- Servers joined: {len(bot.guilds)}",
        "- Provider: not yet integrated (Phase 2)",
    ]
    await interaction.response.send_message("\n".join(lines))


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
