"""The downloadable skill holds the current files and works on its own."""

import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_skill


class Package(unittest.TestCase):
    def test_the_package_is_up_to_date(self):
        with zipfile.ZipFile(build_skill.OUT) as package:
            packed = {n: package.read(n) for n in package.namelist()}
        self.assertEqual(sorted(packed), sorted(build_skill.files()), 'run python tools/build_skill.py')
        old = [n for n, content in build_skill.files().items() if packed[n] != content]
        self.assertEqual(old, [], 'run python tools/build_skill.py')

    def test_the_unpacked_skill_passes_its_own_tests(self):
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(build_skill.OUT) as package:
                package.extractall(tmp)
            args = [sys.executable, '-B', '-m', 'unittest', 'test_skill', 'test_audit']
            run = subprocess.run(args, cwd=Path(tmp) / 'speclens/scripts', capture_output=True, encoding='utf8')
            self.assertEqual(run.returncode, 0, run.stderr[-2000:])


if __name__ == '__main__':
    unittest.main()
