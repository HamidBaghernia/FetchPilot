import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import core
from yt_dlp import YoutubeDL
from yt_dlp.utils import ExtractorError

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'downloader_plugins' / 'fetchpilot' / 'yt_dlp_plugins' / 'extractor' / 'imdb_title.py'
spec = importlib.util.spec_from_file_location('fetchpilot_imdb_test', PLUGIN)
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
Extractor = module.FetchPilotImdbTitleIE
URL = 'https://www.imdb.com/title/tt0423866/'


def node(video_id, kind='TRAILER'):
    return {'node': {'id': video_id, 'contentType': {'id': kind}}}


def page(primary, other=None):
    return {'props': {'pageProps': {
        'aboveTheFoldData': {'id': 'tt0423866', 'primaryVideos': {'edges': primary}},
        'mainColumnData': {'id': 'tt0423866', 'videoStrip': {'edges': other or []}},
    }}}


class ImdbTitleTests(unittest.TestCase):
    def test_title_url_aliases_and_direct_video_fragment(self):
        for url in (URL, 'http://imdb.com/title/tt0423866', 'https://m.imdb.com/title/tt0423866/?ref_=share'):
            self.assertEqual(core.canonical(url), ('imdb-tt0423866', URL))
        self.assertEqual(core.canonical(URL + '#lb-vi123'), ('imdb-vi123', 'https://www.imdb.com/video/vi123/'))

    def test_selects_trailer_over_interview_teaser_and_recommendations(self):
        data = page([node('vi10', 'INTERVIEW'), node('vi11', 'TEASER')], [node('vi12')])
        data['props']['pageProps']['recommendations'] = {'edges': [node('vi999')]}
        self.assertEqual(Extractor.select_trailer(data, '', 'tt0423866'), 'vi12')
        self.assertIsNone(Extractor.select_trailer(page([node('vi10', 'CLIP')]), '', 'tt0423866'))
        self.assertIsNone(Extractor.select_trailer(data, '', 'tt999'), 'Must not resolve another movie')

    def test_trailer_nodes_and_nullable_metadata(self):
        data = page([])
        data['props']['pageProps']['aboveTheFoldData']['primaryVideos'] = [
            {'video': {'id': 'vi11', 'contentType': {'id': 'INTERVIEW'}}},
            {'video': {'videoId': 'vi12', 'contentType': {'id': 'TRAILER'}}}]
        self.assertEqual(Extractor.select_trailer(data, '', 'tt0423866'), 'vi12')
        self.assertIsNone(Extractor.select_trailer({'props': None}, '', 'tt0423866'))
        self.assertEqual(Extractor._video_id(URL+'#vi123'), 'vi123')

    def test_legacy_json_ld_uses_this_movies_trailer(self):
        data = [{'@type': 'Movie', 'url': 'https://www.imdb.com/title/tt999/', 'trailer': {'embedUrl': 'https://www.imdb.com/video/vi999/'}},
                {'@type': 'Movie', 'url': URL, 'trailer': {'embedUrl': 'https://www.imdb.com/video/imdb/vi123/'}}]
        html = '<script type="application/ld+json">' + json.dumps({'@graph': data}) + '</script>'
        self.assertEqual(Extractor.select_trailer({}, html, 'tt0423866'), 'vi123')

    def test_resolved_video_is_pinned_before_delegation_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as temporary, YoutubeDL({'quiet': True}) as ydl:
            cache = Path(temporary) / '.imdb-trailer.json'
            extractor = Extractor(ydl)
            with patch.object(extractor, '_configuration_arg', return_value=[str(cache)]), \
                 patch.object(extractor, '_download_webpage', return_value='fixture'), \
                 patch.object(extractor, '_search_nextjs_data', return_value=page([node('vi123')])):
                result = extractor._real_extract(URL)
            self.assertEqual(result['url'], 'https://www.imdb.com/video/vi123/')
            self.assertEqual(result['ie_key'], 'Imdb')
            self.assertEqual(json.loads(cache.read_text())['video_id'], 'vi123')
            # The featured trailer may change remotely; resume keeps the original.
            extractor = Extractor(ydl)
            with patch.object(extractor, '_configuration_arg', return_value=[str(cache)]), \
                 patch.object(extractor, '_download_webpage', side_effect=AssertionError('Resume must use saved selection')):
                self.assertEqual(extractor._real_extract(URL)['url'], result['url'])

    def test_no_trailer_and_access_challenge_are_explained(self):
        with YoutubeDL({'quiet': True}) as ydl:
            extractor = Extractor(ydl)
            for data, message in ((page([node('vi123', 'CLIP')]), 'No trailer found'), ({}, 'Authentication')):
                with patch.object(extractor, '_configuration_arg', return_value=[]), \
                     patch.object(extractor, '_download_webpage', return_value='fixture'), \
                     patch.object(extractor, '_search_nextjs_data', return_value=data):
                    with self.assertRaisesRegex(ExtractorError, message): extractor._real_extract(URL)

    def test_queue_preserves_existing_jobs_and_detects_title_duplicate_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); store = core.Store(root / 'queue.sqlite3')
            try:
                settings = dict(core.defaults(), output=str(root))
                store.add('https://youtu.be/VQTest00001', settings)
                self.assertEqual(store.add(URL, settings), (1, 0, []))
                self.assertEqual(store.add(URL + '?ref_=share', settings), (0, 1, []))
                job = store.get('imdb-tt0423866'); cmd = core.command(job, settings)
                self.assertEqual(Path(cmd[cmd.index('--plugin-dirs') + 1]), ROOT / 'downloader_plugins')
                self.assertIn('selection_cache=.imdb-trailer.json', cmd[cmd.index('--extractor-args') + 1])
                store.delete(job['id'])
                (root / 'Movie trailer [imdb-tt0423866].mp4').write_bytes(b'existing')
                self.assertEqual(store.add(URL, settings), (0, 1, []))
                self.assertEqual(store.get('VQTest00001')['state'], 'Queued')
            finally: store.close()

    def test_resolution_only_cache_can_retry_without_resetting(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); store = core.Store(root / 'queue.sqlite3')
            try:
                settings = dict(core.defaults(), output=str(root))
                store.add(URL, settings); job = store.get('imdb-tt0423866')
                folder = core.work_dir(job); folder.mkdir(parents=True)
                (folder / '.imdb-trailer.json').write_text(json.dumps(dict(title_id='tt0423866', video_id='vi123')))
                factory = Mock(return_value=Mock())
                engine = core.Engine(store, factory); engine.resume([job['id']]); engine.tick()
                factory.assert_called_once()
                self.assertEqual(store.get(job['id'])['state'], 'Downloading')
            finally: store.close()

    def test_real_cli_and_standalone_load_the_plugin_before_network(self):
        commands = [[sys.executable, '-m', 'yt_dlp']]
        standalone = ROOT / 'tools' / 'yt-dlp.exe'
        if sys.platform == 'win32' and standalone.is_file(): commands.append([str(standalone)])
        for command in commands:
            with self.subTest(command=command), tempfile.TemporaryDirectory() as temporary:
                cache = Path(temporary) / 'bad-selection.json'; cache.write_text('{invalid')
                args = command + ['--ignore-config', '--no-plugin-dirs', '--plugin-dirs', str(ROOT / 'downloader_plugins'),
                                  '--extractor-args', 'fetchpilotimdbtitle:selection_cache=' + cache.as_posix(),
                                  '--simulate', '--', URL]
                result = subprocess.run(args, capture_output=True, text=True, timeout=30)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Saved IMDb trailer selection is invalid', result.stdout + result.stderr)


if __name__ == '__main__': unittest.main()
