from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import core
import website_core as web


SEED='https://example.test/'


def archive(store, output):
    settings=dict(store.settings(),output=str(output),sitemaps=False,delay=.1)
    store.save_settings(settings); store.add(SEED,settings)
    job=store.rows()[0]
    manifest=web.Manifest(Path(job['output']),SEED)
    try:
        manifest.enqueue(SEED,0,False,100)
        path=manifest.path_for(SEED,'application/octet-stream')
        raw=manifest.raw(SEED); raw.parent.mkdir(parents=True,exist_ok=True)
        raw.write_bytes(b'n'*(3*1024*1024))
        manifest.update(SEED,state='done',mime='application/octet-stream',size=raw.stat().st_size,raw_version='new')
        target=web.safe_path(manifest.root,path); target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(b'old usable output')
        with manifest.db:
            for key in ('revision','crawl_complete_revision','sitemap_revision'):
                manifest.db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)',(key,'0'))
    finally: manifest.close()
    return job,target,raw


class GatedCrawler(web.Crawler):
    entered=None
    release=None
    def copy_output(self, source, target):
        self.copy_checks=0
        self.copying=True
        try: return super().copy_output(source,target)
        finally: self.copying=False
    def check(self):
        if getattr(self,'copying',False):
            self.copy_checks+=1
            if self.copy_checks==2:
                self.entered.set()
                if not self.release.wait(5): raise RuntimeError('Test copy gate timed out')
        super().check()


class ShutdownTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.store=web.WebStore(self.root/'web.db'); self.engine=web.WebEngine(self.store)
        self.gate=threading.Event(); self.release=threading.Event()
        class Worker(GatedCrawler): pass
        Worker.entered=self.gate; Worker.release=self.release
        self.worker_class=Worker
    def tearDown(self):
        self.release.set()
        for worker in list(self.engine.workers.values()): worker.stop(); worker.thread.join(10)
        self.store.close(); self.temp.cleanup()
    def pump(self, predicate, timeout=5):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            self.engine.tick()
            if predicate(): return
            time.sleep(.005)
        self.fail(str(self.store.rows()))
    def begin(self):
        job,target,raw=archive(self.store,self.root/'sites')
        self.engine=web.WebEngine(self.store,self.worker_class)
        self.engine.resume([job['id']]); self.engine.tick()
        self.assertTrue(self.gate.wait(3))
        self.pump(lambda:self.store.get(job['id'])['state']=='Finalizing')
        return job,target,raw

    def test_manual_cancel_copy_is_atomic_and_resume_does_not_download(self):
        job,target,raw=self.begin()
        self.engine.pause([job['id']]); self.release.set()
        self.pump(lambda:not self.engine.workers)
        self.assertEqual(self.store.get(job['id'])['state'],'Paused')
        self.assertEqual(target.read_bytes(),b'old usable output')
        self.assertEqual(raw.stat().st_size,3*1024*1024)
        self.assertFalse(list(target.parent.glob('.vq-tmp-*')))
        self.store.close(); self.store=web.WebStore(self.root/'web.db')
        self.engine=web.WebEngine(self.store)
        with patch.object(web.Crawler,'request',side_effect=AssertionError('Unexpected re-download')):
            self.engine.resume([job['id']]); self.pump(lambda:not self.engine.workers and self.store.get(job['id'])['state']=='Completed')
        self.assertEqual(target.read_bytes(),raw.read_bytes())
        with closing(sqlite3.connect(Path(job['output'])/'.vq-mirror'/'manifest.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT raw_version,rendered_version FROM resources').fetchone(),('new','new'))

    def test_schedule_stop_during_finalization_requeues_and_retains_manual_pause(self):
        job,target,raw=self.begin()
        self.engine.clock=lambda:datetime(2026,12,14,1)
        self.engine.configure_schedule(dict(schedule_enabled=True,schedule_days='0',schedule_start='01:00',schedule_end='07:00'))
        self.engine.clock=lambda:datetime(2026,12,14,7)
        self.engine.tick(); self.assertTrue(self.engine.workers[job['id']].cancel.is_set())
        self.release.set(); self.pump(lambda:not self.engine.workers)
        self.assertEqual(self.store.get(job['id'])['state'],'Queued')
        self.assertEqual(target.read_bytes(),b'old usable output')
        self.engine.pause([job['id']]); self.engine.clock=lambda:datetime(2026,12,21,1); self.engine.tick()
        self.assertFalse(self.engine.workers)
        self.assertEqual(self.store.get(job['id'])['state'],'Paused')
        self.engine.worker_factory=web.Crawler
        with patch.object(web.Crawler,'request',side_effect=AssertionError('Unexpected network request')):
            self.engine.resume([job['id']]); self.pump(lambda:not self.engine.workers and self.store.get(job['id'])['state']=='Completed')

    def test_network_cancellation_never_renders_archive(self):
        settings=dict(self.store.settings(),output=str(self.root/'sites'),sitemaps=False)
        self.store.add(SEED,settings); job=self.store.rows()[0]
        worker=web.Crawler(job,settings,queue.Queue())
        with patch.object(worker,'fetch',side_effect=web.Stopped),patch.object(worker,'render') as render:
            worker.run()
        render.assert_not_called()
        self.assertTrue(next(event[2][0] for event in list(worker.events.queue) if event[1]=='done'))

    def test_render_error_retains_pending_phase_and_previous_output(self):
        job,target,raw=archive(self.store,self.root/'sites')
        self.engine=web.WebEngine(self.store)
        with patch.object(web.Crawler,'copy_output',side_effect=OSError('simulated disk error')):
            self.engine.resume([job['id']]); self.pump(lambda:not self.engine.workers and self.store.get(job['id'])['state']=='Failed')
        self.assertIn('simulated disk error',self.store.get(job['id'])['error'])
        self.assertLess(self.store.get(job['id'])['pct'],100)
        self.assertEqual(target.read_bytes(),b'old usable output')
        with patch.object(web.Crawler,'request',side_effect=AssertionError('Unexpected re-download')):
            self.engine.resume([job['id']]); self.pump(lambda:not self.engine.workers and self.store.get(job['id'])['state']=='Completed')

    def test_incremental_render_and_link_map_invalidation(self):
        folder=self.root/'mirror'; m=web.Manifest(folder,SEED)
        try:
            m.enqueue(SEED,0,False,100); m.path_for(SEED,'text/html')
            m.raw(SEED).parent.mkdir(parents=True,exist_ok=True)
            m.raw(SEED).write_bytes(b'<html><a href="/next">next</a><script>void(0)</script></html>')
            m.update(SEED,state='done',mime='text/html',raw_version='html1')
            worker=web.Crawler(dict(url=SEED),web.defaults(),queue.Queue()); worker.m=m
            worker.render(); first=(folder/'index.html').read_text()
            self.assertIn('https://example.test/next',first)
            other=SEED+'next'; m.enqueue(other,1,False,100); m.path_for(other,'application/octet-stream')
            m.raw(other).write_bytes(b'new local resource'); m.update(other,state='done',mime='application/octet-stream',raw_version='bin1')
            with patch.object(worker,'copy_output',wraps=worker.copy_output) as copy:
                worker.render(); self.assertEqual(copy.call_count,1)
                worker.render(); self.assertEqual(copy.call_count,1)
                worker.s['scripts']=True; worker.render(); self.assertEqual(copy.call_count,1)
            self.assertIn('href="next"',(folder/'index.html').read_text())
            self.assertIn('<script>',(folder/'index.html').read_text())
        finally: m.close()

    def test_legacy_manifest_migration_is_additive_and_idempotent(self):
        folder=self.root/'legacy'; private=folder/'.vq-mirror'; private.mkdir(parents=True)
        with closing(sqlite3.connect(private/'manifest.sqlite3')) as db:
            db.executescript("CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE resources(url TEXT PRIMARY KEY,depth INTEGER,asset INTEGER,state TEXT,path TEXT,mime TEXT,etag TEXT,modified TEXT,alias TEXT,size INTEGER,error TEXT,encoding TEXT); INSERT INTO resources VALUES('https://example.test/',0,0,'done','index.html','text/html','','','',4,'','');")
        for _ in range(2):
            m=web.Manifest(folder,SEED)
            try:
                self.assertEqual(m.db.execute('SELECT COUNT(*) FROM resources').fetchone()[0],1)
                self.assertEqual(m.get(SEED)['raw_version'],'')
            finally: m.close()

    def test_finalizing_recovery_preserves_schedule_intent(self):
        settings=dict(self.store.settings(),output=str(self.root/'sites'))
        self.store.add(SEED,settings); ident=self.store.rows()[0]['id']
        for enabled,hold,expected in ((False,False,'Paused'),(True,False,'Queued'),(True,True,'Paused')):
            self.store.save_settings(dict(settings,schedule_enabled=enabled,schedule_hold=hold))
            self.store.update(ident,state='Finalizing'); self.store.close(); self.store=web.WebStore(self.root/'web.db')
            self.assertEqual(self.store.get(ident)['state'],expected)

    def test_video_stop_does_not_wait_for_process_lock(self):
        worker=core.Worker({'id':'test'}, {}, queue.Queue()); killed=threading.Event()
        worker.lock.acquire()
        try:
            with patch.object(worker,'_kill',side_effect=killed.set):
                start=time.monotonic(); worker.stop()
                self.assertLess(time.monotonic()-start,.2)
                self.assertTrue(worker.cancel.is_set()); self.assertFalse(killed.is_set())
                worker.lock.release(); self.assertTrue(killed.wait(2))
        finally:
            if worker.lock.locked(): worker.lock.release()

    def test_progress_events_are_bounded_and_checkpointed(self):
        store=core.Store(self.root/'video.db')
        try:
            store.add('https://youtu.be/AAAAAAAAAAA',dict(store.settings(),output=str(self.root)))
            engine=core.Engine(store); ident=store.rows()[0]['id']; engine.workers[ident]=object()
            for i in range(1000): engine.events.put((ident,'progress',(i,0,-1)))
            engine.tick()
            self.assertEqual(engine.events.qsize(),900)
            with closing(sqlite3.connect(self.root/'video.db')) as saved:
                self.assertEqual(saved.execute('SELECT pct FROM jobs').fetchone()[0],99)
        finally: store.close()

    def test_large_queue_pause_is_saved_in_one_transaction(self):
        store=core.Store(self.root/'video.db')
        try:
            links=['https://youtu.be/X'+str(i).zfill(10) for i in range(500)]
            store.add('\n'.join(links),dict(store.settings(),output=str(self.root)))
            store.update('X0000000000',state='Completed')
            trace=[]; store.db.set_trace_callback(trace.append)
            core.Engine(store).pause_all()
            self.assertEqual(sum(sql=='COMMIT' for sql in trace),1)
            with closing(sqlite3.connect(self.root/'video.db')) as saved:
                self.assertEqual(saved.execute("SELECT COUNT(*) FROM jobs WHERE state='Paused'").fetchone()[0],499)
                self.assertEqual(saved.execute("SELECT state FROM jobs WHERE id='X0000000000'").fetchone()[0],'Completed')
        finally: store.close()


