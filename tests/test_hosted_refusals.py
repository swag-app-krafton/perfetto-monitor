"""Refusals and duplicates when recording (SPEC-PAY-0089, seam H)."""
import os, unittest

from tests.support import pg_url
from tests.support.hosted import HostedCopy


def _files_in(folder):
    return [os.path.join(d, f) for d, _, fs in os.walk(folder) for f in fs]


def _trace(seed=1, pkg="com.example.app"):
    from swagperf.synth_android import gen_device_session
    return gen_device_session(seed, pkg=pkg)[0]


class TestRefusals(unittest.TestCase):

    def setUp(self):
        pg_url()
        self.h = HostedCopy()
        self.addCleanup(self.h.close)

    def test_a_trace_that_never_saw_the_app_is_refused_and_nothing_kept(self):
        """SPEC-PAY-0089/AC-9 no slices from the target app: refused with its reason, no run, no file."""
        status, ans = self.h.record(_trace(pkg="com.example.app"), {"kind": "run", "app_pkg": "com.other.app"})
        self.assertEqual(status, 202, ans)
        got = self.h.wait(ans["id"])
        self.assertEqual(got["state"], "refused")
        self.assertIn("com.other.app", got["failure"])
        self.assertIsNone(self.h.run(ans["id"]))
        self.assertEqual(self.h.json("GET", "/swagperf/api/history")[1]["runs"], [])
        self.assertEqual(_files_in(self.h.files), [])
        self.assertEqual(_files_in(self.h.spool), [])

    def test_the_same_trace_twice_is_one_run(self):
        """SPEC-PAY-0089/AC-11 a second recording of the same Perfetto trace names the first."""
        data = _trace()
        status, first = self.h.record(data, {"kind": "run", "app_pkg": "com.example.app"})
        self.assertEqual(status, 202)
        self.h.wait(first["id"])
        status, again = self.h.record(data, {"kind": "run", "app_pkg": "com.example.app"})
        self.assertEqual(status, 200, again)
        self.assertEqual((again["id"], again["duplicate_of"], again["excluded"]),
                         (first["id"], first["id"], False))
        self.assertEqual(len(self.h.json("GET", "/swagperf/api/history")[1]["runs"]), 1)
        self.assertEqual(len(_files_in(self.h.files)), 1)

    def test_a_duplicate_of_an_excluded_run_says_so_and_it_stays_excluded(self):
        """SPEC-PAY-0089/AC-11 the answer says the first run is excluded; it stays excluded."""
        from swagperf import store
        data = _trace(seed=2)
        _, first = self.h.record(data, {"kind": "run", "app_pkg": "com.example.app"})
        self.h.wait(first["id"])
        c = store.connect()
        c.execute("update runs set excluded_by=?, excluded_at=?, excluded_reason=? where id=?",
                  ("tester@example.test", "2026-12-15T10:00:00+00:00", "a test account", first["id"]))
        c.commit(); c.close()
        status, again = self.h.record(data, {"kind": "run", "app_pkg": "com.example.app"})
        self.assertEqual((status, again["duplicate_of"], again["excluded"]), (200, first["id"], True))
        self.assertEqual(store.run_row(first["id"])["excluded_reason"], "a test account")

    def test_an_unknown_recording(self):
        status, _ = self.h.json("GET", "/swagperf/api/record?id=999999")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
