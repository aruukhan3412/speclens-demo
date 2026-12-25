"""The downloadable skill holds the current checker and works on its own."""

import os
import re
import shutil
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

    def test_a_clean_installation_works_end_to_end(self):
        """In a folder without this repository: write a report, recheck it, then install the GitHub check in a new project."""
        with tempfile.TemporaryDirectory() as tmp:
            home, project, before = Path(tmp) / 'speclens', Path(tmp) / 'project', Path(tmp) / 'before'
            with zipfile.ZipFile(SKILL) as package:
                package.extractall(tmp)
            env = {k: v for k, v in os.environ.items() if k in ('PATH', 'SYSTEMROOT', 'LANG')} | {'PYTHONIOENCODING': 'utf8'}

            def run(*args, text=None):
                done = subprocess.run(
                    [sys.executable, '-B', *map(str, args)], cwd=tmp, env=env, input=text, capture_output=True, encoding='utf8'
                )
                self.assertNotIn('Traceback', done.stderr)
                return done

            demo = (home / 'references/demo.json').read_text(encoding='utf8')
            first = run(home / 'scripts/visual.py', 'first.html', text=demo)
            self.assertEqual(first.returncode, 0, first.stderr)
            again = run(home / 'scripts/visual.py', 'second.html', '--previous', 'first.html', text=demo)
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertIn('</html>', (Path(tmp) / 'second.html').read_text(encoding='utf8'))

            # The steps of references/ci.md.
            sample = home / 'assets/ci'
            shutil.copytree(home / 'ci', project / 'tools/speclens')
            (project / '.github/workflows').mkdir(parents=True)
            (project / 'docs').mkdir()
            shutil.copy(sample / 'speclens.yml', project / '.github/workflows/speclens.yml')
            shutil.copy(sample / 'speclens.json', project / 'speclens.json')
            for name in ('pricing.md', 'help.md'):
                shutil.copy(sample / name, project / 'docs' / name)
            shutil.copytree(project, before)
            check = [before / 'tools/speclens/docs_ci.py', '--root', project, '--base', before, '--out']
            self.assertEqual(run(*check, 'same').returncode, 0)
            page = project / 'docs/pricing.md'
            text = page.read_text(encoding='utf8')
            changed = re.sub(r'(最多导出 )\d+', r'\g<1>987', text)
            self.assertNotEqual(changed, text)
            page.write_text(changed, encoding='utf8')
            self.assertEqual(run(*check, 'wrong').returncode, 1)


if __name__ == '__main__':
    unittest.main()
