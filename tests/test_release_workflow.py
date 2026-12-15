"""The release workflow (SPEC-PAY-0089/AC-22).

It runs only on a push to main; Python and npm packages come only from the
artifact repository, and it fails rather than fall back to a public registry; the
image is tested before it is pushed, and it is pushed only to the `swagperf`
repository. Read from the committed file; nothing here runs it.
"""
import os, re, unittest

import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "release.yml")
INSTALLS = re.compile(r"\b(pip install|npm ci|npm install|npx )")


class TestTheReleaseWorkflow(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with open(WORKFLOW) as fh:
            cls.text = fh.read()
        cls.wf = yaml.safe_load(cls.text)
        # YAML 1.1 reads the key `on` as true.
        cls.on = cls.wf.get("on", cls.wf.get(True))
        cls.steps = [s for job in cls.wf["jobs"].values() for s in job["steps"]]

    def step(self, name):
        return next(s for s in self.steps if s.get("name") == name)

    def index(self, name):
        return self.steps.index(self.step(name))

    def test_runs_only_on_a_push_to_main(self):
        # SPEC-PAY-0089/AC-22
        self.assertEqual(self.on, {"push": {"branches": ["main"]}})

    def test_actions_are_pinned_to_full_commits(self):
        # SPEC-PAY-0089/AC-22
        uses = [s["uses"] for s in self.steps if "uses" in s]
        self.assertTrue(uses)
        for u in uses:
            self.assertRegex(u, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")

    def test_packages_come_only_from_the_artifact_repository(self):
        # SPEC-PAY-0089/AC-22: no public index is named, and nothing installs before the
        # artifact repository is set, which fails the run when it is not configured.
        for public in ("pypi.org", "files.pythonhosted.org", "registry.npmjs.org", "registry.yarnpkg.com"):
            self.assertNotIn(public, self.text)
        first = self.index("artifact repository")
        self.assertIn("exit 1", self.step("artifact repository")["run"])
        for i, s in enumerate(self.steps):
            if INSTALLS.search(s.get("run", "")):
                self.assertGreater(i, first, s.get("name"))
        env = self.step("artifact repository")["run"]
        self.assertIn("PIP_INDEX_URL", env)
        self.assertIn("NPM_CONFIG_USERCONFIG", env)
        # Python packages install exactly as locked.
        self.assertIn("--require-hashes -r requirements-dev.lock", self.step("python tests")["run"])

    def test_the_image_builds_from_the_artifact_repository(self):
        # SPEC-PAY-0089/AC-22: the Dockerfile's package installs read these build secrets.
        build = self.step("build")["run"]
        self.assertIn("--secret id=pipconf", build)
        self.assertIn("--secret id=npmrc", build)

    def test_tests_run_before_the_image_is_pushed(self):
        # SPEC-PAY-0089/AC-22
        push = self.index("push")
        for name in ("python tests", "frontend checks", "build", "image tests"):
            self.assertLess(self.index(name), push, name)
        self.assertIn("SWAGPERF_TEST_IMAGE=1", self.step("image tests")["run"])
        tests = self.step("python tests")
        self.assertEqual(self.step("python").get("with", {}).get("python-version"), "3.12")
        self.assertIn("SWAGPERF_TEST_PG_URL", tests.get("env", {}))
        self.assertEqual(str(tests.get("env", {}).get("CI")), "1")

    def test_pushes_only_to_the_swagperf_repository(self):
        # SPEC-PAY-0089/AC-22
        # Every image named under the registry is swagperf's, and the one push is of it.
        names = re.findall(r"\$IMAGE_REGISTRY/[^\s\"]+", self.text)
        self.assertTrue(names)
        for n in names:
            self.assertEqual(n, "$IMAGE_REGISTRY/swagperf:$GITHUB_SHA")
        self.assertEqual(re.findall(r"docker push [^\n]*", self.text), ['docker push -q "$IMAGE_REGISTRY/swagperf:$GITHUB_SHA" >/dev/null'])
        self.assertIn("digest", self.step("push")["run"])


if __name__ == "__main__":
    unittest.main()
