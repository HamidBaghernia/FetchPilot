"""Draggable notebook tabs with preferences scoped to the user's data folder."""
import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk


class ReorderableNotebook(ttk.Notebook):
    def __init__(self, parent, preferences_path, on_save_error=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.preferences_path = Path(preferences_path)
        self.on_save_error = on_save_error
        self.tab_ids = {}
        self.preferences = {}
        self.drag_tab = None
        self.dragging = False
        self.bind('<ButtonPress-1>', self.press, add='+')
        self.bind('<B1-Motion>', self.motion, add='+')
        self.bind('<ButtonRelease-1>', self.release, add='+')
        self.bind('<Escape>', self.cancel, add='+')

    def restore_order(self, tabs):
        """Use stable identifiers so labels and future new tabs can change."""
        self.tab_ids = {str(widget): key for key, widget in tabs.items()}
        try:
            saved = json.loads(self.preferences_path.read_text(encoding='utf-8'))
            self.preferences = saved if isinstance(saved, dict) else {}
        except (OSError, ValueError):
            self.preferences = {}
        order = self.preferences.get('tab_order', [])
        if not isinstance(order, list):
            return
        by_id = {key: widget for widget, key in self.tab_ids.items()}
        wanted = []
        for key in order:
            if isinstance(key, str) and key in by_id and by_id[key] not in wanted:
                wanted.append(by_id[key])
        for index, widget in enumerate(wanted):
            self.insert(index, widget)

    def tab_at(self, x, y):
        try:
            return self.index(f'@{x},{y}')
        except tk.TclError:
            return None

    def press(self, event):
        self.cancel()
        index = self.tab_at(event.x, event.y)
        if index is not None:
            self.drag_tab = self.tabs()[index]
            self.start_x = event.x
            self.original_order = self.tabs()
            self.original_cursor = self.cget('cursor')
        # Let the normal notebook binding select/focus a clicked tab.

    def motion(self, event):
        if self.drag_tab is None:
            return
        if not self.dragging:
            if abs(event.x - self.start_x) < 6:
                return
            self.dragging = True
            self.configure(cursor='fleur')
        target = self.tab_at(event.x, event.y)
        current = self.index(self.drag_tab)
        if target is not None and target != current:
            # Cross the target's midpoint before moving. This avoids jitter
            # when neighboring tabs have different widths.
            low, high = 0, event.x
            while low < high:
                mid = (low + high) // 2
                if self.tab_at(mid, event.y) == target:
                    high = mid
                else:
                    low = mid + 1
            left = low
            low, high = event.x, self.winfo_width()
            while low < high:
                mid = (low + high) // 2
                if self.tab_at(mid, event.y) == target:
                    low = mid + 1
                else:
                    high = mid
            midpoint = (left + low - 1) // 2
            if (target < current and event.x <= midpoint) or (target > current and event.x >= midpoint):
                self.insert(target, self.drag_tab)
        return 'break'

    def release(self, event):
        if not self.dragging:
            self.drag_tab = None
            return
        if self.tab_at(event.x, event.y) is None:
            return self.cancel()
        changed = self.tabs() != self.original_order
        self.configure(cursor=self.original_cursor)
        self.drag_tab = None
        self.dragging = False
        if changed:
            self.save_order()
        return 'break'

    def cancel(self, event=None):
        active = self.dragging
        if active:
            for index, widget in enumerate(self.original_order):
                self.insert(index, widget)
            self.configure(cursor=self.original_cursor)
        self.drag_tab = None
        self.dragging = False
        if active:
            return 'break'

    def save_order(self):
        self.preferences['tab_order'] = [self.tab_ids[widget] for widget in self.tabs()]
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                    dir=self.preferences_path.parent, prefix='ui-preferences-', suffix='.tmp',
                    delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(self.preferences, stream, indent=2)
                stream.write('\n')
            os.replace(temporary, self.preferences_path)
        except OSError as exc:
            if self.on_save_error:
                self.on_save_error(f'Tab order changed, but could not be saved: {exc}')
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass  # A failed preference save must not interrupt the UI.
