import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import tkinter as tk

from branding import APP_NAME, VERSION, ASSETS, CONTACT_EMAIL, CONTACT_URL
from core import data_dir
from app import App

class BrandingTests(unittest.TestCase):
    def test_existing_data_location(self):
        key = 'LOCALAPPDATA' if os.name == 'nt' else 'XDG_DATA_HOME'
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {key: tmp}):
            self.assertEqual(data_dir(), Path(tmp) / 'VideoQueue')

    def test_assets_and_version(self):
        self.assertEqual(APP_NAME, 'FetchPilot')
        self.assertEqual(VERSION, '2.3.3')
        with (ASSETS / 'fetchpilot.ico').open('rb') as f:
            self.assertEqual(f.read(4), b'\x00\x00\x01\x00')
            self.assertGreaterEqual(int.from_bytes(f.read(2), 'little'), 4)
        self.assertTrue((ASSETS / 'fetchpilot.svg').is_file())

    def test_contact_opens_mail_client(self):
        self.assertEqual(CONTACT_EMAIL, 'baghernia@gmail.com')
        self.assertTrue(CONTACT_URL.startswith('mailto:' + CONTACT_EMAIL))
        with patch('app.webbrowser.open', return_value=True) as launch:
            App.contact_developer(None)
            launch.assert_called_once_with(CONTACT_URL)

    def test_contact_fallback(self):
        from types import SimpleNamespace
        fake = SimpleNamespace(root=None)
        with patch('app.webbrowser.open', return_value=False), patch('app.messagebox.showinfo') as dialog:
            App.contact_developer(fake)
            self.assertIn(CONTACT_EMAIL, dialog.call_args.args[1])

    def test_window_icon_and_header(self):
        try: root = tk.Tk()
        except tk.TclError as exc: self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as tmp:
            app = None
            try:
                root.withdraw()
                app = App(root, Path(tmp))
                root.update_idletasks()
                self.assertIn('FetchPilot 2.3.3', root.title())
                self.assertEqual(app.brand_icon.width(), 32)
                self.assertEqual(app.brand_icon.height(), 32)
                self.assertEqual(len(root._fetchpilot_icons), 4)
                def descend(w):
                    for c in w.winfo_children():
                        yield c
                        yield from descend(c)
                self.assertTrue(any(str(w.cget('text')) == APP_NAME for w in descend(root) if 'text' in w.keys()))
                self.assertTrue(any(CONTACT_EMAIL in str(w.cget('text')) for w in descend(root) if 'text' in w.keys()))
                for name in ('queue.sqlite3','file_queue.sqlite3','website_queue.sqlite3'):
                    self.assertTrue((Path(tmp) / name).exists())
            finally:
                if app is not None:
                    for task in root.tk.splitlist(root.tk.call('after','info')): root.after_cancel(task)
                    app.close(); app.tick()
                else:
                    root.destroy()
