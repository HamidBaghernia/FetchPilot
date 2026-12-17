import unittest, tempfile, os
from datetime import datetime
from pathlib import Path
import schedule as weekly
from core import Store, Engine
from file_core import FileStore, FileEngine

MON = datetime(2026,12,14,1)
TUE = datetime(2026,12,15,1)

def config(**kw):
    return {**weekly.DEFAULTS,'schedule_enabled':True,**kw}

class WindowTests(unittest.TestCase):
    def test_boundaries_and_day(self):
        s=config(schedule_days='0')
        for minute,expected in [(MON.replace(hour=0,minute=59),False),(MON,True),(MON.replace(hour=6,minute=59),True),(MON.replace(hour=7),False),(TUE,False)]:
            self.assertEqual(weekly.in_window(s,minute),expected)
    def test_overnight_and_week_wrap(self):
        s=config(schedule_days='6',schedule_start='23:00',schedule_end='07:00')
        for dt,expected in [(datetime(2026,12,13,22,59),False),(datetime(2026,12,13,23),True),(MON,True),(MON.replace(hour=7),False),(MON.replace(hour=23),False)]:
            self.assertEqual(weekly.in_window(s,dt),expected)
    def test_validation(self):
        for changes in [dict(schedule_start='24:00'),dict(schedule_end='7:00'),dict(schedule_days=''),dict(schedule_days='7'),dict(schedule_end='01:00')]:
            with self.assertRaises(ValueError): weekly.validate(config(**changes))
        self.assertTrue(weekly.in_window(weekly.DEFAULTS,MON))

