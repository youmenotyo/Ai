"""Discord command logic, reply safety, startup behavior. Mocked interactions only."""

import asyncio
import logging
import os
import time
import unittest
from unittest import mock
from unittest.mock import AsyncMock, MagicMock

import bot as bot_module
from providers.base import ProviderError, ProviderResult
from tests.support import FAKE_KEY, isolate_environment, make_adapter, ok_interaction

LIMIT = bot_module.DISCORD_MESSAGE_LIMIT
MAX_MESSAGES = bot_module.MAX_RESPONSE_MESSAGES
COMMANDS = {c.name: c.callback for c in bot_module.bot.tree.get_commands()}


def mock_interaction():
    interaction = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def mentions_disabled(kwargs):
    allowed = kwargs.get("allowed_mentions")
    return allowed is not None and allowed.everyone is False and allowed.users is False and allowed.roles is False


class FakeProvider:
    name = "Google Gemini"
    model = "models/gemini-4-hydrogen"
    thinking_level = "high"
    max_output_tokens = 65536
    timeout_seconds = 120.0
    max_concurrent_requests = 2

    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.prompts = []

    async def ask(self, prompt):
        self.prompts.append(prompt)
        if self.exc:
            raise self.exc
        return self.result


class BotStateMixin:
    """Gives each test a clean provider state on the shared bot instance."""

    def setUp(self):
        isolate_environment(self)
        self._saved = (bot_module.bot.provider, bot_module.bot.provider_unavailable_reason,
                       bot_module.bot.provider_tested)
        self.addCleanup(self._restore_bot_state)

    def _restore_bot_state(self):
        (bot_module.bot.provider, bot_module.bot.provider_unavailable_reason,
         bot_module.bot.provider_tested) = self._saved

    def set_provider(self, provider, reason=None, tested=False):
        bot_module.bot.provider = provider
        bot_module.bot.provider_unavailable_reason = reason
        bot_module.bot.provider_tested = tested


class SplitMessageTests(unittest.TestCase):
    def test_short_text_is_one_chunk(self):
        self.assertEqual(bot_module.split_message("hi"), ["hi"])

    def test_chunks_respect_limit_and_keep_content(self):
        text = "word " * 1000
        chunks = bot_module.split_message(text)
        self.assertTrue(all(len(c) <= LIMIT for c in chunks))
        self.assertEqual(" ".join(chunks).split(), text.split())

    def test_no_empty_chunks(self):
        chunks = bot_module.split_message("\n" * 50 + "x" * 5000)
        self.assertTrue(all(c.strip() for c in chunks))

    def test_hard_split_when_no_break_point(self):
        text = "x" * 5000
        chunks = bot_module.split_message(text)
        self.assertTrue(all(len(c) <= LIMIT for c in chunks))
        self.assertEqual("".join(chunks), text)

    def test_exact_limit_is_one_chunk(self):
        self.assertEqual(bot_module.split_message("a" * LIMIT), ["a" * LIMIT])

    def test_whitespace_only_returns_nothing(self):
        self.assertEqual(bot_module.split_message("   "), [])


class FitResponseTests(unittest.TestCase):
    def test_short_answer_has_no_notice(self):
        self.assertEqual(bot_module.fit_response("short answer"), ["short answer"])

    def test_exactly_max_messages_has_no_notice(self):
        fitted = bot_module.fit_response("y" * (LIMIT * MAX_MESSAGES))
        self.assertNotIn(bot_module.TRUNCATION_NOTICE, fitted)
        self.assertLessEqual(len(fitted), MAX_MESSAGES)

    def test_long_answer_capped_with_notice_last(self):
        fitted = bot_module.fit_response("para. " * 6000)
        self.assertEqual(len(fitted), MAX_MESSAGES)
        self.assertEqual(fitted[-1], bot_module.TRUNCATION_NOTICE)
        self.assertTrue(all(len(m) <= LIMIT for m in fitted))


