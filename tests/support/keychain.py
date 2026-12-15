"""A keychain kept in memory, for the command line's sign-in tests (SPEC-PAY-0089)."""
import keyring.backend
import keyring.errors


class MemoryKeyring(keyring.backend.KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.items = {}

    def get_password(self, service, username):
        return self.items.get((service, username))

    def set_password(self, service, username, password):
        self.items[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.items:
            raise keyring.errors.PasswordDeleteError(username)
        del self.items[(service, username)]


def browser(url):
    """A person's browser: the pool signs them in at once and sends them back."""
    import urllib.error, urllib.request

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **kw):
            return None
    try:
        urllib.request.build_opener(NoRedirect).open(url)
        raise AssertionError("the pool did not redirect")
    except urllib.error.HTTPError as e:
        assert e.code == 302, e.code
        urllib.request.urlopen(e.headers["Location"]).read()


def in_background(fn):
    """`open_browser` runs while login waits for its callback, as a browser would."""
    import threading
    return lambda url: threading.Thread(target=fn, args=(url,), daemon=True).start()


def sign_in():
    """`swagperf login` through the stand-in pool, with no browser."""
    from swagperf import cli_auth
    return cli_auth.login(open_browser=in_background(browser), port=0, timeout=20)
