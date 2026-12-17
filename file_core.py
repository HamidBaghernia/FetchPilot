"""Independent HTTP(S) file queue. Workers never touch the GUI or SQLite."""
from __future__ import annotations
import json, os, queue, re, sqlite3, threading, time, uuid, shutil
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, unquote
from email.message import Message
from email.utils import parsedate_to_datetime
import schedule as weekly
from core import Store, Engine, PROXIES, proxy_value, safe_title, redact, canonical
from duplicates import DiskIndex, history_init

FILE_PROXIES = {'Direct / tunnel': '', 'System / environment': None, 'Begzar HTTP (2081)': PROXIES['Begzar HTTP (2081)'], 'Begzar SOCKS5 (2080)': 'socks5h://127.0.0.1:2080', 'Custom': None}

def defaults():
    return dict(output=str(Path.home()/'Downloads'/'VideoQueue Files'),parallel=3,proxy_mode='Direct / tunnel',proxy_url='',retries=2,rate='',auto_start=False, **weekly.DEFAULTS)

def validate(s):
    if not 1<=int(s['parallel'])<=16 or not 0<=int(s['retries'])<=10: raise ValueError('Parallel: 1–16; retries: 0–10.')
    if s['proxy_mode'] not in FILE_PROXIES: raise ValueError('Invalid proxy mode.')
    if s['proxy_mode']=='Custom': proxy_value(s)
    if s['rate'] and not re.fullmatch(r'[1-9]\d*(?:\.\d+)?[KMG]?',s['rate'],re.I): raise ValueError('Rate must look like 800K or 2M, or be empty.')
    if not s['output'].strip(): raise ValueError('Choose a file download folder.')
    out=Path(s['output']).expanduser().resolve(); out.mkdir(parents=True,exist_ok=True); s['output']=str(out)
    return s

def clean_url(raw):
    try:
        u=urlsplit(raw.strip()); port=u.port
        if u.scheme not in ('http','https') or not u.hostname or u.username is not None or u.password is not None or any(ord(c)<32 for c in raw): return None
        host=u.hostname.lower()
        if ':' in host: host='['+host+']'
        if port is not None and port != {'http':80,'https':443}[u.scheme]: host+=f':{port}'
        return urlunsplit((u.scheme,host,u.path or '/',u.query,''))
    except ValueError: return None

def filename(value):
    value=safe_title(value).strip(' .') or 'download'
    if value.split('.')[0].rstrip(' ').upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}: value='_'+value
    return value

def response_name(r, fallback):
    msg=Message(); msg['Content-Disposition']=r.headers.get('Content-Disposition','')
    name=msg.get_filename()
    return filename(name or unquote(urlsplit(r.url).path.rsplit('/',1)[-1]) or fallback)

def part_dir(j): return Path(j['output'])/'.videoqueue-file-parts'/j['id']

def read_meta(p):
    try:
        value=json.loads(p.read_text(encoding='utf-8')); return value if isinstance(value,dict) else {}
    except (OSError,ValueError): return {}

def write_meta(p,m):
    t=p.with_suffix('.tmp')
    with t.open('w',encoding='utf-8') as f: json.dump(m,f); f.flush(); os.fsync(f.fileno())
    os.replace(t,p)

