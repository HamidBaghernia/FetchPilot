"""Persistent queue and isolated yt-dlp workers; no GUI dependencies."""
from __future__ import annotations
import ctypes
import schedule as weekly
from duplicates import DiskIndex, history_init
from media_sources import (COLLECTION, MEDIA, canonical_media, is_instagram, collection_target,
                           write_collection, validate_collection)
import json
import math
import os
import queue
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ID = re.compile(r'^[A-Za-z0-9_-]{11}$')
ACTIVE = ('Downloading', 'Pausing')
FORMATS = {'Best available': 'bv*+ba/b', 'Up to 2160p': 'bv*[height<=2160]+ba/b[height<=2160]',
           'Up to 1080p': 'bv*[height<=1080]+ba/b[height<=1080]',
           'Up to 720p': 'bv*[height<=720]+ba/b[height<=720]',
           'Up to 1440p': 'bv*[height<=1440]+ba/b[height<=1440]',
           'Up to 480p': 'bv*[height<=480]+ba/b[height<=480]',
           'Up to 360p': 'bv*[height<=360]+ba/b[height<=360]',
           'Up to 240p': 'bv*[height<=240]+ba/b[height<=240]'}
PROXIES = {'Begzar HTTP (2081)': 'http://127.0.0.1:2081',
           'Begzar SOCKS5 (2080)': 'socks5://127.0.0.1:2080',
           'System / environment': None, 'Direct / tunnel': '', 'Custom': None}
AUTH = ('None', 'Firefox', 'Chrome', 'Edge', 'Brave', 'Cookies file')
INHERIT = 'Use YouTube settings'
META, PROGRESS, FILE = '__VQ_META__', '__VQ_PROGRESS__', '__VQ_FILE__'


def data_dir():
    root = os.environ.get('LOCALAPPDATA') if os.name == 'nt' else os.environ.get('XDG_DATA_HOME')
    return (Path(root) if root else Path.home() / '.local' / 'share') / 'VideoQueue'


def canonical(raw):
    """Individual YouTube/IMDb videos and Instagram posts/story collections."""
    try:
        u = urlsplit(raw.strip())
        if u.scheme not in ('http', 'https') or u.username or u.password or u.port is not None:
            return None
        host = (u.hostname or '').lower()
        p = u.path.strip('/').split('/')
        if host in ('youtu.be', 'www.youtu.be') and len(p) == 1:
            vid = p[0]
        elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'):
            vid = (parse_qs(u.query).get('v', [''])[0] if p == ['watch'] else
                   p[1] if len(p) == 2 and p[0] in ('shorts', 'live', 'embed', 'v') else '')
        else:
            return canonical_media(raw)
        return (vid, 'https://www.youtube.com/watch?v=' + vid) if ID.fullmatch(vid) else None
    except ValueError:
        return None


def defaults():
    return dict(output=str(Path.home() / 'Downloads' / 'VideoQueue'), quality='Up to 720p',
                parallel=3, proxy_mode='Begzar HTTP (2081)', proxy_url='', auth='None',
                profile='', cookie_file='', retries=2, ffmpeg='', deno='', rate='',
                imdb_proxy_mode='Direct / tunnel', imdb_proxy_url='',
                imdb_auth=INHERIT, imdb_profile='', imdb_cookie_file='',
                instagram_proxy_mode=INHERIT, instagram_proxy_url='',
                instagram_auth=INHERIT, instagram_profile='', instagram_cookie_file='',
                auto_start=False, **weekly.DEFAULTS)


def media_settings(job, settings):
    """Resolve per-platform connection settings without mutating saved settings."""
    s = dict(settings)
    ident = job['id']
    prefix = 'instagram' if is_instagram(job) else 'imdb' if ident.startswith('imdb-') else None
    if not prefix:
        return s
    mode = s.get(prefix + '_proxy_mode', 'Direct / tunnel' if prefix == 'imdb' else INHERIT)
    if mode != INHERIT:
        s['proxy_mode'] = mode
        s['proxy_url'] = s.get(prefix + '_proxy_url', '')
    auth = s.get(prefix + '_auth', INHERIT)
    if auth != INHERIT:
        s['auth'] = auth
        s['profile'] = s.get(prefix + '_profile', '')
        s['cookie_file'] = s.get(prefix + '_cookie_file', '')
    return s


def proxy_value(s):
    mode = s['proxy_mode']
    if mode != 'Custom':
        return PROXIES[mode]
    val = s['proxy_url'].strip()
    u = urlsplit(val)
    if (u.scheme not in ('http', 'https', 'socks4', 'socks4a', 'socks5', 'socks5h')
            or not u.hostname or not u.port or u.username or u.password
            or u.path not in ('', '/') or u.query or u.fragment):
        raise ValueError('Enter a proxy URL such as http://127.0.0.1:2081 (no embedded credentials).')
    return val


