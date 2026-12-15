"""A stand-in for the user pool, for the hosted copy's tests (SPEC-PAY-0089).

It signs ID tokens with a local RSA key, serves that key as a JWKS, and plays the
pool's two sign-in endpoints: `/oauth2/authorize` redirects straight back with a code,
as if the person had signed in, and `/oauth2/token` trades the code (checking PKCE) or
a refresh token for tokens. Its issuer is its own address, so a token from any other
issuer is refused.
"""
import base64, hashlib, json, secrets, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

PERSON = {"sub": "0f6e6a4c-0000-4000-8000-000000000001", "email": "tester@example.test",
          "name": "Test Person"}


class StandInPool:
    def __init__(self, client_ids=("web-client", "cli-client")):
        self.client_ids = tuple(client_ids)
        self._key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._kid = "test-key"
        self._codes, self._refresh = {}, {}
        self.person = dict(PERSON)
        pool = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body=b"", ctype="application/json", headers=()):
                self.send_response(code)
                for k, v in headers:
                    self.send_header(k, v)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                u = urlparse(self.path)
                if u.path == "/.well-known/jwks.json":
                    return self._send(200, json.dumps(pool.jwks()).encode())
                if u.path == "/oauth2/authorize":
                    q = {k: v[0] for k, v in parse_qs(u.query).items()}
                    code = secrets.token_urlsafe(16)
                    pool._codes[code] = q
                    back = q["redirect_uri"] + "?" + urlencode({"code": code, "state": q.get("state", "")})
                    return self._send(302, headers=[("Location", back)])
                self._send(404)

            def do_POST(self):
                if urlparse(self.path).path != "/oauth2/token":
                    return self._send(404)
                n = int(self.headers.get("Content-Length") or 0)
                f = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}
                ok, body = pool._token(f)
                self._send(200 if ok else 400, json.dumps(body).encode())

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.issuer = f"http://127.0.0.1:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()

    def jwks(self):
        k = jwt.algorithms.RSAAlgorithm.to_jwk(self._key.public_key(), as_dict=True)
        return {"keys": [{**k, "kid": self._kid, "use": "sig", "alg": "RS256"}]}

    def token(self, *, client="web-client", issuer=None, expires_in=3600, token_use="id", key=None, **claims):
        """An ID token for the stand-in person, or with any claim changed."""
        now = int(time.time())
        body = {**self.person, "iss": issuer or self.issuer, "aud": client, "token_use": token_use,
                "iat": now, "exp": now + expires_in, **claims}
        signer = key or self._key
        return jwt.encode(body, signer, algorithm="RS256", headers={"kid": self._kid})

    def _token(self, f):
        if f.get("grant_type") == "authorization_code":
            q = self._codes.pop(f.get("code"), None)
            if not q or q["client_id"] != f.get("client_id") or q["redirect_uri"] != f.get("redirect_uri"):
                return False, {"error": "invalid_grant"}
            want = q.get("code_challenge")
            got = base64.urlsafe_b64encode(hashlib.sha256(f.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
            if q.get("code_challenge_method") != "S256" or want != got:
                return False, {"error": "invalid_grant", "error_description": "PKCE"}
            client = q["client_id"]
        elif f.get("grant_type") == "refresh_token":
            client = self._refresh.get(f.get("refresh_token"))
            if not client or client != f.get("client_id"):
                return False, {"error": "invalid_grant"}
        else:
            return False, {"error": "unsupported_grant_type"}
        refresh = secrets.token_urlsafe(24)
        self._refresh[refresh] = client
        return True, {"id_token": self.token(client=client), "access_token": "unused",
                      "refresh_token": refresh, "expires_in": 3600, "token_type": "Bearer"}
