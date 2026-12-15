"""The hosted copy's settings (SPEC-PAY-0089), read from its environment.

The laptop runs with none of these (`SWAGPERF_MODE` unset or `laptop`) and behaves
as it always has. The hosted copy's task sets them; the names match the infra's task
definition.
"""
import os
from dataclasses import dataclass, field
from urllib.parse import quote, urlparse


def mode():
    return os.environ.get("SWAGPERF_MODE", "laptop")


def hosted():
    return mode() == "hosted"


@dataclass
class Hosted:
    """Everything the hosted copy reads at start."""
    base_path: str = "/swagperf"
    # The host names requests may be addressed to: the internal ingress's.
    allowed_hosts: tuple = ()
    store: str = ""
    files: str = ""
    # Where a recorded file waits on the task's own disk until it is measured. It
    # reaches `files` only once accepted, so a refused one is never kept.
    spool: str = ""
    measure_workers: int = 1
    oidc_issuer: str = ""
    # The pool's sign-in domain, with or without its scheme (https when without).
    oidc_authorize: str = ""
    oidc_web_client_id: str = ""
    oidc_cli_client_id: str = ""
    # Where the browser returns after signing in: the ingress's origin.
    oidc_redirect_origin: str = ""
    session_key: bytes = field(default=b"", repr=False)

    @property
    def authorize_base(self):
        a = self.oidc_authorize.rstrip("/")
        return a if "://" in a else f"https://{a}"

    @property
    def client_ids(self):
        return tuple(x for x in (self.oidc_web_client_id, self.oidc_cli_client_id) if x)


def _store_url(env):
    """The store's Postgres URL: given whole, or made from its host, name and user
    (whose password is then a short-lived token for the task's role; see db.py)."""
    if env.get("SWAGPERF_DB_URL"):
        return env["SWAGPERF_DB_URL"]
    host = env.get("SWAGPERF_DB_HOST")
    if not host:
        return ""
    user = quote(env.get("SWAGPERF_DB_USER", "swagperf_app"))
    return f"postgresql://{user}@{host}:{env.get('SWAGPERF_DB_PORT', '5432')}/{env.get('SWAGPERF_DB_NAME', 'swagperf')}"


def _session_key(env):
    """The session signing key: from Secrets Manager by name, or given directly."""
    if env.get("SWAGPERF_SESSION_KEY"):
        return env["SWAGPERF_SESSION_KEY"].encode()
    name = env.get("SESSION_KEY_SECRET")
    if not name:
        return b""
    import boto3
    value = boto3.client("secretsmanager").get_secret_value(SecretId=name)["SecretString"]
    return value.encode()


def _origin(url):
    """The scheme and host of `url`: the setting may name the ingress or the whole callback."""
    u = urlparse(url.strip())
    return f"{u.scheme}://{u.netloc}" if u.scheme and u.netloc else url.strip().rstrip("/")


def load(env=None):
    """The hosted copy's settings from `env` (the process's environment by default)."""
    env = os.environ if env is None else env
    hosts = tuple(h.strip().lower() for h in env.get("SWAGPERF_ALLOWED_HOSTS", "").split(",") if h.strip())
    return Hosted(
        base_path="/" + env.get("SWAGPERF_BASE_PATH", "/swagperf").strip("/"),
        allowed_hosts=hosts,
        store=_store_url(env),
        files=env.get("SWAGPERF_FILES", ""),
        spool=env.get("SWAGPERF_SPOOL", ""),
        measure_workers=int(env.get("SWAGPERF_MEASURE_WORKERS", "1")),
        oidc_issuer=env.get("OIDC_ISSUER", "").rstrip("/"),
        oidc_authorize=env.get("OIDC_AUTHORIZE_HOST", ""),
        oidc_web_client_id=env.get("OIDC_WEB_CLIENT_ID", ""),
        oidc_cli_client_id=env.get("OIDC_CLI_CLIENT_ID", ""),
        oidc_redirect_origin=_origin(env.get("OIDC_REDIRECT_URI", "")),
        session_key=_session_key(env),
    )
