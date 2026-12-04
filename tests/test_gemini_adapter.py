"""Gemini adapter behavior, using a fake SDK client. No network access."""

import asyncio
import logging
import threading
import time
import unittest
from types import SimpleNamespace

from google.genai import interactions as sdk_interactions

from providers import gemini as gemini_module
from providers.base import ProviderError, ProviderResult
from tests.support import FAKE_KEY, make_adapter, ok_interaction, isolate_environment


class RequestArgumentTests(unittest.TestCase):
    """Verifies what the adapter passes to the SDK call. The SDK itself is faked."""

    def setUp(self):
        isolate_environment(self)
        self.calls = []

    def record(self, **kwargs):
        self.calls.append(kwargs)
        return ok_interaction("hi there")

    def test_model_id_is_exact(self):
        adapter = make_adapter(self.record)
        asyncio.run(adapter.ask("hello"))
        self.assertEqual(self.calls[0]["model"], "models/gemini-4-hydrogen")

    def test_google_search_is_always_included(self):
        adapter = make_adapter(self.record)
        asyncio.run(adapter.ask("hello"))
        self.assertEqual(self.calls[0]["tools"], [{"type": "google_search"}])

    def test_default_generation_config(self):
        adapter = make_adapter(self.record)
        asyncio.run(adapter.ask("hello"))
        self.assertEqual(
            self.calls[0]["generation_config"],
            {"max_output_tokens": 65536, "thinking_level": "high"},
        )

    def test_prompt_and_timeout_are_passed(self):
        adapter = make_adapter(self.record)
        asyncio.run(adapter.ask("hello"))
        self.assertEqual(self.calls[0]["input"], "hello")
        self.assertEqual(self.calls[0]["timeout"], 120.0)

    def test_each_thinking_level_is_passed_through(self):
        for level in ("low", "medium", "high", "xhigh"):
            with self.subTest(level=level):
                self.calls.clear()
                adapter = make_adapter(self.record, thinking_level=level)
                asyncio.run(adapter.ask("hello"))
                self.assertEqual(self.calls[0]["generation_config"]["thinking_level"], level)

    def test_api_key_is_not_part_of_request_arguments(self):
        adapter = make_adapter(self.record)
        asyncio.run(adapter.ask("hello"))
        self.assertNotIn(FAKE_KEY, repr(self.calls[0]))

    def test_single_attempt_no_adapter_retry(self):
        def failing(**kwargs):
            self.calls.append(kwargs)
            raise RuntimeError("provider down")
        adapter = make_adapter(failing)
        with self.assertRaises(ProviderError):
            asyncio.run(adapter.ask("hello"))
        self.assertEqual(len(self.calls), 1)


class ResponseHandlingTests(unittest.TestCase):
    def setUp(self):
        isolate_environment(self)

    def test_returns_trimmed_text_and_model(self):
        adapter = make_adapter(lambda **kw: ok_interaction("  hi there  "))
        result = asyncio.run(adapter.ask("q"))
        self.assertIsInstance(result, ProviderResult)
        self.assertEqual(result.text, "hi there")
        self.assertEqual(result.model, "models/gemini-4-hydrogen")

    def test_extracts_text_from_sdk_response_model(self):
        response = sdk_interactions.Interaction.model_validate({
            "id": "x", "status": "completed", "model": "models/gemini-4-hydrogen",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": "  Hi  "}]}],
        })
        adapter = make_adapter(lambda **kw: response)
        self.assertEqual(asyncio.run(adapter.ask("q")).text, "Hi")

    def test_skips_thought_step_and_uses_answer(self):
        response = sdk_interactions.Interaction.model_validate({
            "id": "x", "status": "completed", "model": "models/gemini-4-hydrogen",
            "steps": [
                {"type": "thought", "signature": "s"},
                {"type": "model_output", "content": [{"type": "text", "text": "Answer"}]},
            ],
        })
        adapter = make_adapter(lambda **kw: response)
        self.assertEqual(asyncio.run(adapter.ask("q")).text, "Answer")

    def test_empty_response_raises_safe_error(self):
        empty = SimpleNamespace(steps=[], output_text=None)
        adapter = make_adapter(lambda **kw: empty)
        with self.assertRaises(ProviderError) as ctx:
            asyncio.run(adapter.ask("q"))
        self.assertIn("empty", str(ctx.exception))

    def test_provider_exception_is_normalized_without_details(self):
        def boom(**kw):
            raise RuntimeError("SECRET detail FAKEKEYLEAK")
        adapter = make_adapter(boom)
        with self.assertRaises(ProviderError) as ctx:
            asyncio.run(adapter.ask("q"))
        message = str(ctx.exception)
        self.assertNotIn("SECRET", message)
        self.assertNotIn("FAKEKEY", message)

    def test_provider_exception_details_are_not_logged(self):
        def boom(**kw):
            raise RuntimeError("leaked FAKEKEYLEAK_IN_MESSAGE")
        adapter = make_adapter(boom)
        with self.assertLogs("mini-uacis.gemini", level=logging.ERROR) as logs:
            with self.assertRaises(ProviderError):
                asyncio.run(adapter.ask("q"))
        rendered = "\n".join(logs.output)
        self.assertIn("RuntimeError", rendered)
        self.assertNotIn("FAKEKEYLEAK", rendered)