class Fake:
    def __init__(self,j,s,events): self.id=j['id']; self.events=events; self.stopped=0
    def start(self): pass
    def stop(self): self.stopped+=1

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name); self.stores=[]
    def tearDown(self):
        for store in self.stores: store.close()
        self.tmp.cleanup()
    def make(self,file=False):
        store=(FileStore if file else Store)(self.path/('files.db' if file else 'videos.db')); self.stores.append(store)
        s=store.settings(); s['output']=self.tmp.name; s['parallel']=1; store.save_settings(s)
        store.add('https://example.com/a.zip https://example.com/b.zip' if file else 'https://youtu.be/AAAAAAAAAAA https://youtu.be/BBBBBBBBBBB',s)
        e=(FileEngine if file else Engine)(store,Fake); e.clock=lambda:MON; return store,e,[j['id'] for j in store.rows()]
    def done(self,e,vid,file=False):
        e.events.put((vid,'done',(None,'',True,False,0) if file else (1,None,'',True)))
    def test_independent_windows_and_resume(self):
        v,ve,vi=self.make(); f,fe,fi=self.make(True)
        ve.configure_schedule(config(schedule_days='0')); fe.configure_schedule(config(schedule_days='1'))
        ve.tick(); fe.tick(); self.assertEqual(list(ve.workers),vi[:1]); self.assertFalse(fe.workers)
        v.update(vi[0],pct=45); ve.clock=lambda:MON.replace(hour=7); ve.tick(); self.assertEqual(ve.workers[vi[0]].stopped,1)
        self.done(ve,vi[0]); ve.tick(); self.assertEqual(v.get(vi[0])['state'],'Queued'); self.assertEqual(v.get(vi[0])['pct'],45); self.assertEqual(v.get(vi[0])['attempts'],0)
        fe.clock=lambda:TUE; fe.tick(); self.assertEqual(list(fe.workers),fi[:1]); self.assertFalse(ve.workers)
        fe.clock=lambda:TUE.replace(hour=7); fe.tick(); self.done(fe,fi[0],True); fe.tick(); self.assertEqual(f.get(fi[0])['state'],'Queued')
        ve.clock=lambda:datetime(2026,12,21,1); ve.tick(); self.assertEqual(list(ve.workers),vi[:1])
    def test_manual_pause_wins_over_scheduled_stop(self):
        s,e,ids=self.make(); e.configure_schedule(config()); e.tick(); e.clock=lambda:MON.replace(hour=7); e.tick(); e.pause(ids[:1]); self.done(e,ids[0]); e.tick(); self.assertEqual(s.get(ids[0])['state'],'Paused')
        e.clock=lambda:TUE; e.tick(); self.assertEqual(list(e.workers),ids[1:])
    def test_pause_all_persists_and_resume_obeys_window(self):
        s,e,ids=self.make(); e.configure_schedule(config()); e.tick(); e.pause_all(); self.done(e,ids[0]); e.tick(); self.assertTrue(s.settings()['schedule_hold']); self.assertFalse(Engine(s,Fake).running)
        e.clock=lambda:MON.replace(hour=10); e.resume(ids[:1]); e.tick(); self.assertFalse(e.workers); self.assertFalse(s.settings()['schedule_hold']); e.clock=lambda:TUE; e.tick(); self.assertEqual(list(e.workers),ids[:1])
    def test_shutdown_and_reopen(self):
        for file in (False,True):
            s,e,ids=self.make(file); e.configure_schedule(config()); e.tick(); e.shutdown(); self.done(e,ids[0],file); e.tick(); self.assertEqual(s.get(ids[0])['state'],'Queued'); self.assertFalse(s.settings()['schedule_hold']); self.assertTrue((FileEngine if file else Engine)(s,Fake).running)
    def test_crash_recovery_respects_manual_pause(self):
        s,e,ids=self.make(); e.configure_schedule(config()); e.tick(); s.update(ids[1],state='Pausing'); s.close(); self.stores.remove(s); s=Store(self.path/'videos.db'); self.stores.append(s); self.assertEqual(s.get(ids[0])['state'],'Queued'); self.assertEqual(s.get(ids[1])['state'],'Paused')
    def test_edit_schedule_while_running(self):
        s,e,ids=self.make(); e.running=True; e.tick(); e.configure_schedule(config(schedule_days='1')); e.tick(); self.assertEqual(e.workers[ids[0]].stopped,1); self.done(e,ids[0]); e.tick(); e.configure_schedule({'schedule_enabled':False}); e.tick(); self.assertEqual(list(e.workers),ids[:1])

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','GUI display required')
class UITests(unittest.TestCase):
    def test_independent_settings_and_apply(self):
        import tkinter as tk
        from app import App
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk(); a=App(root,Path(folder)); root.update()
            try:
                v,f,w=a.schedule_panels; v.enabled.set(True); v.start.set('02:00'); v.end.set('04:00'); v.days[1].set(False); v.save()
                f.enabled.set(True); f.start.set('23:00'); f.end.set('07:00'); f.save(); self.assertTrue(a.apply()); self.assertTrue(a.files.apply())
                w.enabled.set(True); w.start.set('03:00'); w.end.set('05:00'); w.days[2].set(False); w.save(); self.assertTrue(a.websites.apply())
                self.assertEqual(a.websites.store.settings()['schedule_start'],'03:00'); self.assertNotIn('2',a.websites.store.settings()['schedule_days'].split(',')); self.assertIn('2',a.store.settings()['schedule_days'].split(','))
                self.assertEqual(a.store.settings()['schedule_start'],'02:00'); self.assertEqual(a.files.store.settings()['schedule_start'],'23:00'); self.assertNotIn('1',a.store.settings()['schedule_days'].split(',')); self.assertIn('1',a.files.store.settings()['schedule_days'].split(','))
            finally:
                for job in root.tk.call('after','info'): root.after_cancel(job)
                a.websites.store.close(); a.files.store.close(); a.store.close(); a.lock.close(); root.destroy()

    def test_shared_schedule_page_and_persistence(self):
        import tkinter as tk
        from tkinter import ttk
        from app import App
        from website_core import WebStore
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)
            store=WebStore(path/'website_queue.sqlite3')
            saved={**store.settings(),'schedule_enabled':True,'schedule_start':'23:15','schedule_end':'06:30','schedule_days':'1,4'}
            store.save_settings(saved); store.close()
            root=tk.Tk(); a=App(root,path)
            try:
                panels=a.schedule_panels
                self.assertEqual([p.frame.cget('text') for p in panels],['Video downloads','File downloads','Website downloads'])
                self.assertTrue(all(p.frame.master is panels[0].frame.master for p in panels))
                self.assertIs(panels[2].engine,a.websites.engine)
                self.assertFalse(hasattr(a.websites,'schedule_panel'))
                w=panels[2]; self.assertTrue(w.enabled.get()); self.assertEqual(w.start.get(),'23:15'); self.assertEqual(w.end.get(),'06:30')
                self.assertEqual([i for i,v in enumerate(w.days) if v.get()],[1,4])
                page=a.scroll_pages['schedules'].master; notebook=a.tabs
                self.assertEqual(notebook.tab(page,'text').strip(),'Schedules')
                notebook.select(page); root.geometry('890x650'); root.update()
                a.schedule_canvas.yview_moveto(1); root.update_idletasks()
                self.assertAlmostEqual(a.schedule_canvas.yview()[1],1.0)
                self.assertTrue(w.frame.winfo_ismapped())
                w.start.set('22:30'); w.save(); a.update_schedule_labels(); a.websites.refresh()
                self.assertEqual(a.websites.store.settings()['schedule_start'],'22:30')
                self.assertEqual(a.store.settings()['schedule_start'],'01:00')
                self.assertEqual(a.files.store.settings()['schedule_start'],'01:00')
            finally:
                for job in root.tk.call('after','info'): root.after_cancel(job)
                a.websites.store.close(); a.files.store.close(); a.store.close(); a.lock.close(); root.destroy()
