import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from tab_order import ReorderableNotebook


@unittest.skipUnless(os.environ.get('DISPLAY') or os.name == 'nt', 'GUI display required')
class TabOrderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / 'ui_preferences.json'
        self.root = tk.Tk()
        self.root.geometry('800x400')
        self.notebook = ReorderableNotebook(self.root, self.path)
        self.notebook.pack(fill='both', expand=True)
        self.pages = {key: ttk.Frame(self.notebook) for key in ('videos', 'files', 'websites', 'schedules')}
        for key, page in self.pages.items():
            self.notebook.add(page, text=key.title())
        self.notebook.restore_order(self.pages)
        self.root.update()

    def tearDown(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass
        self.temporary.cleanup()

    def position(self, page):
        index = self.notebook.index(page)
        for y in range(1, 50):
            xs = [x for x in range(self.notebook.winfo_width()) if self.notebook.tab_at(x, y) == index]
            if xs:
                x = (xs[0]+xs[-1])//2
                ys = [row for row in range(1, 60) if self.notebook.tab_at(x, row) == index]
                return x, (ys[0]+ys[-1])//2
        self.fail('Tab header not visible')

    def event(self, name, xy):
        self.notebook.event_generate(name, x=xy[0], y=xy[1])
        self.root.update()

    def drag(self, source, target):
        start, end = self.position(source), self.position(target)
        self.event('<ButtonPress-1>', start)
        self.event('<B1-Motion>', end)
        self.event('<ButtonRelease-1>', end)

    def test_drag_both_directions_preserves_selection_and_saves(self):
        self.drag(self.pages['websites'], self.pages['videos'])
        self.assertEqual(self.notebook.tabs()[0], str(self.pages['websites']))
        self.assertEqual(self.notebook.select(), str(self.pages['websites']))
        self.assertEqual(json.loads(self.path.read_text())['tab_order'],
                         ['websites', 'videos', 'files', 'schedules'])
        self.drag(self.pages['websites'], self.pages['schedules'])
        self.assertEqual(self.notebook.tabs()[-1], str(self.pages['websites']))
        self.notebook.restore_order(self.pages)
        self.assertEqual(self.notebook.tabs()[-1], str(self.pages['websites']))
        other = ReorderableNotebook(self.root, self.path)
        other_pages = {key: ttk.Frame(other) for key in self.pages}
        for key, page in other_pages.items():
            other.add(page, text=key)
        other.restore_order(other_pages)
        self.assertEqual([other.tab_ids[p] for p in other.tabs()],
                         ['videos', 'files', 'schedules', 'websites'])

    def test_click_keyboard_and_cancel_do_not_reorder(self):
        original = self.notebook.tabs()
        pos = self.position(self.pages['files'])
        self.event('<ButtonPress-1>', pos); self.event('<ButtonRelease-1>', pos)
        self.assertEqual(self.notebook.select(), str(self.pages['files']))
        self.notebook.focus_force(); self.notebook.event_generate('<Right>'); self.root.update()
        self.assertEqual(self.notebook.select(), str(self.pages['websites']))
        for cancel in ('<Escape>', 'outside'):
            self.event('<ButtonPress-1>', self.position(self.pages['schedules']))
            end = self.position(self.pages['videos'])
            self.event('<B1-Motion>', end)
            self.assertNotEqual(self.notebook.tabs(), original)
            if cancel == 'outside':
                self.event('<ButtonRelease-1>', (30, 200))
            else:
                self.notebook.event_generate(cancel); self.root.update()
                self.event('<ButtonRelease-1>', end)
            self.assertEqual(self.notebook.tabs(), original)
        self.assertFalse(self.path.exists())

    def test_saved_order_handles_unknown_duplicate_and_invalid_values(self):
        self.path.write_text(json.dumps({'tab_order': ['schedules', 'unknown', 'schedules', {}, 'videos'],
                                         'other_preference': True}))
        self.notebook.restore_order(self.pages)
        self.assertEqual([self.notebook.tab_ids[p] for p in self.notebook.tabs()],
                         ['schedules', 'videos', 'files', 'websites'])
        self.notebook.save_order()
        self.assertTrue(json.loads(self.path.read_text())['other_preference'])
        for text in ('broken JSON', '[]', '{"tab_order":false}'):
            self.path.write_text(text)
            self.notebook.restore_order(self.pages)
            self.assertEqual(len(self.notebook.tabs()), 4)

    def test_failed_save_preserves_previous_preferences(self):
        self.notebook.save_order()
        previous = self.path.read_bytes()
        errors = []
        self.notebook.on_save_error = errors.append
        with patch('tab_order.os.replace', side_effect=PermissionError('file locked')):
            self.drag(self.pages['schedules'], self.pages['videos'])
        self.assertEqual(self.path.read_bytes(), previous)
        self.assertEqual(len(errors), 1)
        self.assertEqual(list(self.path.parent.glob('ui-preferences-*.tmp')), [])

    def test_application_restores_tabs_without_changing_engine_settings(self):
        from app import App
        self.notebook.destroy()
        for reopening in (False, True):
            if reopening:
                self.root = tk.Tk()
            app = App(self.root, Path(self.temporary.name))
            try:
                self.root.update()
                self.notebook = app.tabs
                if not reopening:
                    before = [engine.store.settings() for engine in
                              (app.engine, app.files.engine, app.websites.engine)]
                    pages = {app.tabs.tab(p, 'text').strip(): p for p in app.tabs.tabs()}
                    self.drag(pages['Schedules'], pages['Video downloads'])
                    self.assertEqual([engine.store.settings() for engine in
                                      (app.engine, app.files.engine, app.websites.engine)], before)
                self.assertEqual(app.tabs.tab(app.tabs.tabs()[0], 'text').strip(), 'Schedules')
                self.assertEqual(len(app.tabs.tabs()), 7)
                self.assertEqual(len(app.schedule_panels), 3)
            finally:
                for task in self.root.tk.splitlist(self.root.tk.call('after', 'info')):
                    self.root.after_cancel(task)
                app.close(); app.tick()
