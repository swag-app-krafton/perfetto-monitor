"""The measurement version is computed from the measuring code (SPEC-PAY-0089)."""
import os, shutil, tempfile, unittest

from tests import support
from swagperf import measurement


class TestMeasurementVersion(unittest.TestCase):

    def _copy(self):
        root = tempfile.mkdtemp()
        for rel in measurement.MEASURING_FILES:
            os.makedirs(os.path.join(root, os.path.dirname(rel)), exist_ok=True)
            shutil.copy(os.path.join(support.ROOT, rel), os.path.join(root, rel))
        return root

    def test_it_is_stable_for_the_same_code(self):
        """SPEC-PAY-0089/AC-14 the same files give the same version."""
        self.assertEqual(measurement.version(), measurement.version(self._copy()))
        self.assertRegex(measurement.version(), r"^[0-9a-f]{16}$")

    def test_it_changes_when_any_measuring_file_changes(self):
        """SPEC-PAY-0089/AC-14 a change to any measuring file, or to the catalogue, is a new version."""
        base = measurement.version()
        for rel in ("swagperf/extract.py", "swagperf/apps.json", "flashlight/summary.js", "swagperf/analyst.py"):
            root = self._copy()
            with open(os.path.join(root, rel), "ab") as fh:
                fh.write(b"\n")
            self.assertNotEqual(measurement.version(root), base, rel)

    def test_every_measuring_file_exists(self):
        for rel in measurement.MEASURING_FILES:
            self.assertTrue(os.path.isfile(os.path.join(support.ROOT, rel)), rel)


if __name__ == "__main__":
    unittest.main()