def validate(s):
    if not 1 <= int(s['parallel']) <= 16 or not 0 <= int(s['retries']) <= 10:
        raise ValueError('Parallel downloads: 1–16; automatic retries: 0–10.')
    if s['quality'] not in FORMATS or s['auth'] not in AUTH or s['proxy_mode'] not in PROXIES:
        raise ValueError('Invalid setting.')
    proxy_value(s)
    for prefix in ('imdb', 'instagram'):
        mode = s.get(prefix + '_proxy_mode', 'Direct / tunnel' if prefix == 'imdb' else INHERIT)
        auth = s.get(prefix + '_auth', INHERIT)
        if mode not in (*PROXIES, INHERIT) or auth not in (*AUTH, INHERIT):
            raise ValueError(f'Invalid {prefix} connection setting.')
        proxy_value(media_settings({'id': prefix + '-test'}, s))
    if not s['output'].strip():
        raise ValueError('Choose an output folder.')
    if s['rate'] and not re.fullmatch(r'[1-9]\d*(?:\.\d+)?[KMG]?', s['rate'], re.I):
        raise ValueError('Rate must look like 800K or 2M, or be empty.')
    for key in ('ffmpeg', 'deno'):
        if s[key] and not Path(s[key]).is_file():
            raise ValueError(f'Choose an existing {key} executable.')
    out = Path(s['output']).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    s['output'] = str(out)
    return s


