import os, tempfile, unittest, threading, time, queue, sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
import website_core as w

class Handler(BaseHTTPRequestHandler):
    version=1; calls=[]; slow=False; payload=b'x'*1024*1024
    def log_message(self,*a): pass
    def do_GET(self):
        path=urlsplit(self.path).path; type(self).calls.append((self.path,dict(self.headers)))
        pages={'/robots.txt':('text/plain',b'User-agent: *\nDisallow: /blocked\n'), '/':('text/html',f'<html><head><link rel="stylesheet" href="/assets/site.css"></head><body><a href="/about/#part">about</a><a href="/redirect">redirect</a><a href="/blocked">blocked</a><a href="https://example.invalid/out">external</a><img src="/assets/pic.png"><a href="/large.bin">large</a>{"<a href=/new>new</a>" if self.version==2 else ""}<script>alert(1)</script></body></html>'.encode()), '/about/':('text/html',b'<html><body><a href="/">home</a><p id="part">text</p></body></html>'), '/new':('text/html',b'<html>new content</html>'), '/assets/site.css':('text/css',b'@import "more.css"; body {background: url(pic.png)}'), '/assets/more.css':('text/css',b'p {color:red}'), '/assets/pic.png':('image/png',b'png-test'), '/large.bin':('application/octet-stream',self.payload)}
        if path=='/sitemap.xml':
            data=f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>http://127.0.0.1:{self.server.server_port}/hidden</loc></url></urlset>'.encode(); self.send_response(200); self.send_header('Content-Type','application/xml'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data); return
        if path=='/hidden': pages[path]=('text/html',b'<html>Only in sitemap</html>')
        if path=='/redirect': self.send_response(302); self.send_header('Location','/about/'); self.end_headers(); return
        if path not in pages: self.send_error(404); return
        mime,data=pages[path]; etag='"'+str(self.version if path=='/' else 1)+'"'
        if self.headers.get('If-None-Match')==etag:
            self.send_response(304); self.end_headers(); return
        n=0
        if self.headers.get('Range') and self.headers.get('If-Range')==etag: n=int(self.headers['Range'].split('=')[1][:-1])
        self.send_response(206 if n else 200); self.send_header('Content-Type',mime); self.send_header('ETag',etag); self.send_header('Content-Length',str(len(data)-n))
        if n: self.send_header('Content-Range',f'bytes {n}-{len(data)-1}/{len(data)}')
        self.end_headers()
        try:
            for i in range(n,len(data),16384):
                gate=getattr(self.server,'transfer_gate',None)
                if path=='/large.bin' and gate is not None and i>=n+262144:
                    self.server.transfer_entered.set()
                    if not gate.wait(20):
                        self.server.gate_timed_out=True
                        raise TimeoutError('Local transfer gate was not released')
                self.wfile.write(data[i:i+16384]); self.wfile.flush()
                if path=='/large.bin' and self.slow: time.sleep(.025)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError): pass

