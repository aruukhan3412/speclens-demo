"""Offline end-to-end checks on a disposable local history, never a network clone."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

BENCH = Path(__file__).resolve().parents[1] / 'benchmark'


class Benchmark(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.snapshot = self.root / 'neon'
        self.docs = self.snapshot / 'content/docs'
        self.docs.mkdir(parents=True)
        self.rules = self.root / 'rules.json'
        self.sources = ['content/docs/price.md', 'content/docs/帮助.mdx']
        self.rules.write_text(json.dumps([dict(
            id='disk', scope='disk', sources=[
                dict(file=path, line='Storage: {value} TB', unit='TB')
                for path in self.sources])]), encoding='utf8')
        for name in self.sources:
            (self.snapshot/name).write_bytes(b'Storage: 60 TB\r\n')

    def script(self, name, *args):
        return subprocess.run([sys.executable, '-B', str(BENCH/name), self.rules, *args],
                              cwd=self.root, capture_output=True, encoding='utf8', timeout=30)

    def test_inject_distinguishes_suffixes_and_skips_ambiguous_targets(self):
        rules = json.loads(self.rules.read_text(encoding='utf8'))
        for source in rules[0]['sources']:
            source['line'] = 'Example: {_} TB, storage: {value} TB'
        self.rules.write_text(json.dumps(rules), encoding='utf8')
        for other, expected in [('160', 'number 2 / 2'), ('60', 'skipped 2 read errors 0')]:
            for name in self.sources:
                (self.snapshot/name).write_text(f'Example: {other} TB, storage: 60 TB\n', encoding='utf8')
            result = self.script('inject.py', self.snapshot)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(expected, result.stdout)
            if other == '60':
                self.assertEqual(result.stdout.count('no unique target'), 2)

    def test_mutations_are_isolated_and_read_errors_are_counted(self):
        result = self.script('inject.py', self.snapshot)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('number 2 / 2', result.stdout)
        for name in self.sources:
            self.assertEqual((self.snapshot/name).read_bytes(), b'Storage: 60 TB\r\n')
        (self.docs/'price.md').write_bytes(b'\xff\xfe')
        result = self.script('inject.py', self.snapshot)
        self.assertEqual(result.returncode, 2)
        self.assertIn('read errors 1', result.stdout)

    @unittest.skipUnless(shutil.which('git'), 'Git required for local history')
    def test_history_and_rerun(self):
        def git(*args):
            subprocess.run(['git','-c','user.email=test@example.invalid','-c','user.name=Fixture',
                            '-c','commit.gpgsign=false',*args], cwd=self.snapshot,
                           check=True, capture_output=True)
        git('init')
        git('add','.')
        git('commit','-m','initial')
        (self.docs/'帮助.mdx').write_text('Storage: 64 TB\n', encoding='utf8')
        git('commit','-am','change MDX only')
        args = ('replay.py', 'HEAD^', 'HEAD', 'events.json', '--all-docs')
        result = self.script(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.root/'events.json'
        original = output.read_bytes()
        self.assertIn('conflict', [event['now'] for event in json.loads(original)])
        self.assertNotEqual(self.script(*args).returncode, 0)
        self.assertEqual(output.read_bytes(), original)
