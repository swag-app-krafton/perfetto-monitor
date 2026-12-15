"""Run the hosted copy for HostedProcess: `python -m tests.support.hosted_main '<settings JSON>'`.
Prints `port <n>` once it listens."""
import json, sys
from http.server import ThreadingHTTPServer

from tests import support  # noqa: F401  (puts the repo on the path)
from swagperf import server, settings, store


def main():
    cfg = json.loads(sys.argv[1])
    cfg["allowed_hosts"] = tuple(cfg["allowed_hosts"])
    config = settings.Hosted(session_key=b"k" * 32, **cfg)
    store.DB = config.store
    app = server.hosted_app(config)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), app.handler)
    print(f"port {httpd.server_address[1]}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
