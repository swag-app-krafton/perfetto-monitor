"""The hosted copy in process, for its tests (SPEC-PAY-0089, seam H).

`HostedCopy` starts the real request handler in hosted mode on a spare port, against a
fresh schema of the test Postgres, a temporary folder for recorded files and the
stand-in pool. `request` addresses each call to the internal ingress's host name,
signed in as the stand-in person unless told otherwise.
"""
import base64, http.client, json, tempfile, threading, time
from http.server import ThreadingHTTPServer

from tests.support import PgSchema
from tests.support.idp import StandInPool

HOST = "internal.uat.example.test"


class HostedCopy:
    def __init__(self, *, start_worker=True, **overrides):
        from swagperf import server, settings, store
        self.schema = PgSchema()
        self.pool = StandInPool()
        self.files = tempfile.mkdtemp()
        self.spool = tempfile.mkdtemp()
        overrides.setdefault("allowed_hosts", (HOST,))
        self.config = settings.Hosted(
            store=self.schema.url, files=self.files, spool=self.spool,
            oidc_issuer=self.pool.issuer, oidc_authorize=self.pool.issuer,
            oidc_web_client_id="web-client", oidc_cli_client_id="cli-client",
            oidc_redirect_origin=f"https://{HOST}", session_key=b"k" * 32, **overrides)
        self._old_db = store.DB
        store.DB = self.schema.url
        self.app = server.hosted_app(self.config, start_worker=start_worker)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.app.handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        from swagperf import store
        self.httpd.shutdown()
        self.httpd.server_close()
        self.app.stop()
        self.pool.close()
        store.DB = self._old_db
        self.schema.drop()

    def token(self, **kw):
        return self.pool.token(**kw)

    def request(self, method, path, body=None, *, headers=None, host=HOST, signed_in=True, token=None):
        """(status, headers, body); headers is the message, so get_all("Set-Cookie")
        gives every cookie. Signed in with a fresh ID token by default; JSON
        bodies are encoded, and a write carries the write header."""
        h = {"Host": host}
        if signed_in:
            h["Authorization"] = f"Bearer {token or self.token()}"
        if method not in ("GET", "HEAD"):
            h["X-Swagperf"] = "1"
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        h = {k: v for k, v in h.items() if v is not None}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r.msg, data

    def json(self, method, path, body=None, **kw):
        status, headers, data = self.request(method, path, body, **kw)
        return status, (json.loads(data) if data else None)

    def record(self, data, facts, **kw):
        """Record a file with its facts, as the laptop does: (status, answer)."""
        h = {"X-Swagperf-Facts": base64.b64encode(json.dumps(facts).encode()).decode(),
             "Content-Type": "application/octet-stream", **kw.pop("headers", {})}
        return self.json("POST", "/swagperf/api/record", data, headers=h, **kw)

    def wait(self, rid, *, kind="run", until=("measured", "failed", "refused"), timeout=60):
        """The recording's state once it is one of `until`."""
        end = time.time() + timeout
        while True:
            status, body = self.json("GET", f"/swagperf/api/record?kind={kind}&id={rid}")
            if status == 200 and body["state"] in until:
                return body
            if time.time() > end:
                raise AssertionError(f"recording {rid} still {body} after {timeout}s")
            time.sleep(0.1)

    def run(self, rid):
        """The run as the runs list shows it, or None."""
        status, body = self.json("GET", "/swagperf/api/history")
        assert status == 200, body
        return next((r for r in body["runs"] if r["id"] == rid), None)
