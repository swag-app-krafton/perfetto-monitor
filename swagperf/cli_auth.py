"""The laptop's sign-in to the hosted copy (SPEC-PAY-0089): `swagperf login`, `logout`
and the shared address.

`login` opens the browser at the user pool's sign-in, with PKCE and a callback on this
machine's loopback (http://localhost:8790/callback, the address registered for the
command line's client). The tokens go to the operating system's keychain through
`keyring`, under the shared address, and never to a file. The config file holds only
the shared address and this laptop's own id.
"""
import base64, json, os, secrets, threading, time, urllib.error, urllib.parse, urllib.request, uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import auth

SERVICE = "swagperf"
CALLBACK_PORT = 8790
_LOOPBACK = ("127.0.0.1", "localhost", "::1", "[::1]")


class SignInFailed(Exception):
    pass


# --- the shared address

def config_path():
    return os.environ.get("SWAGPERF_CONFIG") or os.path.join(
        os.path.expanduser("~"), ".config", "swagperf", "config.json")


def _config():
    try:
        with open(config_path()) as fh:
            return json.load(fh)
    except (FileNotFoundError, ValueError):
        return {}


def check_shared_url(url):
    """The hosted copy's address, checked: https, or http on this machine (tests)."""
    u = urllib.parse.urlparse((url or "").strip())
    if u.scheme not in ("https", "http") or not u.hostname:
        raise ValueError(f"not an address: {url!r}")
    if u.scheme == "http" and u.hostname not in _LOOPBACK:
        raise ValueError("the shared address must be https")
    return url.strip().rstrip("/")


def _save(cfg):
    p = config_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as fh:
        json.dump(cfg, fh, indent=2)


def set_shared_url(url):
    url = check_shared_url(url)
    cfg = _config()
    cfg["shared_url"] = url
    _save(cfg)
    return url


def laptop_id():
    """This laptop's own id, made once, so a stress run's key is unique across laptops."""
    cfg = _config()
    if not cfg.get("laptop_id"):
        cfg["laptop_id"] = uuid.uuid4().hex
        _save(cfg)
    return cfg["laptop_id"]


def shared_url():
    """The hosted copy's address: SWAGPERF_SHARED_URL, else the config's, else None."""
    url = os.environ.get("SWAGPERF_SHARED_URL") or _config().get("shared_url")
    return check_shared_url(url) if url else None


# --- HTTP

def _json(url, data=None, headers=None, timeout=30):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def signin_config(shared):
    """The pool's sign-in address and the command line's client, from the hosted copy."""
    try:
        return _json(f"{shared}/api/signin-config")
    except (urllib.error.URLError, ValueError) as e:
        raise SignInFailed(f"could not reach the hosted copy at {shared}: {e}")


def _token_request(token_url, form):
    try:
        return _json(token_url, urllib.parse.urlencode(form).encode(),
                     {"Content-Type": "application/x-www-form-urlencoded"})
    except urllib.error.HTTPError as e:
        raise SignInFailed(f"the pool refused the sign-in ({e.code})")
    except (urllib.error.URLError, ValueError) as e:
        raise SignInFailed(f"could not reach the pool: {e}")


def _claims(id_token):
    """The token's claims, unverified: only to say who signed in. The hosted copy
    verifies every token it is sent."""
    payload = id_token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


# --- the keychain

def _keyring():
    import keyring
    return keyring


def _store(shared, tokens):
    _keyring().set_password(SERVICE, shared, json.dumps(tokens))


def _stored(shared):
    raw = _keyring().get_password(SERVICE, shared)
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


# --- login, logout, the token

def redirect_uri(port):
    return f"http://localhost:{port}/callback"


def _callback_server(port):
    got = {}
    done = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path != "/callback":
                self.send_response(404); self.end_headers()
                return
            got.update({k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()})
            body = b"<p>Signed in to swagperf. You can close this tab.</p>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            done.set()

    try:
        server = HTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        raise SignInFailed(f"port {port} is in use on this machine, so the sign-in cannot return here: {e}")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, got, done


def login(*, open_browser=webbrowser.open, port=CALLBACK_PORT, timeout=300):
    """Sign in through the browser; keep the tokens in the keychain. Returns who."""
    shared = shared_url()
    if not shared:
        raise SignInFailed("no shared address: swagperf config set shared-url https://…/swagperf")
    cfg = signin_config(shared)
    verifier, challenge = auth.pkce()
    state = secrets.token_urlsafe(16)
    server, got, done = _callback_server(port)
    try:
        back = redirect_uri(server.server_address[1])
        open_browser(cfg["authorize"].rstrip("/") + "/oauth2/authorize?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": cfg["client_id"], "redirect_uri": back,
            "scope": "openid email profile", "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256"}))
        if not done.wait(timeout):
            raise SignInFailed("the sign-in did not come back in time")
    finally:
        server.shutdown()
        server.server_close()
    if got.get("state") != state or not got.get("code"):
        raise SignInFailed(got.get("error_description") or got.get("error") or "the sign-in came back for another request")
    token_url = cfg["authorize"].rstrip("/") + "/oauth2/token"
    t = _token_request(token_url, {"grant_type": "authorization_code", "client_id": cfg["client_id"],
                                   "code": got["code"], "redirect_uri": back, "code_verifier": verifier})
    if not t.get("id_token") or not t.get("refresh_token"):
        raise SignInFailed("the pool sent no tokens")
    _store(shared, {"id_token": t["id_token"], "refresh_token": t["refresh_token"],
                    "expires_at": int(time.time()) + int(t.get("expires_in") or 3600),
                    "token_url": token_url, "client_id": cfg["client_id"]})
    return auth.person(_claims(t["id_token"]))


def id_token():
    """A current ID token for the shared address, renewed when it is about to
    expire; None when no one is signed in or the sign-in has lapsed."""
    shared = shared_url()
    s = _stored(shared) if shared else None
    if not s:
        return None
    if s.get("expires_at", 0) > time.time() + 60:
        return s["id_token"]
    try:
        t = _token_request(s["token_url"], {"grant_type": "refresh_token", "client_id": s["client_id"],
                                            "refresh_token": s["refresh_token"]})
    except SignInFailed:
        return None
    if not t.get("id_token"):
        return None
    # The pool keeps the refresh token on a refresh; it sends a new one only if it rotates them.
    _store(shared, {**s, "id_token": t["id_token"], "refresh_token": t.get("refresh_token") or s["refresh_token"],
                    "expires_at": int(time.time()) + int(t.get("expires_in") or 3600)})
    return t["id_token"]


def logout():
    """Remove the tokens from the keychain. True when there were some."""
    shared = shared_url()
    if not shared or _stored(shared) is None:
        return False
    import keyring.errors
    try:
        _keyring().delete_password(SERVICE, shared)
    except keyring.errors.PasswordDeleteError:
        return False
    return True
