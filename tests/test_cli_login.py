"""`swagperf login` and `logout` (SPEC-PAY-0089, seam C).

The laptop signs in through the stand-in pool with PKCE and a loopback callback; the
tokens go to the keychain (an in-memory keyring here) and to no file under HOME.
"""
import json, os, tempfile, unittest, urllib.request
from unittest import mock

from tests.support import pg_url
from tests.support.hosted import HostedCopy
from tests.support.keychain import MemoryKeyring


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def browser(url):
    """A person's browser: the pool signs them in at once and sends them back."""
    try:
        urllib.request.build_opener(_NoRedirect).open(url)
        raise AssertionError("the pool did not redirect")
    except urllib.error.HTTPError as e:
        assert e.code == 302, e.code
        urllib.request.urlopen(e.headers["Location"]).read()


def start(fn):
    """`open_browser` runs while login waits for its callback, as a browser would."""
    import threading
    return lambda url: threading.Thread(target=fn, args=(url,), daemon=True).start()


class CliCase(unittest.TestCase):
    """A hosted copy that also answers on 127.0.0.1, a temporary HOME and keychain."""

    def setUp(self):
        pg_url()
        import keyring
        self.h = HostedCopy(allowed_hosts=("internal.uat.example.test", "127.0.0.1"))
        self.addCleanup(self.h.close)
        self.home = tempfile.mkdtemp()
        self.shared = f"http://127.0.0.1:{self.h.port}/swagperf"
        self.keys = MemoryKeyring()
        old = keyring.get_keyring()
        keyring.set_keyring(self.keys)
        self.addCleanup(keyring.set_keyring, old)
        p = mock.patch.dict(os.environ, {"HOME": self.home,
                                         "SWAGPERF_CONFIG": os.path.join(self.home, ".config", "swagperf.json")})
        p.start()
        self.addCleanup(p.stop)
        from swagperf import cli
        self.assertEqual(cli.main(["config", "set", "shared-url", self.shared]), 0)

    def login(self, **kw):
        from swagperf import cli_auth
        return cli_auth.login(open_browser=start(browser), port=0, timeout=20, **kw)


class TestLogin(CliCase):

    def test_tokens_go_to_the_keychain_and_no_file(self):
        """SPEC-PAY-0089/AC-18 after login the tokens are in the keychain and in no file."""
        from swagperf import cli_auth
        who = self.login()
        self.assertEqual(who["email"], "tester@example.test")
        (service, user), stored = next(iter(self.keys.items.items()))
        self.assertEqual((service, user), ("swagperf", self.shared))
        tokens = json.loads(stored)
        for root, _, files in os.walk(self.home):
            for f in files:
                text = open(os.path.join(root, f), errors="replace").read()
                for k in ("id_token", "refresh_token"):
                    self.assertNotIn(tokens[k], text, f"{k} written to {f}")
        token = cli_auth.id_token()
        status, me = self.h.json("GET", "/swagperf/api/me", token=token)
        self.assertEqual((status, me["email"]), (200, "tester@example.test"))

    def test_an_expired_token_is_refreshed(self):
        """SPEC-PAY-0089/AC-18 the ID token is renewed from the refresh token in the keychain."""
        from swagperf import cli_auth
        self.login()
        key = ("swagperf", self.shared)
        tokens = json.loads(self.keys.items[key])
        self.keys.items[key] = json.dumps({**tokens, "expires_at": 0})
        fresh = cli_auth.id_token()
        import time
        self.assertGreater(json.loads(self.keys.items[key])["expires_at"], time.time())  # renewed
        self.assertEqual(self.h.json("GET", "/swagperf/api/me", token=fresh)[0], 200)

    def test_a_refresh_that_sends_no_refresh_token_keeps_the_one_held(self):
        """The pool sends no new refresh token on a refresh unless it rotates them."""
        from swagperf import cli_auth
        self.login()
        key = ("swagperf", self.shared)
        held = json.loads(self.keys.items[key])
        self.keys.items[key] = json.dumps({**held, "expires_at": 0})
        with mock.patch.object(cli_auth, "_token_request", return_value={"id_token": "a.b.c", "expires_in": 3600}):
            self.assertEqual(cli_auth.id_token(), "a.b.c")
        self.assertEqual(json.loads(self.keys.items[key])["refresh_token"], held["refresh_token"])

    def test_logout_removes_the_tokens(self):
        from swagperf import cli, cli_auth
        self.login()
        self.assertEqual(cli.main(["logout"]), 0)
        self.assertEqual(self.keys.items, {})
        self.assertIsNone(cli_auth.id_token())

    def test_a_callback_with_another_state_signs_no_one_in(self):
        from swagperf import cli_auth

        def forged(url):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(url).query)
            urllib.request.urlopen(q["redirect_uri"][0] + "?code=x&state=not-the-state").read()
        with self.assertRaises(cli_auth.SignInFailed):
            cli_auth.login(open_browser=start(forged), port=0, timeout=10)
        self.assertEqual(self.keys.items, {})

    def test_the_callback_is_the_registered_one(self):
        from swagperf import cli_auth
        self.assertEqual(cli_auth.CALLBACK_PORT, 8790)
        self.assertEqual(cli_auth.redirect_uri(cli_auth.CALLBACK_PORT), "http://localhost:8790/callback")

    def test_a_plain_http_address_must_be_this_machine(self):
        from swagperf import cli
        self.assertNotEqual(cli.main(["config", "set", "shared-url", "http://internal.uat.example.test/swagperf"]), 0)
        self.assertEqual(cli.main(["config", "set", "shared-url", "https://internal.uat.example.test/swagperf"]), 0)


if __name__ == "__main__":
    unittest.main()
