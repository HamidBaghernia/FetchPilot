"""A page that expands to its viewport and scrolls when content will not fit."""
import tkinter as tk
from tkinter import ttk


class VerticalScrollPage(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, bg='#eef2f7',
                                width=1, height=1, takefocus=True)
        self.scrollbar = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.content = ttk.Frame(self.canvas)
        self.window = self.canvas.create_window(0, 0, anchor='nw', window=self.content)
        self.canvas.bind('<Configure>', self.layout)
        self.content.bind('<Configure>', self.layout)
        for key, direction in (('<Prior>', -1), ('<Next>', 1)):
            self.canvas.bind(key, lambda _, d=direction: self.canvas.yview_scroll(d, 'pages'))
        self.canvas.bind('<Home>', lambda _: self.canvas.yview_moveto(0))
        self.canvas.bind('<End>', lambda _: self.canvas.yview_moveto(1))

    def layout(self, event=None):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        needed = self.content.winfo_reqheight()
        self.canvas.itemconfigure(self.window, width=width, height=max(height, needed))
        self.canvas.configure(scrollregion=(0, 0, width, max(height, needed)))
        if needed > height:
            if not self.scrollbar.winfo_manager():
                self.scrollbar.pack(side='right', fill='y', before=self.canvas)
        else:
            self.scrollbar.pack_forget()
            self.canvas.yview_moveto(0)

    def bind_mousewheel(self):
        # Bind only this page, so hidden tabs and popup lists are unaffected.
        def bind(widget):
            for event in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
                widget.bind(event, self.mousewheel, add='+')
            if widget not in (self, self.canvas, self.scrollbar):
                widget.bind('<FocusIn>', self.reveal_focus, add='+')
            for child in widget.winfo_children():
                bind(child)
        bind(self)

    def mousewheel(self, event):
        if event.state & 1:  # Keep Shift+wheel available for horizontal scrolling.
            return
        if getattr(event, 'num', None) in (4, 5):
            units = -1 if event.num == 4 else 1
        elif event.delta:
            units = -int(event.delta / 120) or (-1 if event.delta > 0 else 1)
        else:
            return
        widget = event.widget
        # Tables and text scroll themselves until reaching their top/bottom.
        if widget is not self.canvas and hasattr(widget, 'yview'):
            first, last = widget.yview()
            if (units < 0 and first > 0) or (units > 0 and last < 1):
                return
        first, last = self.canvas.yview()
        if (units < 0 and first > 0) or (units > 0 and last < 1):
            self.canvas.yview_scroll(units, 'units')
            return 'break'
        # Scrolling over a closed setting control must not change its value.
        if widget.winfo_class() in ('TCombobox', 'TSpinbox', 'Spinbox'):
            return 'break'

    def reveal_focus(self, event):
        widget = event.widget
        # Tk also sends FocusIn to ancestor frames; reveal only the actual
        # focused control, otherwise a tall ancestor can scroll it away again.
        if self.focus_get() is not widget or not widget.winfo_ismapped():
            return
        viewport = self.canvas.winfo_height()
        top = widget.winfo_rooty() - self.canvas.winfo_rooty()
        bottom = top + widget.winfo_height()
        offset = top if top < 0 else bottom - viewport if bottom > viewport else 0
        if offset:
            height = self.content.winfo_height()
            self.canvas.yview_moveto((self.canvas.canvasy(0) + offset) / max(1, height))
