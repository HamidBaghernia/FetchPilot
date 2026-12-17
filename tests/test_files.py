import os, tempfile, time, threading, unittest, sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
import file_core as f
import core

DATA=bytes(range(256))*8192
NEW=b'y'*len(DATA)
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        srv=self.server; rng=self.headers.get('Range'); srv.seen.append((self.path,rng,self.headers.get('If-Range')))
        if self.path=='/redirect': self.send_response(302); self.send_header('Location','/file.zip'); self.end_headers(); return
        if self.path=='/busy': self.send_response(429); self.send_header('Retry-After','25'); self.end_headers(); return
        body=srv.body; tag=srv.tag; n=0; status=200
        if rng and srv.mode!='ignore' and self.headers.get('If-Range')==tag:
            n=int(rng.split('=')[1].split('-')[0]); status=206
            if srv.mode=='bad_range': n+=1
            if n>=len(body): self.send_response(416); self.end_headers(); return
        self.send_response(status)
        self.send_header('Content-Disposition',"attachment; filename*=UTF-8''%D9%81%D8%A7%DB%8C%D9%84.zip")
        if srv.mode!='unknown': self.send_header('Content-Length',str(len(body)-n))
        if srv.mode!='no_validator': self.send_header('ETag',tag)
        if status==206: self.send_header('Content-Range',f'bytes {n}-{len(body)-1}/{len(body)}')
        self.end_headers()
        stop=min(len(body),n+256*1024) if srv.mode=='disconnect' else len(body)
        try:
            for i in range(n,stop,32768):
                self.wfile.write(body[i:min(i+32768,stop)]); self.wfile.flush(); time.sleep(.007)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError): pass

class FileTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.srv=ThreadingHTTPServer(('127.0.0.1',0),Handler); self.srv.daemon_threads=True; self.srv.mode='normal'; self.srv.body=DATA; self.srv.tag='"one"'; self.srv.seen=[]
        self.thread=threading.Thread(target=self.srv.serve_forever,daemon=True); self.thread.start(); self.url=f'http://127.0.0.1:{self.srv.server_port}'
        self.db=self.root/'files.db'; self.store=f.FileStore(self.db); self.s=f.defaults(); self.s.update(output=str(self.root/'out'),retries=0); f.validate(self.s); self.store.save_settings(self.s); self.e=f.FileEngine(self.store)
    def tearDown(self):
        self.e.pause_all(); self.pump(lambda:not self.e.workers); self.store.close(); self.srv.shutdown(); self.srv.server_close(); self.tmp.cleanup()
    def add(self,path='/file.zip'):
        self.store.add(self.url+path,self.s); return self.store.rows()[-1]['id']
    def pump(self,predicate,timeout=8):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            self.e.tick()
            if predicate(): return
            time.sleep(.015)
        self.fail(str(self.store.rows()))
    def get(self,i): return self.store.get(i)
    def pause_partial(self,i):
        self.e.resume([i]); self.pump(lambda:0<self.get(i)['pct']<90); self.e.pause([i]); self.pump(lambda:self.get(i)['state']=='Paused'); return self.get(i)['received']
    def finish(self,i,body=DATA):
        self.e.resume([i]); self.pump(lambda:self.get(i)['state'] in ('Completed','Failed')); j=self.get(i); self.assertEqual(j['state'],'Completed',j['error']); self.assertEqual(Path(j['target']).read_bytes(),body); self.assertEqual(j['pct'],100)
    def test_real_range_resume_after_restart(self):
        i=self.add(); n=self.pause_partial(i); self.assertGreater(n,0); self.assertLess(n,len(DATA)); self.store.close(); self.store=f.FileStore(self.db); self.e=f.FileEngine(self.store); self.finish(i); self.assertTrue(any(r==f'bytes={n}-' and v=='"one"' for _,r,v in self.srv.seen)); self.assertEqual(Path(self.get(i)['target']).name,'فایل.zip')
    def test_schedule_real_http_resume(self):
        from datetime import datetime
        i=self.add(); self.e.clock=lambda:datetime(2026,12,14,1)
        self.e.configure_schedule(dict(schedule_enabled=True,schedule_days='0',schedule_start='01:00',schedule_end='07:00'))
        self.pump(lambda:0<self.get(i)['pct']<90)
        self.e.clock=lambda:datetime(2026,12,14,7)
        self.pump(lambda:not self.e.workers)
        j=self.get(i); n=j['received']; self.assertEqual(j['state'],'Queued'); self.assertGreater(n,0); self.assertLess(n,len(DATA))
        count=len(self.srv.seen); self.e.tick(); self.assertEqual(len(self.srv.seen),count)
        self.store.close(); self.store=f.FileStore(self.db); self.e=f.FileEngine(self.store)
        self.e.clock=lambda:datetime(2026,12,21,1)
        self.pump(lambda:self.get(i)['state']=='Completed')
        self.assertTrue(any(r==f'bytes={n}-' and v=='"one"' for _,r,v in self.srv.seen)); self.assertEqual(Path(self.get(i)['target']).read_bytes(),DATA)
    def test_changed_resource_restarts(self):
        i=self.add(); self.pause_partial(i); self.srv.body=NEW; self.srv.tag='"two"'; self.finish(i,NEW); self.assertTrue(any('restarting' in x for x in self.e.logs[i]))
    def test_range_ignored_restarts(self):
        i=self.add(); self.pause_partial(i); self.srv.mode='ignore'; self.finish(i); self.assertTrue(any(r for _,r,_ in self.srv.seen))
    def test_bad_range_restarts_without_corruption(self):
        i=self.add(); self.pause_partial(i); self.srv.mode='bad_range'; self.finish(i); self.assertIsNone(self.srv.seen[-1][1])
    def test_no_validator_restarts(self):
        self.srv.mode='no_validator'; i=self.add(); self.pause_partial(i); self.finish(i); self.assertFalse(any(r for _,r,_ in self.srv.seen))
    def test_truncated_response_and_resume(self):
        self.srv.mode='disconnect'; i=self.add(); self.e.resume([i]); self.pump(lambda:self.get(i)['state']=='Failed'); self.assertGreater(self.get(i)['received'],0); self.srv.mode='normal'; self.finish(i); self.assertTrue(any(r for _,r,_ in self.srv.seen))
    def test_unknown_size_and_redirect(self):
        self.srv.mode='unknown'; i=self.add('/redirect'); self.e.resume([i]); self.pump(lambda:self.get(i)['received']>0 and self.get(i)['pct']==-1); self.pump(lambda:self.get(i)['state']=='Completed'); self.assertEqual(Path(self.get(i)['target']).read_bytes(),DATA)
    def test_duplicate_collision_and_no_overwrite(self):
        i=self.add(); self.assertEqual(self.store.add(self.url+'/file.zip#x',self.s),(0,1,[])); p=Path(self.s['output'])/'فایل.zip'; p.write_bytes(b'original'); self.e.resume([i]); self.pump(lambda:self.get(i)['state']=='Failed'); self.assertIn('Duplicate on disk',self.get(i)['error']); self.assertEqual(p.read_bytes(),b'original'); self.assertEqual(list(Path(self.s['output']).glob('*.zip')),[p]); self.assertFalse((f.part_dir(self.get(i))/'data.part').exists())
    def test_retry_after(self):
        self.s['retries']=1; self.e.settings=self.s; i=self.add('/busy'); self.e.resume([i]); self.pump(lambda:self.get(i)['state']=='Retry wait'); self.assertGreater(self.get(i)['due']-time.time(),23)
    def test_proxy_modes(self):
        with patch.dict(os.environ,{'HTTP_PROXY':'http://127.0.0.1:9','NO_PROXY':''}):
            with f.make_session(self.s) as session: self.assertFalse(session.trust_env); self.assertEqual(session.proxies,{})
            for mode in ('Begzar HTTP (2081)','Begzar SOCKS5 (2080)','System / environment'):
                s=dict(self.s,proxy_mode=mode)
                with f.make_session(s) as session:
                    if mode.startswith('Begzar'): self.assertFalse(session.trust_env); self.assertEqual(session.proxies['http'],f.FILE_PROXIES[mode])
                    else: self.assertTrue(session.trust_env)
            self.finish(self.add())
    def test_explicit_http_proxy(self):
        # The local test server acts as an HTTP proxy accepting absolute request targets.
        self.e.settings=dict(self.s,proxy_mode='Custom',proxy_url=self.url)
        self.store.add('http://unreachable.invalid/archive.zip',self.s); i=self.store.rows()[0]['id']; self.finish(i)
        self.assertTrue(any(path=='http://unreachable.invalid/archive.zip' for path,_,_ in self.srv.seen))
    def test_video_progress_regression(self):
        p=core.parse_progress('__VQ_PROGRESS__22904789\t88708599\tNA\t1272189.5685456349\t51')
        self.assertAlmostEqual(p[0],25.819,places=2); self.assertEqual(p[2],51)
    def test_independent_parallel_and_priority(self):
        self.s['parallel']=2; self.e.settings=self.s; ids=[self.add('/'+str(n)) for n in range(3)]; self.store.reorder(ids[::-1]); video=core.Store(self.root/'video.db'); vs=core.defaults(); vs.update(output=str(self.root/'video'),parallel=1); video.save_settings(vs); video.add('https://youtu.be/AAAAAAAAAAA https://youtu.be/BBBBBBBBBBB',vs)
        started=[]
        class Fake:
            def __init__(self,j,s,e): self.j=j
            def start(self): started.append(self.j['id'])
            def stop(self): pass
        ve=core.Engine(video,Fake); ve.running=True; self.e.running=True; ve.tick(); self.e.tick(); self.assertEqual(len(ve.workers),1); self.assertEqual(list(self.e.workers),ids[::-1][:2]); self.e.pause_all(); self.pump(lambda:not self.e.workers); self.assertEqual(len(ve.workers),1); self.assertTrue(ve.running); video.close()
    def test_finalization_recovery(self):
        i=self.add(); j=self.get(i); p=f.part_dir(j)/'data.part'; p.parent.mkdir(parents=True); p.write_bytes(DATA); target=Path(j['output'])/'ready.rar'; self.store.update(i,state='Finalizing',source=str(p),target=str(target)); self.store.close(); self.store=f.FileStore(self.db); self.e=f.FileEngine(self.store); self.assertEqual(self.get(i)['state'],'Completed'); self.assertEqual(target.read_bytes(),DATA)

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','GUI display required')
class FileGuiTests(unittest.TestCase):
    def test_file_tab_sort_drag_and_settings(self):
        import tkinter as tk
        from app import App
        with tempfile.TemporaryDirectory() as td:
            root=tk.Tk(); a=App(root,Path(td)); p=a.files
            try:
                root.update(); a.tabs.select(a.scroll_pages['file_downloads'].master); root.update()
                p.store.add('http://example.test/a.zip http://example.test/b.exe http://example.test/c.rar',dict(p.engine.settings,output=td)); p.refresh(); root.update(); ids=p.tree.get_children()
                p.store.update(ids[0],pct=8,received=100); p.store.update(ids[1],pct=90,received=200); p.refresh(); p.sort_by('pct'); self.assertEqual(p.tree.get_children()[-1],ids[1]); p.queue_order(); root.update()
                b=p.tree.bbox(ids[0]); end=p.tree.bbox(ids[-1]); x=25; y=b[1]+b[3]//2; y2=end[1]+end[3]-2
                p.tree.event_generate('<ButtonPress-1>',x=x,y=y); p.tree.event_generate('<B1-Motion>',x=x,y=y2,state=256); p.tree.event_generate('<ButtonRelease-1>',x=x,y=y2); root.update(); self.assertEqual(p.store.rows()[-1]['id'],ids[0]); p.vars['parallel'].set('5'); p.vars['output'].set(td); self.assertTrue(p.apply(quiet=True)); self.assertEqual(p.engine.settings['parallel'],5); self.assertEqual(a.engine.settings['parallel'],3)
            finally:
                a.drag_cancel(refresh=False); p.drag_cancel(refresh=False)
                for job in root.tk.call('after','info'): root.after_cancel(job)
                a.websites.store.close(); p.store.close(); a.store.close(); a.lock.close(); root.destroy()
