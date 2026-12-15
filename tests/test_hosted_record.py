"""Recording a Perfetto trace measures it like the laptop does (SPEC-PAY-0089, seam H).

Each case records one Perfetto trace to the hosted copy and measures the same bytes the
laptop's way (`extract_any`, `store.record`, the rules verdict) in a SQLite store of
its own. Both stores start empty, so their baselines agree, and the two runs must
carry the same metrics and the same verdict.
"""
import os, tempfile, unittest

from tests.support import pg_url
from tests.support.hosted import HostedCopy

RUN_COLUMNS = ("path_kind", "app_pkg", "derived", "platform", "simulator", "ttff_ms", "slow_pct",
               "janky_pct", "thermal_drift_pct", "peak_rss_mb", "rss_growth_mb",
               "hang_count", "crashed")


def _laptop(data, app_pkg):
    """The laptop's measurement of `data`: (run row, steps, verdict)."""
    from swagperf import cli, extract, store
    tmp = tempfile.mkdtemp()
    trace, db = os.path.join(tmp, "t.pftrace"), os.path.join(tmp, "history.db")
    with open(trace, "wb") as fh:
        fh.write(data)
    m = extract.extract_any(trace, app_pkg=app_pkg)
    rid = store.record(m, device="pixel", trace_path=trace, app_pkg=m.get("app_pkg"), db=db)
    res, _ = cli._analyse_run(rid, m, use_llm=False, db=db)
    row = store.run_row(rid, db=db)
    steps = [(s["step"], s["dur_ms"], s["budget_ms"]) for s in store.history(db=db)[0]["steps"]]
    return row, steps, res


def _instrumented():
    from swagperf.synth import gen_trace
    return gen_trace(7)[0], "com.swag.pay"


def _other_app():
    from swagperf.synth_android import gen_device_session
    return gen_device_session(1, pkg="com.example.app")[0], "com.example.app"


def _simulator():
    from swagperf.synth_ios import gen_ios_trace
    return gen_ios_trace()[0], "com.example.ios"


class TestRecordMeasuresLikeTheLaptop(unittest.TestCase):

    def setUp(self):
        pg_url()
        self.h = HostedCopy()
        self.addCleanup(self.h.close)

    def check_same_as_laptop(self, data, app_pkg):
        status, ans = self.h.record(data, {"kind": "run", "app_pkg": app_pkg, "device": "pixel"})
        self.assertEqual(status, 202, ans)
        self.assertEqual(ans["state"], "processing")
        self.assertEqual(self.h.wait(ans["id"])["state"], "measured")
        run = self.h.run(ans["id"])
        row, steps, verdict = _laptop(data, app_pkg)
        self.assertEqual({k: run[k] for k in RUN_COLUMNS},
                         {k: (bool(row[k]) if k == "simulator" else row[k]) for k in RUN_COLUMNS})
        self.assertEqual([(s["step"], s["dur_ms"], s["budget_ms"]) for s in run["steps"]], steps)
        self.assertEqual((run["analysis"]["verdict"], run["analysis"]["headline"]),
                         (verdict["verdict"], verdict["headline"]))
        self.assertEqual(run["analysis"].get("findings"), verdict.get("findings"))
        return run

    def test_an_instrumented_apps_trace(self):
        """SPEC-PAY-0089/AC-7 an instrumented app's Perfetto trace measures as on the laptop."""
        run = self.check_same_as_laptop(*_instrumented())
        self.assertFalse(run["derived"])

    def test_another_apps_trace(self):
        """SPEC-PAY-0089/AC-7 another app's Perfetto trace measures as on the laptop."""
        run = self.check_same_as_laptop(*_other_app())
        self.assertTrue(run["derived"])
        self.assertTrue(all(s["budget_ms"] is None for s in run["steps"]))

    def test_a_simulator_run_keeps_the_simulator_rules(self):
        """SPEC-PAY-0089/AC-7 a Simulator run: no North Star targets, at most warn, never the benchmark."""
        run = self.check_same_as_laptop(*_simulator())
        self.assertTrue(run["simulator"])
        self.assertIsNone(run["ttid_budget_ms"])
        self.assertTrue(all(s["budget_ms"] is None for s in run["steps"]))
        self.assertIn(run["analysis"]["verdict"], ("pass", "warn"))
        status, body = self.h.json("POST", "/swagperf/api/benchmark/set", {"run_id": run["id"]})
        self.assertEqual(status, 400, body)

    def test_a_run_keeps_its_recorder_and_measurement_version(self):
        """SPEC-PAY-0089/AC-10 the recorder's name and email from the token, and when."""
        from swagperf import measurement
        data, app = _other_app()
        token = self.h.token(email="asha@example.test", name="Asha Rao")
        _, ans = self.h.record(data, {"kind": "run", "app_pkg": app}, token=token)
        self.h.wait(ans["id"])
        run = self.h.run(ans["id"])
        self.assertEqual((run["recorded_by_name"], run["recorded_by_email"]),
                         ("Asha Rao", "asha@example.test"))
        self.assertTrue(run["recorded_at"])
        self.assertEqual(run["measurement_version"], measurement.version())


class TestRecordAnswersAtOnce(unittest.TestCase):

    def setUp(self):
        pg_url()
        self.h = HostedCopy(start_worker=False)
        self.addCleanup(self.h.close)

    def test_processing_until_measured(self):
        """SPEC-PAY-0089/AC-7 the answer comes before the measurement; the run is processing, then measured."""
        data, app = _other_app()
        status, ans = self.h.record(data, {"kind": "run", "app_pkg": app})
        self.assertEqual(status, 202)
        self.assertEqual(self.h.wait(ans["id"], until=("processing",))["state"], "processing")
        self.assertEqual(self.h.run(ans["id"])["state"], "processing")
        self.h.app.queue.drain()
        self.assertEqual(self.h.wait(ans["id"])["state"], "measured")

    def test_facts_are_checked(self):
        """SPEC-PAY-0089/AC-7 a recording without its facts, or of an unknown kind, is refused at once."""
        data, app = _other_app()
        for facts in ({}, {"kind": "run"}, {"kind": "video", "app_pkg": app}):
            status, ans = self.h.record(data, facts)
            self.assertEqual(status, 400, (facts, ans))
        status, ans = self.h.record(b"", {"kind": "run", "app_pkg": app})
        self.assertEqual(status, 400, ans)
        status, ans = self.h.json("POST", "/swagperf/api/record", data,
                                  headers={"Content-Type": "application/octet-stream"})
        self.assertEqual(status, 400, ans)


if __name__ == "__main__":
    unittest.main()
