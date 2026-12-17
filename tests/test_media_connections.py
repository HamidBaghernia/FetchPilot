import os
import queue
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import core


def job(identity, url):
    return dict(id=identity, url=url, quality='Up to 720p', format_id='')


YOUTUBE = job('VQTest00001', 'https://www.youtube.com/watch?v=VQTest00001')
IMDB = job('imdb-vi123', 'https://www.imdb.com/video/vi123/')
INSTAGRAM = job('instagram-post-AbC', 'https://www.instagram.com/p/AbC/')


class MediaConnections(unittest.TestCase):
    def test_default_routes_and_legacy_settings(self):
        s = core.defaults()
        self.assertEqual(core.media_settings(YOUTUBE, s)['proxy_mode'], 'Begzar HTTP (2081)')
        self.assertEqual(core.media_settings(IMDB, s)['proxy_mode'], 'Direct / tunnel')
        self.assertEqual(core.media_settings(INSTAGRAM, s)['proxy_mode'], 'Begzar HTTP (2081)')
        old = {k:v for k,v in s.items() if not k.startswith(('imdb_', 'instagram_'))}
        self.assertEqual(core.media_settings(IMDB, old)['proxy_mode'], 'Direct / tunnel')
        self.assertEqual(core.media_settings(INSTAGRAM, old)['proxy_mode'], old['proxy_mode'])

    def test_independent_commands(self):
        s = dict(core.defaults(), auth='Firefox', profile='youtube',
                 imdb_auth='None', instagram_auth='Chrome', instagram_profile='ig',
                 instagram_proxy_mode='Begzar SOCKS5 (2080)')
        def value(cmd, key):
            return cmd[cmd.index(key)+1]
        youtube = core.command(YOUTUBE, s)
        imdb = core.command(IMDB, s)
        instagram = core.command(INSTAGRAM, s)
        self.assertEqual(value(youtube, '--proxy'), 'http://127.0.0.1:2081')
        self.assertEqual(value(youtube, '--cookies-from-browser'), 'firefox:youtube')
        self.assertEqual(value(imdb, '--proxy'), '')
        self.assertNotIn('--cookies-from-browser', imdb)
        self.assertEqual(value(instagram, '--proxy'), 'socks5h://127.0.0.1:2080')
        self.assertEqual(value(instagram, '--cookies-from-browser'), 'chrome:ig')
        self.assertIn('extractor.proxy-env=false', instagram)
        self.assertEqual(s['auth'], 'Firefox')

    def test_explicit_imdb_custom_proxy_and_cookie_file(self):
        s = dict(core.defaults(), imdb_proxy_mode='Custom', imdb_proxy_url='http://127.0.0.1:8888',
                 imdb_auth='Cookies file', imdb_cookie_file='original.txt')
        with self.assertRaisesRegex(ValueError, 'private cookie'):
            core.command(IMDB,s)
        cmd = core.command(IMDB,s,Path('private.txt'))
        self.assertEqual(cmd[cmd.index('--proxy')+1], 'http://127.0.0.1:8888')
        self.assertEqual(cmd[cmd.index('--cookies')+1], 'private.txt')
        self.assertNotIn('--cookies', core.command(YOUTUBE,s))

    def test_saved_settings_survive_reopening(self):
        with tempfile.TemporaryDirectory() as td:
            db=Path(td)/'queue.sqlite3'
            store=core.Store(db)
            try:
                s=store.settings()
                s.update(output=td, imdb_auth='Firefox', instagram_proxy_mode='Begzar SOCKS5 (2080)')
                core.validate(s)
                store.save_settings(s)
            finally: store.close()
            store=core.Store(db)
            try:
                s=store.settings()
                self.assertEqual(core.media_settings(IMDB,s)['auth'],'Firefox')
                self.assertEqual(core.media_settings(INSTAGRAM,s)['proxy_mode'],'Begzar SOCKS5 (2080)')
            finally: store.close()

    def test_access_and_rate_limit_errors_do_not_retry(self):
        s=core.media_settings(INSTAGRAM,core.defaults())
        for error in ('HTTP 429 Too Many Requests','HTTP 403 Forbidden','Redirect to login page'):
            message=core.friendly_download_error(INSTAGRAM,s,error)
            self.assertIn('Instagram',message)
            self.assertFalse(core.retryable(message))

    def test_worker_uses_selected_private_copy_and_direct_environment(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); original=root/'imdb-cookies.txt'; original.write_text('fixture only')
            s=dict(core.defaults(), auth='Cookies file', cookie_file=str(root/'nonexistent-youtube.txt'),
                   imdb_auth='Cookies file', imdb_cookie_file=str(original))
            j=dict(IMDB,output=td); events=queue.Queue(); copied=[]
            def factory(job,settings,cookie_copy):
                self.assertIsNotNone(cookie_copy)
                self.assertEqual(cookie_copy.read_text(),'fixture only')
                self.assertNotEqual(cookie_copy,original)
                copied.append(cookie_copy)
                # No network: inspect process environment and exit normally.
                return [sys.executable,'-c',"import os; assert not any(k.lower() in ('http_proxy','https_proxy','all_proxy','no_proxy') for k in os.environ)"]
            with patch.dict(os.environ, {'HTTP_PROXY':'http://127.0.0.1:9999','NO_PROXY':'*'}):
                worker=core.Worker(j,s,events,factory); worker.run()
            done=next(value for _,kind,value in list(events.queue) if kind=='done')
            self.assertEqual(done[0],0,done)
            self.assertEqual(original.read_text(),'fixture only')
            self.assertFalse(copied[0].exists())


if __name__ == '__main__':
    unittest.main()
