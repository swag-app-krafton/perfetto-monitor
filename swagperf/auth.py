"""Sign-in for the hosted copy (SPEC-PAY-0089): ID tokens from the user pool, and the
browser's session.

A person signs in through the same pool as the dashboards and the ops console. The
command line sends the pool's ID token as a Bearer token. The browser goes through the
pool's sign-in with PKCE (both clients are public, so neither has a secret) and then
carries a session cookie this copy signs. There are no roles: a person who signs in may
do everything the hosted copy offers.
"""
import base64, hashlib, hmac, json, secrets, time

SESSION_COOKIE = "swagperf_session"
FLOW_COOKIE = "swagperf_signin"
SESSION_SECONDS = 8 * 3600
FLOW_SECONDS = 600


class SignInError(Exception):
    pass


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(key, value, seconds):
    """A cookie value: the JSON of `value` with an expiry, and its HMAC."""
    body = _b64(json.dumps({**value, "exp": int(time.time()) + seconds}, separators=(",", ":")).encode())
    mac = _b64(hmac.new(key, body.encode(), hashlib.sha256).digest())
    return f"{body}.{mac}"


def unsign(key, text):
    """The value of a cookie this copy signed, or None when forged, altered or expired."""
    try:
        body, mac = (text or "").split(".", 1)
        want = _b64(hmac.new(key, body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(mac, want):
            return None
        value = json.loads(_unb64(body))
    except (ValueError, TypeError):
        return None
    return value if value.get("exp", 0) > time.time() else None


def pkce():
    """(verifier, S256 challenge)."""
    verifier = _b64(secrets.token_bytes(32))
    return verifier, _b64(hashlib.sha256(verifier.encode()).digest())


def person(claims):
    """Who a token names: what a recorded run keeps of its recorder."""
    email = claims.get("email") or ""
    return {"sub": claims.get("sub"), "email": email, "name": claims.get("name") or email}


class Verifier:
    """Checks the pool's ID tokens: its signature by the pool's keys, its issuer, its
    audience (one of this copy's clients), its expiry and that it is an ID token."""

    def __init__(self, issuer, client_ids):
        import jwt
        self.issuer, self.client_ids = issuer, tuple(client_ids)
        self._jwks = jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", cache_keys=True, lifespan=3600)

    def claims(self, token):
        import jwt
        try:
            key = self._jwks.get_signing_key_from_jwt(token).key
            c = jwt.decode(token, key, algorithms=["RS256"], issuer=self.issuer,
                           audience=list(self.client_ids), options={"require": ["exp", "iss", "aud", "sub"]})
        except jwt.PyJWTError as e:
            raise SignInError(str(e)) from None
        if c.get("token_use") != "id":
            raise SignInError("not an ID token")
        return c
