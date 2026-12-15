"""Local dashboard server: static page + JSON history API."""
import json, os, tempfile, threading, time
from http.server import HTTPServer, ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlencode, urlparse, parse_qs
from . import auth, runmeta, store
from .budgets import STEP_BUDGETS_MS, GLOBAL_BUDGETS, RISK_MAP, startup_target

WEB = os.path.join(os.path.dirname(__file__), "..", "web")
DIST = os.path.join(WEB, "dist")  # the built dashboard; see frontend/README.md

# Who may talk to this server (T-001). It binds to loopback, but any web page
# open in the user's browser can still reach it: a cross-site POST with a
# text/plain body needs no CORS preflight, and a DNS-rebinding page arrives
# under its own host name. So, after Killcam's rules (KillcamServer.kt): the
# Host must be a loopback name, a browser's Origin (when it sends one) must be
# a loopback page, and every write must carry a header that no cross-site form
# can send and no cross-site fetch can send without a preflight, which this
# server never approves (it sends no CORS headers and has no do_OPTIONS).
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
WRITE_HEADER = "X-Swagperf"


def _host_name(value):
    """The host part of a Host header or URL authority, lower-cased, without
    its port: '127.0.0.1:8787' -> '127.0.0.1', '[::1]:5173' -> '[::1]'.
    None when it is missing or malformed."""
    v = (value or "").strip().lower()
    if not v:
        return None
    if v.startswith("["):
        end = v.find("]")
        rest = v[end + 1:] if end > 0 else None
        if rest is None or (rest and not (rest.startswith(":") and rest[1:].isdigit())):
            return None
        return v[:end + 1]
    name, sep, port = v.partition(":")
    if sep and not port.isdigit():
        return None
    return name


def access_error(method, headers):
    """Why a request must be refused, or None to serve it. Any port is fine:
    `perfetto_init -p`, the Vite dev server and the run skill's driver all use
    their own."""
    if _host_name(headers.get("Host")) not in LOOPBACK_HOSTS:
        return "host_not_allowed"
    origin = headers.get("Origin")
    if origin is not None:
        # "null" (a sandboxed frame, a file:// page) parses to no scheme.
        o = urlparse(origin.strip().lower())
        if o.scheme != "http" or _host_name(o.netloc) not in LOOPBACK_HOSTS:
            return "origin_not_allowed"
    if method not in ("GET", "HEAD") and headers.get(WRITE_HEADER) != "1":
        return "missing_x_swagperf_header"
    return None


def _ios_device_payload():
    """The booted simulator and its apps, for the iOS lane's Capture page.
    Flashlight and manual sessions do not exist on iOS yet, so their fields
    say so rather than being left for the page to guess."""
    from . import capture_ios as cap, catalogue
    sims = cap.simulators()
    info = cap.device_info()
    base = {"platform": "ios", "simulators": sims,
            "profilers": {"flashlight_runner": {"ready": False,
                                                "reason": "Flashlight audits are Android-only."},
                          "other_profilers": cap.other_profilers(),
                          "perfetto_recording": False}}
    if not info:
        return {"connected": False, **base}
    installed = set(cap.installed_packages(info["udid"]))
    rows = []
    for a in catalogue.load():
        if a["platform"] != "ios":
            continue
        row = {**a, "installed": a["pkg"] in installed, "in_catalogue": True}
        if row["installed"]:
            try:
                # Release or Debug decides whether a capture is allowed at all.
                row["build"] = cap.parse_app_bundle(cap.app_path(info["udid"], a["pkg"]))
            except RuntimeError:
                pass
        rows.append(row)
    for pkg in sorted(installed - {r["pkg"] for r in rows}):
        rows.append({"pkg": pkg, "name": pkg, "role": "competitor", "platform": "ios",
                     "instrumented": False, "verified": True, "installed": True,
                     "in_catalogue": False})
    rows.sort(key=lambda a: (not a["installed"], a["role"] != "own",
                             not a.get("in_catalogue", True), a["name"].lower()))
    return {"connected": True, **info, **base, "packages": rows,
            "health": cap.host_state(), "host": cap.host_info(),
            "devices": cap.devices()}


def _device_payload(platform="android"):
    """Device status merged with the catalogue, for the Capture tab's picker."""
    if platform == "ios":
        return _ios_device_payload()
    from . import capture as cap, catalogue
    info = cap.device_info()
    if not info:
        return {"connected": False, "platform": "android"}
    installed = set(cap.installed_packages())
    # The names the phone shows (F-031): an app nobody catalogued reads
    # "PhonePe", not its package id, here and, through the catalogue, on
    # every run of it. Names in the catalogue win.
    labels = cap.app_labels(sorted(installed))
    catalogue.adopt_names(labels)
    known = [a for a in catalogue.load() if a["platform"] == "android"]
    seen = {a["pkg"] for a in known}
    rows = [{**a, "installed": a["pkg"] in installed} for a in known]
    for pkg in sorted(installed - seen):
        rows.append({"pkg": pkg, "name": labels.get(pkg, pkg), "role": "competitor",
                    "instrumented": False, "verified": True, "installed": True,
                    "in_catalogue": False})
    for r in rows:
        r.setdefault("in_catalogue", True)
    # Installed first, then own > catalogued competitor/reference > anything
    # else on the device, so the apps this tool actually knows about surface
    # above the long tail of unrelated installed packages.
    rows.sort(key=lambda a: (not a["installed"], a["role"] != "own",
                             not a.get("in_catalogue", True),
                             a["role"] != "competitor", a["name"].lower()))
    from . import flashlight
    serial = info.get("serial")
    return {"connected": True, "platform": "android", **info, "packages": rows,
            "health": cap.device_health(serial),
            "devices": cap.devices(),
            # One profiler at a time per device: the pages use these to say
            # why a run can't start instead of letting it fail.
            "profilers": {"flashlight_runner": flashlight.runner_status(),
                          "other_profilers": cap.other_profilers(serial),
                          "perfetto_recording": cap.manual_status(serial).get("recording", False)}}