class AskCommandTests(BotStateMixin, unittest.TestCase):
    def test_unavailable_provider_replies_privately_without_deferring(self):
        self.set_provider(None, reason="GEMINI_API_KEY is not set")
        interaction = mock_interaction()
        asyncio.run(COMMANDS["ask"](interaction, "hello"))
        kwargs = interaction.response.send_message.call_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        self.assertTrue(mentions_disabled(kwargs))
        self.assertFalse(interaction.response.defer.called)

    def test_success_defers_then_sends_chunks_with_mentions_disabled(self):
        provider = FakeProvider(result=ProviderResult(text="para. " * 6000, model="m"))
        self.set_provider(provider)
        interaction = mock_interaction()
        asyncio.run(COMMANDS["ask"](interaction, "q"))
        self.assertTrue(interaction.response.defer.called)
        sent = interaction.followup.send.call_args_list
        self.assertEqual(len(sent), MAX_MESSAGES)
        self.assertTrue(all(mentions_disabled(c.kwargs) for c in sent))
        self.assertEqual(sent[-1].args[0], bot_module.TRUNCATION_NOTICE)
        self.assertEqual(provider.prompts, ["q"])

    def test_success_marks_provider_tested(self):
        self.set_provider(FakeProvider(result=ProviderResult(text="ok", model="m")))
        asyncio.run(COMMANDS["ask"](mock_interaction(), "q"))
        self.assertTrue(bot_module.bot.provider_tested)

    def test_mention_syntax_in_answer_is_sent_but_cannot_ping(self):
        self.set_provider(FakeProvider(result=ProviderResult(text="@everyone hi <@&123>", model="m")))
        interaction = mock_interaction()
        asyncio.run(COMMANDS["ask"](interaction, "q"))
        call = interaction.followup.send.call_args
        self.assertEqual(call.args[0], "@everyone hi <@&123>")
        self.assertTrue(mentions_disabled(call.kwargs))

    def test_provider_error_is_private_and_not_tested(self):
        self.set_provider(FakeProvider(exc=ProviderError("The AI provider is busy.")))
        interaction = mock_interaction()
        asyncio.run(COMMANDS["ask"](interaction, "q"))
        kwargs = interaction.followup.send.call_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        self.assertTrue(mentions_disabled(kwargs))
        self.assertFalse(bot_module.bot.provider_tested)

    def test_unexpected_error_shows_generic_message(self):
        self.set_provider(FakeProvider(exc=RuntimeError("SECRET FAKEKEYXYZ")))
        interaction = mock_interaction()
        asyncio.run(COMMANDS["ask"](interaction, "q"))
        message = interaction.followup.send.call_args.args[0]
        self.assertNotIn("SECRET", message)
        self.assertNotIn("FAKEKEY", message)

    def test_timeout_through_bot_is_fast_safe_and_private(self):
        def slow(**kw):
            time.sleep(1.0)
            return ok_interaction()
        self.set_provider(make_adapter(slow, timeout_seconds=0.2))
        interaction = mock_interaction()

        async def timed():
            started = time.monotonic()
            await COMMANDS["ask"](interaction, "q")
            return time.monotonic() - started

        elapsed = asyncio.run(timed())
        kwargs = interaction.followup.send.call_args.kwargs
        self.assertLess(elapsed, 0.8)
        self.assertIn("too long", interaction.followup.send.call_args.args[0])
        self.assertTrue(kwargs["ephemeral"])
        self.assertFalse(bot_module.bot.provider_tested)


class ModelAndStatusTests(BotStateMixin, unittest.TestCase):
    def test_model_shows_settings_and_is_private(self):
        self.set_provider(FakeProvider())
        interaction = mock_interaction()
        asyncio.run(COMMANDS["model"](interaction))
        text = interaction.response.send_message.call_args.args[0]
        kwargs = interaction.response.send_message.call_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        self.assertTrue(mentions_disabled(kwargs))
        for expected in ("models/gemini-4-hydrogen", "high", "65536", "120 seconds",
                         "Maximum concurrent requests: 2", "Google Search: always enabled"):
            self.assertIn(expected, text)

    def test_model_when_unavailable_is_private_with_reason(self):
        self.set_provider(None, reason="GEMINI_API_KEY is not set")
        interaction = mock_interaction()
        asyncio.run(COMMANDS["model"](interaction))
        kwargs = interaction.response.send_message.call_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        self.assertIn("GEMINI_API_KEY is not set", interaction.response.send_message.call_args.args[0])

    def test_status_unconfigured_reports_not_yet_tested(self):
        self.set_provider(None, reason="GEMINI_API_KEY is not set")
        interaction = mock_interaction()
        asyncio.run(COMMANDS["status"](interaction))
        text = interaction.response.send_message.call_args.args[0]
        kwargs = interaction.response.send_message.call_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        self.assertTrue(mentions_disabled(kwargs))
        self.assertIn("Configured (key present): no", text)
        self.assertIn("Tested (successful request this session): not yet", text)

    def test_status_all_states_yes_and_never_shows_key(self):
        os.environ["GEMINI_API_KEY"] = FAKE_KEY
        self.set_provider(FakeProvider(), tested=True)
        interaction = mock_interaction()
        asyncio.run(COMMANDS["status"](interaction))
        text = interaction.response.send_message.call_args.args[0]
        self.assertIn("Configured (key present): yes", text)
        self.assertIn("Available (client initialized): yes", text)
        self.assertIn("Tested (successful request this session): yes", text)
        self.assertNotIn(FAKE_KEY, text)

    def test_ping_responds_publicly_without_mentions(self):
        interaction = mock_interaction()
        asyncio.run(COMMANDS["ping"](interaction))
        kwargs = interaction.response.send_message.call_args.kwargs
        self.assertIn("Pong", interaction.response.send_message.call_args.args[0])
        self.assertFalse(kwargs.get("ephemeral", False))
        self.assertTrue(mentions_disabled(kwargs))


