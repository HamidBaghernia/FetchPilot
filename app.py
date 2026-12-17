"""FetchPilot — Tk desktop interface. Run with Python 3.11+."""
from __future__ import annotations
import os
import sys
import shutil
import sqlite3
import subprocess
import tkinter as tk
import webbrowser
import time
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from branding import APP_NAME, VERSION, DESCRIPTION, TAGLINE, CONTACT_EMAIL, CONTACT_URL, apply_window_icon, set_process_identity
import file_core as fc
from website_ui import WebsitePaneMixin
import schedule as weekly
from schedule_ui import SchedulePanel
from tab_order import ReorderableNotebook
from scrollable import VerticalScrollPage
from session_state import SessionState
from core import Store, Engine, InstanceLock, data_dir, FORMATS, PROXIES, AUTH, INHERIT, media_settings, validate, work_dir, executable, downloader_available
from media_sources import is_instagram

QUALITIES = ['Up to 240p','Up to 360p','Up to 480p','Up to 720p','Up to 1080p','Up to 1440p','Up to 2160p','Best available']

def open_path(path):
    if os.name == 'nt': os.startfile(str(path))
    elif sys.platform == 'darwin': subprocess.Popen(['open',str(path)])
    else: subprocess.Popen(['xdg-open',str(path)])

def size(n):
    if not n: return '—'
    for unit in ('B','KiB','MiB','GiB'):
        if n < 1024 or unit == 'GiB': return f'{n:.1f} {unit}/s'
        n /= 1024

def duration(n):
    if n < 0: return '—'
    n=int(n); return f'{n//3600:d}:{n//60%60:02d}:{n%60:02d}'

