"""Re-measuring on a new measurement version (SPEC-PAY-0089, seam H).

A release whose measuring code differs starts with another measurement version; the
hosted copy then queues every stored Perfetto trace and Flashlight audit again.
"""
import os, unittest

from tests.support import ROOT, pg_url
from tests.support.hosted import HostedCopy

RESULTS = os.path.join(ROOT, "flashlight", "fixtures", "results.json")


def _trace(seed):
    from swagperf.synth_android import gen_device_session
    return gen_device_session(seed, pkg="com.example.app")[0]


class TestRemeasure(unittest.TestCase):

    def setUp(self):
        pg_url()
        from swagperf import flashlight
        if not flashlight.runner_status()["ready"] and not os.environ.get("CI"):
            raise unittest.SkipTest("Flashlight's packages are not installed: npm ci --prefix flashlight")
        self.h = HostedCopy(start_worker=False)
        self.addCleanup(self.h.close)
        _, self.run = self.h.record(_trace(1), {"kind": "run", "app_pkg": "com.example.app"})
        _, self.kept = self.h.record(_trace(2), {"kind": "run", "app_pkg": "com.example.app"})
        _, self.audit = self.h.record(open(RESULTS, "rb").read(),
                                      {"kind": "audit", "app_pkg": "com.swag.pay", "duration_ms": 10000})
        self.h.app.queue.drain()

    def age(self, table, rid):
        """As though measured by an earlier release."""
        from swagperf import store
        c = store.connect()
        c.execute(f"update {table} set measurement_version='0000000000000000' where id=?", (rid,))
        c.commit(); c.close()

    def restart(self):
        from swagperf import server
        return server.hosted_app(self.h.config, start_worker=False)

    def state(self, rid, kind="run"):
        return self.h.json("GET", f"/swagperf/api/record?kind={kind}&id={rid}")[1]["state"]

    def test_each_run_reports_its_measurement_version(self):
        """SPEC-PAY-0089/AC-14 a run, and an audit, show the measurement version that measured them."""
        from swagperf import measurement
        self.assertEqual(self.h.run(self.run["id"])["measurement_version"], measurement.version())
        a = self.h.json("GET", f"/swagperf/api/audits?id={self.audit['id']}")[1]
        self.assertEqual(a["measurement_version"], measurement.version())

    def test_a_start_with_another_version_measures_every_stored_recording_again(self):
        """SPEC-PAY-0089/AC-14 stored Perfetto traces and Flashlight audits measured by another version are queued again."""
        from swagperf import measurement
        self.age("runs", self.run["id"])
        self.age("flashlight_audits", self.audit["id"])
        again = self.restart()
        self.assertEqual((self.state(self.run["id"]), self.state(self.audit["id"], "audit"),
                          self.state(self.kept["id"])), ("processing", "processing", "measured"))
        again.queue.drain()
        self.assertEqual((self.state(self.run["id"]), self.state(self.audit["id"], "audit")),
                         ("measured", "measured"))
        self.assertEqual(self.h.run(self.run["id"])["measurement_version"], measurement.version())
        a = self.h.json("GET", f"/swagperf/api/audits?id={self.audit['id']}")[1]
        self.assertEqual((a["measurement_version"], a["score"]), (measurement.version(), 93))

    def test_an_excluded_run_is_measured_again_and_stays_excluded(self):
        """SPEC-PAY-0089/AC-14 an excluded run's Perfetto trace is re-measured too; it stays excluded."""
        self.h.json("POST", "/swagperf/api/run/exclude", {"run_id": self.run["id"], "reason": "test account"})
        self.age("runs", self.run["id"])
        self.restart().queue.drain()
        run = next(r for r in self.h.json("GET", "/swagperf/api/history?excluded=1")[1]["runs"]
                   if r["id"] == self.run["id"])
        self.assertEqual((run["state"], run["excluded_reason"]), ("measured", "test account"))

    def test_a_laptop_run_without_a_file_is_left_alone(self):
        from swagperf import store
        from swagperf.synth import gen_trace
        import tempfile
        p = os.path.join(tempfile.mkdtemp(), "t.pftrace")
        with open(p, "wb") as fh:
            fh.write(gen_trace(3)[0])
        from swagperf.extract import extract_any
        rid = store.record(extract_any(p, app_pkg="com.swag.pay"), app_pkg="com.swag.pay")
        self.restart()
        self.assertEqual(store.run_row(rid)["state"], "measured")


if __name__ == "__main__":
    unittest.main()
