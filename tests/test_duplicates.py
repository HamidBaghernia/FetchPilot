import tempfile, unittest, time
from pathlib import Path
import core, file_core as fc

VID='VQTest00001'
URL='https://youtu.be/'+VID
FILE='https://example.test/a.zip?version=1'

class DuplicateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.v=core.Store(self.root/'v.db'); self.f=fc.FileStore(self.root/'f.db')
        self.vs=dict(core.defaults(),output=str(self.root/'videos')); self.fs=dict(fc.defaults(),output=str(self.root/'files'))
        core.validate(self.vs); fc.validate(self.fs)
    def tearDown(self):
        self.v.close(); self.f.close(); self.tmp.cleanup()
    def reopen(self):
        self.v.close(); self.f.close(); self.v=core.Store(self.root/'v.db'); self.f=fc.FileStore(self.root/'f.db')
    def test_video_alias_batch_and_completed_queue(self):
        self.assertEqual(self.v.add(URL+' https://www.youtube.com/watch?v='+VID+'&t=4 https://youtube.com/shorts/'+VID,self.vs),(1,2,[]))
        self.v.update(VID,state='Completed'); self.assertEqual(self.v.add(URL,self.vs),(0,1,[]))
    def test_file_url_normalization_and_queries(self):
        self.assertEqual(self.f.add(FILE+' HTTPS://EXAMPLE.TEST:443/a.zip?version=1#fragment https://example.test/a.zip?version=2',self.fs),(2,1,[]))
        self.assertEqual(self.f.add(URL,self.fs),(0,0,[URL]))
    def test_old_noncanonical_file_row(self):
        self.f.add(FILE,self.fs); j=self.f.rows()[0]
        with self.f.db: self.f.db.execute('UPDATE jobs SET url=? WHERE id=?',('https://EXAMPLE.TEST:443/a.zip?version=1',j['id']))
        self.assertEqual(self.f.add(FILE,self.fs),(0,1,[]))
    def test_existing_video_id_legacy_renamed_and_partial(self):
        p=Path(self.vs['output'])/f'New title [{VID}] (2).mkv'; p.write_bytes(b'old')
        self.assertEqual(self.v.add(URL,self.vs),(0,1,[])); self.assertEqual(self.v.last_duplicates,[('disk',str(p))]); p.unlink()
        (Path(self.vs['output'])/f'New title [{VID}].mp4.part').write_bytes(b'partial')
        self.assertEqual(self.v.add(URL,self.vs),(1,0,[]))
    def test_existing_file_casefold(self):
        p=Path(self.fs['output'])/'A.ZIP'; p.write_bytes(b'original')
        self.assertEqual(self.f.add(FILE,self.fs),(0,1,[])); self.assertEqual(p.read_bytes(),b'original')
    def test_history_after_remove_and_restart_both(self):
        self.v.add(URL,self.vs); j=self.v.get(VID); p=core.work_dir(j)/'video.mp4'; p.parent.mkdir(parents=True); p.write_bytes(b'video'); self.v.complete(VID,p)
        vtarget=Path(self.v.get(VID)['target']); self.v.delete(VID)
        self.f.add(FILE,self.fs); j=self.f.rows()[0]; p=fc.part_dir(j)/'data.part'; p.parent.mkdir(parents=True); p.write_bytes(b'file'); self.f.update(j['id'],title='server-name.zip'); self.f.complete(j['id'],p)
        ftarget=Path(self.f.get(j['id'])['target']); self.f.delete(j['id']); self.reopen()
        self.assertEqual(self.v.add(URL,dict(self.vs,output=str(self.root/'other'))),(0,1,[])); self.assertEqual(self.f.add(FILE,dict(self.fs,output=str(self.root/'other'))),(0,1,[]))
        vtarget.unlink(); ftarget.unlink(); self.assertEqual(self.v.add(URL,self.vs),(1,0,[])); self.assertEqual(self.f.add(FILE,self.fs),(1,0,[]))
    def test_migrate_old_completed_rows(self):
        self.f.add(FILE,self.fs); j=self.f.rows()[0]; p=Path(self.fs['output'])/'different.zip'; p.write_bytes(b'existing'); self.f.update(j['id'],state='Completed',target=str(p))
        self.v.add(URL,self.vs); vp=Path(self.vs['output'])/'oldname.mp4'; vp.write_bytes(b'old'); self.v.update(VID,state='Completed',target=str(vp))
        for st in (self.v,self.f):
            with st.db: st.db.execute('DROP TABLE download_history')
        self.reopen(); self.f.delete(j['id']); self.v.delete(VID)
        self.assertEqual(self.f.add(FILE,self.fs),(0,1,[])); self.assertEqual(self.v.add(URL,self.vs),(0,1,[]))
    def test_preflight_existing_after_queue(self):
        self.v.add(URL,self.vs); self.f.add(FILE,self.fs); (Path(self.vs['output'])/f'old [{VID}].mp4').write_bytes(b'v'); (Path(self.fs['output'])/'a.zip').write_bytes(b'f')
        for st, cls in ((self.v,core.Engine),(self.f,fc.FileEngine)):
            def forbidden(*args): self.fail('worker started for an existing download')
            e=cls(st,forbidden); e.running=True; e.tick(); self.assertFalse(e.workers); self.assertIn('Duplicate on disk',st.rows()[0]['error'])
    def test_finalization_collision_keeps_existing_and_partial(self):
        self.f.add(FILE,self.fs); j=self.f.rows()[0]; p=fc.part_dir(j)/'data.part'; p.parent.mkdir(parents=True); p.write_bytes(b'new'); target=Path(j['output'])/'a.zip'; target.write_bytes(b'old'); self.f.complete(j['id'],p)
        self.assertEqual(self.f.get(j['id'])['state'],'Failed'); self.assertEqual(target.read_bytes(),b'old'); self.assertEqual(p.read_bytes(),b'new')
        target.unlink(); self.f.finish_move(j['id']); self.assertEqual(self.f.get(j['id'])['state'],'Completed'); self.assertEqual(target.read_bytes(),b'new')
    def test_video_finalization_different_extension(self):
        self.v.add(URL,self.vs); j=self.v.get(VID); p=core.work_dir(j)/'video.mp4'; p.parent.mkdir(parents=True); p.write_bytes(b'new'); target=Path(j['output'])/f'another [{VID}].webm'; target.write_bytes(b'old'); self.v.complete(VID,p)
        self.assertEqual(self.v.get(VID)['state'],'Failed'); self.assertEqual(target.read_bytes(),b'old'); self.assertTrue(p.exists())

