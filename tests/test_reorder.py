import tempfile, unittest, sqlite3, os
from contextlib import closing
from pathlib import Path
from core import Store, Engine, defaults, work_dir

IDS=['AAAAAAAAAAA','BBBBBBBBBBB','CCCCCCCCCCC','DDDDDDDDDDD']

def fill(store, settings, ids=IDS):
    store.add('\n'.join('https://youtu.be/'+i for i in ids),settings)

def order(store): return [r['id'] for r in store.rows()]

class ReorderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'queue.db'
        self.store=Store(self.path); self.s=defaults(); self.s['output']=self.tmp.name
        fill(self.store,self.s)
    def tearDown(self): self.store.close(); self.tmp.cleanup()
    def test_persistence_append_and_duplicate(self):
        self.store.update(IDS[0],format_id='398+251',pct=36,state='Paused')
        old=self.store.get(IDS[0]); desired=IDS[::-1]; self.store.reorder(desired)
        self.store.close(); self.store=Store(self.path)
        self.assertEqual(order(self.store),desired)
        self.assertEqual({k:v for k,v in self.store.get(IDS[0]).items() if k!='queue_pos'}, {k:v for k,v in old.items() if k!='queue_pos'})
        fill(self.store,self.s,[IDS[1],'EEEEEEEEEEE']); self.assertEqual(order(self.store),desired+['EEEEEEEEEEE'])
    def test_legacy_migration(self):
        self.store.close()
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute('DROP INDEX jobs_queue_pos'); db.execute('ALTER TABLE jobs DROP COLUMN queue_pos')
        self.store=Store(self.path); self.assertEqual(order(self.store),IDS)
        self.store.reorder(IDS[::-1]); self.store.close(); self.store=Store(self.path)
        self.assertEqual(order(self.store),IDS[::-1])
    def test_invalid_reorder(self):
        for ids in (IDS[:-1], [IDS[0]]*4, IDS[:-1]+['EEEEEEEEEEE']):
            with self.assertRaises(ValueError): self.store.reorder(ids)
            self.assertEqual(order(self.store),IDS)
    def test_scheduler_uses_priority_without_interrupting_worker(self):
        self.s['parallel']=1; self.store.save_settings(self.s)
        started=[]
        class Fake:
            def __init__(self,j,s,e): self.vid=j['id']; self.events=e
            def start(self): started.append(self.vid)
            def stop(self): raise AssertionError('Reordering must not stop existing worker')
        e=Engine(self.store,Fake); e.running=True; e.tick(); self.assertEqual(started,[IDS[0]])
        self.store.reorder(IDS[::-1]); e.tick(); self.assertEqual(started,[IDS[0]])
        e.events.put((IDS[0],'done',(1,None,'test failure',False))); e.tick()
        self.assertEqual(started,[IDS[0],IDS[-1]])

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','GUI display required')
class DragTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from app import App
        self.tmp=tempfile.TemporaryDirectory(); self.root=tk.Tk(); self.app=App(self.root,Path(self.tmp.name)); self.root.update()
        fill(self.app.store,self.app.engine.settings); self.app.refresh(); self.root.update()
    def tearDown(self):
        self.app.drag_cancel(refresh=False)
        for job in self.root.tk.call('after','info'): self.root.after_cancel(job)
        self.app.websites.store.close(); self.app.files.store.close(); self.app.store.close(); self.app.lock.close(); self.root.destroy(); self.tmp.cleanup()
    def drag(self,source,target,down=True,commit=True):
        t=self.app.tree; a=t.bbox(source); b=t.bbox(target)
        x=30; start=a[1]+a[3]//2; end=b[1]+(b[3]-2 if down else 2)
        t.event_generate('<ButtonPress-1>',x=x,y=start); self.root.update()
        t.event_generate('<B1-Motion>',x=x,y=end,state=256); self.root.update()
        if commit:
            t.event_generate('<ButtonRelease-1>',x=x,y=end); self.root.update()
    def test_drag_down_and_up(self):
        self.drag(IDS[0],IDS[-1]); self.assertEqual(order(self.app.store),IDS[1:]+IDS[:1]); self.assertEqual(self.app.tree.get_children(),tuple(IDS[1:]+IDS[:1]))
        self.drag(IDS[0],IDS[1],False); self.assertEqual(order(self.app.store),IDS)
    def test_refresh_during_drag_and_cancel(self):
        self.drag(IDS[0],IDS[-1],commit=False); self.assertTrue(self.app.drag_active)
        self.app.store.update(IDS[0],pct=35,state='Downloading'); self.app.refresh()
        self.assertEqual(self.app.tree.get_children(),tuple(IDS[1:]+IDS[:1])); self.assertEqual(self.app.tree.set(IDS[0],'pct'),'35.0%')
        self.app.drag_cancel(); self.assertEqual(self.app.tree.get_children(),tuple(IDS)); self.assertEqual(order(self.app.store),IDS)
    def test_autoscroll_long_queue(self):
        import time
        extra=[f'X{i:010d}' for i in range(50)]
        fill(self.app.store,self.app.engine.settings,extra); self.app.refresh(); self.root.update()
        t=self.app.tree; a=t.bbox(IDS[0]); start=a[1]+a[3]//2; end=t.winfo_height()-6
        t.event_generate('<ButtonPress-1>',x=30,y=start)
        t.event_generate('<B1-Motion>',x=30,y=end,state=256)
        initial=t.yview(); deadline=time.monotonic()+.5
        while time.monotonic()<deadline: self.root.update(); time.sleep(.025)
        self.assertGreater(t.yview()[0],initial[0]); t.event_generate('<ButtonRelease-1>',x=30,y=end); self.root.update()
        self.assertGreater(order(self.app.store).index(IDS[0]),3)
    def test_sort_and_filter_protection(self):
        self.app.sort_by('title'); self.drag(IDS[0],IDS[-1]); self.assertEqual(order(self.app.store),IDS)
        self.app.filter.set('Queued'); self.app.queue_order(); self.assertIsNone(self.app.sort_column); self.assertEqual(self.app.filter.get(),'All')
        self.drag(IDS[-1],IDS[0],False); self.assertEqual(order(self.app.store),IDS[-1:]+IDS[:-1])

if __name__=='__main__': unittest.main()
