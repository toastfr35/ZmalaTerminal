"""Counters, session finalisation and offline retries for the Pi report."""

import json
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch
from zmala_terminal.experimental.astrid.usage import SessionUsage, submit


class UsageTests(unittest.TestCase):
    def test_new_enrollment_never_replays_previous_usage(self):
        with TemporaryDirectory() as folder:
            config = SimpleNamespace(
                cache=Path(folder) / "config.json",
                cancelled=False,
                bootstrap={"device_id": "same", "device_token": "original-token"},
                lock=threading.Lock(),
                request=Mock(side_effect=OSError()),
            )
            with self.assertLogs(level="WARNING"):
                submit(config, SessionUsage().receipt(dict(seconds=45)))
            path = config.cache.with_name("astrid-usage.json")
            self.assertNotIn("original-token", path.read_text())
            config.bootstrap["device_token"] = "replaced-token"
            submit(config)
            self.assertEqual(config.request.call_count, 1)
            self.assertFalse(path.exists())

    def test_failed_atomic_write_leaves_no_scratch_file(self):
        from zmala_terminal.experimental.astrid.storage import store_private
        with TemporaryDirectory() as folder:
            config = SimpleNamespace(cancelled=False, bootstrap={}, lock=threading.Lock())
            path = Path(folder) / "memory.json"
            with self.assertRaises(TypeError):
                store_private(config, path, {"notes": object()})
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_cumulative_duration_deduplicated_responses_and_tools(self):
        counter = SessionUsage()
        counter.observe({"type": "session.usage.updated", "usage": {"seconds": 12}})
        tool = dict(type="web_search_call", status="completed", id="private-search")
        counter.observe(
            dict(
                type="response.event",
                event=dict(type="response.output_item.done", item=tool),
            )
        )
        for idx, tokens in enumerate([272000, 272001]):
            response = dict(
                id=f"private-id-{idx}",
                output=[tool],
                usage=dict(
                    input_tokens=tokens,
                    input_tokens_details=dict(cached_tokens=30),
                    output_tokens=40,
                ),
            )
            for kind in [
                "response.created",
                "response.completed",
                "response.completed",
            ]:
                counter.observe(
                    dict(
                        type="response.event", event=dict(type=kind, response=response)
                    )
                )
        result = counter.receipt({"seconds": 30})
        self.assertEqual(result["seconds"], 30)
        self.assertEqual(result["searches"], 1)
        self.assertEqual(result["short"], [271970, 30, 40])
        self.assertEqual(result["long"], [271971, 30, 40])
        self.assertFalse(result["partial"])
        self.assertNotIn("private", json.dumps(result))

    def test_interrupted_voice_and_unfinished_delegation(self):
        with patch("time.monotonic", side_effect=[10, 31]):
            counter = SessionUsage()
            partial = counter.receipt(None)
            self.assertTrue(partial["partial"])
            self.assertEqual(partial["seconds"], 21)
        counter.observe(
            dict(
                type="response.event",
                event=dict(type="response.created", response=dict(id="pending")),
            )
        )
        self.assertTrue(counter.receipt(dict(seconds=40))["partial"])

    def test_retry_after_offline_reuses_receipt_then_clears(self):
        with TemporaryDirectory() as folder:
            config = SimpleNamespace(
                cache=Path(folder) / "config.json",
                cancelled=False,
                bootstrap={"device_id": "terminal"},
                lock=threading.Lock(),
                request=Mock(side_effect=[OSError(), b'{"accepted":true}']),
            )
            receipt = SessionUsage().receipt(dict(seconds=30))
            with self.assertLogs(level="WARNING"):
                submit(config, receipt)
            submit(config)
            self.assertEqual(config.request.call_count, 2)
            self.assertEqual(
                config.request.call_args_list[0], config.request.call_args_list[1]
            )
            self.assertEqual(list(Path(folder).iterdir()), [])
