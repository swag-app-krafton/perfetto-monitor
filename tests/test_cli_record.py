"""The record prompt and `swagperf record` (SPEC-PAY-0089, seam C).

The laptop's commands run against faked devices (a capture writes a synthetic Perfetto
trace; a stress run and a Flashlight audit are finished jobs), with their own SQLite
store; the hosted copy runs in a process of its own, measuring as it records.
"""
import json, os, shutil, tempfile, time, unittest
from unittest import mock

from tests.support import ROOT, pg_url
from tests.support.hosted import HostedProcess
from tests.support.keychain import MemoryKeyring, sign_in

APP = "com.example.app"
RESULTS = os.path.join(ROOT, "flashlight", "fixtures", "results.json")


def _trace_bytes(seed):
    from swagperf.synth_android import gen_device_session
    return gen_device_session(seed, pkg=APP)[0]


class FakeCapture:
    """A phone that answers and records a synthetic Perfetto trace."""
    seed = 0

    def device_info(self, serial=None):
        return {"model": "pixel", "device": "pixel"}

    def run_metadata(self, pkg, serial=None):
        return None

    def capture(self, out, **kw):
        FakeCapture.seed += 1
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        with open(out, "wb") as fh:
            fh.write(_trace_bytes(FakeCapture.seed))
        return out

    def verify(self, path, instrumented=False):
        return None


