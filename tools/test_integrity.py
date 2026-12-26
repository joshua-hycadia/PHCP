#!/usr/bin/env python3
# Copyright (c) 2026 Hycadia Pty Ltd
# SPDX-License-Identifier: MIT

"""Calculation and file integrity at the command line and in the editor."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hardycross import ModelError, editor, fileio, pipedata, results


class Integrity(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.model = self.folder / 'branch.phc'
        self.model.write_bytes((ROOT / 'examples/07_pipe_database_demo.phc').read_bytes())
        self.db = self.folder / 'pipes.dat'
        self.original = (ROOT / 'data/pipes.dat').read_bytes()
        self.db.write_bytes(self.original)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / 'phcp'), str(self.model), *args],
                              cwd=self.folder, capture_output=True, text=True, encoding='utf-8',
                              env=dict(os.environ, PHCP_DATABASE_DIR=str(self.folder)))

    def test_bad_elbow(self):
        for value in (b'oops', b'', b'1.5x', b'NaN', b'1e999', b'-1', b'0'):
            with self.subTest(value=value):
                self.db.write_bytes(self.original.replace(b'|100|3.0', b'|100|' + value, 1))
                run = self.cli('--json')
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn('pipes.dat line ', run.stderr)
                self.assertEqual(json.loads(run.stdout)['status'], 'error')

    def test_supply_margin(self):
        source = (ROOT / 'examples/01_single_branch.phc').read_text()
        self.model.write_text(source.replace('METHOD    HW', 'METHOD    HW\nOPTION SUPPLY_MARGIN 1000'))
        for args in ([], ['--strict'], ['--json'], ['--json', '--strict'], ['report.txt'], ['--save']):
            with self.subTest(args=args):
                run = self.cli(*args)
                self.assertEqual(run.returncode, 4 if '--strict' in args else 0, run.stderr)
                if '--json' in args:
                    self.assertEqual(json.loads(run.stdout)['acceptance'], 'NONCOMPLIANT')
                else:
                    self.assertIn('# acceptance NONCOMPLIANT', run.stdout)
        self.assertIn('NONCOMPLIANT', (self.folder / 'report.txt').read_text())
        self.assertIn('ACCEPTANCE NONCOMPLIANT', self.model.read_text(encoding='utf-8'))

    def test_path_collisions(self):
        before = self.model.read_bytes()
        for args in (['./branch.phc'], ['--report', 'branch.phc'], ['--annotate', 'branch.phc'],
                     ['out.txt', '--annotate', './out.txt']):
            self.assertEqual(self.cli(*args).returncode, 2)
            self.assertEqual(before, self.model.read_bytes())
        with self.assertRaises(ModelError):
            editor.write_report_file({}, True, str(self.model), str(self.model))
        self.assertEqual(before, self.model.read_bytes())

    def test_hard_link(self):
        try:
            os.link(self.model, self.folder / 'alias.pdf')
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertEqual(self.cli('alias.pdf').returncode, 2)

    def test_interrupted_save(self):
        before = self.model.read_bytes()
        with self.assertRaises(OSError):
            with fileio.atomic_write(self.model) as out:
                out.write('partial')
                raise OSError('write interrupted')
        self.assertEqual(before, self.model.read_bytes())
        self.assertEqual(self.cli('--save').returncode, 0)
        self.assertEqual(before, (self.folder / 'branch.phc.bak').read_bytes())

    def test_results_track_database_and_version(self):
        self.assertEqual(self.cli('--save').returncode, 0)
        saved = self.model.read_text(encoding='utf-8')
        with patch.object(pipedata, 'path', return_value=str(self.db)):
            self.assertEqual(results.status(saved), 'CURRENT')
            with patch.object(results, 'VERSION', 'other'):
                self.assertEqual(results.status(saved), 'ENGINE_CHANGED')
            self.db.write_bytes(self.original + b'\n# new issue\n')
            self.assertEqual(results.status(saved), 'DATABASE_CHANGED')
            self.db.unlink()
            self.assertEqual(results.status(saved), 'UNVERIFIED')


if __name__ == '__main__':
    unittest.main()