class App:
    def __init__(self,root,folder):
        self.root=root; self.folder=folder; self.closing=False
        folder.mkdir(parents=True,exist_ok=True)
        self.lock=InstanceLock(folder/'instance.lock')
        self.store=Store(folder/'queue.sqlite3'); self.engine=Engine(self.store)
        self.vars={k:tk.StringVar(value=str(v)) for k,v in self.engine.settings.items() if k not in weekly.DEFAULTS}
        self.auto=tk.BooleanVar(value=self.engine.settings['auto_start'])
        self.status=tk.StringVar(value='Ready. Paste YouTube, IMDb trailer or Instagram post/story links.')
        self.summary=tk.StringVar(); self.selected_status=tk.StringVar(value='No video selected')
        self.filter=tk.StringVar(value='All'); self.search=tk.StringVar()
        self.sort_column=None; self.sort_descending=False; self.column_titles={}
        self.drag_id=None; self.drag_origin=None; self.drag_active=False
        self.drag_pointer=None; self.drag_scroll_job=None
        self.root.title(f'{APP_NAME} {VERSION} — {DESCRIPTION}'); self.root.geometry('1250x830'); self.root.minsize(890,650)
        self.brand_icon=apply_window_icon(self.root)
        self.style(); self.build(); self.refresh(); self.root.protocol('WM_DELETE_WINDOW',self.close)
        if self.auto.get() and not self.engine.settings['schedule_enabled']:
            if self.apply(check_tools=True,quiet=True): self.engine.running=True
        self.session_state=SessionState(self); self.session_state.restore()
        self.next_checkpoint=time.monotonic()+2
        self.tick_job=self.root.after(200,self.tick)

    def style(self):
        s=ttk.Style(self.root); s.theme_use('clam')
        self.root.configure(bg='#eef2f7')
        s.configure('.',font=('Segoe UI',10),background='#eef2f7',foreground='#19283c')
        s.configure('TFrame',background='#eef2f7'); s.configure('TLabel',background='#eef2f7')
        s.configure('Title.TLabel',font=('Segoe UI',23,'bold'),foreground='#14253c')
        s.configure('Contact.TLabel',foreground='#235acb',font=('Segoe UI',10,'underline'))
        s.configure('Muted.TLabel',foreground='#5c6e83'); s.configure('TButton',padding=(9,6))
        s.configure('Primary.TButton',background='#235acb',foreground='white',font=('Segoe UI',10,'bold'))
        s.map('Primary.TButton',background=[('active','#1848a9'),('disabled','#a1b5db')])
        s.configure('Treeview',rowheight=30,background='white',fieldbackground='white',borderwidth=0)
        s.configure('Treeview.Heading',font=('Segoe UI',9,'bold'),padding=6)
        s.map('Treeview',background=[('selected','#dce9ff')],foreground=[('selected','#102d55')])

    def contact_developer(self, event=None):
        """Open the user's default mail client without sending anything."""
        try:
            if webbrowser.open(CONTACT_URL):
                return
        except (OSError, webbrowser.Error):
            pass
        messagebox.showinfo('Contact FetchPilot',
                            f'No mail application could be opened. Please email {CONTACT_EMAIL}.',
                            parent=self.root)

    def build_url_input(self, parent, height=4, pady=(5,7)):
        row=ttk.Frame(parent); row.grid(row=1,column=0,sticky='ew',pady=pady)
        row.columnconfigure(0,weight=1)
        self.paste=tk.Text(row,height=height,font=('Segoe UI',10),wrap='word',relief='solid',bd=1,undo=True)
        self.paste.grid(row=0,column=0,sticky='ew')
        self.paste_button=ttk.Button(row,text='Paste',command=self.paste_clipboard,width=9)
        self.paste_button.grid(row=0,column=1,sticky='ne',padx=(6,0))

    def paste_clipboard(self):
        try:
            text=self.root.clipboard_get()
        except tk.TclError:
            self.status.set('No text is available on the clipboard.')
            return
        if not text.strip():
            self.status.set('No text is available on the clipboard.')
            return
        current=self.paste.get('1.0','end-1c')
        separator='\n' if current and not current.endswith('\n') else ''
        self.paste.edit_separator()
        self.paste.insert('end',separator+text)
        self.paste.edit_separator()
        self.paste.focus_set(); self.paste.see('end')
        self.status.set('Clipboard pasted. Click Add to queue when ready.')

    def build_queue_controls(self, parent, actions):
        controls=ttk.Frame(parent); controls.grid(row=3,column=0,sticky='ew',pady=(0,5))
        row=ttk.Frame(controls); row.pack(fill='x')
        buttons=[]
        for label,callback,primary in actions:
            button=ttk.Button(row,text=label,command=callback,style='Primary.TButton' if primary else 'TButton')
            button.pack(side='left',padx=(0,5)); buttons.append(button)
        pair=ttk.Frame(controls)
        ttk.Button(pair,text='Remove…',command=self.remove).pack(side='left',padx=(0,5))
        self.clear_completed_button=ttk.Button(pair,text='Clear completed',command=self.clear_completed)
        self.clear_completed_button.pack(side='left',padx=(0,5))
        pair.pack(in_=row,side='left')
        def reflow(event=None):
            needed=sum(button.winfo_reqwidth()+5 for button in buttons)+pair.winfo_reqwidth()
            target=row if controls.winfo_width()>=needed else controls
            if pair.pack_info().get('in') != target:
                pair.pack_forget()
                pair.pack(in_=target,side='left' if target is row else 'top',anchor='w',
                          pady=0 if target is row else (3,0))
        controls.bind('<Configure>',reflow)
        pair.bind('<Configure>',reflow)

    def build(self):
        main=ttk.Frame(self.root,padding=18); main.pack(fill='both',expand=True)
        main.columnconfigure(0,weight=1); main.rowconfigure(2,weight=1)
        header=ttk.Frame(main); header.grid(row=0,column=0,sticky='ew')
        ttk.Label(header,image=self.brand_icon).pack(side='left',padx=(0,8))
        ttk.Label(header,text=APP_NAME,style='Title.TLabel').pack(side='left')
        ttk.Label(header,textvariable=self.summary,style='Muted.TLabel').pack(side='right')
        subtitle=ttk.Frame(main); subtitle.grid(row=1,column=0,sticky='ew',pady=(0,12))
        contact=ttk.Label(subtitle,text=f'Contact: {CONTACT_EMAIL}',style='Contact.TLabel',cursor='hand2',takefocus=True)
        contact.pack(side='right',padx=(8,0))
        contact.bind('<Button-1>',self.contact_developer)
        contact.bind('<Return>',self.contact_developer)
        contact.bind('<space>',self.contact_developer)
        ttk.Label(subtitle,text=f'{DESCRIPTION}  •  {TAGLINE}',style='Muted.TLabel').pack(side='left')
        tabs=ReorderableNotebook(main,self.folder/'ui_preferences.json',on_save_error=self.status.set)
        tabs.grid(row=2,column=0,sticky='nsew'); self.tabs=tabs
        self.scroll_pages={}; tab_frames={}
        for key,label,padding in [('video_downloads','Video downloads',12),('file_downloads','File downloads',12),
                                  ('video_settings','Video settings',16),('file_settings','File settings',16),
                                  ('website_downloads','Website downloads',12),('website_settings','Website settings',12),
                                  ('schedules','Schedules',16)]:
            frame=ttk.Frame(tabs,padding=padding); tabs.add(frame,text=f'  {label}  ')
            page=VerticalScrollPage(frame); page.pack(fill='both',expand=True)
            tab_frames[key]=frame; self.scroll_pages[key]=page
        q=self.scroll_pages['video_downloads'].content; settings=self.scroll_pages['video_settings'].content
        files=self.scroll_pages['file_downloads'].content; file_settings=self.scroll_pages['file_settings'].content
        self.files=FilePane(self.root,self.folder,files,file_settings)
        websites=self.scroll_pages['website_downloads'].content; website_settings=self.scroll_pages['website_settings'].content
        self.websites=WebsitePane(self.root,self.folder,websites,website_settings)
        self.websites.download_page=self.scroll_pages['website_downloads']
        # Tables grow on large windows; page scrolling preserves them on small ones.
        q.columnconfigure(0,weight=1); q.rowconfigure(5,weight=1)
        ttk.Label(q,text='YouTube / IMDb trailer / Instagram post or story URLs').grid(row=0,column=0,sticky='w')
        self.build_url_input(q)
        add=ttk.Frame(q); add.grid(row=2,column=0,sticky='ew',pady=(0,10))
        ttk.Button(add,text='Add to queue',style='Primary.TButton',command=self.add).pack(side='left')
        ttk.Button(add,text='Import TXT…',command=self.import_txt).pack(side='left',padx=5)
        ttk.Label(add,text='YouTube / IMDb quality:').pack(side='left',padx=(12,5))
        ttk.Combobox(add,textvariable=self.vars['quality'],values=QUALITIES,state='readonly',width=17).pack(side='left')
        ttk.Label(add,text='Parallel:').pack(side='left',padx=(15,5))
        ttk.Spinbox(add,from_=1,to=16,textvariable=self.vars['parallel'],width=4).pack(side='left')
        ttk.Button(add,text='Apply',command=self.apply).pack(side='left',padx=5)
        self.build_queue_controls(q,[('Start / resume all',self.start_all,True),('Pause all',self.engine.pause_all,False),('Resume selected',self.resume_selected,False),('Pause selected',lambda:self.engine.pause(self.selection()),False),('Set quality…',self.change_quality,False)])
        searchbar=ttk.Frame(q); searchbar.grid(row=4,column=0,sticky='ew',pady=(0,5))
        ttk.Label(searchbar,text='Filter:').pack(side='left')
        ttk.Combobox(searchbar,textvariable=self.filter,values=['All','Queued','Downloading','Paused','Failed','Completed','Retry wait','Pausing'],state='readonly',width=15).pack(side='left',padx=5)
        ttk.Label(searchbar,text='Search:').pack(side='left',padx=(10,5))
        ttk.Entry(searchbar,textvariable=self.search,width=22).pack(side='left')
        ttk.Button(searchbar,text='Queue order',command=self.queue_order).pack(side='left',padx=5)
        ttk.Button(searchbar,text='Open file / folder',command=self.open_selected).pack(side='right')
        table=ttk.Frame(q); table.grid(row=5,column=0,sticky='nsew')
        cols=('title','quality','state','pct','speed','eta','id')
        self.tree=ttk.Treeview(table,columns=cols,show='headings',selectmode='extended',height=6)
        for c,h,w,a in [('title','Media title',340,'w'),('quality','Quality cap',112,'w'),('state','Status',105,'w'),('pct','Stream %',86,'e'),('speed','Speed',98,'e'),('eta','ETA',76,'e'),('id','Media ID',110,'w')]:
            self.column_titles[c]=h
            self.tree.heading(c,text=h,command=lambda col=c:self.sort_by(col))
            self.tree.column(c,width=w,minwidth=60,anchor=a,stretch=c=='title')
        self.tree.tag_configure('Failed',foreground='#b42318'); self.tree.tag_configure('Completed',foreground='#13734c'); self.tree.tag_configure('Downloading',foreground='#225bc5')
        v=ttk.Scrollbar(table,orient='vertical',command=self.tree.yview); h=ttk.Scrollbar(table,orient='horizontal',command=self.tree.xview)
        self.tree.configure(yscrollcommand=v.set,xscrollcommand=h.set); table.rowconfigure(0,weight=1); table.columnconfigure(0,weight=1)
        self.tree.grid(row=0,column=0,sticky='nsew'); v.grid(row=0,column=1,sticky='ns'); h.grid(row=1,column=0,sticky='ew')
        self.tree.bind('<<TreeviewSelect>>',lambda _:self.details()); self.tree.bind('<Double-1>',lambda event:self.open_selected() if self.tree.identify_region(event.x,event.y) in ('cell','tree') else None)
        self.tree.bind('<ButtonPress-1>',self.drag_press,add='+')
        self.tree.bind('<B1-Motion>',self.drag_motion,add='+')
        self.tree.bind('<ButtonRelease-1>',self.drag_release,add='+')
        self.tree.bind('<Escape>',self.drag_cancel,add='+')
        ttk.Label(q,textvariable=self.selected_status,wraplength=950).grid(row=6,column=0,sticky='w',pady=(8,3))
        detailbar=ttk.Frame(q); detailbar.grid(row=7,column=0,sticky='ew')
        ttk.Button(detailbar,text='Copy selected URL(s)',command=self.copy_urls).pack(side='left')
        ttk.Button(detailbar,text='View log / error',command=self.show_log).pack(side='left',padx=5)
        ttk.Button(detailbar,text='Reset partial download…',command=self.reset_selected).pack(side='left',padx=5)
        ttk.Button(detailbar,text='Open download folder',command=lambda:self.open_folder(self.vars['output'].get())).pack(side='right')
        ttk.Label(q,text='IMDb: movie pages and trailer links. Movie pages resolve to a trailer when started.\nInstagram: original media in a folder; stories need login cookies. Drag rows in Queue order with Filter: All and no search.',style='Muted.TLabel',wraplength=950).grid(row=8,column=0,sticky='w',pady=(5,0))
        self.build_settings(settings)
        # One scrollable page for all three independently saved schedules.
        content=self.scroll_pages['schedules'].content
        self.schedule_canvas=self.scroll_pages['schedules'].canvas
        self.schedule_panels=[SchedulePanel(content,self.engine,'Video downloads'),
                              SchedulePanel(content,self.files.engine,'File downloads'),
                              SchedulePanel(content,self.websites.engine,'Website downloads')]
        for panel in self.schedule_panels: panel.frame.pack(fill='x',pady=(0,12))
        ttk.Label(content,text='Uses the computer’s local clock. Overnight windows belong to the selected start day.\nThe app must remain running and the computer awake. Pause all stops the schedule until Start / resume or Resume selected.\nManually paused jobs are never resumed by a schedule; use Resume selected to make them eligible.',style='Muted.TLabel',wraplength=800,justify='left').pack(anchor='w')
        tabs.restore_order(tab_frames)
        self.schedule_label=tk.StringVar(); self.files.schedule_label=tk.StringVar()
        ttk.Label(q,textvariable=self.schedule_label,style='Muted.TLabel').grid(row=0,column=0,sticky='e')
        ttk.Label(files,textvariable=self.files.schedule_label,style='Muted.TLabel').grid(row=0,column=0,sticky='e')
        self.update_schedule_labels()
        ttk.Label(main,textvariable=self.status,style='Muted.TLabel',wraplength=1100).grid(row=3,column=0,sticky='w',pady=(8,0))
        self.filter.trace_add('write',self.view_changed); self.search.trace_add('write',self.view_changed)
        for page in self.scroll_pages.values(): page.bind_mousewheel()

    def build_settings(self,p):
        p.columnconfigure(1,weight=1)
        def line(row,label,key,values=None,browse=None):
            ttk.Label(p,text=label).grid(row=row,column=0,sticky='w',pady=6,padx=(0,15))
            w=ttk.Combobox(p,textvariable=self.vars[key],values=values,state='readonly') if values else ttk.Entry(p,textvariable=self.vars[key])
            w.grid(row=row,column=1,sticky='ew',pady=6)
            if browse: ttk.Button(p,text='Browse…',command=lambda:self.browse(key,browse)).grid(row=row,column=2,padx=6)
        line(0,'Download folder','output',browse='dir'); line(1,'Default video quality','quality',QUALITIES)
        line(2,'Concurrent downloads (1–16)','parallel'); line(3,'YouTube proxy mode','proxy_mode',list(PROXIES)); line(4,'YouTube custom proxy URL','proxy_url')
        ttk.Label(p,text='Begzar system proxy: HTTP 2081. Proxy only: SOCKS5 2080. Tunnel: Direct / tunnel.',style='Muted.TLabel',wraplength=700).grid(row=5,column=1,sticky='w')
        line(6,'YouTube authentication','auth',AUTH); line(7,'YouTube browser profile (optional)','profile'); line(8,'YouTube Netscape cookie file','cookie_file',browse='file')
        ttk.Label(p,text='Sign in to the source site in your browser first. Instagram stories/private posts need cookies from an account with access. Firefox is often easier on Windows.',style='Muted.TLabel',wraplength=650).grid(row=9,column=1,sticky='w')
        line(10,'Automatic retries (0–10)','retries'); line(11,'Rate limit per video (e.g. 2M)','rate')
        line(12,'FFmpeg executable (optional PATH override)','ffmpeg',browse='file'); line(13,'Deno executable (optional PATH override)','deno',browse='file')
        for row, title, prefix in ((14, 'IMDb', 'imdb'), (21, 'Instagram', 'instagram')):
            ttk.Separator(p).grid(row=row,column=0,columnspan=3,sticky='ew',pady=(12,5))
            ttk.Label(p,text=title+' connection and login',style='Muted.TLabel').grid(row=row+1,column=0,columnspan=3,sticky='w')
            line(row+2,title+' proxy mode',prefix+'_proxy_mode',(INHERIT,*PROXIES))
            line(row+3,title+' custom proxy URL',prefix+'_proxy_url')
            line(row+4,title+' Authentication',prefix+'_auth',(INHERIT,*AUTH))
            line(row+5,title+' browser profile (optional)',prefix+'_profile')
            line(row+6,title+' Netscape cookie file',prefix+'_cookie_file',browse='file')
        ttk.Label(p,text='IMDb defaults to Direct / tunnel. Instagram inherits your YouTube proxy by default; select Begzar HTTP or SOCKS5 explicitly if required. Each platform can use a different browser or cookies file. Direct cannot bypass a system-wide VPN tunnel.',style='Muted.TLabel',wraplength=760).grid(row=28,column=0,columnspan=3,sticky='w',pady=8)
        ttk.Checkbutton(p,text='Automatically start queued jobs on launch (paused jobs remain paused)',variable=self.auto).grid(row=29,column=1,sticky='w',pady=8)
        bar=ttk.Frame(p); bar.grid(row=30,column=1,sticky='w',pady=8)
        ttk.Button(bar,text='Save / apply settings',style='Primary.TButton',command=self.apply).pack(side='left')
        ttk.Button(bar,text='Check dependencies',command=lambda:self.apply(check_tools=True)).pack(side='left',padx=8)
        ttk.Label(p,text='Changes to proxy, authentication and tools apply to the next attempt; active downloads keep their current settings.\nQuality caps apply to YouTube/IMDb. Instagram saves the original images and available pre-merged videos.\nOutput is stored per job. Never share cookies or your app data with strangers.',style='Muted.TLabel',wraplength=760).grid(row=31,column=0,columnspan=3,sticky='w',pady=8)

    def browse(self,key,mode):
        path=filedialog.askdirectory() if mode=='dir' else filedialog.askopenfilename()
        if path: self.vars[key].set(path)

    def apply(self,check_tools=False,quiet=False,job_ids=None):
        try:
            s={**self.engine.settings, **{k:v.get() for k,v in self.vars.items()}}; s['parallel']=int(s['parallel']); s['retries']=int(s['retries']); s['auto_start']=self.auto.get()
            validate(s); self.store.save_settings(s); self.engine.settings=s
            if check_tools:
                missing=[]
                jobs=[j for j in self.store.rows() if (job_ids is None or j['id'] in job_ids) and j['state'] not in ('Completed','Downloading','Pausing','Finalizing')]
                needs_video=not jobs or any(not is_instagram(j) for j in jobs)
                needs_gallery=any(is_instagram(j) for j in jobs)
                if needs_gallery and not downloader_available('gallery-dl'):
                    missing.append('tools/gallery-dl.exe' if getattr(sys, 'frozen', False) else 'gallery-dl (run setup_windows.bat)')
                if needs_video and not downloader_available():
                    missing.append('tools/yt-dlp.exe' if getattr(sys, 'frozen', False) else 'yt-dlp[default] (run setup_windows.bat)')
                if needs_video and not executable('ffmpeg',s['ffmpeg']): missing.append('FFmpeg')
                if needs_video and not executable('ffprobe') and not (s['ffmpeg'] and Path(s['ffmpeg']).with_name('ffprobe.exe' if os.name=='nt' else 'ffprobe').is_file()): missing.append('FFprobe (bundled with FFmpeg)')
                needs_youtube=not jobs or any(j['url'].startswith('https://www.youtube.com/') for j in jobs)
                if needs_youtube and not executable('deno',s['deno']): missing.append('Deno')
                if missing: raise ValueError('Missing: '+', '.join(missing)+'. See README for installation.')
            self.status.set('Settings saved.'+(' Dependencies found (versions and network not tested).' if check_tools else '')); return True
        except Exception as e:
            self.status.set(str(e))
            if not quiet: messagebox.showerror('Settings / dependencies',str(e),parent=self.root)
            return False

    def add(self):
        if not self.apply(): return
        raw=self.paste.get('1.0','end')
        try: added,dup,bad=self.store.add(raw,self.engine.settings)
        except OSError as e:
            messagebox.showerror('Duplicate check',str(e),parent=self.root); return
        self.paste.delete('1.0','end')
        if bad: self.paste.insert('1.0','\n'.join(bad))
        disk=sum(kind=='disk' for kind,_ in self.store.last_duplicates)
        self.status.set(f'Added {added} • already in queue {dup-disk} • already on disk {disk} • invalid links {len(bad)}.'+(' Use YouTube, IMDb movie/trailer, or Instagram post/story links.' if bad and type(self) is App else '')); self.refresh()
        if disk:
            paths=[value for kind,value in self.store.last_duplicates if kind=='disk']
            messagebox.showinfo('Existing downloads skipped',f'{disk} link(s) matched existing files. Nothing was overwritten.\n\n'+'\n'.join(paths[:8])+('\n…' if disk>8 else ''),parent=self.root)

    def import_txt(self):
        f=filedialog.askopenfilename(filetypes=[('Text files','*.txt'),('All files','*')]);
        if not f: return
        try:
            text=Path(f).read_text(encoding='utf-8-sig'); self.paste.insert('end','\n'+text); self.add()
        except Exception as e: messagebox.showerror('Import',str(e))

    def selection(self): return list(self.tree.selection())
    def start_all(self):
        if self.apply(check_tools=True): self.engine.resume([j['id'] for j in self.store.rows()]); self.status.set('Queue armed. '+self.engine.schedule_status())
    def resume_selected(self):
        if self.selection() and self.apply(check_tools=True,job_ids=self.selection()): self.engine.resume(self.selection()); self.status.set('Selected media queued. Other queued jobs may also run.')
    def change_quality(self):
        ids=self.selection()
        if not ids: return
        win=tk.Toplevel(self.root); win.title('Change queued quality'); win.transient(self.root); win.grab_set()
        f=ttk.Frame(win,padding=18); f.pack(fill='both',expand=True)
        v=tk.StringVar(value=self.vars['quality'].get()); ttk.Label(f,text='Only never-started jobs can change quality.').pack(anchor='w')
        ttk.Combobox(f,textvariable=v,values=QUALITIES,state='readonly').pack(fill='x',pady=8)
        def save():
            n=0
            for vid in ids:
                j=self.store.get(vid)
                if j and not is_instagram(j) and j['state'] in ('Queued','Paused','Failed') and not j['format_id'] and not work_dir(j).exists() and vid not in self.engine.workers:
                    self.store.update(vid,quality=v.get()); n+=1
            self.status.set(f'Changed quality for {n} of {len(ids)} selected jobs.'); win.destroy(); self.refresh()
        ttk.Button(f,text='Apply to selection',command=save).pack(anchor='e')
    def reset_selected(self):
        ids=[i for i in self.selection() if i not in self.engine.workers and self.store.get(i)['state']!='Completed']
        if not ids: return
        if not messagebox.askyesno('Reset downloads',f'Delete partial files for {len(ids)} inactive job(s) and reset their selected formats? This cannot be undone. Completed files are not touched.',parent=self.root): return
        n=0
        for i in ids:
            j=self.store.get(i); part=work_dir(j)
            try:
                if part.exists(): shutil.rmtree(part)
                self.store.update(i,state='Paused',format_id='',pct=0,speed=0,eta=-1,attempts=0,due=0,error='',source='',target=''); n+=1
            except OSError as e: messagebox.showerror('Reset failed',str(e),parent=self.root)
        self.status.set(f'Reset {n} job(s). You can change their quality before resuming.'); self.refresh()
    def clear_completed(self):
        self.drag_cancel(refresh=False)
        completed=[j['id'] for j in self.store.rows() if j['state']=='Completed' and j['id'] not in self.engine.workers]
        removed=0
        try:
            for ident in completed:
                self.store.delete(ident)
                self.engine.logs.pop(ident,None); self.engine.schedule_stops.discard(ident)
                removed+=1
        except sqlite3.Error as exc:
            self.status.set(f'Cleared {removed} completed entries; could not finish: {exc}')
        else:
            self.status.set(f'Cleared {removed} completed entries. Downloaded files are kept.')
        self.refresh()

    def remove(self):
        ids=self.selection(); inactive=[i for i in ids if i not in self.engine.workers]
        if not inactive: return
        if not messagebox.askyesno('Remove from queue',f'Remove {len(inactive)} inactive entries? Completed files are never deleted. You will be asked separately before any partial data is deleted.',parent=self.root): return
        # Keep a partial job in queue to protect its locked format; offer separate explicit deletion.
        for i in inactive:
            j=self.store.get(i); part=work_dir(j)
            if j['state']!='Completed' and part.exists() and any(part.iterdir()):
                if not messagebox.askyesno('Delete partial data?',f'{j["title"]}\nRemoving this job requires deleting its partial files to prevent format mismatch. Delete partial files and remove?',parent=self.root): continue
                try: shutil.rmtree(part)
                except OSError as e: messagebox.showerror('Remove',str(e)); continue
            self.store.delete(i); self.engine.logs.pop(i,None)
        self.refresh()
    def copy_urls(self):
        urls=[self.store.get(i)['url'] for i in self.selection()];
        if urls: self.root.clipboard_clear(); self.root.clipboard_append('\n'.join(urls)); self.status.set('URL(s) copied.')
    def open_folder(self,p):
        try: Path(p).mkdir(parents=True,exist_ok=True); open_path(p)
        except Exception as e: messagebox.showerror('Open folder',str(e))
    def open_selected(self):
        ids=self.selection()
        if not ids: return
        j=self.store.get(ids[0]); p=Path(j['target']) if j['state']=='Completed' and j['target'] else Path(j['output'])
        if not p.exists(): p=Path(j['output'])
        try: open_path(p)
        except Exception as e: messagebox.showerror('Open',str(e))
    def show_log(self):
        ids=self.selection()
        if not ids: return
        j=self.store.get(ids[0]); win=tk.Toplevel(self.root); win.title('Download diagnostics'); win.geometry('800x440')
        t=tk.Text(win,wrap='word',font=('Consolas',10)); t.pack(fill='both',expand=True)
        t.insert('end',f'{j["title"]}\n{j["url"]}\nFormat: {j["format_id"] or "not selected"}\nStatus: {j["state"]}\nLast error: {j["error"]}\n\n'+'\n'.join(self.engine.logs.get(j['id'],[]))); t.configure(state='disabled')
    def details(self):
        ids=self.selection()
        if not ids: self.selected_status.set('No video selected'); return
        if len(ids)>1: self.selected_status.set(f'{len(ids)} videos selected'); return
        j=self.store.get(ids[0]);
        if j: self.selected_status.set(f'{j["title"]} • format {j["format_id"] or "not selected"}'+(f' • {j["error"]}' if j['error'] else ''))
    def manual_view(self):
        return self.sort_column is None and self.filter.get()=='All' and not self.search.get().strip()

    def queue_order(self):
        self.drag_cancel(refresh=False)
        self.sort_column=None; self.sort_descending=False
        for col,title in self.column_titles.items():
            self.tree.heading(col,text=title)
        self.filter.set('All'); self.search.set('')
        self.refresh()
        self.status.set('Queue order: drag a row up or down to change its download priority.')

    def view_changed(self,*_):
        self.drag_cancel(refresh=False)
        self.refresh()

    def drag_press(self,event):
        self.drag_cancel(refresh=False)
        if self.closing or event.state & 0x0005: return
        if self.tree.identify_region(event.x,event.y) not in ('cell','tree'): return
        vid=self.tree.identify_row(event.y)
        if vid:
            self.drag_id=vid; self.drag_origin=(event.x,event.y)

    def drag_motion(self,event):
        if not self.drag_id or self.closing: return
        if not self.drag_active:
            x,y=self.drag_origin
            if max(abs(event.x-x),abs(event.y-y))<5: return
            if not self.manual_view():
                self.status.set('Click Queue order to clear sorting and filters before dragging.')
                self.drag_cancel(refresh=False)
                return 'break'
            self.drag_active=True
            self.tree.selection_set(self.drag_id); self.tree.focus(self.drag_id)
            self.tree.configure(cursor='hand2')
        self.drag_pointer=(event.x,event.y)
        self.drag_place(event.y)
        if self.drag_scroll_job is None:
            self.drag_scroll_job=self.root.after(90,self.drag_scroll)
        return 'break'

    def drag_place(self,y):
        vid=self.drag_id
        if not vid or not self.tree.exists(vid): return
        target=self.tree.identify_row(y)
        if target and target!=vid:
            bbox=self.tree.bbox(target)
            if not bbox: return
            old=self.tree.index(vid); index=self.tree.index(target)
            index+=int(y>=bbox[1]+bbox[3]/2)
            if old<index: index-=1
            if index!=old: self.tree.move(vid,'',index)
        elif not target:
            children=self.tree.get_children()
            if children:
                last=self.tree.bbox(children[-1])
                if last and y>=last[1]+last[3] and y<self.tree.winfo_height():
                    self.tree.move(vid,'','end')

    def drag_scroll(self):
        self.drag_scroll_job=None
        if not self.drag_active or not self.drag_pointer: return
        x,y=self.drag_pointer; height=self.tree.winfo_height()
        if -40<=x<=self.tree.winfo_width()+40:
            before=self.tree.yview()
            if y<50:
                self.tree.yview_scroll(-1,'units')
                if self.tree.yview()!=before: self.drag_place(35)
            elif y>height-28:
                self.tree.yview_scroll(1,'units')
                if self.tree.yview()!=before: self.drag_place(height-5)
        self.drag_scroll_job=self.root.after(90,self.drag_scroll)

    def drag_release(self,event):
        if not self.drag_active:
            self.drag_cancel(refresh=False); return
        changed=False; error=None
        if self.manual_view() and not self.closing and 0<=event.x<self.tree.winfo_width() and 0<=event.y<self.tree.winfo_height():
            try: changed=self.store.reorder(self.tree.get_children())
            except (ValueError, OSError, sqlite3.Error) as exc: error=str(exc)
        self.drag_cancel(refresh=True)
        if error: self.status.set('Could not save queue order: '+error)
        elif changed: self.status.set('Queue order saved. Waiting downloads follow the new priority.')
        return 'break'

    def drag_cancel(self,event=None,*,refresh=True):
        was_active=self.drag_active
        if self.drag_scroll_job is not None:
            self.root.after_cancel(self.drag_scroll_job); self.drag_scroll_job=None
        self.drag_id=None; self.drag_origin=None; self.drag_active=False; self.drag_pointer=None
        if was_active:
            self.tree.configure(cursor='')
            if refresh: self.refresh()
        if event is not None and was_active: return 'break'

    def sort_by(self,column):
        """Change the visual ordering, without changing the engine's queue order."""
        self.drag_cancel(refresh=False)
        if self.sort_column==column:
            self.sort_descending=not self.sort_descending
        else:
            self.sort_column=column; self.sort_descending=False
        for col,title in self.column_titles.items():
            arrow=(' ▼' if self.sort_descending else ' ▲') if col==column else ''
            self.tree.heading(col,text=title+arrow)
        self.refresh()

    def sorted_rows(self,rows):
        """Sort raw values, not the formatted Treeview strings; missing values last."""
        col=self.sort_column
        if col is None: return rows
        def key(j):
            value=j[col]
            if col=='quality':
                return QUALITIES.index(value) if value in QUALITIES else None
            if col in ('pct','eta','speed'):
                if value is None or value<0 or (col=='speed' and value==0): return None
                return value
            return value.casefold() if value else None
        known=[]; missing=[]
        for j in rows:
            value=key(j)
            if value is None: missing.append(j)
            else: known.append((value,j))
        known.sort(key=lambda pair:pair[0],reverse=self.sort_descending)
        return [j for _,j in known]+missing

    def refresh(self):
        rows=self.store.rows(); filt=self.filter.get(); term=self.search.get().strip().lower(); visible=set(); order=[]
        for j in self.sorted_rows(rows):
            if filt!='All' and j['state']!=filt: continue
            if term and term not in (j['title']+' '+j['id']).lower(): continue
            vid=j['id']; visible.add(vid); order.append(vid); vals=(j['title'],'Original' if is_instagram(j) else j['quality'],j['state'],f'{j["pct"]:.1f}%' if j['pct']>=0 else '—',size(j['speed']),duration(j['eta']),vid)
            if self.tree.exists(vid):
                if tuple(map(str,self.tree.item(vid,'values')))!=tuple(map(str,vals)): self.tree.item(vid,values=vals,tags=(j['state'],))
            else: self.tree.insert('', 'end',iid=vid,values=vals,tags=(j['state'],))
        for vid in self.tree.get_children():
            if vid not in visible: self.tree.delete(vid)
        # Reorder existing items only when needed; keep selection and focus intact.
        if not self.drag_active and tuple(order)!=self.tree.get_children():
            for index,vid in enumerate(order):
                if self.tree.index(vid)!=index: self.tree.move(vid,'',index)
        self.summary.set(f'Videos: {len(self.engine.workers)} active / {len(rows)}  •  Files: {len(self.files.engine.workers)} active / {len(self.files.store.rows())}  •  Sites: {len(self.websites.engine.workers)} active')
        self.details()
    def update_schedule_labels(self):
        self.schedule_label.set(self.engine.schedule_status()); self.files.schedule_label.set(self.files.engine.schedule_status())
        for panel in self.schedule_panels: panel.refresh()

    def tick(self):
        if getattr(self,'tick_job',None):
            self.root.after_cancel(self.tick_job); self.tick_job=None
        self.engine.tick(); self.files.engine.tick(); self.websites.engine.tick()
        if self.closing:
            remaining=sum(len(engine.workers) for engine in (self.engine,self.files.engine,self.websites.engine))
            if not remaining:
                if hasattr(self,'close_progress'): self.close_progress.stop()
                self.websites.store.close(); self.files.store.close(); self.store.close(); self.lock.close(); self.root.destroy(); return
            self.status.set(f'Closing: waiting for {remaining} worker(s) to stop. Saved progress and partial files are retained.')
            self.tick_job=self.root.after(50,self.tick)
            return
        self.refresh(); self.files.refresh(); self.websites.refresh(); self.update_schedule_labels()
        if time.monotonic()>=self.next_checkpoint:
            self.save_session(); self.next_checkpoint=time.monotonic()+2
        self.tick_job=self.root.after(350,self.tick)

    def save_session(self):
        try: self.session_state.save()
        except (OSError,tk.TclError) as exc: self.status.set(f'Could not save UI session: {exc}')

    def close(self):
        if self.closing: return
        self.save_session()
        self.drag_cancel(refresh=False); self.closing=True; self.files.closing=True; self.files.drag_cancel(refresh=False); self.websites.closing=True; self.websites.drag_cancel(refresh=False); self.websites.engine.shutdown(); self.files.engine.shutdown(); self.engine.shutdown(); self.status.set('Stopping workers safely; partial data retained…')
        # Prevent controls from scheduling new jobs during shutdown.
        def disable(w):
            for child in w.winfo_children():
                try: child.configure(state='disabled')
                except tk.TclError: pass
                disable(child)
        disable(self.root)
        self.close_progress=ttk.Progressbar(self.root,mode='indeterminate')
        self.close_progress.pack(side='bottom',fill='x'); self.close_progress.start(30)

