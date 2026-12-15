"""The hosted copy needs a signed-in person on every route but health
(SPEC-PAY-0089, seam H)."""
import unittest
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse
from urllib.request import HTTPRedirectHandler, build_opener

from cryptography.hazmat.primitives.asymmetric import rsa

from tests.support import pg_url
from tests.support.hosted import HOST, HostedCopy


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def _cookies(headers):
    jar = SimpleCookie()
    for v in headers.get_all("Set-Cookie") or []:
        jar.load(v)
    return jar


class TestSignIn(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        pg_url()
        cls.h = HostedCopy(start_worker=False)

    @classmethod
    def tearDownClass(cls):
        cls.h.close()

    def _follow_authorize(self, location):
        """The browser at the pool: it redirects straight back with a code."""
        opener = build_opener(_NoRedirect)
        try:
            opener.open(location)
        except Exception as e:  # urllib raises on the unfollowed 302
            return e.headers["Location"]
        self.fail("the pool did not redirect back")

    def test_a_page_signs_in_through_the_pool_and_returns(self):
        """SPEC-PAY-0089/AC-3 an unsigned page redirects to the pool's sign-in, and the callback returns to it."""
        status, headers, _ = self.h.request("GET", "/swagperf/compare?a=1", signed_in=False)
        self.assertEqual(status, 302)
        self.assertTrue(headers["Location"].startswith("/swagperf/signin?next="))
        status, headers, _ = self.h.request("GET", headers["Location"], signed_in=False)
        self.assertEqual(status, 302)
        go = urlparse(headers["Location"])
        q = {k: v[0] for k, v in parse_qs(go.query).items()}
        self.assertEqual(f"{go.scheme}://{go.netloc}{go.path}", self.h.pool.issuer + "/oauth2/authorize")
        self.assertEqual((q["client_id"], q["response_type"], q["code_challenge_method"]), ("web-client", "code", "S256"))
        self.assertEqual(q["redirect_uri"], f"https://{HOST}/swagperf/signin/callback")
        flow = _cookies(headers)
        back = urlparse(self._follow_authorize(headers["Location"]))
        cookie = "; ".join(f"{k}={m.value}" for k, m in flow.items())
        status, headers, _ = self.h.request("GET", f"{back.path}?{back.query}", signed_in=False,
                                            headers={"Cookie": cookie})
        self.assertEqual(status, 302)
        self.assertEqual(headers["Location"], "/swagperf/compare?a=1")
        session = _cookies(headers)["swagperf_session"]
        self.assertEqual(session["path"], "/swagperf")
        self.assertTrue(session["httponly"])
        status, _, body = self.h.request("GET", "/swagperf/api/me", signed_in=False,
                                         headers={"Cookie": f"swagperf_session={session.value}"})
        self.assertEqual(status, 200)
        self.assertIn(b"tester@example.test", body)

    def test_a_callback_with_a_forged_state_is_refused(self):
        """SPEC-PAY-0089/AC-3 the callback needs the state it sent."""
        status, _, _ = self.h.request("GET", "/swagperf/signin/callback?code=x&state=y", signed_in=False)
        self.assertEqual(status, 400)

    def test_an_api_call_without_a_good_token_gets_401(self):
        """SPEC-PAY-0089/AC-3 none, expired, another issuer, another client, an access token: 401."""
        other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        bad = {
            "none": None,
            "expired": self.h.token(expires_in=-60),
            "another issuer": self.h.token(issuer="https://cognito-idp.example.test/other"),
            "another key": self.h.token(key=other_key),
            "another client": self.h.token(client="someone-else"),
            "an access token": self.h.token(token_use="access"),
            "a session cookie forged": None,
        }
        for name, token in bad.items():
            headers = {"Cookie": "swagperf_session=eyJzdWIiOiJ4In0.forged"} if name == "a session cookie forged" else None
            status, _, _ = self.h.request("GET", "/swagperf/api/history", signed_in=bool(token), token=token,
                                          headers=headers)
            self.assertEqual(status, 401, name)

    def test_both_clients_tokens_are_accepted(self):
        """SPEC-PAY-0089/AC-3 the web client's and the command line's tokens both sign in."""
        for client in ("web-client", "cli-client"):
            status, _, _ = self.h.request("GET", "/swagperf/api/history", token=self.h.token(client=client))
            self.assertEqual(status, 200, client)

    def test_a_person_in_no_group_may_view_and_pin(self):
        """SPEC-PAY-0089/AC-4 no group, no role: viewing and pinning are open to anyone signed in."""
        token = self.h.token(**{"cognito:groups": []})
        status, _, _ = self.h.request("GET", "/swagperf/api/history", token=token)
        self.assertEqual(status, 200)
        status, _, _ = self.h.request("POST", "/swagperf/api/benchmark/clear", {"run_id": 999}, token=token)
        self.assertEqual(status, 200)

    def test_sign_out_clears_the_session(self):
        """SPEC-PAY-0089/AC-3 sign-out ends the session and leaves through the pool."""
        status, headers, _ = self.h.request("GET", "/swagperf/signout", signed_in=False)
        self.assertEqual(status, 302)
        self.assertIn("/logout?", headers["Location"])
        self.assertEqual(_cookies(headers)["swagperf_session"]["max-age"], "0")


class TestTheRedirectSetting(unittest.TestCase):

    def test_an_origin_or_the_whole_callback_give_the_same_callback(self):
        """SPEC-PAY-0089/AC-3 OIDC_REDIRECT_URI may be the ingress's origin or the web
        client's whole callback address; the callback is the same either way."""
        from swagperf import settings
        for value in ("https://internal.example.test", "https://internal.example.test/",
                      "https://internal.example.test/swagperf/signin/callback"):
            self.assertEqual(settings.load({"OIDC_REDIRECT_URI": value}).oidc_redirect_origin,
                             "https://internal.example.test", value)


if __name__ == "__main__":
    unittest.main()
