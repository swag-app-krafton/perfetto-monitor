"""The hosted copy captures nothing (SPEC-PAY-0089, seam H)."""
import unittest

from tests.support import pg_url
from tests.support.hosted import HostedCopy

CAPTURE_GETS = ("/api/device", "/api/device?platform=ios", "/api/manual/status", "/api/manual/live",
                "/api/jobs", "/api/jobs/1", "/api/tokens")
CAPTURE_POSTS = ("/api/capture/start", "/api/stress/start", "/api/manual/start", "/api/manual/stop",
                 "/api/manual/abort", "/api/audit/start")


class TestNoCapture(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        pg_url()
        cls.h = HostedCopy(start_worker=False)

    @classmethod
    def tearDownClass(cls):
        cls.h.close()

    def test_every_capture_route_answers_404(self):
        """SPEC-PAY-0089/AC-5 device, capture, stress, manual-session, Flashlight audit and job routes answer 404."""
        for path in CAPTURE_GETS:
            status, _, _ = self.h.request("GET", "/swagperf" + path)
            self.assertEqual(status, 404, path)
        for path in CAPTURE_POSTS:
            status, _, _ = self.h.request("POST", "/swagperf" + path, {"pkg": "com.swag.pay"})
            self.assertEqual(status, 404, path)

    def test_the_pages_are_told_the_mode(self):
        """SPEC-PAY-0089/AC-5 /api/mode tells the pages to show no capture control."""
        status, body = self.h.json("GET", "/swagperf/api/mode")
        self.assertEqual((status, body["mode"], body["capture"]), (200, "hosted", False))

    def test_reading_still_works(self):
        """SPEC-PAY-0089/AC-5 what is not capture is still served."""
        for path in ("/api/history", "/api/stress", "/api/audits"):
            status, _, _ = self.h.request("GET", "/swagperf" + path)
            self.assertEqual(status, 200, path)



class TestTheEntryPoint(unittest.TestCase):
    """`swagperf dashboard` starts the hosted copy when SWAGPERF_MODE is hosted."""

    def test_hosted_mode_serves_the_hosted_copy_and_opens_no_browser(self):
        import os
        from unittest import mock
        from swagperf import cli, server
        with mock.patch.dict(os.environ, {"SWAGPERF_MODE": "hosted"}), \
                mock.patch.object(server, "serve_hosted") as hosted, \
                mock.patch.object(server, "serve", side_effect=AssertionError("laptop server")), \
                mock.patch("webbrowser.open", side_effect=AssertionError("browser")):
            self.assertEqual(cli.main(["dashboard", "-p", "8787"]), 0)
        hosted.assert_called_once_with(8787)

    def test_laptop_mode_is_unchanged(self):
        import os
        from unittest import mock
        from swagperf import cli, server
        env = {k: v for k, v in os.environ.items() if k != "SWAGPERF_MODE"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(server, "serve") as laptop, \
                mock.patch.object(server, "serve_hosted", side_effect=AssertionError("hosted")):
            cli.main(["dashboard", "--no-open", "-p", "8788"])
        laptop.assert_called_once_with(8788)


if __name__ == "__main__":
    unittest.main()