def byte_size(n):
    if n is None or n<0: return '—'
    for unit in ('B','KiB','MiB','GiB','TiB'):
        if n<1024 or unit=='TiB': return f'{n:.1f} {unit}'
        n/=1024

class FilePane(App):
    """Independent UI state; reuse queue selection, sorting and drag handlers."""
    def __init__(self,root,folder,q,p):
        self.root=root; self.folder=folder; self.closing=False
        self.store=fc.FileStore(folder/'file_queue.sqlite3'); self.engine=fc.FileEngine(self.store)
        self.vars={k:tk.StringVar(value=str(v)) for k,v in self.engine.settings.items() if k not in weekly.DEFAULTS}
        self.auto=tk.BooleanVar(value=self.engine.settings['auto_start'])
        self.status=tk.StringVar(value='Ready. Paste direct HTTP(S) download links.')
        self.summary=tk.StringVar(); self.selected_status=tk.StringVar(value='No file selected')
        self.filter=tk.StringVar(value='All'); self.search=tk.StringVar()
        self.sort_column=None; self.sort_descending=False; self.column_titles={}
        self.drag_id=None; self.drag_origin=None; self.drag_active=False; self.drag_pointer=None; self.drag_scroll_job=None
        self.build_files(q,p); self.refresh()
        if self.auto.get() and not self.engine.settings['schedule_enabled'] and self.apply(quiet=True): self.engine.running=True
    def build_files(self,q,p):
        q.columnconfigure(0,weight=1); q.rowconfigure(5,weight=1)
        ttk.Label(q,text='Direct file URLs (HTTP / HTTPS; one per line or separated by spaces)').grid(row=0,column=0,sticky='w')
        self.build_url_input(q)
        add=ttk.Frame(q); add.grid(row=2,column=0,sticky='ew',pady=(0,8))
        ttk.Button(add,text='Add to queue',style='Primary.TButton',command=self.add).pack(side='left')
        ttk.Button(add,text='Import TXT…',command=self.import_txt).pack(side='left',padx=5)
        ttk.Label(add,text='Parallel files:').pack(side='left',padx=(10,5))
        ttk.Spinbox(add,from_=1,to=16,textvariable=self.vars['parallel'],width=4).pack(side='left')
        ttk.Button(add,text='Apply',command=self.apply).pack(side='left',padx=5)
        ttk.Label(add,textvariable=self.summary,style='Muted.TLabel').pack(side='right')
        self.build_queue_controls(q,[('Start / resume all',self.start_all,True),('Pause all',self.engine.pause_all,False),('Resume selected',self.resume_selected,False),('Pause selected',lambda:self.engine.pause(self.selection()),False),('Set folder…',self.change_folder,False)])
        bar=ttk.Frame(q); bar.grid(row=4,column=0,sticky='ew',pady=(0,5))
        ttk.Label(bar,text='Filter:').pack(side='left'); ttk.Combobox(bar,textvariable=self.filter,values=['All','Queued','Downloading','Paused','Failed','Completed','Retry wait','Pausing'],state='readonly',width=15).pack(side='left',padx=5)
        ttk.Label(bar,text='Search:').pack(side='left',padx=(10,5)); ttk.Entry(bar,textvariable=self.search,width=22).pack(side='left')
        ttk.Button(bar,text='Queue order',command=self.queue_order).pack(side='left',padx=5)
        ttk.Button(bar,text='Open file / folder',command=self.open_selected).pack(side='right')
        table=ttk.Frame(q); table.grid(row=5,column=0,sticky='nsew'); table.rowconfigure(0,weight=1); table.columnconfigure(0,weight=1)
        cols=('title','state','pct','received','total','speed','eta')
        self.tree=ttk.Treeview(table,columns=cols,show='headings',selectmode='extended',height=6)
        for c,h,w,a in [('title','File name',320,'w'),('state','Status',105,'w'),('pct','Progress %',90,'e'),('received','Downloaded',112,'e'),('total','Size',100,'e'),('speed','Speed',100,'e'),('eta','ETA',85,'e')]:
            self.column_titles[c]=h; self.tree.heading(c,text=h,command=lambda col=c:self.sort_by(col)); self.tree.column(c,width=w,minwidth=60,anchor=a,stretch=c=='title')
        for state,color in [('Failed','#b42318'),('Completed','#13734c'),('Downloading','#225bc5')]: self.tree.tag_configure(state,foreground=color)
        v=ttk.Scrollbar(table,orient='vertical',command=self.tree.yview); h=ttk.Scrollbar(table,orient='horizontal',command=self.tree.xview)
        self.tree.configure(yscrollcommand=v.set,xscrollcommand=h.set); self.tree.grid(row=0,column=0,sticky='nsew'); v.grid(row=0,column=1,sticky='ns'); h.grid(row=1,column=0,sticky='ew')
        self.tree.bind('<<TreeviewSelect>>',lambda _:self.details()); self.tree.bind('<Double-1>',lambda e:self.open_selected() if self.tree.identify_region(e.x,e.y) in ('cell','tree') else None)
        for event,cb in [('<ButtonPress-1>',self.drag_press),('<B1-Motion>',self.drag_motion),('<ButtonRelease-1>',self.drag_release),('<Escape>',self.drag_cancel)]: self.tree.bind(event,cb,add='+')
        ttk.Label(q,textvariable=self.selected_status,wraplength=950).grid(row=6,column=0,sticky='w',pady=(8,3))
        detail=ttk.Frame(q); detail.grid(row=7,column=0,sticky='ew')
        for label,cb in [('Copy selected URL(s)',self.copy_urls),('View log / error',self.show_log),('Reset partial download…',self.reset_selected)]: ttk.Button(detail,text=label,command=cb).pack(side='left',padx=(0,5))
        ttk.Button(detail,text='Open download folder',command=lambda:self.open_folder(self.vars['output'].get())).pack(side='right')
        ttk.Label(q,textvariable=self.status,style='Muted.TLabel',wraplength=950).grid(row=8,column=0,sticky='w',pady=(5,0))
        self.filter.trace_add('write',self.view_changed); self.search.trace_add('write',self.view_changed)
        p.columnconfigure(1,weight=1)
        for i,(label,key,values) in enumerate([('File download folder','output',None),('Concurrent file downloads (1–16)','parallel',None),('File proxy mode','proxy_mode',list(fc.FILE_PROXIES)),('Custom proxy URL','proxy_url',None),('Automatic retries (0–10)','retries',None),('Per-file speed limit (e.g. 800K or 2M)','rate',None)]):
            ttk.Label(p,text=label).grid(row=i,column=0,sticky='w',pady=8,padx=(0,15)); w=ttk.Combobox(p,textvariable=self.vars[key],values=values,state='readonly') if values else ttk.Entry(p,textvariable=self.vars[key]); w.grid(row=i,column=1,sticky='ew',pady=8)
            if key=='output': ttk.Button(p,text='Browse…',command=lambda:self.browse('output','dir')).grid(row=i,column=2,padx=6)
        ttk.Checkbutton(p,text='Automatically start queued files on launch',variable=self.auto).grid(row=6,column=0,columnspan=3,sticky='w',pady=8)
        ttk.Button(p,text='Save / apply file settings',style='Primary.TButton',command=self.apply).grid(row=7,column=0,sticky='w',pady=8)
        ttk.Label(p,text='File settings are independent of video settings. Proxy and speed changes affect the next attempt; folder changes affect new jobs. Use Set folder for selected never-started files. Direct mode ignores application/system HTTP proxies but cannot bypass a system-wide VPN tunnel. Only direct HTTP(S) downloads are supported; no browser cookies are shared with files.',wraplength=800,style='Muted.TLabel').grid(row=8,column=0,columnspan=3,sticky='w',pady=8)
        ttk.Label(p,textvariable=self.status,wraplength=800).grid(row=9,column=0,columnspan=3,sticky='w')
    def apply(self,check_tools=False,quiet=False):
        try:
            import requests
            s={**self.engine.settings, **{k:v.get() for k,v in self.vars.items()}}; s['parallel']=int(s['parallel']); s['retries']=int(s['retries']); s['auto_start']=self.auto.get(); fc.validate(s)
            if s['proxy_mode']=='Begzar SOCKS5 (2080)' or (s['proxy_mode']=='Custom' and s['proxy_url'].startswith('socks')):
                import socks
            self.store.save_settings(s); self.engine.settings=s; self.status.set('File settings saved.'); return True
        except Exception as e:
            self.status.set(str(e))
            if not quiet: messagebox.showerror('File settings',str(e),parent=self.root)
            return False
    def start_all(self):
        if self.apply(): self.engine.resume([j['id'] for j in self.store.rows()]); self.status.set('File queue armed. '+self.engine.schedule_status())
    def resume_selected(self):
        if self.selection() and self.apply(): self.engine.resume(self.selection()); self.status.set('Selected files queued; other queued files may also run.')
    def change_folder(self):
        ids=self.selection()
        if not ids: return
        path=filedialog.askdirectory(parent=self.root)
        if not path: return
        n=0
        for i in ids:
            j=self.store.get(i)
            if i not in self.engine.workers and j['state'] in ('Queued','Paused','Failed') and not j['source'] and not fc.part_dir(j).exists(): self.store.update(i,output=str(Path(path).resolve())); n+=1
        self.status.set(f'Changed folder for {n} of {len(ids)} files (only never-started files).'); self.refresh()
    def reset_selected(self):
        ids=[i for i in self.selection() if i not in self.engine.workers and self.store.get(i)['state']!='Completed']
        if not ids or not messagebox.askyesno('Reset files',f'Delete partial bytes for {len(ids)} inactive file(s)? Completed files are not touched.',parent=self.root): return
        for i in ids:
            try: self.store.reset(i)
            except OSError as e: messagebox.showerror('Reset',str(e),parent=self.root)
        self.refresh()
    def remove(self):
        ids=[i for i in self.selection() if i not in self.engine.workers]
        if not ids or not messagebox.askyesno('Remove files',f'Remove {len(ids)} inactive queue entries? Their unfinished bytes will be deleted; completed files are kept.',parent=self.root): return
        for i in ids:
            j=self.store.get(i)
            try:
                if j['state']!='Completed' and fc.part_dir(j).exists(): shutil.rmtree(fc.part_dir(j))
                self.store.delete(i); self.engine.logs.pop(i,None)
            except OSError as e: messagebox.showerror('Remove',str(e),parent=self.root)
        self.refresh()
    def open_selected(self):
        ids=self.selection()
        if not ids: return
        j=self.store.get(ids[0]); p=Path(j['target']) if j['state']=='Completed' and j['target'] else Path(j['output'])
        # Never execute downloaded files on double-click; open their containing folder.
        self.open_folder(p.parent if p.is_file() else j['output'])
    def show_log(self):
        ids=self.selection()
        if not ids: return
        j=self.store.get(ids[0]); win=tk.Toplevel(self.root); win.title('File diagnostics'); win.geometry('800x440')
        t=tk.Text(win,wrap='word',font=('Consolas',10)); t.pack(fill='both',expand=True)
        t.insert('end',f'{j["title"]}\nFolder: {j["output"]}\nStatus: {j["state"]}\nLast error: {j["error"]}\n\n'+'\n'.join(self.engine.logs.get(j['id'],[]))); t.configure(state='disabled')
    def details(self):
        ids=self.selection()
        if not ids: self.selected_status.set('No file selected'); return
        if len(ids)>1: self.selected_status.set(f'{len(ids)} files selected'); return
        j=self.store.get(ids[0]); self.selected_status.set(f'{j["title"]} • {j["output"]}'+(f' • {j["error"]}' if j['error'] else ''))
    def sorted_rows(self,rows):
        col=self.sort_column
        if col is None: return rows
        def key(j):
            v=j[col]
            return (v if v>=0 and not (col=='speed' and v==0) else None) if isinstance(v,(float,int)) else v.casefold()
        known=[j for j in rows if key(j) is not None]; missing=[j for j in rows if key(j) is None]
        return sorted(known,key=key,reverse=self.sort_descending)+missing
    def refresh(self):
        rows=self.store.rows(); filt=self.filter.get(); term=self.search.get().strip().casefold(); order=[]
        for j in self.sorted_rows(rows):
            if filt!='All' and j['state']!=filt: continue
            if term and term not in (j['title']+' '+j['url']).casefold(): continue
            i=j['id']; order.append(i); vals=(j['title'],j['state'],f'{j["pct"]:.1f}%' if j['pct']>=0 else '—',byte_size(j['received']),byte_size(j['total']),size(j['speed']),duration(j['eta']))
            if self.tree.exists(i):
                if tuple(map(str,self.tree.item(i,'values')))!=tuple(map(str,vals)): self.tree.item(i,values=vals,tags=(j['state'],))
            else: self.tree.insert('','end',iid=i,values=vals,tags=(j['state'],))
        visible=set(order)
        for i in self.tree.get_children():
            if i not in visible: self.tree.delete(i)
        if not self.drag_active and tuple(order)!=self.tree.get_children():
            for index,i in enumerate(order):
                if self.tree.index(i)!=index: self.tree.move(i,'',index)
        self.summary.set(f'{len(rows)} files • {len(self.engine.workers)} active • {sum(j["state"]=="Completed" for j in rows)} complete'); self.details()


