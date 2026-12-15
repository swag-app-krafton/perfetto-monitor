"""Recording to the hosted copy (SPEC-PAY-0089): a Perfetto trace, or a Flashlight
audit's results, with the facts only the laptop knows, answered at once and measured
(or, for an audit, summarised) later by measure_queue.

The file waits in the spool, on the task's own disk, named by its SHA-256. It is kept
in the files store only once measured, so a refused Perfetto trace leaves nothing.
The same file recorded again makes no second run: the answer names the first.
"""
import base64, binascii, hashlib, json, os, tempfile

from . import store

FACTS_HEADER = "X-Swagperf-Facts"
KINDS = ("run", "audit")
# The facts a recording may carry. `build` is the app's version; `captured_at`
# when the laptop measured it; `capture` and `size` what it read on the device.
# An audit's `duration_ms` is each measured window, and `failure` the message
# Flashlight ended with when some iterations failed.
FACT_KEYS = {"kind", "app_pkg", "path_kind", "device", "build", "label", "git_sha",
             "captured_at", "capture", "size", "stress", "duration_ms", "failure"}
MAX_BYTES = 1 << 30


class Refused(ValueError):
    """A recording refused before it was queued: the answer is 400 with this reason."""


def facts_from(header):
    """The recording's facts from its header (base64 JSON)."""
    if not header:
        raise Refused(f"{FACTS_HEADER} is required")
    try:
        facts = json.loads(base64.b64decode(header, validate=True))
    except (binascii.Error, ValueError):
        raise Refused(f"{FACTS_HEADER} is not base64 JSON")
    if not isinstance(facts, dict):
        raise Refused(f"{FACTS_HEADER} is not an object")
    facts = {k: v for k, v in facts.items() if k in FACT_KEYS}
    if facts.get("kind") not in KINDS:
        raise Refused(f"kind must be one of {', '.join(KINDS)}")
    if not isinstance(facts.get("app_pkg"), str) or not facts["app_pkg"]:
        raise Refused("app_pkg is required")
    if "stress" in facts:
        if facts["kind"] != "run":
            raise Refused("only a run can be a stress session")
        facts["stress"] = _stress(facts["stress"])
    return facts


def _stress(s):
    """A stress session's facts: which stress run (`key`, the laptop's own), which
    session of how many, and the stress run's settings."""
    def whole(v):
        return isinstance(v, int) and not isinstance(v, bool)
    if not isinstance(s, dict):
        raise Refused("stress must be an object")
    key, seq, of = s.get("key"), s.get("seq"), s.get("of")
    if not isinstance(key, str) or not 0 < len(key) <= 200:
        raise Refused("stress.key is required")
    if not (whole(seq) and whole(of) and 1 <= seq <= of <= 1000):
        raise Refused("stress.seq and stress.of must be whole numbers, 1 <= seq <= of")
    out = {"key": key, "seq": seq, "of": of, "cold": bool(s.get("cold", True)),
           "platform": s.get("platform") if s.get("platform") in ("android", "ios") else "android"}
    if isinstance(s.get("label"), str):
        out["label"] = s["label"]
    if whole(s.get("duration_ms")):
        out["duration_ms"] = s["duration_ms"]
    return out


def spool_path(spool, sha):
    return os.path.join(spool, sha)


def receive(stream, length, spool):
    """Copy `length` bytes of the request body into the spool: the file's SHA-256."""
    if length <= 0:
        raise Refused("the recorded file is empty")
    if length > MAX_BYTES:
        raise Refused(f"the recorded file is over {MAX_BYTES // (1 << 20)} MB")
    os.makedirs(spool, exist_ok=True)
    h = hashlib.sha256()
    fd, tmp = tempfile.mkstemp(dir=spool, prefix=".in-")
    try:
        with os.fdopen(fd, "wb") as fh:
            left = length
            while left:
                chunk = stream.read(min(left, 1 << 20))
                if not chunk:
                    raise Refused("the recorded file ended early")
                h.update(chunk)
                fh.write(chunk)
                left -= len(chunk)
        sha = h.hexdigest()
        os.replace(tmp, spool_path(spool, sha))
        return sha
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _drop(spool, sha):
    try:
        os.remove(spool_path(spool, sha))
    except FileNotFoundError:
        pass


def _audit_iterations(spool, sha):
    """The number of iterations in spooled Flashlight results, refusing results that
    are not Flashlight's or are of an audit that did not finish."""
    from . import flashlight
    try:
        with open(spool_path(spool, sha), "rb") as fh:
            results = json.load(fh)
    except ValueError:
        _drop(spool, sha)
        raise Refused("the recorded file is not Flashlight results (not JSON)")
    if not flashlight.finished(results):
        _drop(spool, sha)
        raise Refused("only a finished Flashlight audit can be recorded: no iteration succeeded")
    return len(results["iterations"])


def record(*, facts, sha, person, spool, db=None):
    """Queue the spooled file `sha`: (HTTP status, answer)."""
    kind = facts["kind"]
    if kind == "audit":
        rid, new = store.queue_audit(content_sha=sha, facts=facts, person=person,
                                     iterations=_audit_iterations(spool, sha), db=db)
    else:
        rid, new = store.queue_run(content_sha=sha, facts=facts, person=person, db=db)
        if new and facts.get("stress"):
            store.stress_link(facts["stress"], rid, app_pkg=facts["app_pkg"], device=facts.get("device"), db=db)
    if new:
        return 202, {"id": rid, "kind": kind, "state": "processing"}
    first = store.recording_state(rid, kind, db=db)
    if first["state"] == "failed":
        # Recorded again after it failed: measure it again, from this copy.
        if kind == "audit":
            store.set_audit_state(rid, "processing", db=db)
        else:
            store.set_run_state(rid, "processing", db=db)
            store.stress_reopen(rid, db=db)
        return 202, {"id": rid, "kind": kind, "state": "processing", "duplicate_of": rid,
                     "excluded": first["excluded"]}
    if first["state"] == "measured":
        _drop(spool, sha)  # its file is already kept; this copy is not needed
    return 200, {"id": rid, "kind": kind, "state": first["state"], "duplicate_of": rid,
                 "excluded": first["excluded"]}


def refusal(metrics, app_pkg):
    """Why a measured Perfetto trace is refused, or None. The same two signs that
    stop a capture on the laptop (jobs.py): the app's own process contributed
    nothing, or the launch was another app's. And an instrumented app's trace
    without step: markers, which the laptop's `analyse` refuses."""
    from .extract import capture_problems
    if not metrics.get("derived") and not metrics.get("steps"):
        return (f"{app_pkg} is marked instrumented in the app catalogue, but no step: markers "
                "were found in this Perfetto trace")
    for p in capture_problems(metrics, requested_pkg=app_pkg):
        if "own process" in p or "never came to the foreground" in p:
            return p
    return None