class FileStore(Store):
    def __init__(self,path):
        self.db=sqlite3.connect(path); self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL'); self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,url TEXT UNIQUE NOT NULL,title TEXT NOT NULL,output TEXT NOT NULL,
        state TEXT DEFAULT 'Queued',pct REAL DEFAULT 0,speed REAL DEFAULT 0,eta REAL DEFAULT -1,received INTEGER DEFAULT 0,total INTEGER DEFAULT -1,
        attempts INTEGER DEFAULT 0,due REAL DEFAULT 0,error TEXT DEFAULT '',source TEXT DEFAULT '',target TEXT DEFAULT '',created REAL NOT NULL,queue_pos INTEGER NOT NULL);''')
        history_init(self.db)
        self.last_duplicates=[]
        self.recover_interrupted()
        for j in self.rows():
            if j['state']=='Finalizing': self.finish_move(j['id'])
            elif j['state']!='Completed' and not j['source']:
                try:
                    p=part_dir(j)/'data.part'; m=read_meta(part_dir(j)/'resume.json'); n=p.stat().st_size if p.is_file() else 0; t=m.get('total',-1)
                    self.update(j['id'],received=n,total=t,pct=min(99.9,100*n/t) if t>0 else (-1 if n else 0))
                except OSError as e: self.update(j['id'],state='Failed',error=f'Cannot access partial file: {e}')
        self.seed_history()
    def identity(self,j):
        return clean_url(j['url']) or j['url']
    def disk_match(self,j,index=None):
        return self.history_match(self.identity(j)) or (index or DiskIndex(j['output'])).file(j['title'])
    def settings(self):
        s=defaults(); s.update({r['key']:json.loads(r['value']) for r in self.db.execute('SELECT * FROM settings')}); return s
    def add(self,text,s):
        added=dup=0; bad=[]; self.last_duplicates=[]
        index=DiskIndex(s['output']); identities={self.identity(j) for j in self.rows()}
        with self.db:
            for raw in text.split():
                url=clean_url(raw)
                if not url or canonical(raw): bad.append(raw); continue
                if url in identities:
                    dup+=1; self.last_duplicates.append(('queue',url)); continue
                title=filename(unquote(urlsplit(url).path.rsplit('/',1)[-1]) or 'download')
                match=self.disk_match(dict(url=url,title=title,output=s['output']),index)
                if match:
                    dup+=1; self.last_duplicates.append(('disk',str(match))); continue
                cur=self.db.execute('INSERT OR IGNORE INTO jobs(id,url,title,output,created,queue_pos) VALUES(?,?,?,?,?,(SELECT COALESCE(MAX(queue_pos),0)+1 FROM jobs))',(uuid.uuid4().hex,url,title,s['output'],time.time()))
                if cur.rowcount: added+=1; identities.add(url)
                else: dup+=1; self.last_duplicates.append(('queue',url))
        return added,dup,bad
    def update(self,vid,**fields):
        allowed={'title','state','pct','speed','eta','received','total','attempts','due','error','source','target','output'}
        if not fields or not fields.keys()<=allowed: raise ValueError('Invalid update')
        with self.db: self.db.execute('UPDATE jobs SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',(*fields.values(),vid))
    def complete(self,vid,path):
        j=self.get(vid); src=Path(path).resolve()
        if src!= (part_dir(j)/'data.part').resolve() or not src.is_file(): raise OSError('Missing completed partial file.')
        name=filename(j['title']); root=Path(j['output']); dst=root/name
        self.update(vid,state='Finalizing',source=str(src),target=str(dst)); self.finish_move(vid)
    def finish_move(self,vid):
        j=self.get(vid)
        try:
            src,dst=Path(j['source']),Path(j['target'])
            super().finish_move(vid)
            j=self.get(vid)
            if j['state']=='Completed':
                n=Path(j['target']).stat().st_size; self.update(vid,received=n,total=n)
                shutil.rmtree(part_dir(j),ignore_errors=True)
        except OSError as e: self.update(vid,state='Failed',error=f'Finalizing: {e}',speed=0,eta=-1)
    def reset(self,vid):
        j=self.get(vid); p=part_dir(j)
        if p.exists(): shutil.rmtree(p)
        self.update(vid,state='Paused',pct=0,received=0,total=-1,speed=0,eta=-1,error='',source='',target='',due=0,attempts=0)

class TransferError(Exception):
    def __init__(self,msg,retry=False,delay=0): super().__init__(msg); self.retry=retry; self.delay=delay

class Cancelled(Exception): pass

def validator(headers):
    etag=headers.get('ETag','').strip()
    if etag.startswith('"') and etag.endswith('"'): return ('ETag',etag)
    lm=headers.get('Last-Modified','').strip()
    if lm:
        try: parsedate_to_datetime(lm); return ('Last-Modified',lm)
        except (ValueError,TypeError): pass
    return ('','')

def rate_bytes(s):
    if not s: return 0
    return float(s[:-1])*1024**('KMG'.index(s[-1].upper())+1) if s[-1].upper() in 'KMG' else float(s)

def make_session(s):
    import requests
    session=requests.Session(); mode=s['proxy_mode']; session.trust_env=mode=='System / environment'
    proxy=proxy_value(s) if mode=='Custom' else FILE_PROXIES[mode]
    if proxy: session.proxies={'http':proxy,'https':proxy}
    session.headers.update({'Accept-Encoding':'identity','User-Agent':'VideoQueue-Files/2.0'})
    return session

class FileWorker:
    def __init__(self,j,s,events):
        self.j=j; self.s=dict(s); self.events=events; self.cancel=threading.Event()
        self.thread=threading.Thread(target=self.run,daemon=True,name='file-'+j['id'])
    def start(self): self.thread.start()
    def stop(self): self.cancel.set()
    def emit(self,k,v): self.events.put((self.j['id'],k,v))
    def check(self):
        if self.cancel.is_set(): raise Cancelled()
    def run(self):
        try: import requests
        except ImportError:
            self.emit('done',(None,'Install requests[socks] in the application virtual environment.',False,False,0)); return
        path=None; error=''; retry=False; delay=0
        try: path=self.transfer()
        except Cancelled: pass
        except TransferError as e: error=str(e); retry=e.retry; delay=e.delay
        except requests.exceptions.RequestException as e:
            error=redact(str(e)); retry=not isinstance(e,(requests.exceptions.SSLError,requests.exceptions.InvalidURL,requests.exceptions.TooManyRedirects))
        except Exception as e: error=redact(f'{type(e).__name__}: {e}')
        finally: self.emit('done',(path,error,self.cancel.is_set(),retry,delay))
    def transfer(self):
        j=self.j; folder=part_dir(j); folder.mkdir(parents=True,exist_ok=True); p=folder/'data.part'; mp=folder/'resume.json'
        m=read_meta(mp); offset=p.stat().st_size if p.is_file() else 0
        key=m.get('validator_key',''); val=m.get('validator','')
        resume=bool(offset and key and val and m.get('url')==j['url'])
        if offset and not resume: self.emit('log','No saved remote validator; restarting safely instead of appending unchecked bytes.')
        with make_session(self.s) as session:
            for attempt in range(2):
                self.check(); headers={'Range':f'bytes={offset}-','If-Range':val} if resume else {}
                with session.get(j['url'],headers=headers,stream=True,timeout=(12,5),allow_redirects=True) as r:
                    self.check(); code=r.status_code
                    if code==416 and resume:
                        self.emit('log','Range rejected; requesting a fresh full response.'); resume=False; continue
                    if code not in (200,206):
                        retry=code in (408,425,429,500,502,503,504); delay=0
                        if r.headers.get('Retry-After','').isdigit(): delay=int(r.headers['Retry-After'])
                        else:
                            try: delay=max(0,parsedate_to_datetime(r.headers['Retry-After']).timestamp()-time.time())
                            except (KeyError,ValueError,TypeError): pass
                        raise TransferError(f'HTTP {code} {r.reason}',retry,delay)
                    if r.headers.get('Content-Encoding','identity').lower() not in ('','identity'): raise TransferError('Server returned encoded content; byte-range safety cannot be guaranteed.')
                    total=-1; append=False; length=r.headers.get('Content-Length','')
                    if length.isdigit(): total=int(length)
                    if code==206:
                        match=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',r.headers.get('Content-Range',''))
                        valid=False
                        if match and resume:
                            start,end,total=map(int,match.groups()); valid=(start==offset and end==total-1 and end>=start and r.headers.get(key)==val and m.get('resolved_url')==r.url and (m.get('total',-1)<0 or total==m['total']) and (not length.isdigit() or int(length)==end-start+1))
                        if not valid:
                            if resume: self.emit('log','Range or remote validator changed; requesting full response.'); resume=False; continue
                            raise TransferError('Unexpected or invalid partial response.')
                        append=True
                    elif resume: self.emit('log','Server ignored range or file changed; restarting from byte zero.')
                    name=response_name(r,j['title']); k,v=validator(r.headers)
                    match=DiskIndex(j['output']).file(name)
                    if match: raise TransferError(f'Duplicate on disk; download skipped: {match}')
                    # Truncate old data BEFORE recording new metadata; a crash cannot attach old bytes to a new validator.
                    if not append:
                        with p.open('wb') as f: f.flush(); os.fsync(f.fileno())
                        offset=0
                    write_meta(mp,dict(url=j['url'],resolved_url=r.url,validator_key=k,validator=v,total=total))
                    self.emit('meta',name); self.emit('log',f'HTTP {code}; starting at byte {offset}; total {total if total>=0 else "unknown"}.')
                    n=offset; start_time=last_time=checkpoint=time.monotonic(); last_n=n; speed=0; limit=rate_bytes(self.s['rate'])
                    def report():
                        pct=min(99.9,100*n/total) if total>0 else -1
                        self.emit('progress',(n,total,pct,speed,(total-n)/speed if total>=n and speed>0 else -1))
                    report()
                    # Small streamed chunks keep memory usage bounded.
                    with p.open('ab',buffering=0) as f:
                        try:
                            for chunk in r.iter_content(chunk_size=64*1024):
                                self.check()
                                if not chunk: continue
                                f.write(chunk); n+=len(chunk)
                                if total>=0 and n>total: raise TransferError('Server sent more bytes than declared.')
                                if limit and self.cancel.wait(max(0,(n-offset)/limit-(time.monotonic()-start_time))): raise Cancelled()
                                now=time.monotonic()
                                if now-checkpoint>=2:
                                    os.fsync(f.fileno()); checkpoint=now
                                if now-last_time>=.2:
                                    instant=(n-last_n)/(now-last_time); speed=instant if not speed else .65*speed+.35*instant; report(); last_time=now; last_n=n
                        finally:
                            f.flush(); os.fsync(f.fileno()); report()
                    self.check()
                    if total>=0 and n!=total: raise TransferError(f'Incomplete response: {n} of {total} bytes.',True)
                    return str(p)
            raise TransferError('Could not obtain a safe full or resumable response.')

class FileEngine(Engine):
    def __init__(self,store,worker_factory=FileWorker): super().__init__(store,worker_factory)
    def tick(self):
        allowed=self.schedule_gate()
        for vid,kind,value in self.event_batch():
            if vid not in self.workers: continue
            j=self.store.get(vid)
            if kind=='meta': self.store.update(vid,title=value)
            elif kind=='log': self.log(vid,value)
            elif kind=='progress':
                n,t,p,s,e=value; self.store.update(vid,received=n,total=t,pct=p,speed=s,eta=e)
            elif kind=='done':
                self.workers.pop(vid,None); automatic=self.scheduled_done(vid); path,error,canceled,retry,delay=value
                if path:
                    try: self.store.complete(vid,path)
                    except Exception as e: self.store.update(vid,state='Failed',error=str(e),speed=0,eta=-1)
                elif automatic: self.store.update(vid,state='Queued',speed=0,eta=-1,error='Waiting for scheduled window; partial data retained.')
                elif canceled or j['state']=='Pausing': self.store.update(vid,state='Paused',error='Paused; partial bytes retained.',speed=0,eta=-1)
                elif retry and j['attempts']<=int(self.settings['retries']): self.store.update(vid,state='Retry wait',due=time.time()+max(delay,min(120,5*2**(j['attempts']-1))),error=error,speed=0,eta=-1)
                else: self.store.update(vid,state='Failed',error=error or 'Download failed.',speed=0,eta=-1)
                if error: self.log(vid,error)
        if not self.running or not allowed: return
        slots=int(self.settings['parallel'])-len(self.workers)
        for j in self.store.rows():
            if slots<=0: break
            if j['id'] in self.workers or j['state'] not in ('Queued','Retry wait') or j['due']>time.time(): continue
            vid=j['id']
            if self.store.duplicate_before_start(j): continue
            self.store.update(vid,state='Downloading',attempts=j['attempts']+1,error='',speed=0,eta=-1)
            try:
                w=self.worker_factory(j,self.settings,self.events); self.workers[vid]=w; w.start(); slots-=1
            except Exception as e: self.workers.pop(vid,None); self.store.update(vid,state='Failed',error=str(e))