class WebsitePane(WebsitePaneMixin, App):
    _open_path=staticmethod(open_path)
    _byte_size=staticmethod(byte_size)
    _speed_size=staticmethod(size)

def prepare_runtime():
    # PyInstaller changes DLL search order; external yt-dlp and FFmpeg must
    # not inherit our bundled Python DLL lookup directory. No bundled helper
    # processes are used by FetchPilot. Do this before starting workers.
    if sys.platform == 'win32' and getattr(sys, 'frozen', False):
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    set_process_identity()


def smoke_test():
    """Exercise packaged GUI/engines without opening the real user queue."""
    import tempfile
    prepare_runtime()
    with tempfile.TemporaryDirectory(prefix='fetchpilot-smoke-') as tmp:
        root = tk.Tk()
        root.withdraw()
        app = App(root, Path(tmp))
        root.update_idletasks()
        assert app.brand_icon.width() == 32
        assert all((Path(tmp) / n).is_file() for n in ('queue.sqlite3', 'file_queue.sqlite3', 'website_queue.sqlite3'))
        # Verify the reported IMDb Add-to-queue flow in the packaged GUI too.
        app.vars['output'].set(str(Path(tmp) / 'downloads'))
        app.paste.insert('1.0', 'https://www.imdb.com/title/tt0423866/')
        app.add()
        assert app.store.get('imdb-tt0423866')['state'] == 'Queued'
        resolver_root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
        assert (resolver_root / 'downloader_plugins' / 'fetchpilot' / 'yt_dlp_plugins' / 'extractor' / 'imdb_title.py').is_file()
        app.close()
        root.mainloop()
    return 0


def main():
    prepare_runtime()
    root=tk.Tk()
    try: App(root,data_dir())
    except Exception as e: messagebox.showerror(APP_NAME,str(e),parent=root); root.destroy(); return
    root.mainloop()
if __name__=='__main__':
    if sys.argv[1:] == ['--smoke-test']:
        sys.exit(smoke_test())
    main()