class ConstructionTests(unittest.TestCase):
    def setUp(self):
        isolate_environment(self)

    def test_empty_key_rejected(self):
        with self.assertRaises(ProviderError):
            gemini_module.GeminiAdapter(api_key="")

    def test_zero_concurrency_rejected(self):
        with self.assertRaises(ProviderError):
            make_adapter(lambda **kw: ok_interaction(), max_concurrent_requests=0)


class TimeoutAndConcurrencyTests(unittest.TestCase):
    def setUp(self):
        isolate_environment(self)

    def test_timeout_reported_quickly_and_safely(self):
        def slow(**kw):
            time.sleep(1.0)
            return ok_interaction()
        adapter = make_adapter(slow, timeout_seconds=0.2)

        async def run():
            started = time.monotonic()
            try:
                await adapter.ask("q")
                return None, time.monotonic() - started
            except ProviderError as exc:
                return str(exc), time.monotonic() - started

        message, elapsed = asyncio.run(run())
        self.assertIn("too long", message)
        self.assertLess(elapsed, 0.8)

    def test_concurrency_never_exceeds_limit(self):
        lock = threading.Lock()
        active = {"now": 0, "peak": 0}

        def tracked(**kw):
            with lock:
                active["now"] += 1
                active["peak"] = max(active["peak"], active["now"])
            time.sleep(0.2)
            with lock:
                active["now"] -= 1
            return ok_interaction()

        adapter = make_adapter(tracked, max_concurrent_requests=2, timeout_seconds=10)

        async def burst():
            return await asyncio.gather(*(adapter.ask("q") for _ in range(5)), return_exceptions=True)

        results = asyncio.run(burst())
        self.assertLessEqual(active["peak"], 2)
        self.assertTrue(all(isinstance(r, ProviderResult) for r in results))

    def test_timed_out_call_keeps_slot_until_thread_finishes(self):
        calls = {"n": 0}

        def first_slow_then_fast(**kw):
            calls["n"] += 1
            if calls["n"] == 1:
                time.sleep(0.8)
            return ok_interaction("fresh")

        adapter = make_adapter(first_slow_then_fast, max_concurrent_requests=1, timeout_seconds=0.2)

        async def run():
            outcomes = []
            try:
                await adapter.ask("first")
            except ProviderError as exc:
                outcomes.append(("first", str(exc)))
            try:
                await adapter.ask("second")
                outcomes.append(("second", "started"))
            except ProviderError as exc:
                outcomes.append(("second", str(exc)))
            await asyncio.sleep(1.0)  # the abandoned thread has now finished
            outcomes.append(("third", (await adapter.ask("third")).text))
            return outcomes

        outcomes = dict(asyncio.run(run()))
        self.assertIn("busy", outcomes["second"])
        self.assertEqual(outcomes["third"], "fresh")

    def test_abandoned_threads_never_exceed_limit(self):
        lock = threading.Lock()
        live = {"now": 0, "peak": 0}

        def leaky(**kw):
            with lock:
                live["now"] += 1
                live["peak"] = max(live["peak"], live["now"])
            time.sleep(0.5)
            with lock:
                live["now"] -= 1
            return ok_interaction()

        adapter = make_adapter(leaky, max_concurrent_requests=2, timeout_seconds=0.05)

        async def storm():
            await asyncio.gather(*(adapter.ask("q") for _ in range(8)), return_exceptions=True)
            await asyncio.sleep(0.7)

        asyncio.run(storm())
        self.assertLessEqual(live["peak"], 2)

    def test_blocking_sdk_call_does_not_block_event_loop(self):
        def slow(**kw):
            time.sleep(0.3)
            return ok_interaction()
        adapter = make_adapter(slow)

        async def run():
            ticks = 0

            async def ticker():
                nonlocal ticks
                for _ in range(10):
                    await asyncio.sleep(0.01)
                    ticks += 1

            await asyncio.gather(adapter.ask("q"), ticker())
            return ticks

        self.assertEqual(asyncio.run(run()), 10)


if __name__ == "__main__":
    unittest.main()