class BuildProviderTests(BotStateMixin, unittest.TestCase):
    def test_no_key_means_no_provider_and_safe_reason(self):
        provider, reason = bot_module.build_provider()
        self.assertIsNone(provider)
        self.assertEqual(reason, "GEMINI_API_KEY is not set")

    def test_invalid_setting_reported_by_name_without_key(self):
        os.environ["GEMINI_API_KEY"] = FAKE_KEY
        os.environ["GEMINI_MAX_CONCURRENT_REQUESTS"] = "abc"
        provider, reason = bot_module.build_provider()
        self.assertIsNone(provider)
        self.assertIn("GEMINI_MAX_CONCURRENT_REQUESTS", reason)
        self.assertNotIn(FAKE_KEY, reason)

    def test_valid_configuration_builds_adapter_with_exact_model(self):
        from tests.support import fake_sdk_client
        os.environ["GEMINI_API_KEY"] = FAKE_KEY
        with fake_sdk_client(lambda **kw: ok_interaction()):
            provider, reason = bot_module.build_provider()
        self.assertIsNone(reason)
        self.assertEqual(provider.model, "models/gemini-4-hydrogen")
        self.assertEqual(provider.thinking_level, "high")
        self.assertEqual(provider.max_output_tokens, 65536)


class StartupWarningTests(BotStateMixin, unittest.TestCase):
    def construct(self):
        with self.assertLogs("mini-uacis", level=logging.DEBUG) as logs:
            bot = bot_module.MiniUacisBot()
        return bot, logs

    def test_warning_emitted_when_gemini_unavailable(self):
        bot, logs = self.construct()
        warnings = [r for r in logs.records if r.levelno == logging.WARNING]
        self.assertEqual(len(warnings), 1)
        self.assertIsNone(bot.provider)

    def test_warning_contains_the_safe_reason(self):
        bot, logs = self.construct()
        self.assertIn(bot.provider_unavailable_reason, logs.output[0])
        self.assertIn("GEMINI_API_KEY is not set", logs.output[0])

    def test_warning_names_invalid_variable_but_not_key(self):
        os.environ["GEMINI_API_KEY"] = FAKE_KEY
        os.environ["GEMINI_THINKING_LEVEL"] = "minimal"
        _, logs = self.construct()
        rendered = "\n".join(logs.output)
        self.assertIn("GEMINI_THINKING_LEVEL", rendered)
        self.assertNotIn(FAKE_KEY, rendered)

    def test_no_secret_in_log_when_adapter_init_fails(self):
        os.environ["GEMINI_API_KEY"] = FAKE_KEY

        def boom(*args, **kwargs):
            # Accepts the same keywords the adapter receives, then fails with the key in the message.
            raise RuntimeError("client failed with key " + kwargs["api_key"])

        with mock.patch.object(bot_module.GeminiAdapter, "__init__", side_effect=boom):
            _, logs = self.construct()
        rendered = "\n".join(logs.output)
        self.assertNotIn(FAKE_KEY, rendered)
        self.assertIn("Gemini client could not be initialized", rendered)

    def test_no_warning_when_gemini_available(self):
        from tests.support import fake_sdk_client
        os.environ["GEMINI_API_KEY"] = FAKE_KEY
        with fake_sdk_client(lambda **kw: ok_interaction()):
            with self.assertNoLogs("mini-uacis", level=logging.WARNING):
                bot = bot_module.MiniUacisBot()
        self.assertIsNotNone(bot.provider)


class CommandSchemaTests(unittest.TestCase):
    def setUp(self):
        self.payloads = {c.name: c.to_dict(bot_module.bot.tree) for c in bot_module.bot.tree.get_commands()}

    def test_exactly_four_commands(self):
        self.assertEqual(sorted(self.payloads), ["ask", "model", "ping", "status"])

    def test_names_and_descriptions_within_discord_limits(self):
        for name, payload in self.payloads.items():
            with self.subTest(command=name):
                self.assertTrue(1 <= len(name) <= 32 and name == name.lower())
                self.assertTrue(1 <= len(payload["description"]) <= 100)

    def test_ask_prompt_option_required_and_bounded(self):
        option = self.payloads["ask"]["options"][0]
        self.assertEqual(option["name"], "prompt")
        self.assertTrue(option["required"])
        self.assertEqual((option["min_length"], option["max_length"]), (1, 4000))


if __name__ == "__main__":
    unittest.main()
