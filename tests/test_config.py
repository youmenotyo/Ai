"""Configuration validation: thinking level, Gemini settings, Discord token."""

import os
import unittest

import config
from tests.support import isolate_environment


class ThinkingLevelTests(unittest.TestCase):
    def setUp(self):
        isolate_environment(self)

    def load_level(self, value):
        os.environ["GEMINI_THINKING_LEVEL"] = value
        return config.load_gemini_settings().thinking_level

    def test_default_is_high_when_unset(self):
        self.assertEqual(config.load_gemini_settings().thinking_level, "high")

    def test_default_is_high_when_blank(self):
        self.assertEqual(self.load_level("   "), "high")

    def test_accepts_low(self):
        self.assertEqual(self.load_level("low"), "low")

    def test_accepts_medium(self):
        self.assertEqual(self.load_level("medium"), "medium")

    def test_accepts_high(self):
        self.assertEqual(self.load_level("high"), "high")

    def test_accepts_xhigh(self):
        self.assertEqual(self.load_level("xhigh"), "xhigh")

    def test_normalizes_uppercase(self):
        for raw, expected in [("LOW", "low"), ("MEDIUM", "medium"), ("HIGH", "high"), ("XHIGH", "xhigh")]:
            with self.subTest(raw=raw):
                self.assertEqual(self.load_level(raw), expected)

    def test_normalizes_mixed_case(self):
        for raw, expected in [("High", "high"), ("xHiGh", "xhigh"), ("Medium", "medium")]:
            with self.subTest(raw=raw):
                self.assertEqual(self.load_level(raw), expected)

    def test_trims_surrounding_whitespace(self):
        self.assertEqual(self.load_level("  Medium  "), "medium")

    def assert_rejected(self, value):
        with self.subTest(value=value):
            os.environ["GEMINI_THINKING_LEVEL"] = value
            with self.assertRaises(config.ConfigError) as ctx:
                config.load_gemini_settings()
            message = str(ctx.exception)
            self.assertIn("GEMINI_THINKING_LEVEL", message)
            self.assertIn("low, medium, high, xhigh", message)

    def test_rejects_minimal_lowercase(self):
        self.assert_rejected("minimal")

    def test_rejects_minimal_uppercase(self):
        self.assert_rejected("MINIMAL")

    def test_rejects_unsupported_words(self):
        for value in ("bogus", "extreme", "critical high", "none"):
            self.assert_rejected(value)

    def test_rejects_near_miss_spellings(self):
        for value in ("xxhigh", "hi", "med", "x-high"):
            self.assert_rejected(value)

    def test_rejects_numeric_value(self):
        self.assert_rejected("1")

    def test_invalid_value_never_falls_back_to_default(self):
        os.environ["GEMINI_THINKING_LEVEL"] = "minimal"
        with self.assertRaises(config.ConfigError):
            config.load_gemini_settings()

    def test_model_and_token_defaults_unchanged_by_thinking_setting(self):
        os.environ["GEMINI_THINKING_LEVEL"] = "LOW"
        settings = config.load_gemini_settings()
        self.assertEqual(settings.model, "models/gemini-4-hydrogen")
        self.assertEqual(settings.max_output_tokens, 65536)


class GeminiSettingsTests(unittest.TestCase):
    def setUp(self):
        isolate_environment(self)

    def test_all_defaults(self):
        settings = config.load_gemini_settings()
        self.assertEqual(settings.model, "models/gemini-4-hydrogen")
        self.assertEqual(settings.thinking_level, "high")
        self.assertEqual(settings.max_output_tokens, 65536)
        self.assertEqual(settings.timeout_seconds, 120.0)
        self.assertEqual(settings.max_concurrent_requests, 2)

    def test_all_overrides_applied(self):
        os.environ.update({
            "GEMINI_MODEL": "models/other",
            "GEMINI_THINKING_LEVEL": "medium",
            "GEMINI_MAX_OUTPUT_TOKENS": "1024",
            "GEMINI_TIMEOUT_SECONDS": "30",
            "GEMINI_MAX_CONCURRENT_REQUESTS": "4",
        })
        settings = config.load_gemini_settings()
        self.assertEqual(
            (settings.model, settings.thinking_level, settings.max_output_tokens,
             settings.timeout_seconds, settings.max_concurrent_requests),
            ("models/other", "medium", 1024, 30.0, 4),
        )

    def test_blank_model_uses_default(self):
        os.environ["GEMINI_MODEL"] = "   "
        self.assertEqual(config.load_gemini_settings().model, "models/gemini-4-hydrogen")

    def test_invalid_values_rejected_and_name_their_variable(self):
        cases = {
            "GEMINI_MAX_OUTPUT_TOKENS": ["abc", "0", "70000"],
            "GEMINI_TIMEOUT_SECONDS": ["abc", "0", "9999"],
            "GEMINI_MAX_CONCURRENT_REQUESTS": ["0", "11", "two"],
        }
        for variable, values in cases.items():
            for value in values:
                with self.subTest(variable=variable, value=value):
                    os.environ[variable] = value
                    with self.assertRaises(config.ConfigError) as ctx:
                        config.load_gemini_settings()
                    self.assertIn(variable, str(ctx.exception))
                    os.environ.pop(variable)


class KeyHandlingTests(unittest.TestCase):
    def setUp(self):
        isolate_environment(self)

    def test_key_unset_is_reported_as_not_configured(self):
        self.assertFalse(config.is_gemini_api_key_configured())

    def test_key_unset_load_raises_and_names_variable_only(self):
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_gemini_api_key()
        self.assertIn("GEMINI_API_KEY", str(ctx.exception))

    def test_key_set_is_reported_and_loadable(self):
        os.environ["GEMINI_API_KEY"] = "FAKEKEYFAKE_CONFIG_TEST"
        self.assertTrue(config.is_gemini_api_key_configured())
        self.assertEqual(config.load_gemini_api_key(), "FAKEKEYFAKE_CONFIG_TEST")

    def test_discord_token_missing_raises_and_names_variable_only(self):
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_discord_token()
        self.assertIn("DISCORD_TOKEN", str(ctx.exception))
        self.assertFalse(config.is_discord_token_configured())

    def test_discord_token_present_is_reported_without_value(self):
        os.environ["DISCORD_TOKEN"] = "FAKE_DISCORD_TOKEN_TEST"
        self.assertTrue(config.is_discord_token_configured())
        self.assertEqual(config.load_discord_token(), "FAKE_DISCORD_TOKEN_TEST")


if __name__ == "__main__":
    unittest.main()
