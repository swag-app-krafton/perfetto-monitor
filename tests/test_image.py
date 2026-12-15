"""The hosted copy's image (SPEC-PAY-0089/AC-21).

It builds; it runs as a user that is not root; it carries the trace processor the
`perfetto` package pins, checked against that package's SHA-256; and with no network
at all it measures a Perfetto trace and summarises a Flashlight audit, the same as the
laptop does. Building the image takes minutes, so this runs only with
SWAGPERF_TEST_IMAGE=1 and Docker.
"""
import json, os, subprocess, tempfile, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# The release builds the image itself and tests that one, by its tag.
PREBUILT = os.environ.get("SWAGPERF_TEST_IMAGE_TAG")
TAG = PREBUILT or "swagperf:spec-pay-0089-test"
# The hosted copy runs linux/amd64, as the release builds it. An Apple laptop cannot
# run that trace processor under emulation, so there set SWAGPERF_TEST_IMAGE_PLATFORM=linux/arm64.
PLATFORM = os.environ.get("SWAGPERF_TEST_IMAGE_PLATFORM", "linux/amd64")
HOME = "/home/swagperf"
# What a measurement holds that the image must agree with the laptop on.
MEASURES = ("path_kind", "target_slices", "startup", "frames", "memory", "stability", "breaches")


def _pinned_trace_processor():
    """The trace processor the installed `perfetto` package pins for PLATFORM: (url, sha256)."""
    from perfetto.prebuilts.manifests.trace_processor_shell import TRACE_PROCESSOR_SHELL_MANIFEST
    arch = "linux-" + PLATFORM.split("/")[1]
    entry = next(e for e in TRACE_PROCESSOR_SHELL_MANIFEST if e["arch"] == arch)
    return entry["url"], entry["sha256"]


@unittest.skipUnless(os.environ.get("SWAGPERF_TEST_IMAGE") == "1", "builds the image: set SWAGPERF_TEST_IMAGE=1")
class TestTheImage(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not PREBUILT:
            subprocess.run(["docker", "build", "--platform", PLATFORM, "-t", TAG, ROOT], check=True)
        cls.config = json.loads(subprocess.run(["docker", "image", "inspect", TAG], check=True,
                                               capture_output=True, text=True).stdout)[0]["Config"]

    def run_in(self, *cmd, stdin=None):
        """`cmd` in a fresh container with no network, given `stdin` (bytes); its stdout."""
        args = ["docker", "run", "--rm", "-i", "--platform", PLATFORM, "--network", "none"]
        p = subprocess.run(args + [TAG, *cmd], input=stdin or b"", capture_output=True, timeout=600)
        self.assertEqual(p.returncode, 0, p.stderr.decode(errors="replace")[-2000:])
        return p.stdout.decode()

    def test_runs_as_a_user_that_is_not_root(self):
        # SPEC-PAY-0089/AC-21
        self.assertEqual(self.config["User"], "swagperf")
        self.assertEqual(self.run_in("id", "-u").strip(), "10001")

    def test_starts_the_hosted_copy(self):
        # SPEC-PAY-0089/AC-21
        self.assertIn("SWAGPERF_MODE=hosted", self.config["Env"])
        self.assertIn("8787/tcp", self.config["ExposedPorts"])
        self.assertEqual(self.config["Cmd"], ["swagperf", "dashboard"])

    def test_carries_the_pinned_trace_processor(self):
        # SPEC-PAY-0089/AC-21: where the perfetto package looks first, so nothing is fetched at run time.
        _, sha = _pinned_trace_processor()
        path = f"{HOME}/.local/share/perfetto/prebuilts/trace_processor_shell-{sha[:16]}"
        self.assertEqual(self.run_in("sha256sum", path).split()[0], sha)

    def test_measures_a_trace_with_no_network(self):
        # SPEC-PAY-0089/AC-21: the image measures the same bytes the same as the laptop.
        from swagperf.extract import extract_any
        from swagperf.synth_android import gen_device_session
        data, _ = gen_device_session(1, pkg="com.example.app")
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "t.pftrace"), "wb") as fh:
            fh.write(data)
        laptop = extract_any(os.path.join(tmp, "t.pftrace"), app_pkg="com.example.app")
        out = self.run_in("python", "-c", (
            "import json, sys\n"
            "from swagperf.extract import extract_any\n"
            "open('/tmp/t.pftrace', 'wb').write(sys.stdin.buffer.read())\n"
            "m = extract_any('/tmp/t.pftrace', app_pkg='com.example.app')\n"
            f"print(json.dumps({{k: m[k] for k in {MEASURES!r}}}))\n"), stdin=data)
        image = json.loads(out.strip().splitlines()[-1])
        self.assertGreater(image["target_slices"], 0)
        self.assertEqual(image, json.loads(json.dumps({k: laptop[k] for k in MEASURES})))

    def test_summarises_a_flashlight_audit_with_no_network(self):
        # SPEC-PAY-0089/AC-21: the same summary the laptop's flashlight/summary.js gives.
        with open(os.path.join(ROOT, "flashlight", "fixtures", "results.json"), "rb") as fh:
            results = fh.read()
        out = self.run_in("python", "-c", (
            "import json, sys\n"
            "from swagperf import flashlight\n"
            "open('/tmp/results.json', 'wb').write(sys.stdin.buffer.read())\n"
            "print(json.dumps(flashlight.summarise('/tmp/results.json')))\n"), stdin=results)
        with open(os.path.join(ROOT, "tests", "fixtures", "flashlight_summary.json")) as fh:
            self.assertEqual(json.loads(out.strip().splitlines()[-1]), json.load(fh))

    def test_has_no_model_library(self):
        # SPEC-PAY-0089/AC-16: the hosted copy never calls a model.
        self.assertEqual(self.run_in("python", "-c", "import importlib.util as u; print(u.find_spec('anthropic') is None)").strip(), "True")
