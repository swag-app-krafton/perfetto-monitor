"""Excluding and restoring a recorded run (SPEC-PAY-0089, seam H)."""
import unittest
from unittest import mock

from tests.support import pg_url
from tests.support.hosted import HostedCopy

APP, PATH, STEP = "com.swag.pay", "returning_user", "step:bootstrap"


class TestExclude(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        pg_url()
        from swagperf.synth import gen_trace
        cls.traces = [gen_trace(seed)[0] for seed in (11, 12, 13)]

    def setUp(self):
        self.h = HostedCopy(start_worker=False)
        self.addCleanup(self.h.close)
        self.ids = []
        for data in self.traces:
            _, ans = self.h.record(data, {"kind": "run", "app_pkg": APP, "device": "pixel",
                                                 "build": "1.4.0"})
            self.ids.append(ans["id"])
        self.h.app.queue.drain()

    def exclude(self, rid, reason="recorded from a personal account", **kw):
        return self.h.json("POST", "/swagperf/api/run/exclude", {"run_id": rid, "reason": reason}, **kw)

    def listed(self, query=""):
        return [r["id"] for r in self.h.json("GET", f"/swagperf/api/history{query}")[1]["runs"]]

    def trended(self):
        """The ids of the runs on the trend's ttff series."""
        status, body = self.h.json("GET", f"/swagperf/api/trend?app={APP}&path={PATH}")
        self.assertEqual(status, 200, body)
        return sorted(i for s in body["series"] if s["metric"] == "ttff_ms"
                      for p in s["points"] for i in p["run_ids"])

    def baseline_n(self):
        from swagperf import store
        with mock.patch.object(store, "MIN_BASELINE_RUNS", 1):  # three runs make a baseline here
            return store.baseline(STEP, app_pkg=APP, platform="android", simulator=False)["n"]

    def test_a_reason_is_required(self):
        """SPEC-PAY-0089/AC-13 excluding a run needs a reason."""
        for reason in (None, "", "   "):
            status, body = self.exclude(self.ids[0], reason)
            self.assertEqual(status, 400, body)
        self.assertIn(self.ids[0], self.listed())

    def test_an_excluded_run_leaves_baselines_trends_and_the_list(self):
        """SPEC-PAY-0089/AC-13 out of baselines, trends and the default list; who, when and why kept."""
        rid = self.ids[1]
        self.assertEqual((self.baseline_n(), rid in self.trended()), (3, True))
        status, body = self.exclude(rid, token=self.h.token(email="asha@example.test", name="Asha Rao"))
        self.assertEqual(status, 200, body)
        self.assertNotIn(rid, self.listed())
        self.assertNotIn(rid, self.trended())
        self.assertEqual(self.baseline_n(), 2)
        run = next(r for r in self.h.json("GET", "/swagperf/api/history?excluded=1")[1]["runs"] if r["id"] == rid)
        self.assertEqual((run["excluded_by"], run["excluded_reason"]),
                         ("Asha Rao <asha@example.test>", "recorded from a personal account"))
        self.assertTrue(run["excluded_at"])

    def test_an_excluded_run_cannot_be_pinned(self):
        """SPEC-PAY-0089/AC-13 an excluded run cannot be the pinned benchmark."""
        self.exclude(self.ids[0])
        status, body = self.h.json("POST", "/swagperf/api/benchmark/set", {"run_id": self.ids[0]})
        self.assertEqual(status, 400, body)
        self.assertIn("excluded", body["error"])

    def test_the_pinned_benchmark_cannot_be_excluded_until_unpinned(self):
        """SPEC-PAY-0089/AC-13 excluding the pinned benchmark is refused until it is unpinned."""
        rid = self.ids[2]
        self.assertEqual(self.h.json("POST", "/swagperf/api/benchmark/set", {"run_id": rid})[0], 200)
        status, body = self.exclude(rid)
        self.assertEqual(status, 409, body)
        self.assertIn(rid, self.listed())
        self.h.json("POST", "/swagperf/api/benchmark/clear", {"run_id": rid})
        self.assertEqual(self.exclude(rid)[0], 200)

    def test_restoring_brings_it_back(self):
        """SPEC-PAY-0089/AC-13 a restored run is back in baselines, trends, the list, and may be pinned."""
        rid = self.ids[0]
        self.exclude(rid)
        status, body = self.h.json("POST", "/swagperf/api/run/restore", {"run_id": rid})
        self.assertEqual(status, 200, body)
        self.assertIn(rid, self.listed())
        self.assertIn(rid, self.trended())
        self.assertEqual(self.baseline_n(), 3)
        self.assertEqual(self.h.json("POST", "/swagperf/api/benchmark/set", {"run_id": rid})[0], 200)
        run = self.h.run(rid)
        self.assertEqual((run["excluded_by"], run["excluded_at"], run["excluded_reason"]), (None, None, None))

    def test_a_person_in_no_group_may_exclude_restore_and_pin(self):
        """SPEC-PAY-0089/AC-4 the stand-in person belongs to no group, and may do each of these."""
        token = self.h.token(**{"cognito:groups": []})
        rid = self.ids[0]
        self.assertEqual(self.exclude(rid, token=token)[0], 200)
        self.assertEqual(self.h.json("POST", "/swagperf/api/run/restore", {"run_id": rid}, token=token)[0], 200)
        self.assertEqual(self.h.json("POST", "/swagperf/api/benchmark/set", {"run_id": rid}, token=token)[0], 200)

    def test_an_unknown_run(self):
        self.assertEqual(self.exclude(999999)[0], 404)
        self.assertEqual(self.h.json("POST", "/swagperf/api/run/restore", {"run_id": 999999})[0], 404)


if __name__ == "__main__":
    unittest.main()
