"""Recording a laptop run to the hosted copy (SPEC-PAY-0089).

After a capture, a stress run, a manual session or a Flashlight audit the command line
asks whether to record it; `swagperf record <ref>` and Run details record an earlier
one. A recording sends the Perfetto trace (for a Simulator run, the converted one) or
the audit's results with the facts only the laptop knows, as the signed-in person.
Without a sign-in nothing is sent. The laptop run then keeps the hosted run it became.
"""
import base64, json, os, sys, urllib.error, urllib.request, uuid
from datetime import datetime, timezone

from . import cli_auth, store

PROMPT = ("Record this run to the hosted copy? Only runs from testers' devices and test "
          "accounts are recorded. [y/N] ")


class NotRecorded(Exception):
    """Nothing was sent, and why."""


def _laptop_id():
    """This laptop's own id, so a stress run's key is unique across laptops."""
    cfg = cli_auth._config()
    if not cfg.get("laptop_id"):
        cfg["laptop_id"] = uuid.uuid4().hex
        p = cli_auth.config_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            json.dump(cfg, fh, indent=2)
    return cfg["laptop_id"]


def _send(path, facts, *, kind):
    """POST one file and its facts; the hosted copy's answer."""
    shared = cli_auth.shared_url()
    if not shared:
        raise NotRecorded("no shared address is set (swagperf config set shared-url https://…/swagperf); "
                          "nothing was sent")
    token = cli_auth.id_token()
    if not token:
        raise NotRecorded("not signed in to the hosted copy (swagperf login); nothing was sent")
    if not path or not os.path.isfile(path):
        raise NotRecorded(f"the {kind}'s file is gone ({path}); nothing was sent")
    headers = {"Authorization": f"Bearer {token}", "X-Swagperf": "1",
               "Content-Type": "application/octet-stream",
               "Content-Length": str(os.path.getsize(path)),
               "X-Swagperf-Facts": base64.b64encode(json.dumps(facts).encode()).decode()}
    with open(path, "rb") as fh:
        req = urllib.request.Request(f"{shared}/api/record", data=fh, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                answer = json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                why = json.loads(e.read()).get("error")
            except ValueError:
                why = None
            raise NotRecorded(f"the hosted copy refused it ({e.code}{': ' + why if why else ''})")
        except urllib.error.URLError as e:
            raise NotRecorded(f"could not reach the hosted copy at {shared}: {e.reason}")
    return {**answer, "url": shared}


def _recorded(answer):
    return {"hosted_id": answer["id"], "url": answer["url"],
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "duplicate": "duplicate_of" in answer}


def _run_facts(r):
    meta = json.loads(r.get("meta_json") or "{}")
    facts = {"kind": "run", "app_pkg": r["app_pkg"], "path_kind": r["path_kind"], "device": r["device"],
             "build": r["app_version"], "label": r["label"], "git_sha": r["git_sha"], "captured_at": r["ts"]}
    for k in ("capture", "size"):
        if meta.get(k):
            facts[k] = meta[k]
    return {k: v for k, v in facts.items() if v is not None}


def record_run(run_id, *, stress=None, db=None):
    """Record one laptop run; its answer. The run keeps the hosted id."""
    r = store.run_row(run_id, db=db)
    if not r:
        raise NotRecorded(f"no run {run_id}")
    if not r.get("app_pkg"):
        raise NotRecorded(f"run {run_id} has no app recorded")
    facts = _run_facts(r)
    if stress:
        facts["stress"] = stress
    answer = _send(r["trace_path"], facts, kind="run")
    store.set_run_meta(run_id, "recorded", _recorded(answer), db=db)
    return answer


def record_stress(stress_id, *, db=None):
    """Record each session run of a stress run, as one stress record."""
    t = store.stress_get(stress_id, db=db)
    if not t:
        raise NotRecorded(f"no stress test {stress_id}")
    runs = [s for s in t["sessions"] if s.get("run_id")]
    if not runs:
        raise NotRecorded(f"stress test {stress_id} has no measured sessions")
    key = f"{_laptop_id()}:{stress_id}"
    answers = []
    for i, s in enumerate(runs, 1):
        answers.append(record_run(s["run_id"], db=db, stress={
            "key": key, "seq": i, "of": len(runs), "label": t.get("label"), "cold": bool(t.get("cold")),
            "duration_ms": t.get("duration_ms"), "platform": t.get("platform") or "android"}))
    return answers


def record_audit(audit_id, *, db=None):
    """Record a finished Flashlight audit's results; its answer."""
    a = store.audit_get(audit_id, db=db)
    if not a:
        raise NotRecorded(f"no Flashlight audit A-{audit_id}")
    if a["state"] != "done":
        raise NotRecorded(f"Flashlight audit A-{audit_id} did not finish; only a finished audit is recorded")
    facts = {"kind": "audit", "app_pkg": a["app_pkg"], "device": a["device"], "label": a["label"],
             "duration_ms": a["duration_ms"], "captured_at": a["ts"], "failure": a.get("error")}
    if (a.get("meta") or {}).get("capture"):
        facts["capture"] = a["meta"]["capture"]
    answer = _send(a["results_path"], {k: v for k, v in facts.items() if v is not None}, kind="audit")
    store.audit_set_meta(audit_id, "recorded", _recorded(answer), db=db)
    return answer


def record_ref(ref, *, db=None):
    """Record `ref`: a run id (`12` or `run:12`), `stress:N` or `audit:N`. A list of answers."""
    kind, _, num = str(ref).rpartition(":")
    kind = kind or "run"
    try:
        n = int(num)
    except ValueError:
        raise NotRecorded(f"not a run, stress:N or audit:N: {ref!r}")
    if kind == "run":
        return [record_run(n, db=db)]
    if kind == "stress":
        return record_stress(n, db=db)
    if kind == "audit":
        return [record_audit(n, db=db)]
    raise NotRecorded(f"not a run, stress:N or audit:N: {ref!r}")


def describe(answer):
    what = "Flashlight audit" if answer.get("kind") == "audit" else "run"
    if "duplicate_of" in answer:
        return (f"already recorded as {what} {answer['id']} on {answer['url']}"
                + (" (excluded there)" if answer.get("excluded") else ""))
    return f"recorded as {what} {answer['id']} on {answer['url']} ({answer.get('state')})"


def offer(refs, choice, *, ask=None, interactive=None, out=print):
    """After a command: record `refs` when `choice` is True, never when False, and
    otherwise ask (Enter is no) on a terminal. Returns the answers sent."""
    refs = [r for r in refs if r is not None]
    if not refs or choice is False:
        return []
    if choice is None:
        interactive = sys.stdin.isatty() if interactive is None else interactive
        if not interactive:
            return []
        try:
            if (ask or input)(f"  {PROMPT}").strip().lower() not in ("y", "yes"):
                return []
        except EOFError:
            return []
    sent = []
    for ref in refs:
        try:
            for a in record_ref(ref):
                out(f"  {describe(a)}")
                sent.append(a)
        except NotRecorded as e:
            out(f"  not recorded: {e}")
    return sent
