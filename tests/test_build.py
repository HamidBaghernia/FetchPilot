import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import build_windows as build
import core

class BuildCompatibilityTests(unittest.TestCase):
    def test_source_downloader(self):
        with patch.object(sys, 'frozen', False, create=True):
            self.assertEqual(core.downloader_command(), [sys.executable, '-u', '-m', 'yt_dlp'])
            self.assertEqual(core.downloader_command('gallery-dl'), [sys.executable, '-u', '-m', 'gallery_dl'])

    def test_frozen_gallery_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); (root / 'tools').mkdir()
            tool = root / 'tools' / ('gallery-dl.exe' if os.name == 'nt' else 'gallery-dl')
            tool.touch()
            with patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'executable', str(root / 'FetchPilot.exe')):
                self.assertEqual(core.downloader_command('gallery-dl'), [str(tool)])
                self.assertTrue(core.downloader_available('gallery-dl'))

    def test_frozen_downloader_beside_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / 'tools').mkdir()
            tool = root / 'tools' / ('yt-dlp.exe' if os.name == 'nt' else 'yt-dlp')
            tool.touch()
            with patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'executable', str(root / 'FetchPilot.exe')):
                self.assertEqual(core.downloader_command(), [str(tool)])
                self.assertTrue(core.downloader_available())
                self.assertEqual(core.executable('ffmpeg', 'custom.exe'), 'custom.exe')

    def test_frozen_missing_tool(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'executable', str(Path(tmp) / 'FetchPilot.exe')), patch('core.shutil.which', return_value=None):
            self.assertFalse(core.downloader_available())
            with self.assertRaisesRegex(RuntimeError, 'Missing yt-dlp'):
                core.downloader_command()

    def test_build_tools_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'tools').mkdir()
            local = root / 'tools' / 'yt-dlp.exe'
            local.touch()
            with patch('build_windows.shutil.which', side_effect=lambda n: str(root / 'path' / n) if n == 'deno.exe' else None):
                self.assertEqual(build.find_tools(root), {'yt-dlp': local.resolve(), 'deno': (root / 'path' / 'deno.exe').resolve()})

    def test_build_arguments(self):
        args = build.pyinstaller_args()
        for flag in ('--onedir', '--windowed', '--hidden-import', 'socks', 'yt_dlp'):
            self.assertIn(flag, args)
        self.assertTrue(args[args.index('--add-data') + 1].endswith(':assets'))
        self.assertIn(str(build.ROOT / 'downloader_plugins') + ':downloader_plugins', args)
        self.assertTrue(args[args.index('--specpath') + 1].endswith('build'))
