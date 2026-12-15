"""The hosted copy answers under /swagperf only, on the ingress's host only, and its
health check reflects its database (SPEC-PAY-0089, seam H)."""
import os, unittest

from tests.support import pg_url
from tests.support.hosted import HostedCopy

DIST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "dist")


class TestPrefix(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        pg_url()
        cls.h = HostedCopy(start_worker=False)

    @classmethod
    def tearDownClass(cls):
        cls.h.close()

    def test_pages_assets_and_api_are_under_the_prefix(self):
        """SPEC-PAY-0089/AC-1 every page, asset and API route is answered under /swagperf."""
        asset = next(f for f in os.listdir(os.path.join(DIST, "assets")) if f.endswith(".js"))
        for path in ("/swagperf/", "/swagperf/overview", f"/swagperf/assets/{asset}", "/swagperf/api/history"):
            status, _, _ = self.h.request("GET", path)
            self.assertEqual(status, 200, path)
        status, headers, body = self.h.request("GET", "/swagperf/overview")
        self.assertIn(b"<html", body.lower())

    def test_nothing_is_answered_outside_the_prefix(self):
        """SPEC-PAY-0089/AC-1 a path outside /swagperf is not answered."""
        for path in ("/", "/overview", "/api/history", "/assets/x.js", "/swagperfx/api/history", "/grafana"):
            status, _, _ = self.h.request("GET", path)
            self.assertEqual(status, 404, path)

    def test_health_answers_without_sign_in_while_the_database_is_reachable(self):
        """SPEC-PAY-0089/AC-2 the health check needs no sign-in and reads the database."""
        status, body = self.h.json("GET", "/swagperf/api/health", signed_in=False)
        self.assertEqual((status, body["ok"]), (200, True))

    def test_health_is_not_200_while_the_database_is_not(self):
        """SPEC-PAY-0089/AC-2 with the database unreachable, the health check fails."""
        from swagperf import store
        good = store.DB
        store.DB = "postgresql://nobody@127.0.0.1:1/none?connect_timeout=2"
        try:
            status, body = self.h.json("GET", "/swagperf/api/health", signed_in=False)
        finally:
            store.DB = good
        self.assertNotEqual(status, 200)
        self.assertFalse(body["ok"])

    def test_another_host_is_refused(self):
        """SPEC-PAY-0089/AC-6 a request addressed to any host but the ingress's is refused."""
        for host in ("evil.example.test", "127.0.0.1:8787", "localhost", "internal.uat.example.test.evil.test"):
            for path in ("/swagperf/api/history", "/swagperf/", "/swagperf/signin", "/swagperf/api/signin-config"):
                status, _, _ = self.h.request("GET", path, host=host)
                self.assertEqual(status, 403, (host, path))

    def test_the_ingress_health_check_answers_on_the_tasks_address(self):
        """SPEC-PAY-0089/AC-2 the ingress checks health at the task's own address (an IP and
        port as Host), so the health check answers whatever the Host; it reveals only
        whether the database is reachable (SPEC-PAY-0089 defect D6)."""
        for host in ("10.20.3.17:8787", "127.0.0.1:8787"):
            status, body = self.h.json("GET", "/swagperf/api/health", host=host, signed_in=False)
            self.assertEqual((status, body["ok"]), (200, True), host)
        status, _, _ = self.h.request("POST", "/swagperf/api/health", host="10.20.3.17:8787", signed_in=False)
        self.assertNotEqual(status, 200)

    def test_a_cross_site_origin_and_a_write_without_its_header_are_refused(self):
        """SPEC-PAY-0089/AC-6 a page of another site cannot write to the hosted copy."""
        status, _, _ = self.h.request("POST", "/swagperf/api/benchmark/clear", {"run_id": 1},
                                      headers={"Origin": "https://evil.example.test"})
        self.assertEqual(status, 403)
        status, _, _ = self.h.request("POST", "/swagperf/api/benchmark/clear", {"run_id": 1},
                                      headers={"X-Swagperf": None})
        self.assertEqual(status, 403)
        status, _, _ = self.h.request("POST", "/swagperf/api/benchmark/clear", {"run_id": 1},
                                      headers={"Origin": "https://internal.uat.example.test"})
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()
