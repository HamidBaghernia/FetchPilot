import functools
import http.server
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import queue

import core
from media_sources import (COLLECTION, collection_target, validate_collection,
                           write_collection)


class MediaUrls(unittest.TestCase):
    def test_imdb_aliases(self):
        for path in ('video/vi123/', 'video/imdb/vi123', 'videoplayer/vi123',
                     'title/tt456/videoplayer/vi123', 'title/tt456/?ref=x#lb-vi123'):
            self.assertEqual(core.canonical('https://m.imdb.com/' + path),
                             ('imdb-vi123', 'https://www.imdb.com/video/vi123/'))

    def test_instagram_aliases_and_stories(self):
        expected = ('instagram-post-AbC_123', 'https://www.instagram.com/p/AbC_123/')
        for path in ('p/AbC_123/?img_index=2', 'reel/AbC_123/?igsh=x', 'tv/AbC_123', 'reels/AbC_123'):
            self.assertEqual(core.canonical('https://instagram.com/' + path), expected)
        self.assertEqual(core.canonical('https://instagram.com/stories/Some.User/123456/?igsh=x'),
                         ('instagram-story-123456', 'https://www.instagram.com/stories/some.user/123456/'))
        self.assertEqual(core.canonical('https://instagram.com/stories/Some.User/')[0], 'instagram-stories-some.user')
        self.assertNotEqual(core.canonical('https://instagram.com/stories/123456/')[0],
                            core.canonical('https://instagram.com/stories/someone/123456/')[0])

    def test_reject_unsupported_or_misleading_urls(self):
        for url in ('https://instagram.com.evil/p/code/', 'https://evil@instagram.com/p/code/',
                    'https://instagram.com:443/p/code/', 'https://instagram.com/user/',
                    'https://instagram.com/stories/../', 'https://instagram.com/stories/highlights/123/',
                    'https://imdb.com/title/tt123/not-a-trailer', 'https://imdb.com.evil/video/vi123/',
                    'https://imdb.com/video/vi123oops', 'file://instagram.com/p/code/'):
            self.assertIsNone(core.canonical(url), url)


class MediaStoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = core.Store(self.root / 'queue.db')
        self.settings = dict(core.defaults(), output=str(self.root / 'downloads'), proxy_mode='Direct / tunnel')
        core.validate(self.settings)
        self.store.save_settings(self.settings)
        self.url = 'https://instagram.com/p/AbC_123/'
        self.store.add(self.url, self.settings)
        self.job = self.store.rows()[0]

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def payload(self):
        folder = core.work_dir(self.job) / 'media'
        folder.mkdir(parents=True)
        for name in ('001.jpg', '002.mp4', '003.png'):
            (folder / name).write_bytes(name.encode())
        write_collection(folder, self.job['id'], ['001.jpg', '002.mp4', '003.png'])
        return folder


