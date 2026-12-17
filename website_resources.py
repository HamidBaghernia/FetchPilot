"""Read-only, paginated resource view for a website mirror. Never changes crawl state."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import time
import tkinter as tk
from tkinter import ttk

from website_core import digest

PAGE_SIZE = 200
STATES = {'Queued': 'pending', 'Downloading': 'fetching', 'Completed': 'done',
          'Redirected': 'redirect', 'Skipped': 'skipped', 'Failed': 'failed'}
COLS = [('url', 'Resource URL', 340), ('state', 'Status', 100),
        ('received', 'Received', 90), ('expected', 'Size', 90),
        ('percent', 'Progress', 80), ('path', 'Local path', 220),
        ('error', 'Details', 220)]


def open_progress_metadata(path):
    """Allow the worker to remove a completed progress snapshot while it is read."""
    if os.name != 'nt':
        return Path(path).open('r', encoding='utf-8')
    import ctypes
    from ctypes import wintypes
    import msvcrt
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    # GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, OPEN_EXISTING.
    handle = kernel.CreateFileW(str(path), 0x80000000, 7, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY)
    except Exception:
        kernel.CloseHandle(handle)
        raise
    try:
        return os.fdopen(descriptor, 'r', encoding='utf-8')
    except Exception:
        os.close(descriptor)
        raise


def resource_page(job, status='All', search='', page=0, page_size=PAGE_SIZE):
    """Return (total matching, actual page, rows). Short read-only WAL snapshot.

    Does not instantiate Manifest, which would reset fetching rows to pending.
    Old manifests are supported without migration.
    """
    private = Path(job['output']) / '.vq-mirror'
    manifest = private / 'manifest.sqlite3'
    page_size = max(1, min(500, int(page_size)))
    search = search.strip().lower()
    if not manifest.is_file():
        # The seed is already queued in the project database, even before crawling.
        url = job['url']
        row = dict(url=url, state='pending', path='', size=0, error='', alias='')
        rows = [row] if status in ('All', 'Queued') and search in url.lower() else []
        total, page = len(rows), 0
    else:
        clauses, args = [], []
        if status in STATES:
            clauses.append('state=?'); args.append(STATES[status])
        if search:
            clauses.append('(instr(lower(url),?)>0 OR instr(lower(path),?)>0)')
            args.extend((search, search))
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        # No immutable=1: that would ignore uncheckpointed WAL updates.
        with closing(sqlite3.connect(manifest.resolve().as_uri()+'?mode=ro', uri=True, timeout=.05)) as db:
            db.row_factory = sqlite3.Row
            db.execute('BEGIN')
            total = db.execute('SELECT COUNT(*) FROM resources'+where, args).fetchone()[0]
            page = max(0, min(int(page), max(0, (total-1)//page_size)))
            # Keep current transfers first and otherwise use discovery order.
            rows = [dict(r) for r in db.execute('SELECT url,state,path,size,error,alias FROM resources'+where+
                    " ORDER BY CASE state WHEN 'fetching' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END,rowid LIMIT ? OFFSET ?",
                    (*args, page_size, page*page_size))]
    for r in rows:
        state = r['state']; part = private / 'parts' / digest(r['url'])
        r['received'] = r['size'] if state == 'done' else 0
        r['expected'] = r['size'] if state == 'done' else None
        if state in ('pending', 'fetching', 'failed', 'skipped'):
            try:
                r['received'] = part.stat().st_size
                with open_progress_metadata(part.with_suffix('.json')) as stream:
                    meta = json.load(stream)
                size = meta.get('expected')
                if meta.get('url') == r['url'] and type(size) is int and size >= r['received']:
                    r['expected'] = size
            except (OSError, ValueError):
                pass  # Worker may be replacing the partial file right now.
        r['percent'] = (100.0 if state == 'done' else
                        100*r['received']/r['expected'] if r['expected'] else None)
        r['label'] = next((name for name, value in STATES.items() if value == state), state)
        if state == 'pending' and job['state'] in ('Paused', 'Pausing'):
            r['label'] = 'Paused'
        if r['alias'] and not r['error']:
            r['error'] = 'Redirect to ' + r['alias']
    return total, page, rows


class ResourcePanel:
    def __init__(self, parent, owner):
        self.owner = owner; self.job_id = None; self.page = 0; self.last = 0
        self.filter = tk.StringVar(value='All'); self.search = tk.StringVar()
        self.title = tk.StringVar(value='Select a website to see its resources')
        self.count = tk.StringVar(); self.detail = tk.StringVar()
        self.frame = ttk.Frame(parent, padding=(0, 3))
        f = self.frame; f.columnconfigure(0, weight=1); f.rowconfigure(2, weight=1)
        ttk.Label(f, textvariable=self.title).grid(row=0, column=0, sticky='w')
        bar = ttk.Frame(f); bar.grid(row=1, column=0, sticky='ew', pady=(3, 3))
        ttk.Label(bar, text='Resources:').pack(side='left')
        ttk.Combobox(bar, textvariable=self.filter, values=['All', *STATES], state='readonly', width=14).pack(side='left', padx=4)
        ttk.Label(bar, text='Search:').pack(side='left')
        ttk.Entry(bar, textvariable=self.search, width=19).pack(side='left', padx=4)
        ttk.Button(bar, text='Copy URL', command=self.copy).pack(side='left', padx=4)
        self.next = ttk.Button(bar, text='Next ›', command=lambda: self.turn(1)); self.next.pack(side='right')
        self.prev = ttk.Button(bar, text='‹ Prev', command=lambda: self.turn(-1)); self.prev.pack(side='right')
        ttk.Label(bar, textvariable=self.count).pack(side='right', padx=5)
        table = ttk.Frame(f); table.grid(row=2, column=0, sticky='nsew'); table.rowconfigure(0, weight=1); table.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=[c[0] for c in COLS], show='headings', selectmode='extended', height=5)
        for key, label, width in COLS:
            self.tree.heading(key, text=label); self.tree.column(key, width=width, minwidth=60, stretch=key=='url')
        self.tree.grid(row=0, column=0, sticky='nsew')
        v = ttk.Scrollbar(table, orient='vertical', command=self.tree.yview); v.grid(row=0,column=1,sticky='ns')
        h = ttk.Scrollbar(table, orient='horizontal', command=self.tree.xview); h.grid(row=1,column=0,sticky='ew')
        self.tree.configure(yscrollcommand=v.set, xscrollcommand=h.set)
        for state, color in [('Downloading','#225bc5'),('Completed','#13734c'),('Failed','#b42318'),('Skipped','#a65e00')]:
            self.tree.tag_configure(state, foreground=color)
        ttk.Label(f, textvariable=self.detail, wraplength=950, style='Muted.TLabel').grid(row=3,column=0,sticky='w')
        self.tree.bind('<<TreeviewSelect>>', self.show_detail)
        self.filter.trace_add('write', self.changed); self.search.trace_add('write', self.changed)
        self.prev.state(['disabled']); self.next.state(['disabled'])
        self.urls = {}

    def changed(self, *_):
        self.page = 0; self.refresh(force=True)

    def turn(self, delta):
        self.page += delta; self.refresh(force=True)

    def copy(self):
        urls = [self.urls[i] for i in self.tree.selection() if i in self.urls]
        if urls:
            self.tree.clipboard_clear(); self.tree.clipboard_append('\n'.join(urls))

    def show_detail(self, *_):
        selected = self.tree.selection()
        vals = self.tree.item(selected[0], 'values') if selected else ()
        self.detail.set((vals[0] + (' • '+vals[-1] if vals[-1] else '')) if vals else '')

    def refresh(self, force=False):
        ids = self.owner.selection(); visible = self.owner.tree.get_children()
        # Show selected project, otherwise the first active or first visible project.
        chosen = ids[0] if ids else next((i for i in visible if i in self.owner.engine.workers), visible[0] if visible else None)
        if chosen != self.job_id:
            self.job_id = chosen; self.page = 0; force = True
            self.tree.delete(*self.tree.get_children()); self.urls.clear(); self.detail.set('')
        now = time.monotonic()
        if not force and now-self.last < .75: return
        self.last = now
        job = self.owner.store.get(chosen) if chosen else None
        if not job:
            self.title.set('Select a website to see its resources'); self.count.set('0 resources')
            self.prev.state(['disabled']); self.next.state(['disabled']); return
        self.title.set('Website resources — '+job['url'])
        try:
            total, self.page, rows = resource_page(job, self.filter.get(), self.search.get(), self.page)
        except (sqlite3.Error, OSError):
            self.count.set('Manifest busy; retrying…'); return
        self.count.set(f'{self.page*PAGE_SIZE+1}–{self.page*PAGE_SIZE+len(rows)} / {total}' if total else '0 resources')
        self.prev.state(['!disabled'] if self.page else ['disabled'])
        self.next.state(['!disabled'] if (self.page+1)*PAGE_SIZE<total else ['disabled'])
        order=[]; urls={}; size=self.owner._byte_size
        for r in rows:
            i=digest(r['url']); order.append(i); urls[i]=r['url']
            values=(r['url'],r['label'],size(r['received']) if r['received'] else '0 B',size(r['expected']) if r['expected'] is not None else '—',f"{r['percent']:.1f}%" if r['percent'] is not None else '—',r['path'],r['error'])
            if self.tree.exists(i):
                if tuple(map(str,self.tree.item(i,'values'))) != tuple(map(str,values)):
                    self.tree.item(i,values=values,tags=(r['label'],))
            else: self.tree.insert('', 'end', iid=i, values=values, tags=(r['label'],))
        for i in self.tree.get_children():
            if i not in urls: self.tree.delete(i)
        if self.tree.get_children() != tuple(order):
            for n,i in enumerate(order):
                if self.tree.index(i)!=n: self.tree.move(i,'',n)
        self.urls=urls; self.show_detail()
