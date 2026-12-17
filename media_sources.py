"""IMDb/Instagram URL identities and validated multi-file Instagram outputs."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

MEDIA = '__VQ_MEDIA__'
COLLECTION = 'collection.json'
EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.avif', '.heic', '.mp4', '.mov', '.webm'}


def canonical_media(raw):
    try:
        u = urlsplit(raw.strip())
        if u.scheme not in ('http', 'https') or u.username or u.password or u.port is not None:
            return None
        host = (u.hostname or '').lower()
        if host in ('imdb.com', 'www.imdb.com', 'm.imdb.com'):
            # Share links can put the video ID in a title-page fragment.
            if not re.match(r'^/(?:video(?:player)?|title|list)/', u.path):
                return None
            match = re.search(r'(?:[/#-])(vi\d+)(?=[/?#-]|$)', u.path + '#' + u.fragment)
            if match:
                vid = match[1]
                return 'imdb-' + vid, f'https://www.imdb.com/video/{vid}/'
            match = re.fullmatch(r'/title/(tt\d{1,20})/?', u.path)
            if match:
                title_id = match[1]
                return 'imdb-' + title_id, f'https://www.imdb.com/title/{title_id}/'
        if host in ('instagram.com', 'www.instagram.com', 'm.instagram.com'):
            path = u.path.strip('/').split('/')
            if len(path) == 2 and path[0] in ('p', 'reel', 'reels', 'tv') and re.fullmatch(r'[A-Za-z0-9_-]{1,64}', path[1]):
                code = path[1]
                return 'instagram-post-' + code, f'https://www.instagram.com/p/{code}/'
            if (len(path) in (2, 3) and path[0] == 'stories'
                    and re.fullmatch(r'[A-Za-z0-9_.]{1,30}', path[1])
                    and path[1].lower() not in ('highlights', '.', '..')
                    and (len(path) == 2 or re.fullmatch(r'\d{1,30}', path[2]))):
                user = path[1].lower()
                suffix = '/' + path[2] if len(path) == 3 else ''
                ident = 'instagram-story-' + path[2] if len(path) == 3 else 'instagram-stories-' + user
                return ident, f'https://www.instagram.com/stories/{user}{suffix}/'
    except ValueError:
        pass
    return None


def is_instagram(job):
    return job['id'].startswith('instagram-')


def collection_target(job):
    return Path(job['output']) / f'Instagram [{job["id"]}]'


def checked_media(root, filename):
    root = Path(root).resolve()
    if not isinstance(filename, str) or Path(filename).name != filename or filename in ('', '.', '..'):
        raise OSError('Invalid Instagram media filename.')
    path = root / filename
    if (path.is_symlink() or path.resolve().parent != root or path.suffix.lower() not in EXTENSIONS
            or not path.is_file() or path.stat().st_size == 0):
        raise OSError('Instagram output contains missing, empty or invalid media.')
    return path


def write_collection(root, identity, reported):
    """Publish a manifest only after a successful extraction of all items."""
    root = Path(root).resolve()
    if not reported:
        raise OSError('Instagram returned no media. Check login cookies and whether the post/story is still available.')
    files = []
    for filename in dict.fromkeys(reported):
        path = checked_media(root, filename)
        files.append(dict(name=filename, bytes=path.stat().st_size))
    if {p.name for p in root.iterdir()} - {f['name'] for f in files} - {COLLECTION}:
        raise OSError('Instagram output contains unfinished or unexpected files; resume or reset the job.')
    temporary = root.parent / '.collection.tmp'
    with temporary.open('w', encoding='utf-8') as stream:
        json.dump(dict(identity=identity, files=files), stream, ensure_ascii=False, indent=2)
        stream.flush(); os.fsync(stream.fileno())
    os.replace(temporary, root / COLLECTION)


def validate_collection(root, identity):
    try:
        root = Path(root)
        if root.is_symlink() or not root.is_dir():
            raise ValueError('Not a collection directory')
        manifest = json.loads((root / COLLECTION).read_text(encoding='utf-8'))
        if manifest['identity'] != identity or not manifest['files']:
            raise ValueError('Empty or mismatched collection')
        names = set()
        for item in manifest['files']:
            path = checked_media(root, item['name'])
            if path.stat().st_size != item['bytes'] or item['name'] in names:
                raise ValueError('Changed or repeated media')
            names.add(item['name'])
        if {p.name for p in root.iterdir()} != names | {COLLECTION}:
            raise ValueError('Unexpected collection contents')
        return manifest
    except (ValueError, KeyError, TypeError) as exc:
        raise OSError('Invalid Instagram collection manifest.') from exc
