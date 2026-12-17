import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import update_downloader as updater


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.exe = self.root / 'tools' / 'gallery-dl.exe'
        self.exe.parent.mkdir()
        self.exe.write_bytes(b'working original')
        self.root_patch = patch.object(updater, 'ROOT', self.root)
        self.root_patch.start()

    def tearDown(self):
        self.root_patch.stop()
        self.temporary.cleanup()

    def test_equal_fresh_package_version_needs_no_network_update(self):
        with patch.object(updater, 'version', return_value='1.32.22'), \
             patch.object(updater, 'run', side_effect=AssertionError('Unexpected update request')):
            self.assertTrue(updater.update_gallery(self.exe, '1.32.22'))
        self.assertEqual(self.exe.read_bytes(), b'working original')

    def test_failed_update_keeps_original_and_reports_network_guidance(self):
        def fail(args, **kwargs):
            Path(args[0]).write_bytes(b'broken download')
            return subprocess.CompletedProcess(args, 1)
        output = io.StringIO()
        with patch.object(updater, 'version', return_value='1.32.21'), \
             patch.object(updater, 'run', side_effect=fail), contextlib.redirect_stdout(output):
            self.assertFalse(updater.update_gallery(self.exe, '1.32.22'))
        self.assertEqual(self.exe.read_bytes(), b'working original')
        self.assertIn('existing executable was kept', output.getvalue())
        self.assertIn('HTTP_PROXY', output.getvalue())

    def test_successful_update_replaces_only_after_version_check(self):
        def succeed(args, **kwargs):
            Path(args[0]).write_bytes(b'updated executable')
            return subprocess.CompletedProcess(args, 0)
        with patch.object(updater, 'version', side_effect=['1.32.21', '1.32.22']), \
             patch.object(updater, 'run', side_effect=succeed):
            self.assertTrue(updater.update_gallery(self.exe, '1.32.22'))
        self.assertEqual(self.exe.read_bytes(), b'updated executable')

    def test_different_updated_version_is_not_installed(self):
        with patch.object(updater, 'version', side_effect=['1.32.21', '1.33.0']), \
             patch.object(updater, 'run', return_value=subprocess.CompletedProcess([], 0)):
            self.assertFalse(updater.update_gallery(self.exe, '1.32.22'))
        self.assertEqual(self.exe.read_bytes(), b'working original')

    def test_failure_is_reported_even_if_other_components_succeed(self):
        yt = self.root / 'tools' / 'yt-dlp.exe'; yt.touch()
        with patch.object(updater, 'run', return_value=subprocess.CompletedProcess([], 0)), \
             patch.object(updater, 'version', return_value='1.32.22'), \
             patch.object(updater, 'update_gallery', return_value=False):
            self.assertEqual(updater.main(), 1)


if __name__ == '__main__': unittest.main()
