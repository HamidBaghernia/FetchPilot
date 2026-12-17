import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest

from app import App


@unittest.skipUnless(os.environ.get('DISPLAY') or os.name == 'nt', 'GUI display required')
class ScrollableTabsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = tk.Tk()
        self.app = App(self.root, Path(self.temporary.name))
        self.root.update()

    def tearDown(self):
        for task in self.root.tk.splitlist(self.root.tk.call('after', 'info')):
            self.root.after_cancel(task)
        self.app.close(); self.app.tick()
        self.temporary.cleanup()

    def select(self, key):
        page = self.app.scroll_pages[key]
        self.app.tabs.select(page.master)
        self.root.update()
        return page

    def test_every_tab_has_reachable_bottom_and_automatic_scrollbar(self):
        self.root.maxsize(3000, 3000)
        self.root.minsize(890, 300)
        for geometry in ('1250x830', '890x400', '890x650', '1250x1500', '890x650'):
            self.root.geometry(geometry)
            for key in self.app.scroll_pages:
                with self.subTest(tab=key, size=geometry):
                    page = self.select(key)
                    self.assertTrue(page.canvas.winfo_ismapped())
                    self.assertTrue(page.content.winfo_ismapped())
                    self.assertEqual(bool(page.scrollbar.winfo_ismapped()),
                                     page.content.winfo_reqheight() > page.canvas.winfo_height())
                    if geometry == '890x400':
                        self.assertTrue(page.scrollbar.winfo_ismapped())
                    elif geometry == '1250x1500':
                        self.assertFalse(page.scrollbar.winfo_ismapped())
                    page.canvas.yview_moveto(1); self.root.update()
                    bottom = max(w.winfo_rooty()+w.winfo_height() for w in page.content.winfo_children())
                    self.assertLessEqual(bottom, page.canvas.winfo_rooty()+page.canvas.winfo_height()+1)

    def test_settings_wheel_does_not_change_values_or_scroll_another_tab(self):
        self.root.geometry('890x650')
        other = self.select('website_downloads')
        other.canvas.yview_moveto(0)
        page = self.select('video_settings')
        controls = [w for w in page.content.winfo_children() if w.winfo_class() == 'TCombobox']
        before = {key: value.get() for key, value in self.app.vars.items()}
        for fraction, delta in ((0, 120), (1, -120), (0, -120)):
            for control in controls:
                page.canvas.yview_moveto(fraction)
                control.event_generate('<MouseWheel>', delta=delta); self.root.update()
        self.assertGreater(page.canvas.yview()[0], 0)
        self.assertEqual({key: value.get() for key, value in self.app.vars.items()}, before)
        self.assertEqual(other.canvas.yview()[0], 0)

    def test_keyboard_focus_reveals_bottom_settings_controls(self):
        self.root.geometry('890x650')
        page = self.select('video_settings')
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        save = next(w for w in descendants(page.content)
                    if w.winfo_class() == 'TButton' and w.cget('text') == 'Save / apply settings')
        page.canvas.yview_moveto(0)
        save.focus_force(); self.root.update()
        self.assertGreater(page.canvas.yview()[0], 0)
        self.assertGreaterEqual(save.winfo_rooty(), page.canvas.winfo_rooty())
        self.assertLessEqual(save.winfo_rooty()+save.winfo_height(),
                             page.canvas.winfo_rooty()+page.canvas.winfo_height()+1)
        page = self.select('video_downloads')
        self.app.paste.focus_force(); self.root.update()
        self.assertGreaterEqual(self.app.paste.winfo_rooty(), page.canvas.winfo_rooty())
        self.assertLessEqual(self.app.paste.winfo_rooty()+self.app.paste.winfo_height(),
                             page.canvas.winfo_rooty()+page.canvas.winfo_height()+1)
