"""Resolve an IMDb movie page to its featured trailer using yt-dlp's session."""
import html
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError


class FetchPilotImdbTitleIE(InfoExtractor):
    IE_NAME = 'fetchpilot:imdb:title'
    _VALID_URL = r'https?://(?:www\.|m\.)?imdb\.com/title/(?P<id>tt\d+)(?:[/?#]|$)'
    _TESTS = [{'url': 'https://www.imdb.com/title/tt0423866/', 'only_matching': True}]

    @staticmethod
    def _video_id(value):
        if not isinstance(value, str):
            return None
        if re.fullmatch(r'vi\d{1,20}', value):
            return value
        try:
            url = urlsplit(value)
            if url.scheme and url.scheme not in ('http', 'https'):
                return None
            if url.netloc and url.hostname not in ('imdb.com', 'www.imdb.com', 'm.imdb.com'):
                return None
            match = re.search(r'(?:/|#|-)(vi\d{1,20})(?=[/?#]|$)', url.path + '#' + url.fragment)
            return match[1] if match else None
        except ValueError:
            return None

    @staticmethod
    def _nodes(value):
        # GraphQL connections, bare arrays and wrapped video nodes.
        if isinstance(value, list):
            entries = value
        elif isinstance(value, dict):
            entries = next((value[k] for k in ('edges', 'items', 'nodes') if isinstance(value.get(k), list)), [value])
        else:
            return
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            node = entry.get('node', entry)
            if not isinstance(node, dict):
                continue
            video = node.get('video')
            if isinstance(video, dict):
                node = {**node, **video}
            yield node

    @classmethod
    def select_trailer(cls, data, webpage, title_id):
        """Use title-owned video fields; never choose a recommendation or interview."""
        props = data.get('props') if isinstance(data, dict) else {}
        page = props.get('pageProps') if isinstance(props, dict) else {}
        page = page if isinstance(page, dict) else {}
        candidates = []
        for key in ('aboveTheFoldData', 'mainColumnData'):
            section = page.get(key) or {}
            if not isinstance(section, dict):
                continue
            if section.get('id') and section['id'] != title_id:
                continue
            for field in ('primaryVideos', 'videoStrip', 'videos'):
                for node in cls._nodes(section.get(field)):
                    video_id = next((vid for field in ('id', 'videoId', 'url', 'playbackUrl') if (vid := cls._video_id(node.get(field)))), None)
                    if not video_id:
                        continue
                    content_type = node.get('contentType') or {}
                    kind = content_type.get('id', '') if isinstance(content_type, dict) else str(content_type)
                    if not kind and isinstance(content_type, dict):
                        display = content_type.get('displayName') or {}
                        kind = display.get('value', '') if isinstance(display, dict) else str(display)
                    kind = str(kind or '').upper()
                    rank = 0 if 'TRAILER' in kind else 1 if 'TEASER' in kind else 2 if not kind and field == 'primaryVideos' else None
                    if rank is not None:
                        candidates.append((rank, len(candidates), video_id))
        if candidates:
            return min(candidates)[2]
        # Older pages expose the film's trailer in schema.org JSON-LD.
        for script in re.finditer(r'<script\b[^>]*\btype\s*=\s*[\'"]application/ld\+json[\'"][^>]*>(.*?)</script>', webpage, re.I | re.S):
            try:
                document = json.loads(script[1])
            except ValueError:
                try: document = json.loads(html.unescape(script[1]))
                except ValueError: continue
            entries = document if isinstance(document, list) else [document]
            for entry in list(entries):
                if isinstance(entry, dict) and isinstance(entry.get('@graph'), list):
                    entries.extend(entry['@graph'])
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                owner = str(entry.get('url') or entry.get('@id') or '')
                if owner:
                    match = re.search(r'/title/(tt\d+)(?:[/?#]|$)', owner)
                    if not match or match[1] != title_id:
                        continue
                elif not any(t in ('Movie', 'TVSeries', 'TVEpisode', 'TVSeason', 'VideoGame') for t in (entry.get('@type') if isinstance(entry.get('@type'), list) else [entry.get('@type')])):
                    continue
                trailers = entry.get('trailer') or []
                if isinstance(trailers, dict): trailers = [trailers]
                if not isinstance(trailers, list): continue
                for trailer in trailers:
                    if not isinstance(trailer, dict): continue
                    for field in ('embedUrl', 'url', '@id'):
                        video_id = cls._video_id(trailer.get(field))
                        if video_id: return video_id
        return None

    def _real_extract(self, url):
        title_id = self._match_id(url)
        cache_arg = self._configuration_arg('selection_cache')
        cache = Path(cache_arg[0]) if cache_arg else None
        video_id = None
        if cache and cache.exists():
            try:
                selection = json.loads(cache.read_text(encoding='utf-8'))
                video_id = self._video_id(selection['video_id'])
                if selection['title_id'] != title_id or not video_id:
                    raise ValueError('Mismatched trailer selection')
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise ExtractorError('Saved IMDb trailer selection is invalid; reset this download before retrying.', expected=True) from exc
            self.to_screen(f'Resuming the saved trailer {video_id}')
        else:
            self.to_screen('Resolving the movie page to its trailer')
            webpage = self._download_webpage(f'https://www.imdb.com/title/{title_id}/', title_id)
            data = self._search_nextjs_data(webpage, title_id, default={})
            video_id = self.select_trailer(data, webpage, title_id)
            if not video_id:
                if not data:
                    raise ExtractorError('IMDb returned an access challenge or unreadable title page. Open this movie page in your browser on the same network/proxy, then select that browser or fresh cookies in Video settings > IMDb Authentication and resume.', expected=True)
                raise ExtractorError('No trailer found for this IMDb title. Paste a direct IMDb trailer video link instead.', expected=True)
            if cache:
                temporary = cache.with_suffix('.tmp')
                with temporary.open('w', encoding='utf-8') as stream:
                    json.dump(dict(title_id=title_id, video_id=video_id), stream)
                    stream.flush(); os.fsync(stream.fileno())
                os.replace(temporary, cache)
        return self.url_result(f'https://www.imdb.com/video/{video_id}/', ie='Imdb')
