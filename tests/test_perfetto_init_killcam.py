"""The launcher's Killcam lane (SPEC-SWAGPAYAPP-0160/AC-14): `perfetto_init killcam` forwards port 8090 with adb for an
Android phone and with iproxy for an iPhone, and `doctor` reports whether Killcam answers. Stand-in adb, iproxy and
idevice_id sit first on PATH and a stand-in status server answers; nothing real runs.
"""
import http.server, os, shutil, stat, subprocess, sys, tempfile, threading, time, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _stand(folder, name, body):
    path = os.path.join(folder, name)
    with open(path, "w") as f:
        f.write("#!/bin/sh\necho \"%s $*\" >> \"$STUB_LOG\"\n%s\n" % (name, body))
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


class KillcamLane(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # The launcher finds its project from its own location, and wants a virtualenv there.
        self.root = os.path.join(self.tmp, "root")
        os.makedirs(os.path.join(self.root, ".venv", "bin"))
        os.symlink(sys.executable, os.path.join(self.root, ".venv", "bin", "python"))
        shutil.copy(os.path.join(REPO, "perfetto_init"), self.root)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        # Only the system tools the launcher needs, so the stand-ins are the only adb, iproxy and idevice_id, and there
        # is no xcrun to start the simulator checks.
        for tool in ("env", "bash", "sh", "sed", "grep", "curl", "dirname", "readlink", "cat", "nohup", "sleep", "wc", "tr", "head"):
            real = shutil.which(tool)
            if real:
                os.symlink(real, os.path.join(self.bin, tool))
        self.log = os.path.join(self.tmp, "calls.log")
        open(self.log, "w").close()
        self.status = None

    def _run(self, *args, android=False, iphone=False, iproxy=True, port="18090"):
        _stand(self.bin, "adb", 'case "$1" in devices) echo "List of devices attached"; %s ;; esac' %
               ('echo "emulator-5554\tdevice"' if android else "true"))
        _stand(self.bin, "idevice_id", '%s' % ('echo 00008110-000978E93C92401E' if iphone else "true"))
        if iproxy:
            _stand(self.bin, "iproxy", "sleep 30")
        env = dict(os.environ, PATH=self.bin, STUB_LOG=self.log, TMPDIR=self.tmp,
                   KILLCAM_PORT=port)
        return subprocess.run([os.path.join(self.root, "perfetto_init"), *args], env=env, capture_output=True, text=True, timeout=30)

    def _calls(self):
        return open(self.log).read()

    def tearDown(self):
        pidfile = os.path.join(self.tmp, "swagperf-killcam-forward.pid")
        if os.path.exists(pidfile):
            try:
                with open(pidfile) as f:
                    os.kill(int(f.read()), 15)
            except OSError:
                pass

    def test_an_android_phone_is_forwarded_with_adb(self):
        done = self._run("killcam", android=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("adb forward tcp:18090 tcp:18090", self._calls())
        self.assertNotIn("iproxy", self._calls())

    def test_an_iphone_is_forwarded_with_iproxy_once(self):
        first = self._run("killcam", iphone=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        for _ in range(40):  # the forward starts in the background
            if "iproxy 18090 18090" in self._calls():
                break
            time.sleep(0.05)
        second = self._run("killcam", iphone=True)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self._calls().count("iproxy 18090 18090"), 1, "a second run reuses the forward")

    def test_no_phone_says_what_is_missing(self):
        done = self._run("killcam")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("no phone attached", done.stderr)

    def test_an_iphone_without_iproxy_says_how_to_install_it(self):
        done = self._run("killcam", iphone=True, iproxy=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("libimobiledevice", done.stderr)

    def _serve(self, body):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *a):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return str(server.server_address[1])

    def test_doctor_reports_killcam_running_with_its_platform(self):
        port = self._serve('{"platform":"ios","port":8090}')
        done = self._run("doctor", port=port)
        self.assertIn("killcam — ios phone on port " + port, done.stdout)

    def test_doctor_reports_killcam_not_running_with_the_command_to_try(self):
        done = self._run("doctor", port="1")
        self.assertIn("killcam not answering on port 1", done.stdout)
        self.assertIn("perfetto_init killcam", done.stdout)


if __name__ == "__main__":
    unittest.main()