def _payload(limit=100, *, excluded=False):
    from . import catalogue
    runs = store.history(limit, excluded=excluded)
    # The verdict is the newest verdict row; an AI summary (F-023) is its own
    # kind and never replaces it. Only the summary's metadata travels here, so
    # /api/history doesn't grow with every summary: the body is /api/summary.
    verdicts, summaries = store.latest_analyses("verdict"), store.latest_analyses("summary")
    an = {}
    for rid, r in verdicts.items():
        try:
            an[rid] = json.loads(r["json"])
        except Exception:
            pass
    out = []
    for r in runs:
        d = dict(r)
        for k in ("breaches_json", "violations_json", "frames_json", "memory_json", "stability_json"):
            try:
                d[k.replace("_json", "")] = json.loads(d.pop(k) or "null")
            except Exception:
                d[k.replace("_json", "")] = None
        d["steps"] = [{**s, "children": json.loads(s.pop("children_json") or "[]")}
                      for s in d["steps"]]
        d["analysis"] = an.get(r["id"])
        v = verdicts.get(r["id"])
        d["analysis_meta"] = {"model": v["model"], "created": v["created"]} if v else None
        sm = summaries.get(r["id"])
        if sm:
            try:
                headline = (json.loads(sm["json"] or "{}") or {}).get("headline")
            except ValueError:
                headline = None
            d["summary"] = {"model": sm["model"], "created": sm["created"], "headline": headline,
                            "stale": bool(v and v["id"] > sm["id"])}
        else:
            d["summary"] = None
        # Resolve this run's own startup budget from the catalogue rather than
        # letting the client assume Swag Pay's global budget applies to every
        # app. A derived (competitor) run only gets a budget if one was
        # explicitly entered for that package; otherwise it is None, and the
        # dashboard must not draw a budget line or colour a breach for it.
        d["platform"] = d.get("platform") or "android"
        d["simulator"] = bool(d.get("simulator"))
        app = catalogue.get(d.get("app_pkg"), d["platform"]) if d.get("app_pkg") else None
        d["app_name"] = (app or {}).get("name") or d.get("app_pkg")
        d["app_role"] = (app or {}).get("role")
        d["meta"] = runmeta.merge(d, json.loads(d.pop("meta_json", None) or "{}"), (app or {}).get("name"))
        # One rule for a run's startup target (budgets.startup_target): none on
        # a simulator (its numbers are the Mac's), none for a derived run of our
        # own app (B-010), and on iOS only what the catalogue states. When there
        # is none, the reason goes to the page, which shows it in its place.
        d["ttid_budget_ms"], d["ttid_target_reason"] = startup_target(
            app, d["platform"], derived=bool(d.get("derived")), simulator=d["simulator"])
        if d["ttid_budget_ms"] is None and d["breaches"]:
            # A run recorded before the rule changed can still carry a startup
            # breach it no longer has a target for. Drop it here, where the
            # dashboard, triage and the Copilot all read breaches.
            d["breaches"] = [b for b in d["breaches"]
                             if b.get("metric") != "time_to_first_camera_frame_ms"]
        out.append(d)
    from .budgets import (CRITICAL_PATH_FIRST_RUN, CRITICAL_PATH_RETURNING, DEFERRED_STEPS,
                          STEP_DESCRIPTIONS, STEP_RUNTIME)
    return {"runs": out, "step_budgets": STEP_BUDGETS_MS,
            # The instrumented app's stated startup architecture: which steps a
            # user waits through on each path, and which work must wait for the
            # first frame. Published so the UI does not keep its own copy.
            "startup_model": {"critical_path": {"returning_user": CRITICAL_PATH_RETURNING,
                                                "first_run": CRITICAL_PATH_FIRST_RUN},
                              "deferred_steps": DEFERRED_STEPS,
                              "step_runtime": STEP_RUNTIME,
                              # What each step covers, in plain words, shown
                              # wherever the dashboard names a step.
                              "step_descriptions": STEP_DESCRIPTIONS},
            "global_budgets": GLOBAL_BUDGETS, "risk_map": RISK_MAP,
            "benchmarks": store.benchmarks(),
            "metric_direction": store.METRIC_DIRECTION,
            "signed_metrics": sorted(store.SIGNED_METRICS)}


# ----------------------------------------------------------- live marker view

# The dashboard polls while a manual session records. Each poll reads only the
# bytes written since the last one (see live.py), so its cost no longer grows
# with the session. The short TTL just stops several open tabs from each
# triggering their own adb read within the same couple of seconds.
_LIVE_TTL_S = 2.0
_live_cache = {"at": 0.0, "value": None}
_live_lock = threading.Lock()
_live = None
_live_mode = {"incremental": True}


def _live_trace():
    global _live
    if _live is None:
        from .capture import manual_read_from
        from .live import LiveTrace
        from .screens import marker_rows
        _live = LiveTrace(manual_read_from, marker_rows)
    return _live


