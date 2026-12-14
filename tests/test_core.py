import sys, tempfile, time, unittest
from pathlib import Path
from core import *

class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.store=Store(self.root/'queue.db'); self.s=defaults(); self.s['output']=str(self.root/'out'); validate(self.s)
        self.store.save_settings(self.s)
    def tearDown(self): self.store.close(); self.tmp.cleanup()
    def add(self,ids=('VQTest00001',)):
        return self.store.add('\n'.join('https://youtu.be/'+i for i in ids),self.s)
    def pump(self,engine,predicate,timeout=8):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            engine.tick()
            if predicate(): return
            time.sleep(.025)
        self.fail('Timed out: '+str(self.store.rows()))
    def engine(self,mode='ok'):
        script=Path(__file__).with_name('fake_downloader.py').resolve()
        return Engine(self.store,lambda j,s,e: Worker(j,s,e,lambda *_:[sys.executable,'-u',str(script),mode]))
    def test_links_and_default(self):
        self.assertEqual(self.s['quality'],'Up to 720p'); self.assertEqual(self.add(),(1,0,[])); self.assertEqual(self.add(),(0,1,[]))
        self.assertIsNone(canonical('https://youtube.com.evil/watch?v=VQTest00001'))
        self.assertIsNone(canonical('https://youtube.com/playlist?list=foo'))
        self.assertEqual(canonical('https://youtube.com/shorts/VQTest00001?feature=share')[0],'VQTest00001')
    def test_command(self):
        self.add(); j=self.store.rows()[0]; cmd=command(j,self.s)
        self.assertIn('http://127.0.0.1:2081',cmd); self.assertIn('--continue',cmd); self.assertIn('height<=720',cmd[cmd.index('-f')+1]); self.assertIn('--no-playlist',cmd)
        j['format_id']='136+140'; self.s['proxy_mode']='Begzar SOCKS5 (2080)'; self.s['auth']='Firefox'
        cmd=command(j,self.s); self.assertIn('136+140',cmd); self.assertIn('socks5://127.0.0.1:2080',cmd); self.assertIn('firefox',cmd)
        self.s['proxy_mode']='Direct / tunnel'; cmd=command(j,self.s); self.assertEqual(cmd[cmd.index('--proxy')+1],'')
    def test_pause_resume_and_output(self):
        self.add(); e=self.engine(); vid=self.store.rows()[0]['id']; e.resume([vid]); self.pump(e,lambda:self.store.get(vid)['pct']>10)
        e.pause([vid]); self.pump(e,lambda:self.store.get(vid)['state']=='Paused'); j=self.store.get(vid); part=work_dir(j)/'video.mp4.part'; self.assertTrue(part.exists()); before=part.stat().st_size; self.assertGreater(before,0)
        self.assertEqual(j['format_id'],'136+140'); e.resume([vid]); self.pump(e,lambda:self.store.get(vid)['state']=='Completed'); j=self.store.get(vid); self.assertEqual(Path(j['target']).read_bytes(),b'x'*30); self.assertFalse(part.exists())
    def test_parallel(self):
        self.add(('VQTest00001','AAAAAAAAAAA','BBBBBBBBBBB')); self.s['parallel']=2; self.store.save_settings(self.s); e=self.engine(); e.running=True
        e.tick(); self.assertEqual(len(e.workers),2); self.pump(e,lambda:all(j['state']=='Completed' for j in self.store.rows()))
    def test_restart_recovery(self):
        self.add(); vid=self.store.rows()[0]['id']; self.store.update(vid,state='Downloading',format_id='136+140',pct=20)
        self.store.close(); self.store=Store(self.root/'queue.db'); j=self.store.get(vid); self.assertEqual(j['state'],'Paused'); self.assertEqual(j['format_id'],'136+140'); self.assertEqual(j['pct'],20)
    def test_retry(self):
        self.add(); e=self.engine('fail'); e.running=True; vid=self.store.rows()[0]['id']; self.pump(e,lambda:self.store.get(vid)['state']=='Retry wait'); self.assertGreater(self.store.get(vid)['due'],time.time()); e.pause_all()
    def test_finalizing_recovery(self):
        self.add(); j=self.store.rows()[0]; src=work_dir(j)/'video.mp4'; src.parent.mkdir(parents=True); src.write_bytes(b'video'); dst=Path(j['output'])/'done.mp4'; self.store.update(j['id'],state='Finalizing',source=str(src),target=str(dst)); self.store.close(); self.store=Store(self.root/'queue.db'); self.assertEqual(self.store.get(j['id'])['state'],'Completed'); self.assertEqual(dst.read_bytes(),b'video')

if __name__=='__main__': unittest.main()
