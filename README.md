# Mini UACIS

A small experimental Discord bot that forwards questions to Google Gemini. It is a learning prototype for testing ideas that may later be reused in a larger project: provider isolation, asynchronous execution, safe configuration, and clear error handling.

It is intentionally small. It has no memory, database, moderation, dashboard, or economy features.

## Current status

| Area | Status |
|---|---|
| Discord commands and response logic | Tested offline with mocked Discord interactions |
| Gemini request arguments | Tested offline with a fake SDK client |
| Gemini response handling and errors | Tested offline with fake and SDK-validated responses |
| Discord connection, command registration, real replies | **Not tested live** |
| Gemini API acceptance of the model ID, Google Search, and thinking levels | **Not tested live** |

Offline tests confirm the code behaves as designed. They do not prove that Discord or Gemini accept it. See [Testing status](#testing-status).

## Architecture

```
Discord user
  -> bot.py (slash command handlers)
  -> providers/base.py (provider interface: ProviderResult, ProviderError)
  -> providers/gemini.py (GeminiAdapter, the only code that uses the Gemini SDK)
  -> Gemini Interactions API (Google Search enabled)
  -> normalized text
  -> bot.py (split into messages, send with mentions disabled)
```

| File | Role |
|---|---|
| `bot.py` | Discord client, four slash commands, response splitting, startup warnings |
| `config.py` | Reads and validates environment variables; never prints secret values |
| `providers/base.py` | Provider-independent types: `ProviderResult`, `ProviderError`, and the `AIProvider` interface |
| `providers/gemini.py` | Gemini adapter: SDK call, Google Search, timeouts, concurrency limit, response extraction |
| `requirements.txt` | Pinned dependency ranges |
| `.env.example` | Template for environment variables (contains no real values) |

Discord code never calls the Gemini SDK directly. Replacing Gemini means writing another adapter that returns `ProviderResult` and raises `ProviderError`.

## Features

- `/ping`: confirms the bot responds and shows latency.
- `/ask`: sends a prompt to Gemini with Google Search always enabled.
- `/model`: shows the model, thinking level, token limit, timeout, and concurrency settings.
- `/status`: shows Discord connection state and whether Gemini is configured, available, and tested.

## Commands

| Command | Visibility | Notes |
|---|---|---|
| `/ping` | Public | Shows latency, or "unknown" if not yet connected |
| `/ask prompt:<text>` | Public answer; errors are private | Prompt must be 1–4000 characters. Long answers are split into up to 8 messages |
| `/model` | Private (only you see it) | Shows configuration, not secrets |
| `/status` | Private (only you see it) | Shows state, not secrets |

Bot messages never ping users, roles, or `@everyone`/`@here`, even when Gemini's answer contains mention text.

## Requirements

- Python 3.12 (this is the version the project was tested with; other versions are unverified)
- A Discord account and a server where you can add a bot
- A Google account with access to a Gemini API key
- Packages from `requirements.txt`:
  - `discord.py` 2.3 or newer (below 3.0)
  - `python-dotenv` 1.0 or newer (below 2.0)
  - `google-genai` 3.7.0 or newer (below 4.0)

## Installation

```bash
git clone https://github.com/youmenotyo/Ai.git
cd Ai
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then edit .env as described below
```

Do not commit `.env`. The provided `.gitignore` excludes it.

## Discord bot setup

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application**.
2. In **Bot**, click **Reset Token** (or **Copy** if shown) and save the token. This is `DISCORD_TOKEN`. Treat it like a password.
3. In **OAuth2 → URL Generator**, select the scopes `bot` and `applications.commands`. The slash commands require `applications.commands`.
4. Open the generated URL and add the bot to a server you control.
5. Start the bot (see [Running the bot](#running-the-bot)). Global slash commands can take several minutes to appear in Discord.

The bot does not need the message content intent, because it only uses slash commands.

## Gemini API setup

1. Create an API key in [Google AI Studio](https://aistudio.google.com/).
2. Save it as `GEMINI_API_KEY`.
3. Keep the default model unless you have a reason to change it. The default is `models/gemini-4-hydrogen`.

Whether your account can use `models/gemini-4-hydrogen` through the Interactions API has not been verified by a live call. If the model is rejected at request time, `/ask` shows "could not complete the request" and the log records only the error class. `/status` does not show per-request errors. Once you know which identifier your account accepts, set `GEMINI_MODEL` to it.

## Environment variables

Copy `.env.example` to `.env`, or set the same variables in your hosting environment (for example, Replit Secrets).

| Variable | Required | Default | Allowed values |
|---|---|---|---|
| `DISCORD_TOKEN` | **Yes** | none | Your bot token. If missing, the bot exits at startup. |
| `GEMINI_API_KEY` | No | none | Your Gemini API key. If missing, the bot runs without AI features. |
| `GEMINI_MODEL` | No | `models/gemini-4-hydrogen` | Any non-empty model identifier. Empty means the default. |
| `GEMINI_THINKING_LEVEL` | No | `high` | `low`, `medium`, `high`, `xhigh` (case-insensitive) |
| `GEMINI_MAX_OUTPUT_TOKENS` | No | `65536` | Whole number, 1–65536 |
| `GEMINI_TIMEOUT_SECONDS` | No | `120` | Number, 1–600 |
| `GEMINI_MAX_CONCURRENT_REQUESTS` | No | `2` | Whole number, 1–10 |

Invalid values are never replaced with defaults. The Gemini provider becomes unavailable, the reason is logged at startup, and `/status` shows it. Only unset or blank variables use defaults.

## Thinking levels

`GEMINI_THINKING_LEVEL` accepts `low`, `medium`, `high`, and `xhigh`. Input is trimmed and converted to lowercase, so `HIGH` and `  Medium ` are accepted.

`minimal` is rejected. Google's documentation says Gemini 4 Hydrogen returns an HTTP 400 error for it.

The default `high` is what Google documents for this model. Live acceptance of each value is not yet verified.

## Google Search behavior

Every `/ask` request includes the `google_search` tool. The adapter always sends it, and no setting turns it off. This is intentional, because the project's purpose is to test grounded answers.

Google Search results are used by the model when it answers. The bot does not display the sources separately, so answers may not cite them.

## Running the bot

```bash
python bot.py
```

On success you should see a log line saying the bot connected to Discord. If `GEMINI_API_KEY` is missing, you should also see a warning that the bot will run without AI features. Use `/status` to confirm the state.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Process exits with "Missing required environment variable: DISCORD_TOKEN" | Token not set | Add `DISCORD_TOKEN` to `.env` or your host's secrets |
| Log: "Gemini provider unavailable: GEMINI_API_KEY is not set" | Key not set | Add `GEMINI_API_KEY`; restart. The bot still runs without it |
| Log or `/status` names an invalid variable (e.g., `GEMINI_THINKING_LEVEL must be one of: ...`) | Unsupported value | Correct the variable; restart |
| `/ask` says "not available" | Gemini unavailable | Check `/status` for the reason |
| `/ask` says the provider "took too long" | Request exceeded `GEMINI_TIMEOUT_SECONDS` | Ask a shorter question, or raise the timeout (max 600) |
| `/ask` says the provider is "busy" | Too many concurrent requests | Wait a moment, or raise `GEMINI_MAX_CONCURRENT_REQUESTS` (max 10) |
| `/ask` says the provider "could not complete the request" | Provider error (for example, the key, quota, or model may be rejected) | Check the bot's log, which shows only the error class, not details |
| Slash commands do not appear | Global sync delay, or missing `applications.commands` scope | Wait several minutes; re-invite the bot with both scopes |
| An answer ends with "[Response truncated ...]" | Answer longer than 8 messages (about 13,000 characters) | Ask a narrower question |

## Configuration and secrets

- Keys and tokens are read from environment variables only. They are never printed, logged, or sent to Discord.
- Error messages name variables, never their values.
- Provider errors are shown to users as fixed messages. The raw exception text is not shown.
- Do not paste secrets into chat, issues, or commits.

## Known limitations

- **Live behavior is unverified.** See [Testing status](#testing-status).
- **Long answers are cut.** Answers are split into at most 8 messages. A longer answer is truncated with a notice.
- **Markdown can break across messages.** A code block split between two messages may display incorrectly.
- **Concurrency is per process.** Running two bot processes gives two separate limits.
- **Shutdown may wait.** If the process stops while a Gemini call is running, it may wait up to the timeout before exiting.
- **Timed-out calls keep their concurrency slot.** A call that timed out still counts against `GEMINI_MAX_CONCURRENT_REQUESTS` until its SDK call actually returns. This bounds resource use, but a slow provider can make `/ask` report "busy" for a while.
- **No conversation memory.** Each `/ask` is independent.
- **No sources displayed.** Google Search grounding is used, but the answer does not list sources.
- **Thinking-level values beyond `high` are not verified live.**

## Testing status

### Offline tested (run without network access or credentials)

- Configuration validation: defaults, overrides, case normalization, invalid values, `minimal` rejection.
- Startup: the bot starts without Gemini and logs a safe warning; a missing Discord token exits.
- Gemini request arguments: the adapter passes the exact model ID, the Google Search tool, and the thinking level and token limit to the SDK call (checked with a fake client). The SDK's own HTTP format is not checked offline.
- Response handling: text extraction from the SDK's own response model; empty and malformed responses produce safe errors.
- Timeouts and concurrency: a timed-out call reports a safe error quickly; the concurrency limit holds; a timed-out call keeps its slot until its thread finishes.
- Discord commands: four commands with valid names, descriptions, and options.
- Discord replies: all replies disable mentions; `/model` and `/status` are ephemeral; long answers are split and truncated correctly.
- Secrets: API keys do not appear in logs, errors, or command output.

### Not tested live (requires credentials and a test server)

- Discord connection and slash command registration.
- Real replies in Discord, including whether mentions are actually suppressed.
- Gemini acceptance of `models/gemini-4-hydrogen`, the Google Search tool, and each thinking level.
- Real Gemini response structure and error types, and real timeout behavior.
- Behavior under real concurrent load.

The offline tests are not a substitute for these. Run them with your own credentials before relying on the bot.

## Development

### Installing test dependencies

The test suite needs only the project's runtime dependencies (the standard library `unittest` module handles the rest). For the optional static checker, install the development requirements:

```bash
pip install -r requirements-dev.txt
```

### Running the offline test suite

From the project root:

```bash
python -m unittest
```

A passing run ends with `OK` and exits with status 0. A failing run lists each failure and exits nonzero, so the command can be used in scripts or continuous integration.

To run one module, or one test class:

```bash
python -m unittest tests.test_config -v
python -m unittest tests.test_bot.AskCommandTests -v
```

The tests need no Discord token, no Gemini key, and no network access. They use fake SDK clients and mocked Discord interactions, and they never send traffic. Environment variables that the project reads are cleared for each test and restored afterwards, so your local `.env` values do not affect results.

### Static checks

```bash
python -m py_compile bot.py config.py providers/*.py
python -m pyflakes bot.py config.py providers tests
```

### Test layout

| File | Covers |
|---|---|
| `tests/__init__.py` | Makes the project root importable when tests run |
| `tests/support.py` | Shared helpers: environment isolation, fake SDK client, fake responses |
| `tests/test_config.py` | Thinking-level validation, Gemini settings, key and token handling |
| `tests/test_gemini_adapter.py` | Request arguments, response handling, errors, timeouts, concurrency, slot handling |
| `tests/test_bot.py` | Message splitting and truncation, the four commands, mention protection, ephemeral replies, startup warnings, command schema |

### What the offline tests do not prove

They confirm that the code behaves as designed with fake dependencies. They do not confirm that Discord or Gemini accept the bot's requests, that Google Search works for the model, or that each thinking level is accepted by the live service. Those are listed under [Testing status](#testing-status).