@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','GUI display required')
class ShutdownGuiTests(unittest.TestCase):
    def test_periodic_ui_checkpoint_restores_drafts_without_applying_them(self):
        from app import App
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder); root=__import__('tkinter').Tk(); app=App(root,path); root.update()
            try:
                app.paste.insert('1.0','https://example.test/unsent')
                app.vars['parallel'].set('7'); app.auto.set(True)
                app.schedule_panels[0].enabled.set(True)
                app.tabs.select(app.scroll_pages['video_settings'].master)
                app.next_checkpoint=0; app.tick()
                self.assertTrue((path/'session_state.json').is_file())
                self.assertEqual(app.store.settings()['parallel'],3)
                self.assertFalse(app.store.settings()['schedule_enabled'])
                with patch('session_state.os.replace') as replace:
                    app.save_session(); replace.assert_not_called()
            finally:
                for task in root.tk.splitlist(root.tk.call('after','info')): root.after_cancel(task)
                app.close(); app.tick()
            root=__import__('tkinter').Tk(); app=App(root,path); root.update()
            try:
                self.assertEqual(app.paste.get('1.0','end-1c'),'https://example.test/unsent')
                self.assertEqual(app.vars['parallel'].get(),'7')
                self.assertEqual(app.engine.settings['parallel'],3)
                self.assertTrue(app.auto.get()); self.assertFalse(app.engine.running)
                self.assertTrue(app.schedule_panels[0].enabled.get())
                self.assertFalse(app.engine.settings['schedule_enabled'])
                self.assertEqual(app.tabs.tab(app.tabs.select(),'text').strip(),'Video settings')
            finally:
                for task in root.tk.splitlist(root.tk.call('after','info')): root.after_cancel(task)
                app.close(); app.tick()

    def test_close_remains_responsive_while_canceled_worker_drains(self):
        import tkinter as tk
        from app import App
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk(); app=App(root,Path(folder)); root.update()
            entered=threading.Event(); release=threading.Event()
            class Worker(GatedCrawler): pass
            Worker.entered=entered; Worker.release=release
            job,target,_=archive(app.websites.store,Path(folder)/'sites')
            engine=web.WebEngine(app.websites.store,Worker); app.websites.engine=engine
            engine.resume([job['id']]); engine.tick()
            self.assertTrue(entered.wait(3))
            alive=[]
            try:
                start=time.monotonic(); app.close(); self.assertLess(time.monotonic()-start,.5)
                root.after(10,lambda:alive.append(True))
                deadline=time.monotonic()+.2
                while time.monotonic()<deadline: root.update(); time.sleep(.005)
                self.assertTrue(alive); self.assertTrue(root.winfo_exists())
                self.assertEqual(target.read_bytes(),b'old usable output')
            finally:
                release.set()
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    try:
                        if not root.winfo_exists(): break
                        root.update()
                    except tk.TclError: break
                    time.sleep(.005)
                for worker in list(engine.workers.values()): worker.thread.join(5)
            with closing(sqlite3.connect(Path(folder)/'website_queue.sqlite3')) as db:
                self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(job['id'],)).fetchone()[0],'Paused')
