"""The measuring queue (SPEC-PAY-0089, seam H): one run at a time by default, in arrival
order, a failure kept with its reason, and a restart that finds the queue again."""
import os, shutil, threading, time, unittest

from tests.support import pg_url
from tests.support.hosted import HostedCopy

APP = "com.example.app"


def _trace(seed):
    from swagperf.synth_android import gen_device_session
    return gen_device_session(seed, pkg=APP)[0]


class TestQueue(unittest.TestCase):

    def setUp(self):
        pg_url()
        self.h = HostedCopy(start_worker=False)
        self.addCleanup(self.h.close)

    def record(self, data):
        status, ans = self.h.record(data, {"kind": "run", "app_pkg": APP})
        self.assertEqual(status, 202, ans)
        return ans["id"]

    def state(self, rid):
        return self.h.json("GET", f"/swagperf/api/record?id={rid}")[1]["state"]

    def test_one_at_a_time_in_arrival_order(self):
        """SPEC-PAY-0089/AC-12 with one worker, a run waits processing until the one before is done."""
        q = self.h.app.queue
        self.assertEqual(q.workers, 1)
        spans, real = [], q.measure

        def timed(rid):
            start = time.monotonic()
            real(rid)
            spans.append((rid, start, time.monotonic()))
        q.measure = timed
        ids = [self.record(_trace(seed)) for seed in (1, 2, 3)]
        q.start()
        for rid in ids:
            self.assertEqual(self.h.wait(rid)["state"], "measured")
        self.assertEqual([rid for rid, _, _ in spans], ids)
        for (_, _, end), (_, start, _) in zip(spans, spans[1:]):
            self.assertLessEqual(end, start)

    def test_a_run_waits_while_the_one_before_is_measured(self):
        """SPEC-PAY-0089/AC-12 the second run stays processing while the first is measured."""
        q = self.h.app.queue
        first, second = self.record(_trace(1)), self.record(_trace(2))
        seen, real = {}, q.measure

        def watching(rid):
            if rid == first:
                seen["second"] = self.state(second)
            real(rid)
        q.measure = watching
        self.assertTrue(q.run_once())
        self.assertEqual((self.state(first), seen["second"], self.state(second)),
                         ("measured", "processing", "processing"))
        q.drain()
        self.assertEqual(self.state(second), "measured")

    def test_a_failure_keeps_its_reason(self):
        """SPEC-PAY-0089/AC-12 a run that fails shows failed with its reason."""
        rid = self.record(b"not a perfetto trace " * 64)
        self.h.app.queue.drain()
        got = self.h.wait(rid)
        self.assertEqual(got["state"], "failed")
        self.assertIn("corrupt", got["failure"])
        run = self.h.run(rid)
        self.assertEqual((run["state"], run["failure"]), ("failed", got["failure"]))

    def test_recording_a_failed_run_again_measures_it_again(self):
        """SPEC-PAY-0089/AC-11 a failed run recorded again is the same run, measured again."""
        data = _trace(4)
        rid = self.record(data)
        self.h.app.queue.measure = lambda r: __import__("swagperf.store").store.set_run_state(r, "failed", "boom")
        self.h.app.queue.drain()
        self.assertEqual(self.state(rid), "failed")
        del self.h.app.queue.measure
        status, again = self.h.record(data, {"kind": "run", "app_pkg": APP})
        self.assertEqual((status, again["id"], again["state"]), (202, rid, "processing"))
        self.h.app.queue.drain()
        self.assertEqual(self.state(rid), "measured")

    def test_a_restart_finds_the_queue_again(self):
        """The queue is the processing runs in the database, so a restart measures them."""
        from swagperf import server
        rid = self.record(_trace(5))
        self.h.app.stop()
        again = server.hosted_app(self.h.config, start_worker=False)
        again.queue.drain()
        self.assertEqual(self.state(rid), "measured")

    def test_a_restart_that_lost_the_file_says_so(self):
        """A run whose file was lost in a restart fails, asking to be recorded again."""
        from swagperf import server
        rid = self.record(_trace(6))
        shutil.rmtree(self.h.spool)
        os.makedirs(self.h.spool)
        again = server.hosted_app(self.h.config, start_worker=False)
        again.queue.drain()
        got = self.h.wait(rid)
        self.assertEqual(got["state"], "failed")
        self.assertIn("record it again", got["failure"])

    def test_workers_come_from_the_settings(self):
        from swagperf import settings
        self.assertEqual(settings.load({"SWAGPERF_MEASURE_WORKERS": "3"}).measure_workers, 3)
        self.assertEqual(settings.load({}).measure_workers, 1)


if __name__ == "__main__":
    unittest.main()