def _live_reset():
    """Forget the previous session's position and markers."""
    with _live_lock:
        if _live is not None:
            _live.reset()
        _live_mode["incremental"] = True   # each new session tries the fast path again
        _live_cache["value"] = None


def _live_markers():
    """Markers seen so far in the in-progress manual session.

    Best-effort by design: the session keeps recording whatever happens here,
    so a failed read degrades to the last good answer with a note rather than
    disturbing the capture.
    """
    from .capture import manual_remote_size, manual_snapshot, manual_status
    from .screens import live_markers, summarise_markers

    st = manual_status()
    if not st.get("recording"):
        return {"recording": False, "events": [], "counts": {}}

    now = time.time()
    with _live_lock:
        c = _live_cache["value"]
        if c and (now - _live_cache["at"]) < _LIVE_TTL_S:
            return {**c, "cached": True}
        lt = _live_trace()
        try:
            t0 = time.time()
            if _live_mode["incremental"]:
                try:
                    size = manual_remote_size()
                    # A file smaller than what was already read is a new session.
                    if size is not None and size < lt.offset:
                        lt.reset()
                    rows = lt.poll()
                    out = {"recording": True, **summarise_markers(rows),
                           "read_mb": round(lt.offset / 1e6, 1),
                           "remote_mb": round(size / 1e6, 1) if size is not None else None}
                except (ValueError, RuntimeError):
                    # The phone's tail/head, or exec-out, did not hand back the
                    # bytes asked for (misaligned or failed). Rather than a blank
                    # feed, fall back to copying the whole file for the rest of
                    # this session: slower, but known to work.
                    _live_mode["incremental"] = False
                    lt.reset()
            if not _live_mode["incremental"]:
                tmp = os.path.join(tempfile.gettempdir(), "swagperf_live.pftrace")
                manual_snapshot(tmp)
                out = {"recording": True, **live_markers(tmp), "mode": "full-copy fallback"}
            out["poll_s"] = round(time.time() - t0, 2)
        except Exception as e:
            prev = _live_cache["value"] or {"recording": True, "events": [], "counts": {}}
            out = {**prev, "note": f"markers unavailable this poll: {e}"}
        _live_cache["at"] = time.time()
        _live_cache["value"] = out
        return out


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=os.path.abspath(WEB), **kw)

    def send_response(self, code, *a):
        # The dashboard is edited and reloaded constantly, and this is a local
        # single-user server, so caching buys nothing and costs real confusion:
        # SimpleHTTPRequestHandler sends Last-Modified and answers a browser's
        # If-Modified-Since with 304, which silently served a stale index.html
        # long after its CSS had changed -- the red titles were in the file but
        # never on the page. Dropping the request's If-Modified-Since (below)
        # stops the 304, and this no-store header stops the browser reusing a
        # response it already holds, so an edit is one ordinary reload away.
        super().send_response(code, *a)
        self.send_header("Cache-Control", "no-store, must-revalidate")

    def translate_path(self, path):
        """Map a URL to a file: the built app, or the token-usage page.

        The React app (web/dist, built from frontend/) owns every client route,
        so any path that is not a real file falls back to its index.html --
        /overview, /steps/... are routes, not files. A missing *asset* (a name
        with an extension) still 404s rather than silently getting HTML.
        """
        p = urlparse(path).path
        if p == "/tokens.html":
            return super().translate_path(path)
        dist = os.path.abspath(DIST)
        cand = os.path.normpath(os.path.join(dist, p.lstrip("/")))
        # `..` in a raw request path must never reach a file outside the build
        # (a browser normalises it away; curl --path-as-is does not).
        if cand != dist and not cand.startswith(dist + os.sep):
            return os.path.join(dist, ".not-found")
        if os.path.isfile(cand):
            return cand
        if "." not in os.path.basename(p):
            return os.path.join(dist, "index.html")
        return cand

    def send_head(self):
        # Static files only reach here, so this is where the conditional-GET
        # negotiation happens: drop the browser's validators so the base class
        # cannot answer 304 from a file it thinks is unchanged.
        for h in ("If-Modified-Since", "If-None-Match"):
            if h in self.headers:
                del self.headers[h]
        return super().send_head()

    def _refused(self):
        """Answer 403 and return True when access_error() refuses the request.
        Called first in every do_*, before a request body is read."""
        err = access_error(self.command, self.headers)
        if not err:
            return False
        if self.command == "HEAD":
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self._json({"error": err}, 403)
        return True

    def do_HEAD(self):
        if self._refused():
            return
        super().do_HEAD()

    def _text(self, text, code=200):
        body = text.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # The page went away before a slow answer (a live poll, a trace
            # extraction) was ready -- a tab switch or a closed window. Normal,
            # and not worth a traceback in the server log every time.
            pass

    def _sse_start(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

    def _sse(self, kind, data):
        """One server-sent event. Returns False once the client has gone (Stop
        in the panel aborts the request), so the producer can stop early."""
        try:
            self.wfile.write(f"event: {kind}\ndata: {json.dumps(data)}\n\n".encode())
            self.wfile.flush()
            return True
        except (BrokenPipeError, ConnectionResetError):
            return False

    def do_GET(self):
        if self._refused():
            return
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/api/mode":
            # The laptop copy captures; the hosted copy answers this itself (HostedH).
            return self._json({"mode": "laptop", "capture": True, "summaries": True})
        if u.path.startswith("/api/history"):
            return self._json(_payload(excluded=q.get("excluded", [""])[0] == "1"))
        if u.path == "/api/trend":
            # F-026: every run of one app, path and platform, not the newest 100.
            from . import trend
            return self._json(trend.trend(q.get("app", [""])[0], q.get("path", [""])[0],
                                          q.get("platform", ["android"])[0] or "android"))
        if u.path == "/api/sizes":
            # App size: every reading of one app on one phone, newest first.
            from . import appsize
            app = q.get("app", [""])[0]
            if not app:
                return self._json({"error": "app is required"}, 400)
            return self._json(appsize.history(app, q.get("device", [None])[0] or None))
        if u.path == "/api/size":
            from . import appsize
            try:
                sid = int(q.get("id", [""])[0])
            except ValueError:
                return self._json({"error": "id is required"}, 400)
            d = appsize.detail(sid)
            return self._json(d) if d else self._json({"error": f"no size reading {sid}"}, 404)
        if u.path == "/api/summary":
            # The body of a run's AI summary; /api/history carries only its
            # metadata, so it doesn't grow with every summary.
            from . import jobs
            try:
                rid = int(q.get("run", [""])[0])
            except ValueError:
                return self._json({"error": "run is required"}, 400)
            return self._json({"run_id": rid, "summary": store.summary_of(rid),
                               "generating": jobs.summarising(rid)})
        if u.path.startswith("/api/compare"):
            try:
                run = int(q.get("run", [""])[0])
                base = int(q.get("base", [""])[0])
            except (ValueError, IndexError):
                return self._json({"error": "run and base query params are required"}, 400)
            try:
                return self._json(store.compare(run, base))
            except ValueError as e:
                return self._json({"error": str(e)}, 404)
        if u.path.startswith("/api/tokens"):
            from . import tokens as _tokens
            try:
                return self._json(_tokens.payload(os.getcwd()))
            except Exception as e:
                return self._json({"error": str(e), "sessions": []}, 500)
        if u.path.startswith("/api/device"):
            platform = q.get("platform", ["android"])[0]
            if platform not in ("android", "ios"):
                return self._json({"error": "platform must be android or ios"}, 400)
            return self._json(_device_payload(platform))
        if u.path.startswith("/api/manual/status"):
            from .capture import manual_status
            return self._json(manual_status())
        if u.path.startswith("/api/manual/live"):
            return self._json(_live_markers())
        if u.path.startswith("/api/screens"):
            from .screens import extract_screens
            import os as _os
            rid = q.get("run", [None])[0]
            if not rid:
                return self._json({"error": "run query param is required"}, 400)
            c = store.connect()
            row = c.execute("select trace_path, app_pkg from runs where id=?",
                            (rid,)).fetchone()
            c.close()
            if not row or not row["trace_path"]:
                return self._json({"error": "no trace recorded for that run"}, 404)
            if not _os.path.exists(row["trace_path"]):
                return self._json({"error": f"trace file is gone: {row['trace_path']}"}, 404)
            try:
                return self._json(extract_screens(row["trace_path"]))
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if u.path == "/api/stability":
            # A run's hangs, JS errors and crash state, its error stacks
            # resolved against the build's source map (found now, so a map
            # added after the run still applies).
            try:
                rid = int(q.get("run", [""])[0])
            except (ValueError, IndexError):
                return self._json({"error": "run query param is required"}, 400)
            run = store.run_row(rid)
            if not run:
                return self._json({"error": f"no run {rid}"}, 404)
            from . import sourcemaps
            st = json.loads(run.get("stability_json") or "null")
            if st is None:
                return self._json({"run_id": rid, "stability": None})
            meta = runmeta.merge(run, json.loads(run.get("meta_json") or "{}"))
            path = sourcemaps.map_for_run(run, meta)
            return self._json({"run_id": rid, "stability": sourcemaps.resolve(st, path)})
        if u.path == "/api/run/meta":
            try:
                rid = int(q.get("id", [""])[0])
            except ValueError:
                return self._json({"error": "id is required"}, 400)
            return self._run_meta(rid)
        if u.path == "/api/copilot/threads":
            tid = q.get("id", [None])[0]
            if tid:
                t = store.copilot_thread(int(tid))
                return self._json(t) if t else self._json({"error": "unknown thread"}, 404)
            return self._json({"threads": store.copilot_threads()})
        if u.path == "/api/copilot/pins":
            rid = q.get("run", [None])[0]
            return self._json({"pins": store.copilot_pins(int(rid) if rid else None)})
        if u.path.startswith("/api/audits"):
            from . import catalogue, flashlight, threads

            def named(a):
                app = catalogue.get(a["app_pkg"]) or {}
                return {**a, "app_name": app.get("name") or a["app_pkg"], "app_role": app.get("role"),
                        "summary": threads.describe_summary(a.get("summary"))}
            aid = q.get("id", [None])[0]
            if aid:
                try:
                    a = store.audit_get(int(aid))
                except ValueError:
                    return self._json({"error": "id must be a number"}, 400)
                return self._json(named(a)) if a else self._json({"error": "unknown audit"}, 404)
            return self._json({"audits": [named(a) for a in store.audit_list(q.get("app", [None])[0])],
                               "runner": flashlight.runner_status()})
        if u.path.startswith("/api/stress"):
            sid = q.get("id", [None])[0]
            if sid:
                st = store.stress_get(int(sid))
                return self._json(st) if st else self._json({"error": "unknown stress test"}, 404)
            return self._json({"stress_tests": store.stress_list()})
        if u.path.startswith("/api/jobs"):
            from . import jobs
            jid = q.get("id", [None])[0]
            if jid:
                job = jobs.get(jid)
                return self._json(job) if job else self._json({"error": "unknown job"}, 404)
            return self._json({"jobs": jobs.recent()})
        if not os.path.isfile(os.path.join(DIST, "index.html")):
            return self._text("The dashboard is not built. Run `npm install && npm run build` in frontend/.", 503)
        return super().do_GET()

    def do_POST(self):
        # Refused before the body is read: see access_error().
        if self._refused():
            return
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "invalid JSON body"}, 400)
        # There is no login: the server binds to loopback, and access_error()
        # refuses other sites' pages. Do not expose it on a routable interface.
        if u.path == "/api/copilot/ask":
            return self._copilot_ask(payload)
        if u.path == "/api/copilot/pin":
            try:
                return self._json({"ok": True, "pin": store.copilot_pin(int(payload["message_id"]))})
            except (KeyError, ValueError, TypeError) as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/copilot/unpin":
            try:
                return self._json({"ok": bool(store.copilot_unpin(int(payload["id"])))})
            except (KeyError, ValueError, TypeError) as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/copilot/feedback":
            try:
                n = store.copilot_feedback(int(payload["message_id"]), payload.get("value"))
            except (KeyError, ValueError, TypeError) as e:
                return self._json({"error": str(e)}, 400)
            return self._json({"ok": bool(n)})
        if u.path == "/api/benchmark/set":
            try:
                res = store.set_benchmark(int(payload["run_id"]), note=payload.get("note"))
            except (KeyError, ValueError, TypeError) as e:
                return self._json({"error": str(e)}, 400)
            return self._json({"ok": True, "benchmark": res})
        if u.path == "/api/benchmark/clear":
            k = store.clear_benchmark(run_id=payload.get("run_id"),
                                      path_kind=payload.get("path_kind"),
                                      device=payload.get("device"),
                                      app_pkg=payload.get("app_pkg"),
                                      platform=payload.get("platform") or "android")
            return self._json({"ok": True, "cleared": k})
        if u.path in ("/api/manual/start", "/api/audit/start") and payload.get("platform") == "ios":
            return self._json({"error": "Manual sessions and Flashlight audits are not "
                                        "available on iOS yet."}, 409)
        if u.path == "/api/manual/start":
            from .capture import manual_start
            from . import jobs
            # Between two audit iterations Flashlight's profiler is briefly not
            # running, so the device-side check alone could miss an audit.
            if jobs.busy():
                return self._json({"error": "A capture or Flashlight audit is using the device. "
                                            "Wait for it to finish."}, 409)
            try:
                _live_reset()
                r = manual_start(pkg=(payload.get("pkg") or "com.swag.pay").strip(),
                                 cold=bool(payload.get("cold")))
            except RuntimeError as e:
                return self._json({"error": str(e)}, 409)
            return self._json({"ok": True, **r})
        if u.path == "/api/manual/stop":
            from . import jobs
            try:
                jid = jobs.start_manual_stop(label=payload.get("label"),
                                             app_pkg=payload.get("pkg"),
                                             ai_summary=bool(payload.get("ai_summary")))
            except RuntimeError as e:
                return self._json({"error": str(e)}, 409)
            return self._json({"ok": True, "job_id": jid})
        if u.path == "/api/manual/abort":
            from .capture import manual_abort
            return self._json({"ok": True, "discarded": manual_abort()})
        if u.path == "/api/stress/start":
            from . import jobs
            try:
                jid = jobs.start_stress(
                    payload.get("pkg", "").strip(),
                    sessions=payload.get("sessions", 5),
                    cold=payload.get("cold", True),
                    duration_ms=payload.get("duration_ms", 8000),
                    label=payload.get("label"),
                    ai_summary=bool(payload.get("ai_summary")),
                    device=payload.get("device") or None,
                    platform=payload.get("platform") or "android")
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            return self._json({"ok": True, "job_id": jid})
        if u.path == "/api/audit/start":
            from . import jobs
            try:
                jid = jobs.start_audit(
                    payload.get("pkg", "").strip(),
                    iterations=payload.get("iterations", 5),
                    duration_ms=payload.get("duration_ms", 10000),
                    label=payload.get("label"))
            except (ValueError, TypeError) as e:
                return self._json({"error": str(e)}, 400)
            return self._json({"ok": True, "job_id": jid})
        if u.path == "/api/capture/start":
            from . import jobs
            try:
                jid = jobs.start_capture(
                    payload.get("pkg", "").strip(),
                    cold=payload.get("cold", True),
                    duration_ms=payload.get("duration_ms", 10000),
                    label=payload.get("label"),
                    ai_summary=bool(payload.get("ai_summary")),
                    device=payload.get("device") or None,
                    platform=payload.get("platform") or "android")
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            return self._json({"ok": True, "job_id": jid})
        if u.path.startswith("/api/record/"):
            # SPEC-PAY-0089: Run details records an earlier run to the hosted copy.
            return self._record_to_hosted(u.path[len("/api/record/"):])
        if u.path == "/api/summary/generate":
            # F-023: an AI summary of a recorded run, as a background job. It
            # never changes the run's verdict.
            from . import jobs
            try:
                rid = int(payload["run_id"])
            except (KeyError, TypeError, ValueError):
                return self._json({"error": "run_id is required"}, 400)
            if not store.run_exists(rid):
                return self._json({"error": f"no run #{rid}"}, 404)
            try:
                jid = jobs.start_summary([rid])
            except RuntimeError as e:
                return self._json({"error": str(e)}, 409)
            return self._json({"ok": True, "job_id": jid})
        return self._json({"error": "unknown endpoint"}, 404)

    def _record_to_hosted(self, ref):
        from . import recorder
        try:
            answers = recorder.record_ref(ref)
        except recorder.NotRecorded as e:
            return self._json({"error": "not_recorded", "message": str(e)}, 409)
        return self._json({"ok": True, "recorded": answers, "lines": [recorder.describe(a) for a in answers]})

    def _run_meta(self, rid):
        """A run's merged metadata. The first time a run is looked at, what its
        trace records (device build, SoC, kernel, Perfetto, the app's version
        code) is read once and kept, so runs captured before capture-time
        metadata existed still show their device."""
        run = store.run_row(rid)
        if not run:
            return self._json({"error": f"no run {rid}"}, 404)
        raw = json.loads(run.get("meta_json") or "{}")
        path = run.get("trace_path")
        if "from_trace" not in raw and path and os.path.exists(path):
            from .extract import trace_metadata
            try:
                raw = store.set_run_meta(rid, "from_trace", trace_metadata(path, run.get("app_pkg")))
            except Exception as e:  # a trace the processor cannot open: say so, once
                raw = store.set_run_meta(rid, "from_trace", {"error": str(e)[:300]})
        from . import catalogue
        app = catalogue.get(run.get("app_pkg"), run.get("platform") or "android") \
            if run.get("app_pkg") else None
        return self._json({"run_id": rid, "meta": runmeta.merge(run, raw, (app or {}).get("name"))})

    def _copilot_ask(self, payload):
        """Stream a Copilot answer as server-sent events.

        The question and the finished answer are saved to the thread, so it
        reopens as it was. A client that stops mid-stream simply stops
        receiving: nothing half-finished is saved as an answer.
        """
        from . import copilot
        from .screens import extract_screens
        text = (payload.get("text") or "").strip()
        if not text:
            return self._json({"error": "empty question"}, 400)
        tid = payload.get("thread_id") or store.copilot_thread_new(text)
        store.copilot_message_add(tid, "user", {"text": text, "context": payload.get("context") or []})
        self._sse_start()
        self._sse("thread", {"id": tid})
        blocks, final = [], {}
        alive = [True]

        def emit(kind, data):
            if not alive[0]:
                return
            if kind == "block":
                blocks.append(data)
            elif kind in ("done", "error"):
                final.update({"kind": kind, **data})
            alive[0] = self._sse(kind, data)

        services = {"stress_tests": lambda: [store.stress_get(t["id"]) for t in store.stress_list()],
                    "compare": store.compare, "extract_screens": extract_screens,
                    "trace_path": lambda r: r["trace_path"]}
        copilot.answer(text, history=_payload(), scope=payload.get("scope") or {},
                       chips=payload.get("context") or [], deep=bool(payload.get("deep")),
                       emit=emit, services=services)
        if alive[0] and final:
            mid = store.copilot_message_add(tid, "assistant", {"blocks": blocks, "result": final})
            self._sse("saved", {"message_id": mid})

    def log_message(self, *a):
        pass


