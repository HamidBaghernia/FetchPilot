import json, os, tempfile, unittest
from pathlib import Path
from website_core import Manifest, digest
from website_resources import resource_page

class ResourceViewTests(unittest.TestCase):
    def test_seed_before_crawl(self):
        with tempfile.TemporaryDirectory() as d:
            job=dict(output=d,url='https://example.org/',state='Queued')
            total,_,rows=resource_page(job)
            self.assertEqual(total,1); self.assertEqual(rows[0]['label'],'Queued')
            self.assertEqual(resource_page(job,'Completed')[0],0)
            self.assertFalse((Path(d)/'.vq-mirror').exists())
    def test_manifest_live_progress_filters_and_no_writes(self):
        with tempfile.TemporaryDirectory() as d:
            job=dict(output=d,url='https://example.org/',state='Downloading')
            m=Manifest(Path(d),job['url'])
            try:
                urls=[job['url']+x for x in ('home','large.zip','next','blocked')]
                for u in urls: m.enqueue(u,0,False,100)
                m.update(urls[0],state='done',size=200,path='home/index.html')
                m.update(urls[1],state='fetching'); m.update(urls[3],state='skipped',error='robots.txt')
                part=m.partial(urls[1]); part.parent.mkdir(); part.write_bytes(b'x'*40)
                part.with_suffix('.json').write_text(json.dumps({'url':urls[1],'expected':100}))
                total,_,rows=resource_page(job)
                self.assertEqual(total,4); self.assertEqual(rows[0]['url'],urls[1]); self.assertEqual(rows[0]['percent'],40)
                self.assertEqual(m.get(urls[1])['state'],'fetching')
                self.assertEqual(resource_page(job,'Completed')[2][0]['percent'],100)
                self.assertEqual(resource_page(job,'All','INDEX.HTML')[0],1)
                self.assertEqual(resource_page(job,'Skipped')[2][0]['error'],'robots.txt')
                self.assertEqual(resource_page(job,page=99,page_size=2)[:2],(4,1))
                m.update(urls[1],state='pending'); job['state']='Paused'
                self.assertEqual(resource_page(job,'Queued')[2][0]['label'],'Paused')
                self.assertEqual(resource_page(job,'Queued')[2][0]['received'],40)
            finally: m.close()

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','GUI display required')
class ResourceGuiTests(unittest.TestCase):
    def test_selected_project_and_progress_refresh(self):
        import tkinter as tk
        from app import App
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk(); a=App(root,Path(folder)); root.update()
            try:
                w=a.websites; w.vars['output'].set(str(Path(folder)/'sites')); w.paste.insert('1.0','https://example.org/\nhttps://example.com/'); w.add()
                first,second=w.tree.get_children(); w.tree.selection_set(second); root.update()
                j=w.store.get(second); panel=w.resources
                self.assertEqual(panel.job_id,second)
                m=Manifest(Path(j['output']),j['url'])
                try:
                    url=j['url']+'large.zip'; m.enqueue(url,1,True,100); m.update(url,state='fetching')
                    part=m.partial(url); part.parent.mkdir(); part.write_bytes(b'x'*50); part.with_suffix('.json').write_text(json.dumps({'url':url,'expected':100}))
                    panel.refresh(force=True); i=digest(url); self.assertEqual(panel.tree.set(i,'percent'),'50.0%')
                    panel.tree.selection_set(i); part.write_bytes(b'x'*75); panel.refresh(force=True)
                    self.assertEqual(panel.tree.set(i,'percent'),'75.0%'); self.assertEqual(panel.tree.selection(),(i,))
                    panel.filter.set('Queued'); self.assertFalse(panel.tree.exists(i)); panel.filter.set('All')
                    w.tree.selection_set(first); root.update(); self.assertEqual(panel.job_id,first)
                    self.assertFalse(panel.tree.exists(i))
                finally: m.close()
            finally:
                for task in root.tk.splitlist(root.tk.call('after','info')): root.after_cancel(task)
                a.close(); a.tick()