class WebsiteTests(unittest.TestCase):
    def setUp(self):
        Handler.version=1; Handler.calls=[]; Handler.slow=False
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler); threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.url=f'http://127.0.0.1:{self.server.server_port}/'; self.store=w.WebStore(self.root/'queue.db'); self.s=w.defaults(); self.s.update(output=str(self.root/'sites'),delay=.1); self.store.save_settings(self.s); self.store.add(self.url,self.s); self.id=self.store.rows()[0]['id']; self.engine=w.WebEngine(self.store); self.site=Path(self.store.get(self.id)['output'])
    def tearDown(self):
        for worker in self.engine.workers.values(): worker.stop(); worker.thread.join(20)
        self.store.close(); self.server.shutdown(); self.server.server_close(); self.tmp.cleanup()
    def finish(self,timeout=20):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            self.engine.tick()
            if not self.engine.workers and self.store.get(self.id)['state'] not in ('Queued','Downloading','Pausing'): return self.store.get(self.id)
            time.sleep(.02)
        self.fail('Timed out')
    def start(self): self.engine.resume([self.id]); return self.finish()
    def test_mirror_links_robots_css_redirect_and_update(self):
        self.assertEqual(self.start()['state'],'Completed')
        index=self.site/'index.html'; soup=BeautifulSoup(index.read_bytes(),'html.parser'); links=[a['href'] for a in soup.find_all('a')]
        self.assertIn('about/index.html#part',links); self.assertIn('about/index.html',links); self.assertIn('https://example.invalid/out',links); self.assertFalse(soup.find('script'))
        self.assertTrue((self.site/'hidden/index.html').is_file()); self.assertTrue((self.site/'assets/pic.png').is_file()); self.assertIn('more.css',(self.site/'assets/site.css').read_text()); self.assertEqual((self.site/'large.bin').read_bytes(),Handler.payload); self.assertNotIn('/blocked',[x[0] for x in Handler.calls]); self.assertEqual(self.store.add(self.url,self.s)[:2],(0,1))
        Handler.version=2; Handler.calls=[]; self.engine.revise([self.id]); self.assertEqual(self.finish()['state'],'Completed'); self.assertIn('new/index.html',index.read_text()); self.assertTrue((self.site/'new/index.html').is_file()); self.assertTrue(any('If-None-Match' in h for _,h in Handler.calls)); self.assertIn('about/index.html#part',index.read_text())
    def test_pause_resume_after_reopen_range(self):
        Handler.slow=True; self.engine.resume([self.id]); self.engine.tick(); deadline=time.monotonic()+15; part=self.site/'.vq-mirror'/'parts'/w.digest(self.url+'large.bin')
        while time.monotonic()<deadline:
            self.engine.tick()
            if part.exists() and part.stat().st_size>=65536: break
            time.sleep(.02)
        self.assertTrue(part.exists()); self.engine.pause([self.id]); self.assertEqual(self.finish()['state'],'Paused'); n=part.stat().st_size; self.assertGreater(n,0); self.assertLess(n,len(Handler.payload)); self.store.close(); self.store=w.WebStore(self.root/'queue.db'); self.engine=w.WebEngine(self.store); Handler.slow=False; self.assertEqual(self.start()['state'],'Completed'); self.assertEqual((self.site/'large.bin').read_bytes(),Handler.payload); self.assertTrue(any(h.get('Range')==f'bytes={n}-' for _,h in Handler.calls))
    def test_live_resource(self):
        from website_resources import resource_page
        Handler.slow=True
        self.server.transfer_gate=threading.Event(); self.server.transfer_entered=threading.Event()
        self.server.gate_timed_out=False
        self.engine.resume([self.id]); end=time.monotonic()+15
        found=False
        try:
            while time.monotonic()<end:
                self.engine.tick()
                try:
                    rows=resource_page(self.store.get(self.id))[2]
                except (sqlite3.Error, OSError):
                    time.sleep(.02); continue
                for r in rows:
                    if r['url'].endswith('large.bin') and r['label']=='Downloading' and r['percent'] is not None and 0<r['percent']<100:
                        found=True; break
                if found: break
                time.sleep(.03)
            self.assertTrue(found)
            self.assertFalse(self.server.gate_timed_out)
            self.engine.pause([self.id])
        finally:
            self.server.transfer_gate.set()
        self.assertEqual(self.finish()['state'],'Paused')
        row=next(r for r in resource_page(self.store.get(self.id))[2] if r['url'].endswith('large.bin'))
        self.assertEqual(row['label'],'Paused'); self.assertGreater(row['received'],0)
        Handler.slow=False; self.assertEqual(self.start()['state'],'Completed')
        row=next(r for r in resource_page(self.store.get(self.id))[2] if r['url'].endswith('large.bin'))
        self.assertEqual(row['percent'],100); self.assertEqual(row['received'],len(Handler.payload))

    def test_reattach_existing_mirror_after_removal(self):
        self.assertEqual(self.start()['state'],'Completed'); self.engine.revise([self.id]); self.assertEqual(self.finish()['state'],'Completed')
        rev=self.store.get(self.id)['revision']; self.store.remove(self.id); self.s['output']=str(self.root/'new-destination'); self.assertEqual(self.store.add(self.url,self.s)[:2],(1,0)); j=self.store.get(self.id); self.assertEqual(j['output'],str(self.site)); self.assertEqual(j['revision'],rev)
        Handler.calls=[]; self.assertEqual(self.start()['state'],'Completed'); self.assertEqual(Handler.calls,[])
    def test_scope_and_path_collision(self):
        self.assertTrue(w.scope('https://example.com/','https://a.example.com/x',True)); self.assertFalse(w.scope('https://example.com/','https://example.com.evil/x',True)); self.assertFalse(w.scope('https://example.com/','https://a.example.com/x'))
        m=w.Manifest(self.root/'collision',self.url)
        try:
            a=self.url+'a'; b=self.url+'a/'; c=self.url+'a?q=1'; d=self.url+'%2e%2e/CON'
            for u in (a,b,c,d): m.enqueue(u,0,False,10)
            paths=[m.path_for(u,'text/html') for u in (a,b,c,d)]; self.assertEqual(len(set(paths)),4); self.assertTrue(all(w.safe_path(m.root,p).resolve().is_relative_to(m.root.resolve()) for p in paths))
        finally:m.close()
    def test_schedule_and_priority(self):
        from datetime import datetime
        self.engine.configure_schedule(dict(schedule_enabled=True,schedule_start='01:00',schedule_end='07:00',schedule_days='0'))
        self.engine.clock=lambda:datetime(2026,12,14,0,59); self.engine.tick(); self.assertFalse(self.engine.workers)
        self.engine.clock=lambda:datetime(2026,12,14,1); self.engine.tick(); self.assertTrue(self.engine.workers)
        self.engine.clock=lambda:datetime(2026,12,14,7); self.engine.tick(); self.assertEqual(self.store.get(self.id)['state'],'Queued')
        for worker in list(self.engine.workers.values()):worker.thread.join(20)
        self.engine.tick(); self.assertFalse(self.engine.workers); self.assertEqual(self.store.get(self.id)['state'],'Queued')
    def test_limits(self):
        self.engine.settings['max_urls']=2; j=self.start(); self.assertEqual(j['state'],'Failed'); self.assertIn('limit',j['error'].lower()); self.assertLessEqual(j['total'],2)

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','GUI display required')
class WebsiteGuiTests(unittest.TestCase):
    def test_website_pane_and_independent_settings(self):
        import tkinter as tk
        from app import App
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk(); a=App(root,Path(folder)); root.update()
            try:
                wq=a.websites; wq.vars['output'].set(str(Path(folder)/'sites')); wq.vars['parallel'].set('2'); wq.paste.insert('1.0','https://example.com/\nhttps://example.org/'); wq.add(); root.update(); self.assertEqual(len(wq.tree.get_children()),2); self.assertEqual(wq.engine.settings['parallel'],2); self.assertNotEqual(wq.engine.settings['output'],a.files.engine.settings['output']); wq.sort_by('title'); wq.queue_order(); ids=wq.tree.get_children(); wq.store.reorder(ids[::-1]); wq.refresh(); self.assertEqual(wq.tree.get_children(),ids[::-1]); self.assertFalse(a.engine.running); self.assertFalse(a.files.engine.running)
            finally:
                for job in root.tk.call('after','info'): root.after_cancel(job)
                wq.store.close(); a.files.store.close(); a.store.close(); a.lock.close(); root.destroy()
