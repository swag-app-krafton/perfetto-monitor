"""The hosted copy's measuring queue (SPEC-PAY-0089).

The queue is the runs and Flashlight audits whose state is processing, in the order
they were recorded, so it lives in the database and a restart finds it again. Each
worker takes the oldest one no other worker holds. A run is measured with the
laptop's own code: `extract_any`, the refusal checks, then the rules verdict
(`analyst.heuristic`), never a model's. An audit is summarised by the laptop's
summary.js. One task runs the hosted copy, so the claim is kept in this process.
"""
import os, threading

from . import ingest, store


class MeasureQueue:
    def __init__(self, *, files, spool, version, workers=1, db=None):
        self.files, self.spool, self.version = files, spool, version
        self.workers, self.db = max(1, int(workers)), db
        self._lock = threading.Lock()
        self._held = set()
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._threads = []

    # --- running

    def start(self):
        for i in range(self.workers):
            t = threading.Thread(target=self._loop, name=f"measure-{i}", daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self, timeout=30):
        self._stopping.set()
        self._wake.set()
        for t in self._threads:
            t.join(timeout)
        self._threads = []

    def wake(self):
        self._wake.set()

    def drain(self):
        """Measure every waiting run in this thread (tests, and a one-off command)."""
        while self.run_once():
            pass

    def run_once(self):
        """Measure the oldest waiting recording no one holds. False when there is none."""
        item = self._claim()
        if item is None:
            return False
        kind, rid = item
        try:
            (self.measure_audit if kind == "audit" else self.measure)(rid)
        finally:
            with self._lock:
                self._held.discard(item)
        return True

    def _loop(self):
        while not self._stopping.is_set():
            try:
                worked = self.run_once()
            except Exception:
                worked = False  # a store outage: try again after the wait
            if not worked:
                self._wake.wait(5)
                self._wake.clear()

    def _claim(self):
        with self._lock:
            for item in store.waiting(db=self.db):
                if item not in self._held:
                    self._held.add(item)
                    return item
        return None

    # --- measuring one run

    LOST = "its file was lost before it was measured (the hosted copy restarted); record it again"

    def _with_file(self, sha, work, fail):
        """Run work(path, spooled) on the recording's file: the spooled copy, else the
        kept one. A failure is passed to fail(reason). The spooled copy goes after."""
        spooled = ingest.spool_path(self.spool, sha)
        fetched = None
        try:
            if os.path.exists(spooled):
                path = spooled
            else:
                try:
                    path = fetched = self.files.fetch(sha)
                except FileNotFoundError:
                    return fail(self.LOST)
            work(path, path == spooled)
        except Exception as e:
            fail(f"{type(e).__name__}: {e}")
        finally:
            for p in (fetched, spooled):
                if p and os.path.exists(p):
                    os.remove(p)

    def measure(self, rid):
        row = store.run_row(rid, db=self.db)
        if not row or row["state"] != "processing":
            return
        self._with_file(row["content_sha"],
                        lambda path, spooled: self._measure_file(rid, row, path, spooled=spooled),
                        lambda reason: self._failed(rid, reason))

    def _failed(self, rid, reason):
        store.set_run_state(rid, "failed", reason, db=self.db)
        store.stress_settle(rid, state="error", error=reason, db=self.db)

    def measure_audit(self, aid):
        a = store.audit_get(aid, db=self.db)
        if not a or a["state"] != "processing":
            return

        def work(path, spooled):
            from . import flashlight
            summary = flashlight.summarise(path, (a.get("meta") or {}).get("failure"))
            if spooled:
                self.files.put_file(path)
            store.set_measurement_version("flashlight_audits", aid, self.version, db=self.db)
            store.audit_finish(aid, state="done", error=summary.get("failure"), summary=summary, db=self.db)

        self._with_file(a["content_sha"], work,
                        lambda reason: store.set_audit_state(aid, "error", reason, db=self.db))

    def _measure_file(self, rid, row, path, *, spooled):
        from . import analyst
        from .extract import extract_any
        m = extract_any(path, app_pkg=row["app_pkg"], path_kind=row["path_kind"])
        reason = ingest.refusal(m, row["app_pkg"])
        if reason and spooled:
            store.stress_settle(rid, state="error", error=reason, refused=True, db=self.db)
            store.refuse_run(rid, reason, db=self.db)
            return
        if reason:
            raise RuntimeError(reason)
        if spooled:
            self.files.put_file(path)
        store.write_measurement(rid, m, version=self.version, db=self.db)
        # The laptop's rules verdict (cli._analyse_run with use_llm=False).
        res = analyst.heuristic(m, store.regressions(rid, db=self.db))
        store.add_analysis(rid, res, kind="verdict", db=self.db)
        store.set_run_state(rid, "measured", db=self.db)
        store.stress_settle(rid, state="done", ttid_ms=m["startup"]["time_to_first_camera_frame_ms"],
                            db=self.db)
