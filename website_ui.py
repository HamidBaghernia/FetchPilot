"""Website pane, sharing the existing queue sorting and drag handlers via App."""
import tkinter as tk
from contextlib import closing
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import website_core as wc
import schedule as weekly
from file_core import FILE_PROXIES
from website_resources import ResourcePanel

class WebsitePaneMixin:
    def __init__(self,root,folder,q,p):
        self.root=root; self.folder=folder; self.closing=False
        self.store=wc.WebStore(folder/'website_queue.sqlite3'); self.engine=wc.WebEngine(self.store)
        self.vars={k:tk.StringVar(value=str(v)) for k,v in self.engine.settings.items() if k not in weekly.DEFAULTS and not isinstance(v,bool)}
        self.flags={k:tk.BooleanVar(value=self.engine.settings[k]) for k in ('auto_start','subdomains','query_links','scripts','sitemaps')}
        self.status=tk.StringVar(value='Ready. Enter one starting URL per website.'); self.selected_status=tk.StringVar(); self.schedule_label=tk.StringVar()
        self.filter=tk.StringVar(value='All'); self.search=tk.StringVar(); self.sort_column=None; self.sort_descending=False; self.column_titles={}
        self.drag_id=None; self.drag_origin=None; self.drag_active=False; self.drag_pointer=None; self.drag_scroll_job=None
        self.build_web(q,p); self.refresh()
        if self.flags['auto_start'].get() and not self.engine.settings['schedule_enabled']: self.engine.running=True
    def build_web(self,q,p):
        q.columnconfigure(0,weight=1); q.rowconfigure(5,weight=1)
        ttk.Label(q,text='Website starting URLs (HTTP/S; one per line)').grid(row=0,column=0,sticky='w')
        ttk.Label(q,textvariable=self.schedule_label,style='Muted.TLabel').grid(row=0,column=0,sticky='e')
        self.paste=tk.Text(q,height=3,wrap='word',font=('Segoe UI',10)); self.paste.grid(row=1,column=0,sticky='ew',pady=5)
        a=ttk.Frame(q); a.grid(row=2,column=0,sticky='ew',pady=5)
        ttk.Button(a,text='Add to queue',command=self.add,style='Primary.TButton').pack(side='left')
        ttk.Button(a,text='Import TXT…',command=self.import_txt).pack(side='left',padx=5)
        ttk.Label(a,text='Parallel websites:').pack(side='left',padx=5)
        ttk.Spinbox(a,from_=1,to=16,textvariable=self.vars['parallel'],width=4).pack(side='left')
        ttk.Button(a,text='Apply',command=self.apply).pack(side='left',padx=5)
        b=ttk.Frame(q); b.grid(row=3,column=0,sticky='ew',pady=5)
        for name,cmd in [('Start / resume all',self.start_all),('Pause all',self.engine.pause_all),('Resume selected',self.resume_selected),('Pause selected',lambda:self.engine.pause(self.selection())),('Revise / update selected',self.revise),('Remove…',self.remove)]:
            ttk.Button(b,text=name,command=cmd).pack(side='left',padx=(0,4))
        c=ttk.Frame(q); c.grid(row=4,column=0,sticky='ew')
        ttk.Label(c,text='Filter:').pack(side='left'); ttk.Combobox(c,textvariable=self.filter,values=['All','Queued','Downloading','Pausing','Paused','Failed','Completed','Completed with errors'],state='readonly',width=19).pack(side='left',padx=4)
        ttk.Label(c,text='Search:').pack(side='left'); ttk.Entry(c,textvariable=self.search,width=22).pack(side='left',padx=4)
        ttk.Button(c,text='Queue order',command=self.queue_order).pack(side='left')
        split=ttk.Panedwindow(q,orient='vertical'); split.grid(row=5,column=0,sticky='nsew',pady=5)
        table=ttk.Frame(split); split.add(table,weight=1); table.rowconfigure(0,weight=1); table.columnconfigure(0,weight=1)
        cols=[('title','Website',300),('state','Status',145),('done','Processed',85),('total','Discovered',85),('failed','Errors',65),('received','Saved size',95),('speed','Speed',90),('pct','Known %',80)]
        self.tree=ttk.Treeview(table,columns=[x[0] for x in cols],show='headings',selectmode='extended',height=6)
        for k,h,w in cols:
            self.column_titles[k]=h; self.tree.heading(k,text=h,command=lambda col=k:self.sort_by(col)); self.tree.column(k,width=w,minwidth=60,stretch=k=='title')
        self.tree.grid(row=0,column=0,sticky='nsew'); v=ttk.Scrollbar(table,orient='vertical',command=self.tree.yview); v.grid(row=0,column=1,sticky='ns'); h=ttk.Scrollbar(table,orient='horizontal',command=self.tree.xview); h.grid(row=1,column=0,sticky='ew'); self.tree.configure(yscrollcommand=v.set,xscrollcommand=h.set)
        for state,color in [('Failed','#b42318'),('Completed','#13734c'),('Completed with errors','#a65e00'),('Downloading','#225bc5')]: self.tree.tag_configure(state,foreground=color)
        self.tree.bind('<<TreeviewSelect>>',lambda _:self.on_website_selected()); self.tree.bind('<Double-1>',lambda e:self.open_selected() if self.tree.identify_region(e.x,e.y)=='cell' else None)
        for event,callback in [('<ButtonPress-1>',self.drag_press),('<B1-Motion>',self.drag_motion),('<ButtonRelease-1>',self.drag_release),('<Escape>',self.drag_cancel)]: self.tree.bind(event,callback,add='+')
        self.resources=ResourcePanel(split,self); split.add(self.resources.frame,weight=2)
        ttk.Label(q,textvariable=self.selected_status,wraplength=1050).grid(row=6,column=0,sticky='w')
        d=ttk.Frame(q); d.grid(row=7,column=0,sticky='ew',pady=5)
        for label,cb in [('Copy selected URL(s)',self.copy_urls),('Open offline website',self.open_selected),('Open site folder',self.open_site_folder),('View log / report',self.show_log)]: ttk.Button(d,text=label,command=cb).pack(side='left',padx=(0,5))
        ttk.Label(q,textvariable=self.status,style='Muted.TLabel',wraplength=1050).grid(row=8,column=0,sticky='w')
        ttk.Label(q,text='Known % is processed/discovered, not a prediction of the entire site. It can decrease as new links are found.',style='Muted.TLabel',wraplength=1050).grid(row=9,column=0,sticky='w')
        self.filter.trace_add('write',self.view_changed); self.search.trace_add('write',self.view_changed)
        p.columnconfigure(1,weight=1); p.columnconfigure(3,weight=1)
        fields=[('Destination folder','output',None),('Proxy mode','proxy_mode',list(FILE_PROXIES)),('Custom proxy URL','proxy_url',None),('Parallel sites','parallel',None),('Retries per resource','retries',None),('Rate per site (e.g. 2M)','rate',None),('Maximum page depth','max_depth',None),('Maximum URLs per site','max_urls',None),('Maximum resource MiB','max_mib',None),('Minimum request delay (s)','delay',None),('Include page URL regex','include',None),('Exclude URL regex','exclude',None)]
        for i,(label,key,values) in enumerate(fields):
            row=i//2; col=(i%2)*2; ttk.Label(p,text=label).grid(row=row,column=col,sticky='w',padx=5,pady=4)
            if key=='output':
                f=ttk.Frame(p); f.grid(row=row,column=col+1,sticky='ew'); ttk.Entry(f,textvariable=self.vars[key]).pack(side='left',fill='x',expand=True); ttk.Button(f,text='…',command=lambda:self.browse('output','dir')).pack(side='right')
            else:
                w=ttk.Combobox(p,textvariable=self.vars[key],values=values,state='readonly') if values else ttk.Entry(p,textvariable=self.vars[key]); w.grid(row=row,column=col+1,sticky='ew',padx=5)
        flags=ttk.Frame(p); flags.grid(row=6,column=0,columnspan=4,sticky='w',pady=6)
        for i,(key,label) in enumerate([('subdomains','Include subdomains'),('query_links','Follow page query-string links'),('scripts','Keep scripts/frames (may contact internet)'),('auto_start','Start queued sites on launch'),('sitemaps','Discover XML sitemaps')]): ttk.Checkbutton(flags,text=label,variable=self.flags[key]).grid(row=i//2,column=i%2,sticky='w',padx=5)
        ttk.Button(p,text='Save website settings',style='Primary.TButton',command=self.apply).grid(row=7,column=0,columnspan=2,sticky='w',pady=5)
        ttk.Label(p,text='Robots.txt is respected. One HTTP request at a time per site. Existing projects keep their destination; revised crawls retain old files. Use only sites you are permitted to archive.',wraplength=1000,style='Muted.TLabel').grid(row=8,column=0,columnspan=4,sticky='w')
    def apply(self,check_tools=False,quiet=False):
        try:
            s={**self.engine.settings,**{k:v.get() for k,v in self.vars.items()},**{k:v.get() for k,v in self.flags.items()}}
            for k in ('parallel','retries','max_depth','max_urls','max_mib'): s[k]=int(s[k])
            s['delay']=float(s['delay']); wc.validate(s); self.store.save_settings(s); self.engine.settings=s; self.status.set('Website settings saved; active crawls use their previous settings.'); return True
        except Exception as e:
            if not quiet: messagebox.showerror('Website settings',str(e),parent=self.root)
            return False
    def add(self):
        if not self.apply(): return
        added,dup,bad=self.store.add(self.paste.get('1.0','end'),self.engine.settings); self.paste.delete('1.0','end'); self.paste.insert('1.0','\n'.join(bad)); self.status.set(f'Added {added} • duplicates {dup} • invalid/occupied destinations {len(bad)}'); self.refresh()
    def start_all(self):
        if self.apply(): self.engine.resume([j['id'] for j in self.store.rows()])
    def resume_selected(self):
        if self.apply(): self.engine.resume(self.selection())
    def revise(self):
        if self.selection() and self.apply(): self.engine.revise(self.selection()); self.status.set('Revision queued: conditional requests, discovery and offline link rebuild.')
    def remove(self):
        ids=[i for i in self.selection() if i not in self.engine.workers]
        if ids and messagebox.askyesno('Remove websites','Remove selected inactive projects from the queue? Mirror files and crawl manifests remain on disk.',parent=self.root):
            for i in ids: self.store.remove(i)
            self.refresh()
    def open_site_folder(self):
        if self.selection(): self.open_folder(self.store.get(self.selection()[0])['output'])
    def open_selected(self):
        if not self.selection(): return
        j=self.store.get(self.selection()[0]); root=Path(j['output']); marker=root/'.vq-mirror'/'entry.txt'
        try:
            p=wc.safe_path(root,marker.read_text());
            if not p.is_file(): raise OSError('Missing start page')
            # Only open HTML; binary entry points are opened as folders.
            if p.suffix.lower() not in ('.html','.htm'): self.open_folder(root)
            else: self._open_path(p)
        except OSError: self.status.set('Offline start page not yet available. Pause or finish crawl to rebuild links.')
    def show_log(self):
        if not self.selection(): return
        j=self.store.get(self.selection()[0]); win=tk.Toplevel(self.root); win.title('Website crawl report'); text=tk.Text(win,wrap='word',width=110,height=27); text.pack(fill='both',expand=True)
        report=[]
        try:
            import sqlite3
            path=Path(j['output'])/'.vq-mirror'/'manifest.sqlite3'
            if path.is_file():
                with closing(sqlite3.connect(path)) as db: report=[f'{state}: {url} — {error}' for state,url,error in db.execute("SELECT state,url,error FROM resources WHERE state IN ('skipped','failed') LIMIT 500")]
        except Exception as e: report=[str(e)]
        text.insert('end',j['url']+'\n'+j['state']+'\n'+j['error']+'\n\n'+'\n'.join(self.engine.logs.get(j['id'],[])+report)); text.configure(state='disabled')
    def on_website_selected(self):
        self.details(); self.resources.refresh(force=True)
    def details(self):
        ids=self.selection(); j=self.store.get(ids[0]) if ids else None; self.selected_status.set(f"{j['output']} • {j['error']}" if j else 'No website selected')
    def sorted_rows(self,rows):
        k=self.sort_column
        if not k:return rows
        valid=[j for j in rows if j[k] is not None and j[k]!=-1]; missing=[j for j in rows if j[k] is None or j[k]==-1]
        return sorted(valid,key=lambda j:j[k].casefold() if isinstance(j[k],str) else j[k],reverse=self.sort_descending)+missing
    def refresh(self):
        byte_size,size=self._byte_size,self._speed_size
        order=[]; term=self.search.get().strip().casefold(); filt=self.filter.get()
        for j in self.sorted_rows(self.store.rows()):
            if filt!='All' and j['state']!=filt or term and term not in j['url'].casefold(): continue
            i=j['id']; order.append(i); vals=(j['url'],j['state'],j['done'],j['total'],j['failed'],byte_size(j['received']),size(j['speed']),f'{j["pct"]:.1f}%' if j['pct']>=0 else '—')
            if self.tree.exists(i):
                if tuple(map(str,self.tree.item(i,'values')))!=tuple(map(str,vals)): self.tree.item(i,values=vals,tags=(j['state'],))
            else: self.tree.insert('','end',iid=i,values=vals,tags=(j['state'],))
        for i in self.tree.get_children():
            if i not in order:self.tree.delete(i)
        if not self.drag_active and tuple(order)!=self.tree.get_children():
            for n,i in enumerate(order):
                if self.tree.index(i)!=n:self.tree.move(i,'',n)
        self.schedule_label.set(self.engine.schedule_status()); self.details(); self.resources.refresh()