# ------------------------------------------------------------- the hosted copy
# SPEC-PAY-0089: the same handler, served on the internal ingress under one prefix.
# The ingress admits the VPN alone; here, a request must be addressed to the
# ingress's host name, a browser's Origin must be that host over https, and a
# write carries the write header, as on the laptop. The prefix is taken off before
# the laptop's routes see the path, so every route is the laptop's own.

def hosted_access_error(method, headers, allowed_hosts):
    """Why the hosted copy must refuse a request, or None to serve it."""
    if _host_name(headers.get("Host")) not in allowed_hosts:
        return "host_not_allowed"
    origin = headers.get("Origin")
    if origin is not None:
        o = urlparse(origin.strip().lower())
        if o.scheme != "https" or _host_name(o.netloc) not in allowed_hosts:
            return "origin_not_allowed"
    if method not in ("GET", "HEAD") and headers.get(WRITE_HEADER) != "1":
        return "missing_x_swagperf_header"
    return None


class HostedH(H):
    """The handler in hosted mode. `app` (a HostedApp) is set on a subclass."""
    app = None

    def _refused(self):
        return False  # the hosted gate (_gate) has already run

    def _error(self, code, err):
        """An error answer: JSON, or headers alone for HEAD. Returns True."""
        if self.command == "HEAD":
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self._json({"error": err}, code)
        return True

    def _gate(self):
        """Answer and return True when the request is refused, outside the prefix,
        or the health check. Otherwise strip the prefix and return False."""
        cfg = self.app.config
        u = urlparse(self.path)
        base = cfg.base_path
        # The ingress checks health at the task's own address, so its Host is an IP
        # and port, never the ingress's name: the health check alone answers before
        # the host rule. It says only whether the database is reachable.
        if self.command == "GET" and u.path == base + "/api/health":
            self._health()
            return True
        err = hosted_access_error(self.command, self.headers, cfg.allowed_hosts)
        if err:
            return self._error(403, err)
        if u.path != base and not u.path.startswith(base + "/"):
            return self._error(404, "not_found")
        rest = u.path[len(base):] or "/"
        self.path = rest + (f"?{u.query}" if u.query else "")
        if rest == "/api/signin-config" and self.command == "GET":
            # Open: what `swagperf login` needs to start a sign-in. The command
            # line's client is public (PKCE, no secret), so nothing here is secret.
            return self._json({"authorize": cfg.authorize_base, "client_id": cfg.oidc_cli_client_id,
                               "issuer": cfg.oidc_issuer}) or True
        if rest in ("/signin", "/signin/callback", "/signout") and self.command == "GET":
            getattr(self, "_" + rest.strip("/").replace("/", "_"))(parse_qs(u.query))
            return True
        self.person = self._signed_in()
        if self.person is None:
            if rest.startswith("/api/"):
                return self._error(401, "sign_in_required")
            return self._redirect(f"{base}/signin?" + urlencode({"next": self.path}))
        if self._is_capture(rest):
            return self._error(404, "not_found")
        if self.command == "POST" and rest in self._MODEL_POST:
            # Model summaries are off in the hosted copy: answered here, before any
            # code that would read a model key or reach a model runs.
            return self._error(403, "summaries_off")
        if rest == "/api/mode":
            return self._json({"mode": "hosted", "capture": False, "summaries": False}) or True
        if rest == "/api/me":
            return self._json(self.person) or True
        return False

    # --- sign-in (SPEC-PAY-0089 behaviour 3)

    def _cookie(self, name):
        from http.cookies import SimpleCookie
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie") or "")
        except Exception:
            return None
        return jar[name].value if name in jar else None

    def _set_cookie(self, name, value, max_age):
        self.send_header("Set-Cookie", f"{name}={value}; Path={self.app.config.base_path}; Max-Age={max_age}; "
                                       "HttpOnly; Secure; SameSite=Lax")

    def _redirect(self, location, cookies=()):
        self.send_response(302)
        self.send_header("Location", location)
        for name, value, max_age in cookies:
            self._set_cookie(name, value, max_age)
        self.send_header("Content-Length", "0")
        self.end_headers()
        return True

    def _signed_in(self):
        """The signed-in person, from a Bearer ID token or the session cookie; else None."""
        cfg = self.app.config
        h = self.headers.get("Authorization") or ""
        if h.startswith("Bearer "):
            try:
                return auth.person(self.app.verifier.claims(h[7:].strip()))
            except auth.SignInError:
                return None
        s = auth.unsign(cfg.session_key, self._cookie(auth.SESSION_COOKIE))
        return {k: s.get(k) for k in ("sub", "email", "name")} if s else None

    def _callback_uri(self):
        cfg = self.app.config
        return f"{cfg.oidc_redirect_origin}{cfg.base_path}/signin/callback"

    def _signin(self, q):
        cfg = self.app.config
        nxt = (q.get("next") or ["/"])[0]
        if not nxt.startswith("/") or nxt.startswith("//"):
            nxt = "/"
        verifier, challenge = auth.pkce()
        state = auth.secrets.token_urlsafe(16)
        flow = auth.sign(cfg.session_key, {"state": state, "verifier": verifier, "next": nxt}, auth.FLOW_SECONDS)
        go = f"{cfg.authorize_base}/oauth2/authorize?" + urlencode({
            "response_type": "code", "client_id": cfg.oidc_web_client_id, "redirect_uri": self._callback_uri(),
            "scope": "openid email profile", "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256"})
        self._redirect(go, [(auth.FLOW_COOKIE, flow, auth.FLOW_SECONDS)])

    def _signin_callback(self, q):
        cfg = self.app.config
        flow = auth.unsign(cfg.session_key, self._cookie(auth.FLOW_COOKIE))
        if not flow or flow.get("state") != (q.get("state") or [None])[0] or not q.get("code"):
            return self._error(400, "sign_in_state_mismatch")
        from urllib.request import Request, urlopen
        form = urlencode({"grant_type": "authorization_code", "client_id": cfg.oidc_web_client_id,
                          "code": q["code"][0], "redirect_uri": self._callback_uri(),
                          "code_verifier": flow["verifier"]}).encode()
        try:
            with urlopen(Request(f"{cfg.authorize_base}/oauth2/token", data=form,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"}), timeout=15) as r:
                tokens = json.loads(r.read())
            who = auth.person(self.app.verifier.claims(tokens["id_token"]))
        except Exception:
            return self._error(401, "sign_in_failed")
        session = auth.sign(cfg.session_key, who, auth.SESSION_SECONDS)
        self._redirect(f"{cfg.base_path}{flow['next']}",
                       [(auth.SESSION_COOKIE, session, auth.SESSION_SECONDS), (auth.FLOW_COOKIE, "", 0)])

    def _signout(self, q):
        cfg = self.app.config
        leave = f"{cfg.authorize_base}/logout?" + urlencode({
            "client_id": cfg.oidc_web_client_id, "logout_uri": f"{cfg.oidc_redirect_origin}{cfg.base_path}/signin"})
        self._redirect(leave, [(auth.SESSION_COOKIE, "", 0)])

    # --- no capture in the hosted copy (SPEC-PAY-0089 behaviour 5)

    _CAPTURE_GET = ("/api/device", "/api/manual/", "/api/jobs", "/api/tokens")
    _MODEL_POST = ("/api/summary/generate", "/api/copilot/ask")
    _CAPTURE_POST = ("/api/capture/start", "/api/stress/start", "/api/manual/start", "/api/manual/stop",
                     "/api/manual/abort", "/api/audit/start")

    def _is_capture(self, path):
        if self.command == "POST":
            # /api/record/<ref> is the laptop's way to record to a hosted copy.
            return path in self._CAPTURE_POST or path.startswith("/api/record/")
        return path.startswith(self._CAPTURE_GET)

    def _health(self):
        """200 while the database answers; the ingress's health check."""
        try:
            c = store.connect()
            c.execute("select 1").fetchone()
            c.close()
        except Exception:
            return self._json({"ok": False}, 503)
        self._json({"ok": True})

    def do_HEAD(self):
        if self._gate():
            return
        super().do_HEAD()

    def do_GET(self):
        if self._gate():
            return
        u = urlparse(self.path)
        if u.path == "/api/record":
            return self._recording(parse_qs(u.query))
        super().do_GET()

    def do_POST(self):
        if self._gate():
            return
        path = urlparse(self.path).path
        if path == "/api/record":
            return self._record()
        if path in ("/api/run/exclude", "/api/run/restore"):
            return self._exclude_or_restore(path)
        super().do_POST()

    def _exclude_or_restore(self, path):
        """Exclude a run (a reason is required) or restore it (SPEC-PAY-0089 behaviour 17)."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(n) or b"{}")
            rid = int(payload["run_id"])
        except (ValueError, KeyError, TypeError):
            return self._error(400, "run_id is required")
        p = self.person or {}
        try:
            if path.endswith("/exclude"):
                by = f"{p.get('name')} <{p.get('email')}>" if p.get("name") != p.get("email") else p.get("email")
                store.exclude_run(rid, by=by, reason=payload.get("reason"))
            else:
                store.restore_run(rid)
        except LookupError:
            return self._error(404, "not_found")
        except store.PinnedRun as e:
            return self._error(409, str(e))
        except ValueError as e:
            return self._error(400, str(e))
        return self._json({"ok": True, "run": store.recording_state(rid)})

    # --- recording (SPEC-PAY-0089 behaviours 9-16)

    def _record(self):
        """A Perfetto trace and its facts: answered at once, measured by the queue."""
        from . import ingest
        app = self.app
        try:
            facts = ingest.facts_from(self.headers.get(ingest.FACTS_HEADER))
            length = int(self.headers.get("Content-Length") or 0)
            sha = ingest.receive(self.rfile, length, app.config.spool)
        except ValueError as e:  # ingest.Refused, or a Content-Length that is not a number
            self.close_connection = True  # the body may be unread
            return self._error(400, str(e))
        try:
            code, answer = ingest.record(facts=facts, sha=sha, person=self.person, spool=app.config.spool)
        except ingest.Refused as e:  # an audit that did not finish
            return self._error(400, str(e))
        app.queue.wake()
        return self._json(answer, code)

    def _recording(self, q):
        """A recording's state, polled by the laptop: processing, measured, failed or refused."""
        try:
            rid = int(q.get("id", [""])[0])
        except ValueError:
            return self._error(400, "id is required")
        kind = q.get("kind", ["run"])[0]
        if kind not in ("run", "audit"):
            return self._error(400, "kind must be run or audit")
        state = store.recording_state(rid, kind)
        return self._json(state) if state else self._error(404, "not_found")


class HostedApp:
    """The hosted copy's state: its settings and its request handler."""

    def __init__(self, config, *, start_worker=True):
        from . import blobs, measurement
        from .measure_queue import MeasureQueue
        if not config.spool:
            config.spool = os.path.join(tempfile.gettempdir(), "swagperf-spool")
        self.config = config
        self.verifier = auth.Verifier(config.oidc_issuer, config.client_ids)
        self.files = blobs.open_files(config.files)
        self.version = measurement.version()
        self.queue = MeasureQueue(files=self.files, spool=config.spool, version=self.version,
                                  workers=config.measure_workers)
        self.handler = type("HostedHandler", (HostedH,), {"app": self})
        # A release with other measuring code re-measures what is stored, through
        # the queue, so old and new runs compare like for like.
        runs, audits = store.requeue_other_versions(self.version)
        if runs or audits:
            print(f"  measurement version {self.version}: measuring {runs} run(s) and "
                  f"{audits} Flashlight audit(s) again")
        if start_worker:
            self.queue.start()

    def stop(self):
        self.queue.stop()


def hosted_app(config, *, start_worker=True):
    return HostedApp(config, start_worker=start_worker)


def serve_hosted(port=8787):
    """The hosted copy: its settings from the environment, on every interface (it
    runs in a private subnet, behind the internal ingress)."""
    from . import settings
    cfg = settings.load()
    store.DB = cfg.store
    app = hosted_app(cfg)
    print(f"  swagperf hosted copy -> :{port}{cfg.base_path}")
    ThreadingHTTPServer(("0.0.0.0", port), app.handler).serve_forever()


def serve(port=8787):
    print(f"  swagperf dashboard -> http://127.0.0.1:{port}   (ctrl-c to stop)")
    # Jobs live in this process, so nothing can still be running at startup.
    store.audit_mark_interrupted()
    stale = store.stress_mark_interrupted()
    if stale:
        print(f"  marked {stale} stress test(s) left running by a previous server as interrupted")
    # Threading server: a capture job can run for tens of seconds, and the
    # dashboard must keep polling /api/jobs and serving the page while it does.
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
