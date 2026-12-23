"""Offline tests for the Hy4 transport and per-trader journal."""
import gzip
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from pysdk import hy4
from pysdk.defichain import LLM, TradeMemory


def event(delta, finish=None):
    return b"data: " + json.dumps({"choices": [{"delta": delta, "finish_reason": finish}]}).encode()


class Hy4Test(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "creds.json"
        env = patch.dict(os.environ, {"HY4_CREDS": str(self.path), "LLM_COMPACT_AFTER": "4"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        with self.assertRaises(ValueError):
            LLM()
        self.rotate("first")
        self.client = LLM()

    def rotate(self, token):
        self.path.write_text(json.dumps({
            "upstream_host": "example.invalid",
            "headers": [{"name": "Authorization", "value": "Bearer " + token},
                        {"name": "X-Model-ID", "value": "stale"}]}))

    @patch("pysdk.hy4.requests.post")
    def test_request(self, post):
        response = post.return_value.__enter__.return_value
        response.status_code = 200
        response.iter_lines.return_value = [event({"reasoning_content": "ignored"}),
                                            event({"content": '{"actions":'}),
                                            event({"content": "[]}"}, "stop"),
                                            b'data: {"choices":null}', b"data: [DONE]"]
        previous = None
        for token in ("first", "rotated"):
            self.rotate(token)
            self.assertEqual(self.client.chat_json("rules", "observation"), {"actions": []})
            self.assertEqual(post.call_args.args, ("https://copilot.tencent.com/v2/chat/completions",))
            args = post.call_args.kwargs
            self.assertFalse(args["allow_redirects"])
            headers = args["headers"]
            self.assertEqual(headers["authorization"], "Bearer " + token)
            self.assertEqual(headers["content-encoding"], "gzip")
            self.assertEqual(headers["accept-encoding"], "identity")
            self.assertEqual(headers["x-model-id"], "hy4std")
            self.assertEqual(headers["x-request-id"], headers["x-conversation-request-id"])
            self.assertNotEqual(headers["x-request-id"], previous)
            previous = headers["x-request-id"]
            data = json.loads(gzip.decompress(args["data"]))
            self.assertTrue(data["stream"])
            self.assertEqual(data["model"], "hy4std")
            self.assertEqual(data["reasoning_effort"], "high")
            self.assertLessEqual(data["max_completion_tokens"], 64000)
            self.assertNotIn("max_tokens", data)
            self.assertNotIn("context_window", data)

    @patch("pysdk.hy4.time.sleep")
    @patch("pysdk.hy4.requests.post")
    def test_overload_then_unauthorized(self, post, sleep):
        response = post.return_value.__enter__.return_value
        response.status_code = 429
        sleep.side_effect = lambda delay: setattr(response, "status_code", 401)
        with self.assertRaisesRegex(RuntimeError, "HTTP 401"):
            self.client.chat_json("rules", "observation")
        self.assertEqual(post.call_count, 2)
        self.assertNotEqual(*(call.kwargs["headers"]["x-request-id"] for call in post.call_args_list))

    def test_bad_stream(self):
        with self.assertRaises(TimeoutError):
            hy4.read_stream([event({"content": "{}"}), b"data: [DONE]"], deadline=0)
        for lines in ([event({"content": "{}"})], [b"data: [DONE]"],
                      [event({"content": "{}"}, "length"), b"data: [DONE]"],
                      [b'data: {"code":14019,"msg":"quota"}'], [b"data: {bad"]):
            with self.assertRaises((ValueError, RuntimeError)):
                hy4.read_stream(lines)

    def test_isolated_memory_and_failure(self):
        a, b = TradeMemory(self.client), TradeMemory(self.client)
        self.client.chat_json = MagicMock(side_effect=[{"summary": "merged"}, TimeoutError()])
        for i in range(1, 7):
            a.remember(i, 2000, {"debt": 2, "collateral": 3}, [], [f"result{i}"])
        first, second = self.client.chat_json.call_args_list
        self.assertIn("result2", first.args[1])
        self.assertNotIn("result3", first.args[1])
        self.assertIn("merged", second.args[1])
        self.assertIn("result3", second.args[1])
        self.assertEqual(a.summary, "merged")
        self.assertEqual(len(a.recent), 2)
        self.assertIn("result6", "\n".join(a.lines(1900)))
        self.assertEqual(list(b.lines(1900)), [])