class TestRecordFromTheCommandLine(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        pg_url()
        cls.hosted = HostedProcess()

    @classmethod
    def tearDownClass(cls):
        cls.hosted.close()

    def setUp(self):
        import keyring
        from swagperf import analyst, appsize, cli, store
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.keys = MemoryKeyring()
        old = keyring.get_keyring()
        keyring.set_keyring(self.keys)
        self.addCleanup(keyring.set_keyring, old)
        db = os.path.join(self.tmp, "history.db")
        for p in (mock.patch.dict(os.environ, {"SWAGPERF_CONFIG": os.path.join(self.tmp, "swagperf.json")}),
                  mock.patch.object(store, "DB", db),
                  mock.patch.object(analyst, "BACKEND", "heuristic"),
                  mock.patch.object(appsize, "attach", lambda *a, **kw: None),
                  mock.patch("swagperf.backends.get", lambda platform: FakeCapture())):
            p.start()
            self.addCleanup(p.stop)
        self.shared = f"http://127.0.0.1:{self.hosted.port}/swagperf"
        self.assertEqual(cli.main(["config", "set", "shared-url", self.shared]), 0)
        self.prompts = []

    def ask(self, answer):
        """A terminal where the person types `answer` at the prompt."""
        def ask(prompt):
            self.prompts.append(prompt)
            return answer
        return [mock.patch("builtins.input", ask), mock.patch("sys.stdin.isatty", lambda: True)]

    def run_cli(self, args, answer=None):
        from swagperf import cli
        patches = self.ask(answer) if answer is not None else [
            mock.patch("builtins.input", side_effect=AssertionError("asked")),
            mock.patch("sys.stdin.isatty", lambda: True)]
        for p in patches:
            p.start()
        try:
            return cli.main(args)
        finally:
            for p in reversed(patches):
                p.stop()

    def capture(self, *flags, answer=None):
        out = os.path.join(self.tmp, f"cap{time.time_ns()}.pftrace")
        rc = self.run_cli(["capture", "--pkg", APP, "--analyse", "-o", out, *flags], answer)
        from swagperf import store
        return rc, store.run_id_for_trace(out)

    def hosted_ids(self):
        return {r["id"] for r in self.hosted.json("GET", "/swagperf/api/history?excluded=1")[1]["runs"]}

    def recorded(self, rid):
        from swagperf import store
        return json.loads(store.run_row(rid)["meta_json"] or "{}").get("recorded")

    # --- the prompt

    def test_the_prompt_says_testers_only_and_enter_records_nothing(self):
        """SPEC-PAY-0089/AC-17 SPEC-PAY-0089/AC-20 asked after a capture; Enter records nothing."""
        sign_in()
        before = self.hosted_ids()
        rc, rid = self.capture(answer="")  # rc is the verdict's: this session's hangs fail it
        self.assertEqual(len(self.prompts), 1)
        self.assertIn("Only runs from testers' devices and test accounts", self.prompts[0])
        self.assertEqual(self.hosted_ids(), before)
        self.assertIsNone(self.recorded(rid))

    def test_yes_records_and_the_laptop_run_shows_the_hosted_run(self):
        """SPEC-PAY-0089/AC-17 SPEC-PAY-0089/AC-19 y records; the laptop run shows the hosted run it became."""
        sign_in()
        rc, rid = self.capture(answer="y")
        rec = self.recorded(rid)
        self.assertEqual((rec["url"], rec["duplicate"]), (self.shared, False))
        self.assertIn(rec["hosted_id"], self.hosted_ids())
        self.assertEqual(self.hosted.wait(rec["hosted_id"])["state"], "measured")
        from swagperf import server
        laptop = next(r for r in server._payload()["runs"] if r["id"] == rid)
        self.assertEqual(laptop["meta"]["recorded"]["hosted_id"], rec["hosted_id"])

    def test_record_flag_records_without_asking(self):
        """SPEC-PAY-0089/AC-17 --record records without asking."""
        sign_in()
        rc, rid = self.capture("--record")
        self.assertEqual(self.prompts, [])
        self.assertIn(self.recorded(rid)["hosted_id"], self.hosted_ids())

    def test_no_record_neither_asks_nor_records(self):
        """SPEC-PAY-0089/AC-17 --no-record neither asks nor records."""
        sign_in()
        before = self.hosted_ids()
        rc, rid = self.capture("--no-record")
        self.assertEqual((self.prompts, self.hosted_ids(), self.recorded(rid)), ([], before, None))

    def test_without_a_terminal_nothing_is_asked_or_recorded(self):
        from swagperf import cli
        sign_in()
        before = self.hosted_ids()
        out = os.path.join(self.tmp, "ci.pftrace")
        with mock.patch("builtins.input", side_effect=AssertionError("asked")), \
                mock.patch("sys.stdin.isatty", lambda: False):
            cli.main(["capture", "--pkg", APP, "--analyse", "-o", out])
        self.assertEqual(self.hosted_ids(), before)

    def test_without_a_sign_in_it_says_so_and_sends_nothing(self):
        """SPEC-PAY-0089/AC-18 without a sign-in, recording says so and sends nothing."""
        import io, contextlib
        before = self.hosted_ids()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc, rid = self.capture("--record")
        self.assertIn("not signed in", buf.getvalue())
        self.assertEqual(self.hosted_ids(), before)
        self.assertIsNone(self.recorded(rid))

    # --- the other commands

    def test_after_a_manual_session(self):
        """SPEC-PAY-0089/AC-17 a manual session is offered for recording, and --record records it."""
        from swagperf import capture as cap
        sign_in()
        fake = FakeCapture()
        out = os.path.join(self.tmp, "manual.pftrace")
        with mock.patch.object(cap, "manual_stop", lambda o: fake.capture(o)), \
                mock.patch.object(cap, "device_info", lambda *a: {"model": "pixel"}), \
                mock.patch("swagperf.extract.tracing_lost", lambda p: None):
            self.run_cli(["manual", "stop", "-o", out, "--app", APP, "--record"])
        from swagperf import store
        self.assertIn(self.recorded(store.run_id_for_trace(out))["hosted_id"], self.hosted_ids())

    def stress_on_laptop(self, n=2):
        from swagperf import store
        sid = store.stress_create(app_pkg=APP, device="pixel", label="nightly", sessions=n, duration_ms=8000)
        for seq in range(1, n + 1):
            _, rid = self.capture("--no-record")
            store.stress_session_done(sid, seq, run_id=rid, ttid_ms=100.0)
        store.stress_finish(sid)
        return sid

    def test_after_a_stress_run(self):
        """SPEC-PAY-0089/AC-17 a stress run is recorded as one stress record of its session runs."""
        from swagperf import jobs
        sign_in()
        sid = self.stress_on_laptop()
        with mock.patch.object(jobs, "start_stress", lambda *a, **kw: "job"), \
                mock.patch.object(jobs, "get", lambda j: {"state": "done", "log": [], "result": {"stress_id": sid}}):
            self.run_cli(["stress", "run", "--pkg", APP, "-n", "2"], answer="y")
        self.assertEqual(len(self.prompts), 1)
        deadline = time.time() + 60
        while True:
            tests = self.hosted.json("GET", "/swagperf/api/stress")[1]["stress_tests"]
            st = [t for t in tests if t["label"] == "nightly" and t["state"] == "done"]
            if st or time.time() > deadline:
                break
            time.sleep(0.2)
        self.assertTrue(st, tests)
        self.assertEqual(st[0]["completed"], 2)

    def audit_on_laptop(self):
        from swagperf import store
        aid = store.audit_create(app_pkg="com.swag.pay", device="V2514", iterations=3, duration_ms=10000)
        results = os.path.join(self.tmp, f"audit{aid}.json")
        shutil.copy(RESULTS, results)
        store.audit_finish(aid, results_path=results, summary=json.load(
            open(os.path.join(ROOT, "tests", "fixtures", "flashlight_summary.json"))))
        return aid

    def test_after_a_flashlight_audit(self):
        """SPEC-PAY-0089/AC-17 a Flashlight audit is offered for recording, and --record records it."""
        from swagperf import flashlight, jobs, store
        if not flashlight.runner_status()["ready"] and not os.environ.get("CI"):
            self.skipTest("Flashlight's packages are not installed: npm ci --prefix flashlight")
        sign_in()
        aid = self.audit_on_laptop()
        with mock.patch.object(jobs, "start_audit", lambda *a, **kw: "job"), \
                mock.patch.object(jobs, "get", lambda j: {"state": "done", "log": [], "audit_id": aid}):
            self.run_cli(["audit", "run", "--pkg", "com.swag.pay", "--record"])
        hosted_id = store.audit_get(aid)["meta"]["recorded"]["hosted_id"]
        self.assertEqual(self.hosted.wait(hosted_id, kind="audit")["state"], "measured")

    # --- an earlier run

    def test_swagperf_record_an_earlier_run(self):
        """SPEC-PAY-0089/AC-17 `swagperf record <run>` records an earlier run; again names the first."""
        sign_in()
        _, rid = self.capture("--no-record")
        self.assertEqual(self.run_cli(["record", str(rid)]), 0)
        first = self.recorded(rid)
        self.assertIn(first["hosted_id"], self.hosted_ids())
        self.assertEqual(self.run_cli(["record", f"run:{rid}"]), 0)
        again = self.recorded(rid)
        self.assertEqual((again["hosted_id"], again["duplicate"]), (first["hosted_id"], True))

    def test_run_details_records_an_earlier_run(self):
        """SPEC-PAY-0089/AC-17 the laptop's Run details records an earlier run (POST /api/record/<ref>)."""
        import http.client, threading
        from http.server import ThreadingHTTPServer
        from swagperf import server
        sign_in()
        _, rid = self.capture("--no-record")
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=60)
        c.request("POST", f"/api/record/run:{rid}", body=b"{}",
                  headers={"Host": f"127.0.0.1:{httpd.server_address[1]}", "X-Swagperf": "1",
                           "Content-Type": "application/json"})
        r = c.getresponse()
        body = json.loads(r.read())
        self.assertEqual(r.status, 200, body)
        self.assertEqual(body["recorded"][0]["id"], self.recorded(rid)["hosted_id"])

    def test_the_hosted_copy_has_no_record_ref_route(self):
        status, _ = self.hosted.json("POST", "/swagperf/api/record/run:1", {})
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
