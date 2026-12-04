"""Shared helpers for the offline test suites. No network access."""

import contextlib
import os
from types import SimpleNamespace
from unittest import mock

from providers import gemini as gemini_module

GEMINI_VARS = (
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "GEMINI_THINKING_LEVEL",
    "GEMINI_MAX_OUTPUT_TOKENS",
    "GEMINI_TIMEOUT_SECONDS",
    "GEMINI_MAX_CONCURRENT_REQUESTS",
)
DISCORD_VARS = ("DISCORD_TOKEN",)
ALL_VARS = GEMINI_VARS + DISCORD_VARS

# Clearly fake values. They must never appear in logs or user-facing output.
FAKE_KEY = "FAKEKEYFAKE_TEST_KEY_NOT_REAL"


def isolate_environment(test_case):
    """Remove project variables for one test and restore them afterwards."""
    saved = {name: os.environ.pop(name, None) for name in ALL_VARS}

    def restore():
        for name in ALL_VARS:
            os.environ.pop(name, None)
        for name, value in saved.items():
            if value is not None:
                os.environ[name] = value

    test_case.addCleanup(restore)


class FakeSDK:
    """Stands in for google.genai.Client. Only interactions.create is used."""

    def __init__(self, create):
        self.interactions = SimpleNamespace(create=create)


@contextlib.contextmanager
def fake_sdk_client(create):
    """Patch the SDK client constructor so no real client is created."""
    with mock.patch.object(gemini_module.genai, "Client", lambda api_key: FakeSDK(create)):
        yield


def make_adapter(create, **settings):
    """Build a real GeminiAdapter whose SDK calls go to the fake `create`."""
    with fake_sdk_client(create):
        return gemini_module.GeminiAdapter(
            api_key=FAKE_KEY,
            settings=gemini_module.GeminiSettings(**settings),
        )


def ok_interaction(text="answer"):
    """A minimal response shaped like the SDK's final model_output step."""
    return SimpleNamespace(steps=[SimpleNamespace(content=[SimpleNamespace(text=text)])])
