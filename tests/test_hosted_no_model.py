"""No model in the hosted copy (SPEC-PAY-0089, seam H).

While the hosted copy answers, every read of a model key, every outbound connection
and every process started is watched; asking for a summary or the Copilot must cause
none of them.
"""
import os, socket, subprocess, unittest
from unittest import mock

from tests.support import pg_url
from tests.support.hosted import HostedCopy

MODEL_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SWAGPERF_CLAUDE_BIN", "SWAGPERF_CODEX_BIN")


class _WatchedEnviron(dict):
    def __init__(self, base, seen):
        super().__init__(base)
        self.seen = seen

    def __getitem__(self, k):
        if k in MODEL_KEYS:
            self.seen.append(("env", k))
        return super().__getitem__(k)

    def get(self, k, default=None):
        if k in MODEL_KEYS:
            self.seen.append(("env", k))
        return super().get(k, default)


class TestNoModel(unittest.TestCase):

    def setUp(self):
        pg_url()
        self.h = HostedCopy(start_worker=False)
        self.addCleanup(self.h.close)
        from swagperf.synth_android import gen_device_session
        _, ans = self.h.record(gen_device_session(1, pkg="com.example.app")[0],
                               {"kind": "run", "app_pkg": "com.example.app"})
        self.h.app.queue.drain()
        self.rid = ans["id"]

    def watching(self):
        seen = []
        real_connect = socket.socket.connect

        def connect(sock, addr):
            if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
                seen.append(("connect", addr))
            return real_connect(sock, addr)

        def popen(*a, **kw):
            seen.append(("process", a[0] if a else kw.get("args")))
            raise AssertionError("no process may start")

        env = _WatchedEnviron(os.environ, seen)
        env["ANTHROPIC_API_KEY"] = "sk-test-not-a-key"
        return seen, [mock.patch.object(os, "environ", env),
                      mock.patch.object(socket.socket, "connect", connect),
                      mock.patch.object(subprocess, "Popen", popen)]

    def test_asking_for_a_summary_makes_no_request_and_reads_no_key(self):
        """SPEC-PAY-0089/AC-16 a summary or a Copilot question is answered as off, with no model touched."""
        seen, patches = self.watching()
        for p in patches:
            p.start()
        try:
            asks = [("/swagperf/api/summary/generate", {"run_id": self.rid}),
                    ("/swagperf/api/copilot/ask", {"text": "why is startup slow?"})]
            for path, body in asks:
                status, ans = self.h.json("POST", path, body)
                self.assertEqual((status, ans["error"]), (403, "summaries_off"), path)
        finally:
            for p in reversed(patches):
                p.stop()
        self.assertEqual(seen, [])

    def test_the_mode_says_summaries_are_off(self):
        """SPEC-PAY-0089/AC-16 the pages are told summaries are off."""
        self.assertFalse(self.h.json("GET", "/swagperf/api/mode")[1]["summaries"])

    def test_the_verdict_is_the_rules(self):
        """SPEC-PAY-0089/AC-16 the verdict a recorded run carries is the rules', not a model's."""
        self.assertEqual(self.h.run(self.rid)["analysis_meta"]["model"], "heuristic")


if __name__ == "__main__":
    unittest.main()