class InstanceLock:
    def __init__(self, path):
        self.f = open(path, 'a+b')
        try:
            if self.f.seek(0, 2) == 0:
                self.f.write(b'0'); self.f.flush()
            self.f.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.f.close()
            raise RuntimeError('FetchPilot (or an older VideoQueue instance) is already running for this data folder.')

    def close(self):
        self.f.close()


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs (
          id TEXT PRIMARY KEY, url TEXT NOT NULL, title TEXT NOT NULL, output TEXT NOT NULL,
          quality TEXT NOT NULL, format_id TEXT DEFAULT '', state TEXT DEFAULT 'Queued',
          pct REAL DEFAULT 0, speed REAL DEFAULT 0, eta REAL DEFAULT -1,
          attempts INTEGER DEFAULT 0, due REAL DEFAULT 0, error TEXT DEFAULT '',
          source TEXT DEFAULT '', target TEXT DEFAULT '', created REAL NOT NULL,
          queue_pos INTEGER);
        ''')
        # Upgrade existing databases in place, preserving their previous queue order.
        with self.db:
            if 'queue_pos' not in {r['name'] for r in self.db.execute('PRAGMA table_info(jobs)')}:
                self.db.execute('ALTER TABLE jobs ADD COLUMN queue_pos INTEGER')
            missing = self.db.execute('SELECT id FROM jobs WHERE queue_pos IS NULL ORDER BY created, rowid').fetchall()
            start = self.db.execute('SELECT COALESCE(MAX(queue_pos),0) FROM jobs').fetchone()[0]
            self.db.executemany('UPDATE jobs SET queue_pos=? WHERE id=?',
                                [(start+i, r['id']) for i,r in enumerate(missing,1)])
            self.db.execute('CREATE INDEX IF NOT EXISTS jobs_queue_pos ON jobs(queue_pos)')
        history_init(self.db)
        self.last_duplicates = []
        self.recover_interrupted()
        self.db.commit()
        for row in self.rows():
            # Recover a format selection written by the worker before the GUI committed it.
            if not row['format_id'] and row['state'] != 'Completed':
                try:
                    fmt = json.loads((work_dir(row)/'.format.json').read_text(encoding='utf-8'))
                    if isinstance(fmt['format_id'], str) and fmt['format_id']:
                        self.update(row['id'], format_id=fmt['format_id'], title=fmt['title'])
                except (OSError, ValueError, KeyError, TypeError): pass
            if row['state'] == 'Finalizing':
                self.finish_move(row['id'])
        self.seed_history()

    def identity(self, j):
        return j['id']

    def seed_history(self):
        with self.db:
            for j in self.rows():
                if j['state']=='Completed' and j['target']:
                    self.record_history(j)

    def record_history(self, j):
        self.db.execute('INSERT OR IGNORE INTO download_history(identity,target) VALUES(?,?)',
                        (self.identity(j),str(Path(j['target']).absolute())))

    def history_match(self, identity):
        for r in self.db.execute('SELECT target FROM download_history WHERE identity=?',(identity,)):
            p=Path(r['target'])
            if p.is_file(): return p
            if identity.startswith('instagram-') and p.is_dir():
                try: validate_collection(p, identity); return p
                except OSError: pass
        return None

    def disk_match(self, j, index=None):
        if is_instagram(j):
            target = collection_target(j)
            return self.history_match(j['id']) or (target if target.exists() else None)
        return self.history_match(self.identity(j)) or (index or DiskIndex(j['output'])).video(j['id'])

    def duplicate_before_start(self, j):
        try:
            match=self.disk_match(j)
            if not match: return False
            error=f'Duplicate on disk; download skipped: {match}'
        except OSError as e:
            error=f'Cannot check destination for duplicates: {e}'
        self.update(j['id'],state='Failed',error=error,speed=0,eta=-1)
        return True

    def mark_completed(self, j):
        with self.db:
            self.db.execute("UPDATE jobs SET state='Completed',pct=100,speed=0,eta=-1,error='' WHERE id=?",(j['id'],))
            self.record_history(j)

    def recover_interrupted(self):
        # A scheduled, armed queue can recover a crash automatically. Manual Pausing is always respected.
        s = self.settings()
        with self.db:
            if s.get('schedule_enabled') and not s.get('schedule_hold'):
                self.db.execute("UPDATE jobs SET state='Queued', speed=0, eta=-1, due=0, attempts=MAX(0,attempts-1), error='Interrupted; waiting for schedule.' WHERE state='Downloading'")
            self.db.execute("UPDATE jobs SET state='Paused', speed=0, eta=-1, error='Interrupted; resume to continue.' WHERE state IN ('Downloading','Pausing')")

    def settings(self):
        s = defaults()
        s.update({r['key']: json.loads(r['value']) for r in self.db.execute('SELECT * FROM settings')})
        return s

    def save_settings(self, s):
        with self.db:
            self.db.executemany('INSERT OR REPLACE INTO settings VALUES (?,?)', [(k, json.dumps(v)) for k,v in s.items()])

    def rows(self):
        return [dict(r) for r in self.db.execute('SELECT * FROM jobs ORDER BY queue_pos, created, rowid')]

    def reorder(self, ids):
        """Atomically save a full queue permutation; never modify job state or files."""
        ids = list(ids)
        with self.db:
            current = [r['id'] for r in self.db.execute('SELECT id FROM jobs ORDER BY queue_pos, created, rowid')]
            if len(ids) != len(current) or set(ids) != set(current):
                raise ValueError('Queue changed; try dragging again.')
            if ids == current: return False
            self.db.executemany('UPDATE jobs SET queue_pos=? WHERE id=?',
                                [(i, vid) for i,vid in enumerate(ids,1)])
        return True

    def get(self, vid):
        r = self.db.execute('SELECT * FROM jobs WHERE id=?', (vid,)).fetchone()
        return dict(r) if r else None

    def add(self, text, s):
        added = dup = 0; rejected = []; self.last_duplicates = []
        index=DiskIndex(s['output'])
        for raw in re.split(r'\s+', text.strip()):
            if not raw: continue
            parsed = canonical(raw)
            if not parsed:
                rejected.append(raw); continue
            vid, url = parsed
            if self.get(vid):
                dup+=1; self.last_duplicates.append(('queue',vid)); continue
            match=self.disk_match(dict(id=vid,output=s['output']),index)
            if match:
                dup+=1; self.last_duplicates.append(('disk',str(match))); continue
            with self.db:
                cur = self.db.execute('INSERT OR IGNORE INTO jobs(id,url,title,output,quality,created,queue_pos) VALUES(?,?,?,?,?,?,(SELECT COALESCE(MAX(queue_pos),0)+1 FROM jobs))',
                                      (vid,url,vid,s['output'],s['quality'],time.time()))
            if cur.rowcount: added += 1
            else: dup += 1; self.last_duplicates.append(('queue',vid))
        return added, dup, rejected

    def update(self, vid, **fields):
        allowed = {'title','format_id','state','pct','speed','eta','attempts','due','error','source','target','quality'}
        if not fields or not fields.keys() <= allowed:
            raise ValueError('Invalid update')
        with self.db:
            self.db.execute('UPDATE jobs SET '+','.join(k+'=?' for k in fields)+' WHERE id=?', (*fields.values(),vid))

    def delete(self, vid):
        with self.db:
            j=self.get(vid)
            if j and j['state']=='Completed' and j['target']: self.record_history(j)
            self.db.execute('DELETE FROM jobs WHERE id=?', (vid,))

    def finish_move(self, vid):
        """Persist intent before moving; replay safely after application restart."""
        j = self.get(vid)
        try:
            src, dst = Path(j['source']), Path(j['target'])
            if not j['source'] or not j['target']:
                raise OSError('Missing completion paths.')
            if is_instagram(j):
                if src.resolve() != (work_dir(j) / 'media').resolve() or dst != collection_target(j):
                    raise OSError('Invalid Instagram completion paths.')
                if src.exists():
                    validate_collection(src, vid)
                    if dst.exists(): raise OSError('Destination already exists; refusing to overwrite it.')
                    if self.history_match(vid): raise OSError('Duplicate Instagram collection on disk.')
                    # The collection is on the output filesystem; rename it as a unit.
                    src.rename(dst)
                validate_collection(dst, vid)
                self.mark_completed(j)
                return
            if src.is_file():
                match=self.disk_match(j)
                if match and not (dst.is_file() and os.path.samefile(src,dst) and os.path.samefile(match,dst)):
                    raise OSError(f'Duplicate on disk; existing file retained: {match}')
                if dst.exists(): raise OSError('Destination already exists; refusing to overwrite it.')
                # Atomic on same filesystem; no-clobber on Windows; link+unlink on POSIX.
                if os.name == 'nt': src.rename(dst)
                else:
                    os.link(src, dst); src.unlink()
            elif not dst.is_file():
                raise OSError('Downloaded file is missing.')
            self.mark_completed(j)
        except OSError as e:
            # If POSIX crashed between link and unlink, both names identify the same file.
            try:
                if j['source'] and j['target'] and src.is_file() and dst.is_file() and os.path.samefile(src,dst):
                    src.unlink(); self.mark_completed(j); return
            except OSError: pass
            self.update(vid, state='Failed', error=f'Finalizing: {e}', speed=0, eta=-1)

    def complete(self, vid, filepath):
        j = self.get(vid)
        src = Path(filepath).resolve()
        if is_instagram(j):
            if src != (work_dir(j) / 'media').resolve():
                raise OSError('Downloader reported an invalid Instagram output directory.')
            validate_collection(src, vid)
            self.update(vid, state='Finalizing', source=str(src), target=str(collection_target(j)))
            self.finish_move(vid)
            return
        if src.parent != work_dir(j).resolve() or not src.is_file() or src.stat().st_size == 0:
            raise OSError('Downloader did not report a valid non-empty output file.')
        root = Path(j['output'])
        name = safe_title(j['title']) + f' [{vid}]'
        dst = root / (name + src.suffix)
        self.update(vid, state='Finalizing', source=str(src), target=str(dst))
        self.finish_move(vid)

    def close(self): self.db.close()


def safe_title(title):
    # UTF-8 byte limit also protects Linux filesystem names; Windows names are Unicode.
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', title).strip(' .') or 'Video'
    title = title.encode('utf-8')[:150].decode('utf-8', 'ignore').rstrip(' .') or 'Video'
    return title


def work_dir(j): return Path(j['output']) / '.videoqueue-parts' / j['id']


def executable(name, override=''):
    if override: return override
    base = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
    local = base / 'tools' / (name + ('.exe' if os.name == 'nt' else ''))
    return str(local) if local.is_file() else shutil.which(name)


def downloader_command(name='yt-dlp'):
    if getattr(sys, 'frozen', False):
        path = executable(name)
        if not path:
            raise RuntimeError(f'Missing {name} executable. Install tools/{name}.exe beside FetchPilot.exe.')
        return [path]
    return [sys.executable, '-u', '-m', name.replace('-', '_')]


def downloader_available(name='yt-dlp'):
    if getattr(sys, 'frozen', False):
        return bool(executable(name))
    import importlib.util
    return importlib.util.find_spec(name.replace('-', '_')) is not None


def authentication_args(s, cookie_copy):
    if s['auth'] == 'Cookies file':
        if not cookie_copy: raise ValueError('Missing private cookie copy.')
        return ['--cookies', str(cookie_copy)]
    if s['auth'] != 'None':
        spec = s['auth'].lower() + (':'+s['profile'] if s['profile'] else '')
        return ['--cookies-from-browser', spec]
    return []


def instagram_command(j, s, cookie_copy=None):
    s = media_settings(j, s)
    cmd = downloader_command('gallery-dl') + [
        '--config-ignore', '--no-input', '--no-colors', '--directory', './media',
        '--filename', '{post_id}_{num:03}_{media_id}.{extension}',
        '--windows-filenames', '--retries', '5', '--http-timeout', '30',
        '-o', 'extractor.instagram.videos=merged',
        '-o', 'extractor.instagram.order-files=asc',
        '-o', 'extractor.instagram.order-posts=asc',
        '-o', 'extractor.cookies-update=false',
        '-o', 'cache.file=":memory:"',
        '--Print', 'after:'+MEDIA+'{_path!j}',
        '--Print', 'skip:'+MEDIA+'{_path!j}']
    proxy = proxy_value(s)
    # gallery-dl uses Requests; socks5h resolves DNS through the chosen SOCKS proxy.
    if s['proxy_mode'] == 'Begzar SOCKS5 (2080)':
        proxy = 'socks5h://127.0.0.1:2080'
    if proxy is not None:
        cmd += ['-o', 'extractor.proxy-env=false', '--proxy', proxy]
    cmd += authentication_args(s, cookie_copy)
    if s['rate']: cmd += ['--limit-rate', s['rate']]
    return cmd + ['--', j['url']]


def command(j, s, cookie_copy=None):
    if is_instagram(j): return instagram_command(j, s, cookie_copy)
    s = media_settings(j, s)
    # Relative output template avoids interpreting percent signs in an absolute folder.
    cmd = downloader_command() + ['--ignore-config', '--no-playlist',
           '--no-simulate', '--progress', '--newline', '--progress-delta', '0.2', '--color', 'no_color', '--output-na-placeholder', 'null',
           '--encoding', 'utf-8', '--continue', '--part', '--no-overwrites', '--windows-filenames',
           '--no-mtime', '--downloader', 'native', '--abort-on-unavailable-fragments',
           '--retries', '5', '--fragment-retries', '5', '--extractor-retries', '3',
           '--socket-timeout', '30', '--concurrent-fragments', '1',
           '--print', 'before_dl:'+META+'%(title)j\t%(format_id)j',
           '--print', 'after_move:'+FILE+'%(filepath)j',
           '--progress-template', 'download:'+PROGRESS+'%(progress.downloaded_bytes)j\t%(progress.total_bytes)j\t%(progress.total_bytes_estimate)j\t%(progress.speed)j\t%(progress.eta)j\t%(progress._percent_str)j',
           '-f', j['format_id'] or FORMATS[j['quality']], '-o', '%(id)s.%(ext)s']
    proxy = proxy_value(s)
    if proxy is not None: cmd += ['--proxy', proxy]
    cmd += authentication_args(s, cookie_copy)
    if j['id'].startswith('imdb-tt'):
        base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
        cmd += ['--no-plugin-dirs', '--plugin-dirs', str(base / 'downloader_plugins'),
                '--extractor-args', 'fetchpilotimdbtitle:selection_cache=.imdb-trailer.json']
    ff = executable('ffmpeg', s['ffmpeg'])
    if ff: cmd += ['--ffmpeg-location', ff]
    deno = executable('deno', s['deno'])
    if deno: cmd += ['--js-runtimes', 'deno:'+deno]
    if s['rate']: cmd += ['--limit-rate', s['rate']]
    return cmd + ['--', j['url']]


def decode_parts(line, prefix):
    return [json.loads(v) for v in line[len(prefix):].split('\t')]


def progress_number(value):
    """Accept raw numbers, JSON numbers/strings and missing yt-dlp values."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value or value.casefold() in ('na', 'n/a', 'null', 'none', 'unknown', '--', '—'):
            return None
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            pass
        if isinstance(value, bool) or value is None:
            return None
    try:
        value = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def parse_progress(line):
    """Return (percentage, bytes/sec, ETA) or None for a malformed record.

    Old five-field records and new six-field records are both supported.
    Missing optional fields must never suppress valid downloaded byte counts.
    """
    if not line.startswith(PROGRESS):
        return None
    fields = line[len(PROGRESS):].rstrip('\r\n').split('\t')
    if len(fields) not in (5, 6):
        return None
    done, total, estimate, speed, eta = map(progress_number, fields[:5])
    den = total or estimate
    pct = 100 * (done / den) if done is not None and den else -1
    if pct < 0 and len(fields) == 6:
        raw = fields[5].strip()
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError):
            pass
        if isinstance(raw, str) and raw.strip().endswith('%'):
            value = progress_number(raw.strip()[:-1])
            if value is not None:
                pct = value
    # An unknown size is not 0%; the GUI displays a dash instead.
    if done is None and pct < 0 and speed is None and eta is None:
        return None
    return (min(100, pct) if pct >= 0 else -1,
            speed if speed is not None else 0,
            eta if eta is not None else -1)


class WindowsJob:
    """Kill process tree when the app exits/crashes. Windows only."""
    def __init__(self):
        from ctypes import wintypes as w
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        class Basic(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),
                        ('LimitFlags',w.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),
                        ('ActiveProcessLimit',w.DWORD),('Affinity',ctypes.c_size_t),('PriorityClass',w.DWORD),('SchedulingClass',w.DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(n,ctypes.c_ulonglong) for n in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
        class Extended(ctypes.Structure):
            _fields_ = [('BasicLimitInformation',Basic),('IoInfo',IO)]+[(n,ctypes.c_size_t) for n in ('ProcessMemoryLimit','JobMemoryLimit','PeakProcessMemoryUsed','PeakJobMemoryUsed')]
        k.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR]; k.CreateJobObjectW.restype=w.HANDLE
        k.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD]; k.SetInformationJobObject.restype=w.BOOL
        k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE]; k.AssignProcessToJobObject.restype=w.BOOL
        k.TerminateJobObject.argtypes=[w.HANDLE,w.UINT]; k.TerminateJobObject.restype=w.BOOL
        k.CloseHandle.argtypes=[w.HANDLE]; k.CloseHandle.restype=w.BOOL
        self.k=k; self.h=k.CreateJobObjectW(None,None)
        if not self.h: raise ctypes.WinError(ctypes.get_last_error())
        limits=Extended(); limits.BasicLimitInformation.LimitFlags=0x2000
        if not k.SetInformationJobObject(self.h,9,ctypes.byref(limits),ctypes.sizeof(limits)):
            e=ctypes.WinError(ctypes.get_last_error()); self.close(); raise e

    def assign(self,p):
        if not self.k.AssignProcessToJobObject(self.h,int(p._handle)):
            raise ctypes.WinError(ctypes.get_last_error())

    def stop(self):
        if self.h: self.k.TerminateJobObject(self.h,1)

    def close(self):
        if self.h: self.k.CloseHandle(self.h); self.h=None


class Worker:
    def __init__(self,j,s,events,cmd_factory=command):
        self.j=j; self.s=dict(s); self.events=events; self.cmd_factory=cmd_factory
        self.cancel=threading.Event(); self.lock=threading.Lock(); self.p=None; self.job=None
        self.thread=threading.Thread(target=self.run, name='download-'+j['id'], daemon=True)

    def emit(self,kind,value): self.events.put((self.j['id'],kind,value))
    def start(self): self.thread.start()

    def save_format(self, cwd, title, fmt):
        # Persist before emitting, so an abrupt exit retains resume metadata.
        tmpfile = cwd / '.format.tmp'
        with tmpfile.open('w', encoding='utf-8') as f:
            json.dump({'title': title, 'format_id': fmt}, f); f.flush(); os.fsync(f.fileno())
        os.replace(tmpfile, cwd / '.format.json')
        self.emit('meta', (title, fmt))

    def _kill(self):
        if self.p is None: return
        try:
            if self.job: self.job.stop()
            elif os.name != 'nt': os.killpg(self.p.pid,signal.SIGKILL)
            elif self.p.poll() is None: self.p.kill()
        except ProcessLookupError: pass
        except OSError: pass

    def stop(self):
        self.cancel.set()
        # Process creation/cleanup can hold this lock for seconds. Never wait
        # for it on the Tk thread when pausing or closing the application.
        if self.lock.acquire(blocking=False):
            try: self._kill()
            finally: self.lock.release()
        else:
            def terminate():
                with self.lock: self._kill()
            threading.Thread(target=terminate,name='stop-'+self.j['id'],daemon=True).start()

    def run(self):
        code=-1; output=None; last=''; errors=[]; reported_progress=False; reported_bad_progress=False
        gallery = is_instagram(self.j); media = []
        try:
            s = media_settings(self.j, self.s)
            platform = 'Instagram' if gallery else 'IMDb' if self.j['id'].startswith('imdb-') else 'YouTube'
            self.emit('log', f"{platform} connection: {s['proxy_mode']}; authentication: {s['auth']}.")
            with tempfile.TemporaryDirectory(prefix='vq-auth-') as td:
                copy=None
                cwd=work_dir(self.j); cwd.mkdir(parents=True,exist_ok=True)
                if gallery:
                    gallery_title = f'Instagram {self.j["url"].split("instagram.com/")[-1].rstrip("/")}'
                    self.save_format(cwd, gallery_title, 'instagram-original')
                    self.emit('progress', (-1, 0, -1))
                    if (cwd / 'media' / COLLECTION).is_file():
                        manifest = validate_collection(cwd / 'media', self.j['id'])
                        self.emit('meta', (f'{gallery_title} ({len(manifest["files"])} items saved)', 'instagram-original'))
                        output = str((cwd / 'media').resolve()); code = 0
                        return
                if s['auth']=='Cookies file':
                    if not s['cookie_file'] or not Path(s['cookie_file']).is_file():
                        raise ValueError(f'{platform}: choose an existing Netscape cookies file in Video settings.')
                    copy=Path(td)/'cookies.txt'; shutil.copyfile(s['cookie_file'],copy)
                    try: copy.chmod(0o600)
                    except OSError: pass
                cmd=self.cmd_factory(self.j,self.s,copy)
                env=os.environ.copy(); env['PYTHONIOENCODING']='utf-8'; env['PYTHONUNBUFFERED']='1'
                # Explicit routing should not be undermined by NO_PROXY from the environment.
                if proxy_value(s) is not None:
                    env={k:v for k,v in env.items() if k.lower() not in ('no_proxy','http_proxy','https_proxy','all_proxy')}
                with self.lock:
                    if self.cancel.is_set(): return
                    if os.name=='nt': self.job=WindowsJob()
                    self.p=subprocess.Popen(cmd,cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                            stdin=subprocess.DEVNULL,text=True,encoding='utf-8',errors='replace',
                                            **({'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {'start_new_session':True}))
                    if self.job:
                        try: self.job.assign(self.p)
                        except OSError:
                            self.p.kill(); raise
                with self.p.stdout as pipe:
                    for raw in pipe:
                        line=raw.rstrip('\r\n')
                        if not line.strip(): continue
                        try:
                            if gallery and line.startswith(MEDIA):
                                p = Path(json.loads(line[len(MEDIA):]))
                                p = (cwd / p).resolve() if not p.is_absolute() else p.resolve()
                                if p.parent != (cwd / 'media').resolve():
                                    raise OSError('Instagram reported a file outside its media directory.')
                                if p.name not in media:
                                    media.append(p.name)
                                    self.emit('log', f'Instagram: {len(media)} media item(s) saved or retained.')
                                    self.emit('meta', (f'{gallery_title} ({len(media)} items saved)', 'instagram-original'))
                                continue
                            if line.startswith(META):
                                title,fmt=decode_parts(line,META)
                                if not isinstance(fmt,str) or not fmt: raise ValueError('Missing selected format')
                                # Keep an on-disk format lock as well as the queue database.
                                # The GUI may not have processed the event when power is lost.
                                self.save_format(cwd, title, fmt); continue
                            if line.startswith(FILE):
                                p=Path(decode_parts(line,FILE)[0]); output=str((cwd/p).resolve() if not p.is_absolute() else p.resolve()); continue
                            if line.startswith(PROGRESS):
                                progress = parse_progress(line)
                                if progress is not None:
                                    self.emit('progress', progress)
                                    if not reported_progress:
                                        self.emit('log', 'Live progress parser active (v2); receiving download updates.')
                                        reported_progress = True
                                elif not reported_bad_progress:
                                    self.emit('log', 'Live progress parser v2: received a progress record with no usable values or unexpected fields.')
                                    reported_bad_progress = True
                                continue
                        except (ValueError,TypeError,IndexError): pass
                        last=line[:1000]
                        if 'ERROR:' in line or (gallery and '[error]' in line.lower()): errors.append(last)
                        # Keep diagnostics in memory only, redact URLs (may contain signed tokens).
                        self.emit('log',redact(last))
                code=self.p.wait()
                if code != 0:
                    error = errors[-1] if errors else last
                    message = friendly_download_error(self.j, s, error)
                    if message != error:
                        errors.append(message); self.emit('log', message)
                if gallery and errors and code == 0: code = 1
                if gallery and code == 0 and not self.cancel.is_set():
                    write_collection(cwd / 'media', self.j['id'], media)
                    output = str((cwd / 'media').resolve())
        except Exception as e:
            code=-1; output=None
            last=f'{type(e).__name__}: {e}'; errors.append(last); self.emit('log',redact(last))
        finally:
            with self.lock:
                if self.p and self.p.poll() is None:
                    self._kill()
                    try: self.p.wait(timeout=5)
                    except subprocess.TimeoutExpired: pass
                if self.job: self.job.close()
                self.p=None; self.job=None
            self.emit('done',(code,output,redact(errors[-1] if errors else last),self.cancel.is_set()))


def redact(s):
    return re.sub(r'https?://[^\s<>\]\)]+','[URL]',str(s))[:1000]


def friendly_download_error(job, settings, error):
    text = error.lower()
    if any(token in text for token in ('unable to connect to proxy', 'cannot connect to proxy', 'proxyerror')):
        refused = any(token in text for token in ('10061', 'connection refused', 'actively refused'))
        prefix = 'Proxy unavailable: ' if refused else 'Proxy connection failed: '
        return (prefix + settings['proxy_mode'] + '. Start/check the selected proxy, or choose '
                'the relevant platform proxy in Video settings (Direct / tunnel only if appropriate for that site). '
                'Save / apply settings, then Resume selected.')
    if job['id'].startswith('imdb-') and any(token in text for token in ('next.js', '403', 'challenge')):
        return ('IMDb returned an access challenge or unreadable page. Open this movie/trailer page in your '
                'browser on the same network/proxy, confirm it plays, then choose that browser or fresh cookies '
                'in Video settings > IMDb Authentication. Save / apply settings and Resume selected. '
                'If it persists, update yt-dlp.')
    if is_instagram(job):
        if any(token in text for token in ('429', 'too many requests', 'rate limit')):
            return ('Instagram rate limit (429): stop and retry later. Reduce parallel downloads. '
                    'Do not repeatedly retry or change accounts to evade the limit.')
        if any(token in text for token in ('login', 'sign in', 'challenge', '401', '403', 'cookie', 'private', 'forbidden')):
            return ('Instagram login/access or cookie error: confirm the content is available to your account '
                    'in your browser using the same VPN/proxy. Select Instagram Authentication in Video settings '
                    '(a signed-in browser or a private Netscape cookies file), Save / apply settings and Resume selected. '
                    'If access is denied or a challenge remains, stop; FetchPilot cannot solve it.')
    return error


def retryable(error):
    e=error.lower()
    if any(x in e for x in ('proxy unavailable:', 'private video','sign in','login','cookies','not available','unavailable','requested format','ffmpeg','no module named','permission','no space','disk full','copyright','drm','age-restricted','403','429','rate limit')):
        return False
    return any(x in e for x in ('timed out','timeout','connection','network','proxy','temporar','reset by peer','remote end closed','502','503','504','incomplete','fragment','transport'))


class Engine:
    def __init__(self,store,worker_factory=Worker):
        self.store=store; self.settings=store.settings(); self.events=queue.Queue(); self.workers={}
        self.running=bool(self.settings.get('schedule_enabled') and not self.settings.get('schedule_hold')); self.worker_factory=worker_factory; self.logs={}
        self.schedule_stops=set()
        self.clock=None  # optional injected local clock for deterministic tests

    def window_open(self):
        return weekly.in_window(self.settings, self.clock() if self.clock else None)

    def schedule_status(self):
        if not self.settings.get('schedule_enabled'): return 'Schedule off • manual mode'
        if not self.running: return 'Schedule on • manually stopped'
        return 'Schedule on • window open' if self.window_open() else 'Schedule on • waiting for window'

    def configure_schedule(self, changes):
        new={**self.settings, **changes}; weekly.validate(new)
        if new['schedule_enabled'] and not self.settings['schedule_enabled']:
            new['schedule_hold']=False
        self.store.save_settings(new); self.settings=new
        if new['schedule_enabled']:
            self.running=not new['schedule_hold']

    def hold_schedule(self, hold):
        if self.settings.get('schedule_enabled') and self.settings.get('schedule_hold') != hold:
            new={**self.settings,'schedule_hold':hold}
            self.store.save_settings(new); self.settings=new

    def suspend_workers(self):
        # Keep a durable Queued intent while an automatic stop drains. The worker
        # remains registered, so the scheduler cannot start a duplicate.
        for vid,w in list(self.workers.items()):
            j=self.store.get(vid)
            if not j or j['state']=='Pausing' or vid in self.schedule_stops: continue
            self.schedule_stops.add(vid)
            self.store.update(vid,state='Queued',due=0,attempts=max(0,j['attempts']-1),speed=0,eta=-1,error='Waiting for scheduled window; partial data retained.')
            w.stop()

    def schedule_gate(self):
        allowed=self.window_open()
        if not allowed: self.suspend_workers()
        return allowed

    def shutdown(self):
        if self.settings.get('schedule_enabled') and self.running:
            self.running=False; self.suspend_workers()
        else: self.pause_all()

    def scheduled_done(self,vid):
        automatic=vid in self.schedule_stops
        self.schedule_stops.discard(vid)
        return automatic


    def log(self,vid,line):
        lines=self.logs.setdefault(vid,[]); lines.append(line); del lines[:-250]

    def resume(self,ids):
        for vid in ids:
            j=self.store.get(vid)
            if j and j['state'] in ('Paused','Failed','Retry wait','Queued') and vid not in self.workers:
                if j['source'] and j['target']:
                    self.store.finish_move(vid)
                    continue
                self.store.update(vid,state='Queued',due=0,attempts=0,error='',speed=0,eta=-1)
        self.hold_schedule(False)
        self.running=True

    def pause(self,ids):
        inactive=[]
        for vid in ids:
            if vid in self.workers:
                if not self.store.get(vid): continue
                self.schedule_stops.discard(vid)
                self.store.update(vid,state='Pausing'); self.workers[vid].stop()
            else: inactive.append((vid,))
        # A large queue needs one durable transaction, rather than a disk sync
        # for every inactive entry during Pause all / shutdown.
        if inactive:
            with self.store.db:
                self.store.db.executemany("UPDATE jobs SET state='Paused',due=0,speed=0,eta=-1 WHERE id=? AND state IN ('Queued','Retry wait')",inactive)

    def pause_all(self):
        self.running=False; self.hold_schedule(True); self.pause([j['id'] for j in self.store.rows()])

    def event_batch(self, limit=100):
        """Bound UI work and coalesce redundant progress within this batch."""
        batch=[]; progress={}
        for _ in range(limit):
            try: event=self.events.get_nowait()
            except queue.Empty: break
            ident,kind,_=event
            if kind=='progress':
                if ident in progress:
                    batch[progress[ident]]=event
                    continue
                progress[ident]=len(batch)
            elif kind=='done': progress.pop(ident,None)
            batch.append(event)
        return batch

    def tick(self):
        allowed=self.schedule_gate()
        for vid,kind,value in self.event_batch():
            if vid not in self.workers: continue
            j=self.store.get(vid)
            if not j: continue
            if kind=='meta':
                title,fmt=value
                if isinstance(title,str) and isinstance(fmt,str): self.store.update(vid,title=title,format_id=fmt)
            elif kind=='progress':
                pct,speed,eta=value; self.store.update(vid,pct=pct,speed=speed,eta=eta)
            elif kind=='log': self.log(vid,value)
            elif kind=='done':
                self.workers.pop(vid,None)
                automatic=self.scheduled_done(vid)
                code,path,error,canceled=value
                if code==0 and path:
                    try: self.store.complete(vid,path)
                    except Exception as e: self.store.update(vid,state='Failed',error=str(e),speed=0,eta=-1)
                elif automatic:
                    self.store.update(vid,state='Queued',speed=0,eta=-1,error='Waiting for scheduled window; partial data retained.')
                elif canceled or j['state']=='Pausing':
                    self.store.update(vid,state='Paused',speed=0,eta=-1,error='Paused; partial files retained.')
                else:
                    error=error or ('No final output reported.' if code==0 else f'Downloader exited with code {code}.')
                    if retryable(error) and j['attempts'] <= int(self.settings['retries']):
                        self.store.update(vid,state='Retry wait',due=time.time()+min(120,5*2**(j['attempts']-1)),error=error,speed=0,eta=-1)
                    else: self.store.update(vid,state='Failed',error=error,speed=0,eta=-1)
        if not self.running or not allowed: return
        slots=int(self.settings['parallel'])-len(self.workers)
        for j in self.store.rows():
            if slots<=0: break
            if j['id'] in self.workers or j['state'] not in ('Queued','Retry wait') or j['due']>time.time(): continue
            vid=j['id']
            if self.store.duplicate_before_start(j): continue
            metadata_only = {'.format.tmp'}
            if vid.startswith('imdb-tt'):
                metadata_only.update(('.imdb-trailer.json', '.imdb-trailer.tmp'))
            if not j['format_id'] and work_dir(j).exists() and any(p.name not in metadata_only for p in work_dir(j).iterdir()):
                self.store.update(vid,state='Failed',error='Partial data has no recorded format. Reset this job before downloading again.'); continue
            self.store.update(vid,state='Downloading',attempts=j['attempts']+1,error='',speed=0,eta=-1)
            w=self.worker_factory(j,self.settings,self.events); self.workers[vid]=w
            try: w.start(); slots-=1
            except Exception as e:
                self.workers.pop(vid,None); self.store.update(vid,state='Failed',error=str(e))
