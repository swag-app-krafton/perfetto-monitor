"""A stress run recorded: its session runs, and the stress record that groups them
(SPEC-PAY-0089, seam H; the hosted half of AC-17)."""
import unittest

from tests.support import pg_url
from tests.support.hosted import HostedCopy

APP = "com.example.app"


def _trace(seed, pkg=APP):
    from swagperf.synth_android import gen_device_session
    return gen_device_session(seed, pkg=pkg)[0]


def _facts(seq, of=3, key="laptop-stress-17", app=APP):
    return {"kind": "run", "app_pkg": app, "device": "pixel", "label": "nightly",
            "stress": {"key": key, "seq": seq, "of": of, "label": "nightly", "cold": True,
                       "duration_ms": 8000}}


class TestHostedStress(unittest.TestCase):

    def setUp(self):
        pg_url()
        self.h = HostedCopy(start_worker=False)
        self.addCleanup(self.h.close)

    def stress(self):
        status, body = self.h.json("GET", "/swagperf/api/stress")
        self.assertEqual(status, 200, body)
        self.assertEqual(len(body["stress_tests"]), 1, body)
        status, one = self.h.json("GET", f"/swagperf/api/stress?id={body['stress_tests'][0]['id']}")
        self.assertEqual(status, 200, one)
        return one

    def test_n_sessions_make_one_stress_record_of_n_runs(self):
        """SPEC-PAY-0089/AC-17 a stress run's N sessions recorded are one stress record of N measured runs."""
        ids = []
        for seq in (1, 2, 3):
            status, ans = self.h.record(_trace(seq), _facts(seq))
            self.assertEqual(status, 202, ans)
            ids.append(ans["id"])
        st = self.stress()
        self.assertEqual((st["state"], st["sessions_requested"], st["app_pkg"], st["label"]),
                         ("running", 3, APP, "nightly"))
        self.h.app.queue.drain()
        st = self.stress()
        self.assertEqual(st["state"], "done")
        self.assertEqual([(s["seq"], s["run_id"], s["state"]) for s in st["sessions"]],
                         [(1, ids[0], "done"), (2, ids[1], "done"), (3, ids[2], "done")])
        self.assertEqual(st["completed"], 3)
        self.assertEqual([self.h.run(i)["state"] for i in ids], ["measured"] * 3)

    def test_a_refused_session_is_a_failed_session(self):
        """SPEC-PAY-0089/AC-17 a session the hosted copy refuses counts as failed; the rest stand."""
        self.h.record(_trace(1), _facts(1, of=2))
        self.h.record(_trace(2, pkg="com.other.app"), _facts(2, of=2))
        self.h.app.queue.drain()
        st = self.stress()
        self.assertEqual(st["state"], "done")
        self.assertEqual([s["state"] for s in st["sessions"]], ["done", "error"])
        self.assertIsNone(st["sessions"][1]["run_id"])
        self.assertIn("com.example.app", st["sessions"][1]["error"])

    def test_every_session_refused_fails_the_stress_record(self):
        self.h.record(_trace(1, pkg="com.other.app"), _facts(1, of=1))
        self.h.app.queue.drain()
        self.assertEqual(self.stress()["state"], "error")

    def test_stress_facts_are_checked(self):
        for stress in ({"seq": 1, "of": 2}, {"key": "k", "seq": 3, "of": 2}, {"key": "k", "seq": 0, "of": 2},
                       {"key": "k", "seq": "1", "of": 2}, "k"):
            status, ans = self.h.record(_trace(1), dict(_facts(1), stress=stress))
            self.assertEqual(status, 400, (stress, ans))


if __name__ == "__main__":
    unittest.main()
