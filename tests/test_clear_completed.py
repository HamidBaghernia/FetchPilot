import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from app import App


@unittest.skipUnless(os.environ.get('DISPLAY') or os.name == 'nt', 'GUI display required')
class ClearCompletedTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory()
        self.root=tk.Tk(); self.app=App(self.root,Path(self.temporary.name)); self.root.update()

    def tearDown(self):
        for pane in (self.app,self.app.files): pane.engine.workers.clear()
        for task in self.root.tk.splitlist(self.root.tk.call('after','info')): self.root.after_cancel(task)
        self.app.close(); self.app.tick(); self.temporary.cleanup()

    def test_completed_entries_clear_without_prompts_and_keep_files_and_history(self):
        for key,pane in [('video_downloads',self.app),('file_downloads',self.app.files)]:
            with self.subTest(queue=key):
                output=Path(self.temporary.name)/key; output.mkdir()
                links=[f'https://youtu.be/{letter*11}' if pane is self.app else f'https://example.test/{letter}.zip'
                       for letter in 'ABCDEFG']
                settings=dict(pane.engine.settings,output=str(output))
                self.assertEqual(pane.store.add('\n'.join(links),settings),(7,0,[]))
                rows=pane.store.rows()
                states=['Completed','Queued','Paused','Failed','Finalizing','Downloading','Completed']
                for row,state in zip(rows,states): pane.store.update(row['id'],state=state)
                target=output/'download-kept.bin'; target.write_bytes(b'completed download')
                pane.store.update(rows[0]['id'],target=str(target))
                partial=output/'partial-kept.part'; partial.write_bytes(b'unfinished download')
                pane.engine.workers[rows[-1]['id']]=Mock()
                pane.engine.logs[rows[0]['id']]=['finished']
                # The command clears all completed entries, even if hidden, and
                # ignores selection, unfinished states and registered workers.
                pane.filter.set('Failed'); pane.search.set('no matching row')
                before_other=[dict(j) for j in (self.app.files if pane is self.app else self.app).store.rows()]
                with patch('app.messagebox.askyesno',side_effect=AssertionError('Unexpected confirmation')), \
                     patch('app.messagebox.showinfo',side_effect=AssertionError('Unexpected dialog')):
                    pane.clear_completed_button.invoke()
                self.assertIsNone(pane.store.get(rows[0]['id']))
                self.assertEqual([(j['id'],j['state']) for j in pane.store.rows()],
                                 [(row['id'],state) for row,state in zip(rows[1:],states[1:])])
                self.assertEqual(target.read_bytes(),b'completed download')
                self.assertEqual(partial.read_bytes(),b'unfinished download')
                self.assertNotIn(rows[0]['id'],pane.engine.logs)
                self.assertEqual(pane.store.history_match(pane.store.identity(rows[0])),target)
                self.assertEqual(pane.store.add(links[0],settings),(0,1,[]))
                self.assertEqual([dict(j) for j in (self.app.files if pane is self.app else self.app).store.rows()],before_other)
                pane.engine.workers.clear()

    def test_button_is_next_to_remove_and_empty_queue_is_harmless(self):
        self.root.geometry('890x650')
        for key,pane in [('video_downloads',self.app),('file_downloads',self.app.files)]:
            page=self.app.scroll_pages[key]; self.app.tabs.select(page.master); self.root.update()
            controls=pane.clear_completed_button.master.winfo_children()
            index=controls.index(pane.clear_completed_button)
            self.assertEqual(controls[index-1].cget('text'),'Remove…')
            pane.clear_completed_button.invoke(); pane.clear_completed_button.invoke()
            self.assertEqual(pane.store.rows(),[])
            self.assertTrue(pane.clear_completed_button.winfo_ismapped())
            self.assertGreaterEqual(pane.clear_completed_button.winfo_width(),pane.clear_completed_button.winfo_reqwidth())
            self.assertLessEqual(pane.clear_completed_button.winfo_rootx()+pane.clear_completed_button.winfo_width(),
                                 page.canvas.winfo_rootx()+page.canvas.winfo_width())
