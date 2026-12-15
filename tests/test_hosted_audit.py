"""A recorded Flashlight audit summarises like the laptop (SPEC-PAY-0089, seam H).

`flashlight/fixtures/results.json` is three real cold starts; the laptop's summary of
it, by `flashlight/summary.js`, is `tests/fixtures/flashlight_summary.json`. The hosted
copy computes its summary with the same code, through `node`.
"""
import json, os, unittest

from tests.support import ROOT, pg_url
from tests.support.hosted import HostedCopy

RESULTS = os.path.join(ROOT, "flashlight", "fixtures", "results.json")
LAPTOP = os.path.join(ROOT, "tests", "fixtures", "flashlight_summary.json")
FACTS = {"kind": "audit", "app_pkg": "com.swag.pay", "device": "V2514", "duration_ms": 10000}


def _results(**change):
    r = json.load(open(RESULTS))
    r.update(change)
    return json.dumps(r).encode()


def _files_in(folder):
    return [f for _, _, fs in os.walk(folder) for f in fs]


class TestHostedAudit(unittest.TestCase):

    def setUp(self):
        pg_url()
        from swagperf import flashlight
        if not flashlight.runner_status()["ready"] and not os.environ.get("CI"):
            raise unittest.SkipTest("Flashlight's packages are not installed: npm ci --prefix flashlight")
        self.h = HostedCopy()
        self.addCleanup(self.h.close)

    def audit(self, aid):
        status, body = self.h.json("GET", f"/swagperf/api/audits?id={aid}")
        self.assertEqual(status, 200, body)
        return body

    def test_a_finished_audit_summarises_like_the_laptop(self):
        """SPEC-PAY-0089/AC-8 the same results give the laptop's summary and score."""
        status, ans = self.h.record(open(RESULTS, "rb").read(), FACTS)
        self.assertEqual(status, 202, ans)
        self.assertEqual((ans["kind"], ans["state"]), ("audit", "processing"))
        got = self.h.wait(ans["id"], kind="audit")
        self.assertEqual(got["state"], "measured", got)
        a = self.audit(ans["id"])
        laptop = json.load(open(LAPTOP))
        self.assertEqual(a["state"], "done")
        self.assertEqual(a["score"], laptop["score"])
        self.assertEqual(a["summary"]["metrics"], laptop["metrics"])
        self.assertEqual(a["summary"]["series"], laptop["series"])
        self.assertEqual((a["iterations"], a["duration_ms"], a["device"]), (3, 10000, "V2514"))
        self.assertEqual(a["recorded_by_email"], "tester@example.test")

    def test_an_audit_that_did_not_finish_is_refused(self):
        """SPEC-PAY-0089/AC-8 an audit with no successful iteration is refused, and nothing kept."""
        r = json.load(open(RESULTS))
        failed = dict(r, status="FAILURE", iterations=[dict(it, status="FAILURE") for it in r["iterations"]])
        status, ans = self.h.record(json.dumps(failed).encode(), FACTS)
        self.assertEqual(status, 400, ans)
        self.assertIn("finish", ans["error"])
        self.assertEqual(self.h.json("GET", "/swagperf/api/audits")[1]["audits"], [])
        self.assertEqual(_files_in(self.h.files) + _files_in(self.h.spool), [])

    def test_results_that_are_not_flashlights_are_refused(self):
        status, ans = self.h.record(b"{not json", FACTS)
        self.assertEqual(status, 400, ans)

    def test_the_same_results_twice_are_one_audit(self):
        """SPEC-PAY-0089/AC-11 a second recording of the same results names the first."""
        data = open(RESULTS, "rb").read()
        _, first = self.h.record(data, FACTS)
        self.h.wait(first["id"], kind="audit")
        status, again = self.h.record(data, FACTS)
        self.assertEqual((status, again["kind"], again["duplicate_of"], again["excluded"]),
                         (200, "audit", first["id"], False))
        self.assertEqual(len(self.h.json("GET", "/swagperf/api/audits")[1]["audits"]), 1)


if __name__ == "__main__":
    unittest.main()