class DuplicateGuiTests(unittest.TestCase):
    @unittest.skipUnless(__import__('os').environ.get('DISPLAY') or __import__('os').name=='nt','GUI display required')
    def test_both_tabs_report_queue_and_disk_duplicates(self):
        import tkinter as tk
        from unittest.mock import patch
        from app import App
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk(); a=App(root,Path(folder)); root.update()
            try:
                for pane,existing,link,other in (
                    (a,f'Old [{VID}].mp4',URL,'https://youtu.be/AAAAAAAAAAA'),
                    (a.files,'a.zip',FILE,'https://example.test/b.zip')):
                    out=Path(folder)/('v' if pane is a else 'f'); out.mkdir(); (out/existing).write_bytes(b'existing'); pane.vars['output'].set(str(out)); pane.paste.insert('1.0',f'{link}\n{other}\n{other}')
                    with patch('app.messagebox.showinfo') as info:
                        pane.add(); info.assert_called_once(); self.assertIn(existing,info.call_args.args[1])
                    self.assertIn('Added 1',pane.status.get()); self.assertIn('already in queue 1',pane.status.get()); self.assertIn('already on disk 1',pane.status.get()); self.assertEqual(len(pane.store.rows()),1)
            finally:
                for job in root.tk.call('after','info'): root.after_cancel(job)
                a.websites.store.close(); a.files.store.close(); a.store.close(); a.lock.close(); root.destroy()