class CollectionTests(MediaStoreCase):
    def test_bundle_completion_history_and_restart(self):
        folder = self.payload()
        self.store.complete(self.job['id'], folder)
        job = self.store.get(self.job['id'])
        self.assertEqual(job['state'], 'Completed')
        target = Path(job['target'])
        self.assertEqual([x['name'] for x in validate_collection(target, job['id'])['files']],
                         ['001.jpg', '002.mp4', '003.png'])
        self.assertFalse(folder.exists())
        self.store.delete(job['id'])
        self.store.close(); self.store = core.Store(self.root / 'queue.db')
        self.assertEqual(self.store.add(self.url, dict(self.settings, output=str(self.root / 'other'))), (0, 1, []))
        self.assertEqual((target / '002.mp4').read_bytes(), b'002.mp4')

    def test_finalizing_recovery_before_and_after_rename(self):
        folder = self.payload(); target = collection_target(self.job)
        self.store.update(self.job['id'], state='Finalizing', source=str(folder), target=str(target))
        self.store.close(); self.store = core.Store(self.root / 'queue.db')
        self.assertEqual(self.store.get(self.job['id'])['state'], 'Completed')
        # A crash can also occur after the directory move but before the DB commit.
        self.store.update(self.job['id'], state='Finalizing')
        self.store.close(); self.store = core.Store(self.root / 'queue.db')
        self.assertEqual(self.store.get(self.job['id'])['state'], 'Completed')

    def test_collision_never_overwrites(self):
        folder = self.payload(); target = collection_target(self.job)
        target.mkdir(); (target / 'keep.jpg').write_bytes(b'old')
        self.store.complete(self.job['id'], folder)
        self.assertEqual(self.store.get(self.job['id'])['state'], 'Failed')
        self.assertTrue(folder.is_dir())
        self.assertEqual((target / 'keep.jpg').read_bytes(), b'old')
        target.joinpath('keep.jpg').unlink(); target.rmdir()
        self.store.finish_move(self.job['id'])
        self.assertEqual(self.store.get(self.job['id'])['state'], 'Completed')

    def test_invalid_missing_empty_and_partial_outputs(self):
        folder = self.payload()
        (folder / '002.mp4').write_bytes(b'')
        with self.assertRaises(OSError): self.store.complete(self.job['id'], folder)
        with self.assertRaises(OSError): write_collection(folder, self.job['id'], ['../outside.jpg'])
        with self.assertRaises(OSError): write_collection(folder, self.job['id'], [])
        (folder / 'pending.jpg.part').write_bytes(b'partial')
        with self.assertRaises(OSError): write_collection(folder, self.job['id'], ['001.jpg', '003.png'])
        self.assertNotEqual(self.store.get(self.job['id'])['state'], 'Completed')

    def test_backend_routing_and_cookie_protection(self):
        settings = dict(self.settings, auth='Cookies file', rate='2M')
        with self.assertRaisesRegex(ValueError, 'private cookie'): core.command(self.job, settings)
        cmd = core.command(self.job, settings, self.root / 'private.txt')
        self.assertIn('gallery_dl', cmd)
        self.assertIn('after:__VQ_MEDIA__{_path!j}', cmd)
        self.assertIn('skip:__VQ_MEDIA__{_path!j}', cmd)
        self.assertIn('extractor.cookies-update=false', cmd)
        self.assertIn('extractor.proxy-env=false', cmd)
        self.assertEqual(cmd[cmd.index('--proxy')+1], '')
        self.assertIn('2M', cmd)
        self.store.add('https://imdb.com/video/vi123/', self.settings)
        cmd = core.command(self.store.get('imdb-vi123'), self.settings)
        self.assertIn('yt_dlp', cmd)
        self.assertIn('height<=720', cmd[cmd.index('-f')+1])

    def test_imdb_disk_duplicate_and_independent_identity(self):
        (Path(self.settings['output']) / 'Trailer [imdb-vi123].mp4').write_bytes(b'existing')
        self.assertEqual(self.store.add('https://imdb.com/video/vi123/', self.settings), (0, 1, []))
        self.assertEqual(self.store.add('https://youtu.be/AbC_123xxxx', self.settings), (1, 0, []))

    def test_completed_manifest_can_recover_without_a_downloader(self):
        self.payload()
        events = queue.Queue()
        def forbidden(*args): self.fail('Should recover the completed local collection without network/tool access')
        worker = core.Worker(self.job, self.settings, events, forbidden)
        worker.run()
        done = next(value for _, kind, value in list(events.queue) if kind == 'done')
        self.assertEqual(done[0], 0)
        self.store.complete(self.job['id'], done[1])
        self.assertEqual(self.store.get(self.job['id'])['state'], 'Completed')

    def test_imdb_challenge_reports_cookie_recovery(self):
        self.store.add('https://imdb.com/video/vi123/', self.settings)
        job = self.store.get('imdb-vi123'); events = queue.Queue()
        script = "import sys; print('ERROR: Unable to extract next.js data'); sys.exit(1)"
        worker = core.Worker(job, self.settings, events, lambda *args: [sys.executable, '-u', '-c', script])
        worker.run()
        done = next(value for _, kind, value in list(events.queue) if kind == 'done')
        self.assertNotEqual(done[0], 0)
        self.assertIsNone(done[1])
        self.assertIn('Authentication', done[2])
        self.assertIn('same network/proxy', done[2])

    def test_proxy_refusal_explains_settings_and_does_not_repeat(self):
        error = "Unable to connect to proxy: ProxyError NewConnectionError WinError 10061 actively refused"
        settings = dict(self.settings, proxy_mode='Begzar HTTP (2081)')
        message = core.friendly_download_error(dict(id='imdb-vi2009909785'), settings, error)
        self.assertIn('Proxy unavailable:', message)
        self.assertIn('Direct / tunnel', message)
        self.assertIn('Resume selected', message)
        self.assertNotIn('IMDb returned an access challenge', message)
        self.assertFalse(core.retryable(message))

    def test_temporary_proxy_and_other_network_failures_remain_retryable(self):
        message = core.friendly_download_error(self.job, self.settings, 'ProxyError network timed out')
        self.assertTrue(core.retryable(message))
        self.assertTrue(core.retryable('network connection timed out'))


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args): pass


