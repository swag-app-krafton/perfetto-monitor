"""One storage suite, run on both stores (SPEC-PAY-0089/AC-15).

The laptop keeps SQLite and the hosted copy keeps Postgres, with the same schema. Every
test here runs once on each, so any store function that behaves differently on one of
them fails here. The Postgres half needs `SWAGPERF_TEST_PG_URL` (see tests/support).
"""
import os, sqlite3, tempfile, unittest

from tests.support import PgSchema
from swagperf import db as storedb, store


def _metrics(dur, *, platform="android", simulator=False, app="com.swag.pay", path_kind="cold"):
    return {"path_kind": path_kind, "platform": platform, "simulator": simulator,
            "app_pkg": app, "derived": True,
            "startup": {"time_to_first_camera_frame_ms": dur},
            "frames": {"slow_pct": 1.5, "janky_pct": 0.5, "thermal_drift_pct": -2.0},
            "memory": {"rss": {"peak_mb": 300.25, "growth_mb": 12.5}},
            "breaches": [], "ordering_violations": [],
            "steps": [{"step": "step:x", "dur_ms": dur, "start_ms": 0.0, "budget_ms": None,
                       "over_budget": False, "children": []}]}


class StoreContract:
    """The behaviour both stores share. A subclass sets `self.db` in setUp."""

    def record(self, dur, **kw):
        device = kw.pop("device", "dev")
        return store.record(_metrics(dur, **kw), device=device, label=f"r{dur}", db=self.db)

    def test_a_recorded_run_reads_back_whole(self):
        """SPEC-PAY-0089/AC-15 a run's columns, its JSON and its steps read back alike."""
        rid = self.record(123.5)
        row = store.run_row(rid, db=self.db)
        self.assertEqual((row["label"], row["device"], row["path_kind"], row["app_pkg"]),
                         ("r123.5", "dev", "cold", "com.swag.pay"))
        self.assertEqual((row["ttff_ms"], row["peak_rss_mb"], row["thermal_drift_pct"]),
                         (123.5, 300.25, -2.0))
        self.assertEqual((row["platform"], row["simulator"], row["derived"]), ("android", 0, 1))
        self.assertEqual([r["id"] for r in store.history(db=self.db)], [rid])
        self.assertTrue(store.run_exists(rid, db=self.db))
        self.assertEqual(store.run_metrics(rid, db=self.db)["steps"][0]["dur_ms"], 123.5)

    def test_ids_rise_and_each_insert_returns_its_own(self):
        """SPEC-PAY-0089/AC-15 each insert hands back the id it made."""
        a, b = self.record(100.0), self.record(101.0)
        self.assertGreater(b, a)
        self.assertEqual(store.run_row(b, db=self.db)["ttff_ms"], 101.0)

    def test_baselines_and_regressions_never_mix_platforms(self):
        """SPEC-PAY-0089/AC-15 baselines filter by platform and simulator on both stores."""
        for _ in range(6):
            self.record(100.0)
            self.record(800.0, platform="ios", simulator=True)
        b = store.baseline("step:x", app_pkg="com.swag.pay", platform="android", simulator=False, db=self.db)
        self.assertEqual((b["median_ms"], b["stdev_ms"]), (100.0, 0.0))
        rid = self.record(810.0, platform="ios", simulator=True)
        self.assertEqual(store.regressions(rid, db=self.db), [])
        slow = self.record(400.0)
        self.assertTrue(store.regressions(slow, db=self.db))

    def test_benchmarks_pin_replace_and_clear(self):
        """SPEC-PAY-0089/AC-15 pinning twice in one scope replaces the pin."""
        a, b = self.record(100.0), self.record(110.0)
        store.set_benchmark(a, note="first", db=self.db)
        store.set_benchmark(b, note="second", db=self.db)
        got = store.get_benchmark(path_kind="cold", device="dev", app_pkg="com.swag.pay", db=self.db)
        self.assertEqual((got["run_id"], got["note"]), (b, "second"))
        self.assertEqual(len(store.benchmarks(db=self.db)), 1)
        self.assertEqual(store.clear_benchmark(run_id=b, db=self.db), 1)
        self.assertIsNone(store.get_benchmark(path_kind="cold", device="dev", app_pkg="com.swag.pay", db=self.db))
        sim = self.record(800.0, platform="ios", simulator=True)
        with self.assertRaises(ValueError):
            store.set_benchmark(sim, db=self.db)

    def test_compare_two_runs(self):
        """SPEC-PAY-0089/AC-15 compare reads both runs and their steps."""
        a, b = self.record(100.0), self.record(150.0)
        d = store.compare(b, a, db=self.db)
        self.assertTrue(d["comparable"])

    def test_analyses_keep_the_verdict_apart_from_a_summary(self):
        """SPEC-PAY-0089/AC-15 the newest verdict is read per kind."""
        rid = self.record(100.0)
        store.add_analysis(rid, {"verdict": "pass"}, db=self.db)
        store.add_analysis(rid, {"verdict": "warn", "_model": "m"}, kind="summary", db=self.db)
        self.assertEqual(store.latest_analyses(db=self.db)[rid]["verdict"], "pass")
        self.assertEqual(store.summary_of(rid, db=self.db)["_model"], "m")

    def test_a_stress_test_groups_its_sessions(self):
        """SPEC-PAY-0089/AC-15 a stress test's sessions and stats."""
        sid = store.stress_create(app_pkg="com.swag.pay", device="dev", sessions=2, db=self.db)
        for seq, dur in ((1, 100.0), (2, 120.0)):
            store.stress_session_done(sid, seq, run_id=self.record(dur), ttid_ms=dur, db=self.db)
        store.stress_finish(sid, db=self.db)
        t = store.stress_get(sid, db=self.db)
        self.assertEqual(t["state"], "done")
        self.assertEqual([s["ttid_ms"] for s in t["sessions"]], [100.0, 120.0])
        self.assertEqual([x["id"] for x in store.stress_list(db=self.db)], [sid])

    def test_app_sizes_and_their_probes(self):
        """SPEC-PAY-0089/AC-15 a size reading, found by content and by probe; a probe re-pointed."""
        kw = dict(platform="android", app_pkg="com.swag.pay", device=None, version_name="1.0",
                  version_code=1, install_bytes=1000, js_bytes=200, js_hermes=1,
                  hbc_source_hash="h", detail={"apks": []})
        a = store.size_insert(content_sha="a", **kw, db=self.db)
        b = store.size_insert(content_sha="b", **kw, db=self.db)
        self.assertEqual(store.size_by_content("android", "com.swag.pay", None, "a", db=self.db)["id"], a)
        store.size_add_probe("p", a, db=self.db)
        store.size_add_probe("p", b, db=self.db)
        self.assertEqual(store.size_by_probe("p", db=self.db)["id"], b)
        self.assertEqual(len(store.app_sizes("com.swag.pay", db=self.db)), 2)

    def test_a_flashlight_audit_opens_and_closes(self):
        """SPEC-PAY-0089/AC-15 an audit's row, finished with its summary."""
        aid = store.audit_create(app_pkg="com.swag.pay", device="dev", iterations=3,
                                 duration_ms=10000, db=self.db)
        store.audit_finish(aid, results_path="r.json",
                           summary={"score": 81.5, "cpu_pct": 30.0, "ram_mb": 250.0, "fps": 58.0},
                           db=self.db)
        a = store.audit_get(aid, db=self.db)
        self.assertEqual((a["state"], a["score"]), ("done", 81.5))
        self.assertEqual([x["id"] for x in store.audit_list(db=self.db)], [aid])

    def test_copilot_threads_messages_and_pins(self):
        """SPEC-PAY-0089/AC-15 a thread, its messages and a pin."""
        rid = self.record(100.0)
        tid = store.copilot_thread_new("why slow?", db=self.db)
        mid = store.copilot_message_add(tid, "assistant",
                                        {"blocks": [], "run_id": rid, "title": "t", "severity": "warn"},
                                        db=self.db)
        self.assertEqual(len(store.copilot_thread(tid, db=self.db)["messages"]), 1)
        self.assertEqual(len(store.copilot_threads(db=self.db)), 1)
        store.copilot_feedback(mid, "up", db=self.db)

    def test_an_earlier_schema_is_brought_up_to_date(self):
        """SPEC-PAY-0089/AC-15 connecting adds every column added since the first release."""
        self.make_old_runs_table()
        c = store.connect(self.db)
        have = storedb.columns(c, "runs")
        row = c.execute("select platform, simulator from runs").fetchone()
        c.close()
        self.assertTrue({"app_pkg", "platform", "simulator", "meta_json", "crash_count"} <= have)
        self.assertEqual((row["platform"], row["simulator"]), ("android", 0))

    def test_runs_and_audits_carry_the_recording_columns(self):
        """SPEC-PAY-0089/AC-15 both stores carry who recorded a run, its state and its exclusion."""
        self.make_old_runs_table()
        c = store.connect(self.db)
        runs, audits = storedb.columns(c, "runs"), storedb.columns(c, "flashlight_audits")
        old = c.execute("select state from runs").fetchone()
        c.close()
        self.assertTrue(set(store.RECORDING_COLUMNS) <= runs, set(store.RECORDING_COLUMNS) - runs)
        self.assertTrue(set(store.RECORDING_COLUMNS) - {"failure"} <= audits)
        # A run measured before this change is measured.
        self.assertEqual(old["state"], "measured")

    def test_a_laptop_run_is_measured_and_unrecorded(self):
        """SPEC-PAY-0089/AC-15 a run stored on the laptop is measured, with no recorder."""
        row = store.run_row(self.record(100.0), db=self.db)
        self.assertEqual(row["state"], "measured")
        self.assertIsNone(row["recorded_by_email"])
        self.assertIsNone(row["excluded_at"])


class TestSQLiteStore(StoreContract, unittest.TestCase):

    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "history.db")

    def make_old_runs_table(self):
        c = sqlite3.connect(self.db)
        c.executescript("""create table runs (id integer primary key autoincrement, ts text not null,
            label text, device text, path_kind text, ttff_ms real);
            insert into runs (ts, path_kind) values ('2026-01-01', 'cold');""")
        c.commit(); c.close()


class TestPostgresStore(StoreContract, unittest.TestCase):

    def setUp(self):
        self.schema = PgSchema()
        self.addCleanup(self.schema.drop)
        self.db = self.schema.url

    def make_old_runs_table(self):
        import psycopg
        with psycopg.connect(self.db, autocommit=True) as c:
            c.execute("""create table runs (id integer generated by default as identity primary key,
                ts text not null, label text, device text, path_kind text, ttff_ms double precision)""")
            c.execute("insert into runs (ts, path_kind) values ('2026-01-01', 'cold')")


if __name__ == "__main__":
    unittest.main()
