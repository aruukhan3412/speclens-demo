"""The downloadable skill holds the current checker and works on its own."""

import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills/speclens.skill'


class Package(unittest.TestCase):
    def test_the_checker_inside_is_up_to_date(self):
        with zipfile.ZipFile(SKILL) as package:
            inside = {n[len('speclens/ci/'):]: package.read(n) for n in package.namelist() if n.startswith('speclens/ci/')}
        current = {p.name: p.read_bytes() for p in (ROOT / 'tools/speclens').glob('*.py')}
        current['LICENSE'] = (ROOT / 'LICENSE').read_bytes()
        self.assertEqual(sorted(inside), sorted(current))
        self.assertEqual([n for n in current if inside[n] != current[n]], [], 'replace these files in speclens/ci/')

    def test_the_version_matches_the_changelog(self):
        latest = re.search(r'^\| (\d+\.\d+\.\d+) \|', (ROOT / 'CHANGELOG.md').read_text(encoding='utf8'), re.M)[1]
        self.assertIn(f"VERSION = '{latest}'", (ROOT / 'tools/speclens/docs_ci.py').read_text(encoding='utf8'))

    def test_the_unpacked_skill_passes_its_own_tests(self):
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(SKILL) as package:
                package.extractall(tmp)
            args = [sys.executable, '-B', '-m', 'unittest', 'test_skill', 'test_audit']
            run = subprocess.run(args, cwd=Path(tmp) / 'speclens/scripts', capture_output=True, encoding='utf8')
            self.assertEqual(run.returncode, 0, run.stderr[-2000:])


if __name__ == '__main__':
    unittest.main()