@unittest.skipUnless(os.name == 'nt' or os.environ.get('DISPLAY'), 'GUI display required')
class MediaGuiTests(unittest.TestCase):
    def test_screenshot_movie_url_adds_without_network(self):
        import tkinter as tk
        from app import App
        with tempfile.TemporaryDirectory() as temporary:
            root = tk.Tk(); root.withdraw(); app = App(root, Path(temporary))
            try:
                app.vars['output'].set(str(Path(temporary) / 'media'))
                app.paste.insert('1.0', 'https://www.imdb.com/title/tt0423866/')
                with patch('urllib.request.urlopen', side_effect=AssertionError('Adding must not access the network')):
                    app.add()
                self.assertEqual(len(app.store.rows()), 1)
                job = app.store.rows()[0]
                self.assertEqual(job['id'], 'imdb-tt0423866')
                self.assertEqual(job['state'], 'Queued')
                self.assertEqual(app.paste.get('1.0', 'end').strip(), '')
                self.assertIn('Added 1', app.status.get())
            finally:
                app.close(); app.tick()

    def test_instagram_queue_and_dependency_checks(self):
        import tkinter as tk
        from app import App
        with tempfile.TemporaryDirectory() as temporary:
            root = tk.Tk(); root.withdraw(); app = App(root, Path(temporary))
            try:
                app.vars['output'].set(str(Path(temporary) / 'media'))
                app.paste.insert('1.0', 'https://instagram.com/p/AbC_123/')
                app.add(); root.update_idletasks()
                job = app.store.rows()[0]
                self.assertEqual(app.tree.item(job['id'], 'values')[1], 'Original')
                with patch('app.downloader_available', return_value=True) as available, patch('app.executable', return_value=None):
                    self.assertTrue(app.apply(check_tools=True, quiet=True))
                    available.assert_called_once_with('gallery-dl')
                with patch('app.downloader_available', return_value=False):
                    self.assertFalse(app.apply(check_tools=True, quiet=True))
                    self.assertIn('gallery-dl', app.status.get())
                # IMDb needs the existing video tools but no YouTube JS runtime.
                app.store.delete(job['id'])
                app.store.add('https://imdb.com/video/vi123/', app.engine.settings)
                with patch('app.downloader_available', return_value=True), patch('app.executable', side_effect=lambda name, *args: None if name == 'deno' else name):
                    self.assertTrue(app.apply(check_tools=True, quiet=True))
            finally:
                app.close(); app.tick()


@unittest.skipUnless(importlib.util.find_spec('gallery_dl'), 'gallery-dl is not installed')
class GalleryIntegrationTests(MediaStoreCase):
    """Use gallery-dl's real parser, filename formatter, HTTP transfer and hooks."""
    def setUp(self):
        super().setUp()
        for name in ('first.jpg', 'second.mp4', 'third.png'):
            (self.root / name).write_bytes(b'media-' + name.encode())
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(QuietHandler, directory=str(self.root)))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        self.engine = None

    def tearDown(self):
        if self.engine:
            for worker in list(self.engine.workers.values()): worker.stop(); worker.thread.join(5)
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        super().tearDown()

    def factory(self, mode):
        script = Path(__file__).with_name('fixture_gallery.py').resolve()
        def make(j, s, events):
            def command(*args):
                original = core.command(*args)
                return [sys.executable, '-u', str(script), self.base, mode] + original[4:]
            return core.Worker(j, s, events, command)
        return make

    def pump(self, predicate, timeout=10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.engine.tick()
            if predicate(): return
            time.sleep(.01)
        self.fail(str(self.store.rows()) + str(self.engine.logs))

    def test_real_gallery_cli_downloads_all_media_and_story(self):
        self.store.add('https://instagram.com/stories/someone/123456/', self.settings)
        self.engine = core.Engine(self.store, self.factory('normal'))
        self.engine.resume([j['id'] for j in self.store.rows()])
        self.pump(lambda: all(j['state'] in ('Completed', 'Failed') for j in self.store.rows()))
        for job in self.store.rows():
            self.assertEqual(job['state'], 'Completed', self.engine.logs)
            files = validate_collection(job['target'], job['id'])['files']
            self.assertEqual([Path(f['name']).suffix for f in files], ['.jpg', '.mp4', '.png'])
            self.assertEqual((Path(job['target']) / files[1]['name']).read_bytes(), b'media-second.mp4')

    def test_failure_after_first_item_resumes_and_retains_it(self):
        self.engine = core.Engine(self.store, self.factory('fail'))
        self.engine.resume([self.job['id']]); self.pump(lambda: self.store.get(self.job['id'])['state'] == 'Failed')
        folder = core.work_dir(self.job) / 'media'
        first = next(folder.glob('*.jpg')); before = first.stat().st_mtime_ns
        self.assertFalse((folder / COLLECTION).exists())
        self.engine.worker_factory = self.factory('normal')
        self.engine.resume([self.job['id']]); self.pump(lambda: self.store.get(self.job['id'])['state'] == 'Completed')
        target = Path(self.store.get(self.job['id'])['target'])
        self.assertEqual((target / first.name).stat().st_mtime_ns, before)
        self.assertEqual(len(validate_collection(target, self.job['id'])['files']), 3)

    def test_pause_resume_and_empty_response(self):
        self.engine = core.Engine(self.store, self.factory('slow'))
        self.engine.resume([self.job['id']])
        folder = core.work_dir(self.job) / 'media'
        self.pump(lambda: folder.exists() and bool(list(folder.glob('*.jpg'))))
        self.engine.pause([self.job['id']]); self.pump(lambda: self.store.get(self.job['id'])['state'] == 'Paused')
        self.engine.worker_factory = self.factory('normal')
        self.engine.resume([self.job['id']]); self.pump(lambda: self.store.get(self.job['id'])['state'] == 'Completed')
        self.store.add('https://instagram.com/p/Empty/', self.settings)
        self.engine.worker_factory = self.factory('empty')
        self.engine.resume(['instagram-post-Empty']); self.pump(lambda: self.store.get('instagram-post-Empty')['state'] == 'Failed')
        self.assertIn('no media', self.store.get('instagram-post-Empty')['error'])


if __name__ == '__main__': unittest.main()
