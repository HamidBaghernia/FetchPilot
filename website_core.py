"""Persistent, same-host HTTP website mirroring. No browser automation or script execution."""
from __future__ import annotations
import hashlib, json, os, posixpath, queue, re, sqlite3, threading, time, tempfile, shutil
from contextlib import closing
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, unquote, quote
from urllib.robotparser import RobotFileParser
from email.utils import parsedate_to_datetime
import requests
from bs4 import BeautifulSoup
import tinycss2
import schedule as weekly
from core import Store, Engine, redact
from file_core import clean_url, filename, make_session, validate as validate_file, rate_bytes, validator

AGENT='VideoQueueMirror'
HTML={'text/html','application/xhtml+xml'}
REDIRECT={301,302,303,307,308}

def defaults():
    return dict(output=str(Path.home()/'Downloads'/'VideoQueue Websites'), parallel=1, proxy_mode='Direct / tunnel', proxy_url='', retries=2, rate='', auto_start=False, max_depth=10, max_urls=5000, max_mib=256, delay=1.0, subdomains=False, query_links=False, scripts=False, sitemaps=True, include='', exclude='', **weekly.DEFAULTS)

def validate(s):
    validate_file(s); weekly.validate(s)
    if not 0<=int(s['max_depth'])<=100 or not 1<=int(s['max_urls'])<=100000 or not 1<=int(s['max_mib'])<=4096 or not .1<=float(s['delay'])<=120: raise ValueError('Depth 0–100; URLs 1–100000; resource MiB 1–4096; delay 0.1–120 seconds.')
    for key in ('include','exclude'):
        if s[key]: re.compile(s[key])
    return s

def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def site_folder(output,url): return Path(output)/(filename(urlsplit(url).netloc)[:60]+'--'+digest(url)[:12])
def scope(seed,url,subdomains=False):
    a,b=urlsplit(seed),urlsplit(url)
    return bool(b.hostname and (b.hostname==a.hostname or (subdomains and b.hostname.endswith('.'+a.hostname))) and a.port==b.port)

def resolve(base,raw):
    if not raw or raw.strip().startswith('#'): return None
    try: return clean_url(urljoin(base,raw.strip()))
    except ValueError: return None

def atomic(path,data,check=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.vq-tmp-',dir=path.parent); temp=Path(name)
    try:
        with os.fdopen(fd,'wb') as f:
            for offset in range(0,len(data),1024*1024):
                if check: check()
                f.write(data[offset:offset+1024*1024])
            f.flush(); os.fsync(f.fileno())
        if check: check()
        os.replace(temp,path)
    finally: temp.unlink(missing_ok=True)

def safe_path(root,relative):
    p=root/relative
    if not p.resolve().is_relative_to(root.resolve()): raise OSError('Unsafe output path')
    return p

class WebStore(Store):
    def __init__(self,path):
        self.db=sqlite3.connect(path); self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS mirrors(url TEXT PRIMARY KEY,output TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,url TEXT UNIQUE,title TEXT,output TEXT,state TEXT DEFAULT 'Queued',pct REAL DEFAULT -1,speed REAL DEFAULT 0,eta REAL DEFAULT -1,attempts INTEGER DEFAULT 0,due REAL DEFAULT 0,error TEXT DEFAULT '',source TEXT DEFAULT '',target TEXT DEFAULT '',created REAL,queue_pos INTEGER,revision INTEGER DEFAULT 0,done INTEGER DEFAULT 0,total INTEGER DEFAULT 0,failed INTEGER DEFAULT 0,received INTEGER DEFAULT 0);''')
        with self.db: self.db.execute('INSERT OR IGNORE INTO mirrors SELECT url,output FROM jobs')
        self.recover_interrupted()
    def recover_interrupted(self):
        super().recover_interrupted()
        s=self.settings()
        state='Queued' if s.get('schedule_enabled') and not s.get('schedule_hold') else 'Paused'
        with self.db:
            self.db.execute("UPDATE jobs SET state=?,speed=0,eta=-1,error='Offline finalization interrupted; resume to continue.' WHERE state='Finalizing'",(state,))
    def settings(self):
        s=defaults(); s.update({r['key']:json.loads(r['value']) for r in self.db.execute('SELECT * FROM settings')}); return s
    def add(self,text,s):
        added=dup=0; bad=[]
        for raw in text.split():
            url=clean_url(raw)
            if not url: bad.append(raw); continue
            ident=digest(url); root=site_folder(s['output'],url)
            if self.get(ident): dup+=1; continue
            known=self.db.execute('SELECT output FROM mirrors WHERE url=?',(url,)).fetchone()
            if known and (Path(known[0])/'.vq-mirror'/'manifest.sqlite3').is_file(): root=Path(known[0])
            # Existing managed mirror can be reattached, never silently overwritten.
            if root.exists() and not (root/'.vq-mirror'/'manifest.sqlite3').is_file(): bad.append(raw); continue
            rev=0
            manifest=root/'.vq-mirror'/'manifest.sqlite3'
            if manifest.is_file():
                try:
                    with closing(sqlite3.connect(manifest)) as db:
                        seed=db.execute("SELECT value FROM meta WHERE key='seed'").fetchone(); r=db.execute("SELECT value FROM meta WHERE key='revision'").fetchone()
                    if not seed or seed[0]!=url: bad.append(raw); continue
                    rev=int(r[0]) if r else 0
                except (sqlite3.Error,ValueError): bad.append(raw); continue
            with self.db:
                self.db.execute('INSERT INTO jobs(id,url,title,output,target,created,revision,queue_pos) VALUES(?,?,?,?,?,?,?,(SELECT COALESCE(MAX(queue_pos),0)+1 FROM jobs))',(ident,url,url,str(root),str(root),time.time(),rev)); self.db.execute('INSERT OR REPLACE INTO mirrors VALUES(?,?)',(url,str(root))); added+=1
        return added,dup,bad
    def update(self,vid,**fields):
        allowed={'state','pct','speed','eta','attempts','due','error','revision','done','total','failed','received'}
        if not fields or not fields.keys()<=allowed: raise ValueError('Invalid website update')
        with self.db: self.db.execute('UPDATE jobs SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',(*fields.values(),vid))
    def remove(self,vid):
        with self.db: self.db.execute('DELETE FROM jobs WHERE id=?',(vid,))

class Stopped(Exception): pass
class Skip(Exception): pass
class Transient(Exception):
    def __init__(self,msg,delay=0): super().__init__(msg); self.delay=delay

class Manifest:
    def __init__(self,root,seed):
        self.root=root; self.private=root/'.vq-mirror'; self.private.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.private/'manifest.sqlite3'); self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL'); self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS resources(url TEXT PRIMARY KEY,depth INTEGER,asset INTEGER,state TEXT DEFAULT 'pending',path TEXT DEFAULT '',mime TEXT DEFAULT '',etag TEXT DEFAULT '',modified TEXT DEFAULT '',alias TEXT DEFAULT '',size INTEGER DEFAULT 0,error TEXT DEFAULT '',encoding TEXT DEFAULT '');''')
        with self.db:
            columns={r['name'] for r in self.db.execute('PRAGMA table_info(resources)')}
            for name in ('raw_version','rendered_version','render_context'):
                if name not in columns: self.db.execute(f"ALTER TABLE resources ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        old=self.db.execute("SELECT value FROM meta WHERE key='seed'").fetchone()
        if old and old[0]!=seed: self.db.close(); raise ValueError('Existing mirror belongs to another URL.')
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO meta VALUES('seed',?)",(seed,)); self.db.execute("UPDATE resources SET state='pending' WHERE state='fetching'")
    def close(self): self.db.close()
    def get(self,url): return self.db.execute('SELECT * FROM resources WHERE url=?',(url,)).fetchone()
    def update(self,url,**kw):
        old=self.get(url) if 'path' in kw or 'alias' in kw else None
        with self.db:
            self.db.execute('UPDATE resources SET '+','.join(k+'=?' for k in kw)+' WHERE url=?',(*kw.values(),url))
            if old and any(key in kw and kw[key]!=old[key] for key in ('path','alias')):
                self.db.execute("INSERT INTO meta VALUES('mapping_version','1') ON CONFLICT(key) DO UPDATE SET value=CAST(value AS INTEGER)+1")
    def enqueue(self,url,depth,asset,limit):
        if self.get(url): return True
        with self.db:
            if self.db.execute('SELECT COUNT(*) FROM resources').fetchone()[0]<limit:
                self.db.execute('INSERT OR IGNORE INTO resources(url,depth,asset) VALUES(?,?,?)',(url,depth,int(asset))); return True
        return False
    def counts(self):
        row=self.db.execute("SELECT COUNT(*),COALESCE(SUM(state IN ('done','redirect','skipped','failed')),0),COALESCE(SUM(state='failed'),0),COALESCE(SUM(size),0) FROM resources").fetchone(); return tuple(row)
    def raw(self,url): return self.private/'raw'/digest(url)
    def partial(self,url): return self.private/'parts'/digest(url)
    def path_for(self,url,mime):
        row=self.get(url)
        if row['path']: return row['path']
        u=urlsplit(url); parts=[filename(unquote(x))[:80] for x in u.path.split('/') if x]
        # Never allow traversal or internal metadata paths. Dot segments are encoded.
        parts=[('_'+digest(x)[:12]) if x in ('.','..') or x.casefold().startswith('.vq-') or x.casefold()=='vq-mirror' else x for x in parts]
        if u.netloc!=urlsplit(self.db.execute("SELECT value FROM meta WHERE key='seed'").fetchone()[0]).netloc: parts=['_hosts',filename(u.netloc),*parts]
        if mime in HTML:
            if not parts or u.path.endswith('/') or not Path(parts[-1]).suffix: parts.append('index.html')
            elif Path(parts[-1]).suffix.lower() not in ('.html','.htm'): parts[-1]+='.html'
        elif not parts or u.path.endswith('/'): parts.append('resource.bin')
        if u.query:
            p=Path(parts[-1]); parts[-1]=p.stem+'~'+digest(u.query)[:12]+p.suffix
        candidate='/'.join(parts); p=Path(candidate)
        used={r[0].casefold() for r in self.db.execute("SELECT path FROM resources WHERE path!=''")}
        def conflict(c):
            folded=c.casefold(); target=safe_path(self.root,c)
            return folded in used or any(x.startswith(folded+'/') or folded.startswith(x+'/') for x in used) or target.exists() or any(parent.is_file() for parent in target.parents if parent!=self.root and parent.is_relative_to(self.root))
        if len(candidate)>180 or conflict(candidate): candidate='_vq_conflicts/'+digest(url)+p.suffix
        if conflict(candidate): raise OSError('Output path already occupied: '+candidate)
        self.update(url,path=candidate); return candidate
    def local(self,url):
        seen=set()
        while url and url not in seen:
            seen.add(url); row=self.get(url)
            if not row: return None
            if row['alias']: url=row['alias']; continue
            if row['path'] and self.raw(url).is_file(): return row['path']
            return None
        return None

# CSS token traversal handles url(), @import and nested functions without regex parsing.
def css_transform(text,callback):
    def token(t):
        if t.type=='url':
            value=callback(t.value,True); t.value=value; t.representation='url('+json.dumps(value,ensure_ascii=False)+')'
        elif t.type=='function':
            if t.lower_name=='url':
                args=[a for a in t.arguments if a.type not in ('whitespace','comment')]
                if len(args)==1 and args[0].type=='string':
                    a=args[0]; a.value=callback(a.value,True); a.representation=json.dumps(a.value,ensure_ascii=False)
            else:
                for a in t.arguments: token(a)
        elif hasattr(t,'content') and t.content is not None:
            for a in t.content: token(a)
    tokens=tinycss2.parse_component_value_list(text)
    for i,t in enumerate(tokens):
        if t.type=='at-keyword' and t.lower_value=='import':
            for a in tokens[i+1:]:
                if a.type in ('whitespace','comment'): continue
                if a.type=='string': a.value=callback(a.value,True); a.representation=json.dumps(a.value,ensure_ascii=False)
                break
        token(t)
    try: return tinycss2.serialize(tokens)
    except (TypeError, ValueError): return text

def html_transform(raw,encoding,base,callback,scripts):
    soup=BeautifulSoup(raw,'html.parser',from_encoding=encoding or None)
    b=soup.find('base',href=True)
    if b: base=urljoin(base,b['href'])
    for tag in soup.find_all('base'): tag.decompose()
    for tag in soup.find_all('meta'):
        if str(tag.get('http-equiv','')).lower() in ('refresh','content-security-policy','content-type') or tag.has_attr('charset'): tag.decompose()
    if not scripts:
        for tag in soup.find_all(['script','iframe','object','embed']): tag.decompose()
    for tag in soup.find_all(True):
        for attr in list(tag.attrs):
            if not scripts and (attr.lower().startswith('on') or attr=='srcdoc'): del tag[attr]
        if tag.name=='form': tag['action']='#'; tag['onsubmit']='return false'; tag['method']='get'
        for attr in ('href','src','poster','data','background','xlink:href'):
            if not isinstance(tag.get(attr),str): continue
            if attr=='data' and tag.name!='object': continue
            val=tag[attr]
            if val.strip().lower().startswith('javascript:') and not scripts: tag[attr]='#'; continue
            asset=tag.name not in ('a','area') or tag.has_attr('download')
            # Canonical/alternate navigation metadata does not expand the crawl.
            if tag.name=='link' and not set(tag.get('rel',[])) & {'stylesheet','icon','shortcut','preload','modulepreload','apple-touch-icon','manifest'}: continue
            tag[attr]=callback(base,val,asset)
            if attr in ('href','src') and tag.has_attr('integrity'): del tag['integrity']
        for attr in ('srcset','imagesrcset'):
            if isinstance(tag.get(attr),str) and 'data:' not in tag[attr].lower():
                entries=[]
                for entry in tag[attr].split(','):
                    p=entry.strip().split(None,1)
                    if p: entries.append(callback(base,p[0],True)+(' '+p[1] if len(p)>1 else ''))
                tag[attr]=', '.join(entries)
        if tag.has_attr('style'): tag['style']=css_transform(tag['style'],lambda v,a:callback(base,v,a))
        if tag.name=='style' and tag.string is not None: tag.string.replace_with(css_transform(str(tag.string),lambda v,a:callback(base,v,a)))
    if not soup.head:
        head=soup.new_tag('head')
        if soup.html: soup.html.insert(0,head)
        else: soup.insert(0,head)
    if soup.head:
        meta=soup.new_tag('meta',charset='utf-8'); soup.head.insert(0,meta)
        if not scripts:
            meta=soup.new_tag('meta',attrs={'http-equiv':'Content-Security-Policy','content':"default-src 'none'; script-src 'none'; form-action 'none'; object-src 'none'; connect-src 'none'; img-src file: data: 'self'; style-src file: 'self' 'unsafe-inline'; font-src file: data: 'self'; media-src file: data: 'self'"}); soup.head.insert(1,meta)
    return str(soup).encode('utf-8')

class Crawler:
    def __init__(self,j,s,events):
        self.j=j; self.s=dict(s); self.events=events; self.cancel=threading.Event(); self.thread=threading.Thread(target=self.run,daemon=True); self.robots={}; self.last={}; self.speed=0; self.session=None; self.m=None
    def start(self): self.thread.start()
    def stop(self): self.cancel.set()
    def emit(self,k,v): self.events.put((self.j['id'],k,v))
    def check(self):
        if self.cancel.is_set(): raise Stopped()
    def wait(self,n):
        if self.cancel.wait(max(0,n)): raise Stopped()
    def allowed(self,url): return scope(self.j['url'],url,self.s['subdomains'])
    def request(self,url,headers=None,robot=False):
        self.check();
        if not self.allowed(url): raise Skip('URL outside allowed domain')
        u=urlsplit(url); host=u.hostname; delay=float(self.s['delay'])
        if not robot:
            rp=self.robot(url)
            if not rp.can_fetch(AGENT,url): raise Skip('robots.txt disallows URL')
            delay=max(delay,rp.crawl_delay(AGENT) or 0,rp.crawl_delay('*') or 0)
        self.wait(self.last.get(host,0)+delay-time.monotonic()); self.last[host]=time.monotonic()
        r=self.session.get(url,headers=headers or {},stream=True,allow_redirects=False,timeout=(5,3))
        if r.status_code==429 or r.status_code>=500:
            retry=r.headers.get('Retry-After',''); status=r.status_code; r.close()
            try: seconds=float(retry)
            except ValueError:
                try: seconds=parsedate_to_datetime(retry).timestamp()-time.time()
                except Exception: seconds=0
            if seconds>0: self.last[host]=max(self.last[host],time.monotonic()+seconds)
            raise Transient(f'HTTP {status}',max(0,seconds))
        return r
    def robot(self,url):
        u=urlsplit(url); origin=urlunsplit((u.scheme,u.netloc,'','',''))
        if origin in self.robots: return self.robots[origin]
        rp=RobotFileParser(); current=origin+'/robots.txt'; rp.set_url(current)
        for _ in range(6):
            with self.request(current,robot=True) as r:
                if r.status_code in REDIRECT:
                    nxt=resolve(current,r.headers.get('Location',''))
                    if not nxt or not self.allowed(nxt): raise Skip('robots.txt redirected outside scope')
                    current=nxt; continue
                if r.status_code in (404,410): rp.parse([])
                elif r.status_code==200:
                    content=bytearray()
                    for block in r.iter_content(16384):
                        self.check(); content.extend(block)
                        if len(content)>512000: raise Skip('robots.txt too large')
                    rp.parse(content.decode('utf-8','replace').splitlines())
                else: raise Skip(f'robots.txt unavailable: HTTP {r.status_code}')
                self.robots[origin]=rp; return rp
        raise Skip('robots.txt redirect limit')
    def discover_sitemaps(self):
        """Best effort, bounded, same-scope XML sitemaps; no external entity expansion."""
        import xml.etree.ElementTree as ET
        import gzip, io
        seed=self.j['url']; u=urlsplit(seed); origin=urlunsplit((u.scheme,u.netloc,'','',''))
        try: rp=self.robot(seed)
        except (Skip,Transient,requests.RequestException) as e:
            self.emit('log','Sitemap discovery unavailable: '+redact(str(e))); return
        todo=list(rp.site_maps() or [])+[origin+'/sitemap.xml']; seen=set()
        while todo and len(seen)<50:
            self.check(); url=resolve(origin+'/',todo.pop(0))
            if not url or url in seen or not self.allowed(url): continue
            seen.add(url)
            try:
                with self.request(url) as r:
                    if r.status_code in REDIRECT:
                        nxt=resolve(url,r.headers.get('Location',''))
                        if nxt and self.allowed(nxt): todo.append(nxt)
                        continue
                    if r.status_code!=200: continue
                    data=bytearray()
                    for block in r.iter_content(65536):
                        self.check(); data.extend(block)
                        if len(data)>10*1024**2: raise Skip('Sitemap exceeds 10 MiB')
                if data[:2]==b'\x1f\x8b':
                    with gzip.GzipFile(fileobj=io.BytesIO(data)) as gz: data=gz.read(10*1024**2+1)
                    if len(data)>10*1024**2: raise Skip('Expanded sitemap exceeds 10 MiB')
                # Reject DTDs/entities rather than processing externally supplied declarations.
                xml=bytes(data).decode('utf-8-sig')
                if '<!DOCTYPE' in xml.upper() or '<!ENTITY' in xml.upper(): raise Skip('Sitemap DTD not supported')
                tree=ET.fromstring(xml); kind=tree.tag.rsplit('}',1)[-1]
                for node in tree:
                    self.check()
                    loc=next((x.text for x in node if x.tag.rsplit('}',1)[-1]=='loc'),None)
                    if not loc: continue
                    if kind=='sitemapindex':
                        if len(todo)<100: todo.append(loc)
                    elif kind=='urlset': self.discover(url,loc,False,1)
            except (Skip,Transient,requests.RequestException,ET.ParseError,OSError,UnicodeError) as e: self.emit('log','Sitemap skipped: '+redact(str(e)))
    def discover(self,base,raw,asset,depth):
        self.check()
        url=resolve(base,raw)
        if not url or not self.allowed(url): return raw
        if not asset and (depth>self.s['max_depth'] or (urlsplit(url).query and not self.s['query_links'] and url!=self.j['url'])): return raw
        if self.s['exclude'] and re.search(self.s['exclude'],url): return raw
        if self.s['include'] and not asset and not re.search(self.s['include'],url): return raw
        if not self.m.get(url) and not self.m.enqueue(url,depth,int(asset),self.s['max_urls']):
            if not getattr(self,'limit_hit',False):
                self.limit_hit=True; self.emit('log','Maximum URL count reached; some links were not queued. Increase limit and revise.')
                with self.m.db: self.m.db.execute("INSERT OR REPLACE INTO meta VALUES('limit_hit',?)",(str(self.s['max_urls']),))
        return raw
    def inspect(self,row):
        mime=row['mime']; raw=self.m.raw(row['url']); base=row['url']; depth=row['depth']
        if mime in HTML:
            html_transform(raw.read_bytes(),row['encoding'],base,lambda b,v,a:self.discover(b,v,a,depth+(not a)),self.s['scripts'])
        elif mime=='text/css':
            css_transform(raw.read_bytes().decode(row['encoding'] or 'utf-8','replace'),lambda v,a:self.discover(base,v,a,depth))
    def fetch(self,row):
        url=row['url'];
        if not self.allowed(url): raise Skip('URL outside allowed domain')
        if url!=self.j['url'] and (self.s['exclude'] and re.search(self.s['exclude'],url) or not row['asset'] and (row['depth']>self.s['max_depth'] or urlsplit(url).query and not self.s['query_links'] or self.s['include'] and not re.search(self.s['include'],url))): raise Skip('Excluded by current crawl settings')
        part=self.m.partial(url); meta=part.with_suffix('.json'); raw=self.m.raw(url); part.parent.mkdir(parents=True,exist_ok=True)
        headers={}; n=0; old={}
        try: old=json.loads(meta.read_text()); n=part.stat().st_size
        except (OSError,ValueError): pass
        if n and old.get('validator') and old.get('url')==url:
            headers={'Range':f'bytes={n}-','If-Range':old['validator'][1]}
        elif raw.is_file() and row['path']:
            n=0
            if row['etag']: headers['If-None-Match']=row['etag']
            if row['modified']: headers['If-Modified-Since']=row['modified']
        else: n=0
        with self.request(url,headers) as r:
            if r.status_code in REDIRECT:
                nxt=resolve(url,r.headers.get('Location',''))
                if not nxt or not self.allowed(nxt): raise Skip('Redirect outside allowed domain')
                if nxt==url: raise Skip('Redirect loop')
                self.m.enqueue(nxt,row['depth'],row['asset'],self.s['max_urls']); self.m.update(url,state='redirect',alias=nxt,error=''); return
            if r.status_code==304 and raw.is_file():
                self.inspect(row); self.m.update(url,state='done',error=''); return
            if r.status_code==416 and n:
                part.unlink(missing_ok=True); meta.unlink(missing_ok=True); raise Transient('Range no longer valid; restarting resource')
            if r.status_code not in (200,206):
                self.m.update(url,state='failed',error=f'HTTP {r.status_code}'); self.emit('log',f'HTTP {r.status_code}'); return
            mime=r.headers.get('Content-Type',old.get('content_type','application/octet-stream') if r.status_code==206 else 'application/octet-stream').split(';')[0].strip().lower(); v=validator(r.headers); expected=-1
            if r.headers.get('Content-Encoding','identity').lower() not in ('','identity'):
                if r.status_code==206: part.unlink(missing_ok=True); meta.unlink(missing_ok=True); raise Transient('Encoded byte range; restarting')
                v=('', '')
            if r.status_code==206:
                match=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',r.headers.get('Content-Range',''))
                if not n or not match or int(match[1])!=n or int(match[2])!=int(match[3])-1 or list(v)!=old.get('validator'):
                    part.unlink(missing_ok=True); meta.unlink(missing_ok=True); raise Transient('Invalid byte range; restarting')
                expected=int(match[3])
            else:
                n=0
                if r.headers.get('Content-Encoding','identity').lower() in ('','identity'):
                    try: expected=int(r.headers.get('Content-Length','-1'))
                    except ValueError: pass
            limit=self.s['max_mib']*1024**2
            if mime in HTML or mime=='text/css': limit=min(limit,32*1024**2)
            if expected>limit: raise Skip('Resource exceeds size limit')
            # Truncate before recording metadata, so a crash cannot pair old bytes with a new validator.
            with part.open('ab' if n else 'wb',buffering=0) as f:
                atomic(meta,json.dumps({'url':url,'validator':list(v) if v[0] else None,'content_type':r.headers.get('Content-Type',mime),'expected':expected}).encode()); start=time.monotonic(); received=n; last=0; checkpoint=start; rate=rate_bytes(self.s['rate'])
                try:
                    for block in r.iter_content(65536):
                        self.check()
                        if received+len(block)>limit: raise Skip('Resource exceeds size limit')
                        f.write(block); received+=len(block)
                        now=time.monotonic()
                        if now-checkpoint>=2:
                            os.fsync(f.fileno()); checkpoint=now
                        if rate: self.wait((received-n)/rate-(time.monotonic()-start))
                        if now-last>.35:
                            self.speed=(received-n)/max(.001,now-start); self.report(); last=now
                finally:
                    f.flush(); os.fsync(f.fileno())
            if expected>=0 and received!=expected: raise Transient('Incomplete response')
            path=self.m.path_for(url,mime); raw.parent.mkdir(parents=True,exist_ok=True)
            # Preserve the last successful snapshot until the replacement is fully received.
            self.check()
            self.m.update(url,rendered_version='',raw_version=str(time.time_ns()))
            os.replace(part,raw); meta.unlink(missing_ok=True)
            encoding=r.encoding or ('utf-8' if mime=='text/css' else '')
            if mime in HTML and 'charset=' not in r.headers.get('Content-Type','').lower(): encoding=''
            self.m.update(url,path=path,mime=mime,etag=r.headers.get('ETag',''),modified=r.headers.get('Last-Modified',''),encoding=encoding,alias='',size=received,state='pending',error='')
            self.inspect(self.m.get(url)); self.m.update(url,state='done')
    def report(self):
        total,done,failed,received=self.m.counts(); self.emit('progress',(done,total,failed,received,self.speed))
    def copy_output(self,source,target):
        target.parent.mkdir(parents=True,exist_ok=True)
        fd,name=tempfile.mkstemp(prefix='.vq-tmp-',dir=target.parent); temp=Path(name)
        try:
            with os.fdopen(fd,'wb') as out,source.open('rb') as stream:
                while True:
                    self.check(); block=stream.read(1024*1024)
                    if not block: break
                    out.write(block)
                out.flush(); os.fsync(out.fileno())
            self.check(); os.replace(temp,target)
        finally: temp.unlink(missing_ok=True)

    def render(self):
        # Rebuild from unmodified originals, never from already rewritten HTML.
        mapping=self.m.db.execute("SELECT value FROM meta WHERE key='mapping_version'").fetchone()
        context=f'links-v1:{mapping[0] if mapping else 0}:{bool(self.s["scripts"])}'
        for row in self.m.db.execute("SELECT * FROM resources WHERE path!=''").fetchall():
            self.check()
            source=self.m.raw(row['url']); path=row['path']; target=safe_path(self.m.root,path)
            if not source.is_file(): continue
            version=row['raw_version']
            if not version:
                # Legacy archives get a durable fingerprint once, without
                # trusting timestamps or loading large files into memory.
                fingerprint=hashlib.sha256()
                with source.open('rb') as stream:
                    while True:
                        self.check(); block=stream.read(1024*1024)
                        if not block: break
                        fingerprint.update(block)
                version=fingerprint.hexdigest()
                self.m.update(row['url'],raw_version=version)
            policy=context if row['mime'] in HTML or row['mime']=='text/css' else 'binary-v1'
            if row['rendered_version']==version and row['render_context']==policy and target.is_file():
                continue
            def rewrite(base,raw,asset):
                self.check()
                if raw.strip().startswith('#'): return raw
                url=resolve(base,raw)
                if not url: return raw
                fragment=urlsplit(urljoin(base,raw)).fragment
                local=self.m.local(url)
                if local: result=quote(posixpath.relpath(local,posixpath.dirname(path) or '.'),safe='/~')
                else: result=url
                return result+('#'+fragment if fragment else '')
            if row['mime'] in HTML:
                data=html_transform(source.read_bytes(),row['encoding'],row['url'],rewrite,self.s['scripts'])
                atomic(target,data,self.check)
            elif row['mime']=='text/css':
                data=css_transform(source.read_bytes().decode(row['encoding'] or 'utf-8','replace'),lambda v,a:rewrite(row['url'],v,a)).encode()
                atomic(target,data,self.check)
            else:
                self.copy_output(source,target)
            self.m.update(row['url'],rendered_version=version,render_context=policy)
        self.check()
        entry=self.m.local(self.j['url'])
        if entry: atomic(self.m.private/'entry.txt',entry.encode(),self.check)
    def run(self):
        error=''; stopped=False
        try:
            self.m=Manifest(Path(self.j['output']),self.j['url']); self.session=make_session(self.s); self.session.headers['User-Agent']=AGENT+'/1.0'
            self.m.enqueue(self.j['url'],0,0,self.s['max_urls'])
            rev=str(self.j['revision']); old=self.m.db.execute("SELECT value FROM meta WHERE key='revision'").fetchone()
            finished=self.m.db.execute("SELECT value FROM meta WHERE key='crawl_complete_revision'").fetchone()
            rendering_only=bool(old and old[0]==rev and finished and finished[0]==rev)
            with self.m.db:
                if not old or old[0]!=rev:
                    self.m.db.execute("UPDATE resources SET state='pending' WHERE state!='pending'"); self.m.db.execute("INSERT OR REPLACE INTO meta VALUES('revision',?)",(rev,)); self.m.db.execute("DELETE FROM meta WHERE key='limit_hit'")
                elif not rendering_only: self.m.db.execute("UPDATE resources SET state='pending' WHERE state='failed'")
            sm=self.m.db.execute("SELECT value FROM meta WHERE key='sitemap_revision'").fetchone()
            sitemap_pending=not rendering_only and self.s.get('sitemaps') and (not sm or sm[0]!=rev)
            # Re-discover links from saved resources if settings or limits were changed.
            for row in ([] if rendering_only else self.m.db.execute("SELECT * FROM resources WHERE state='done' AND path!=''").fetchall()):
                self.check(); self.inspect(row)
            while True:
                self.check(); row=None if rendering_only else self.m.db.execute("SELECT * FROM resources WHERE state='pending' ORDER BY depth,asset DESC,rowid LIMIT 1").fetchone()
                if not row:
                    if sitemap_pending:
                        self.discover_sitemaps(); sitemap_pending=False
                        with self.m.db: self.m.db.execute("INSERT OR REPLACE INTO meta VALUES('sitemap_revision',?)",(rev,))
                        continue
                    break
                url=row['url']; self.m.update(url,state='fetching'); self.emit('log','Checking '+urlsplit(url).path[:400])
                for attempt in range(self.s['retries']+1):
                    try: self.fetch(row); break
                    except Skip as e: self.m.update(url,state='skipped',error=str(e)); self.emit('log','Skipped: '+str(e)); break
                    except (requests.RequestException,Transient) as e:
                        msg=redact(str(e)); self.emit('log',msg)
                        if attempt==self.s['retries']:
                            self.m.update(url,state='failed',error=msg); break
                        self.wait(max(2**attempt,getattr(e,'delay',0)))
                self.report()
            self.check()
            with self.m.db:
                self.m.db.execute("INSERT OR REPLACE INTO meta VALUES('crawl_complete_revision',?)",(rev,))
            self.emit('phase','Finalizing'); self.emit('log','Finalizing offline files; progress is saved per resource.')
            self.render()
            with self.m.db: self.m.db.execute("DELETE FROM meta WHERE key='crawl_complete_revision'")
        except Stopped: stopped=True
        except Exception as e: error=redact(str(e))
        finally:
            if self.m:
                try:
                    with self.m.db: self.m.db.execute("UPDATE resources SET state='pending' WHERE state='fetching'")
                    self.speed=0; self.report()
                    if not stopped and not error and not self.m.local(self.j['url']): error='Start page unavailable; inspect the crawl log.'
                    elif not stopped and not error and (getattr(self,'limit_hit',False) or self.m.db.execute("SELECT 1 FROM meta WHERE key='limit_hit'").fetchone()): error='URL limit reached; increase limit and revise to discover more.'
                except Exception as e: error=redact(str(e))
                finally: self.m.close()
            if self.session: self.session.close()
            self.emit('done',(stopped or self.cancel.is_set(),error))

class WebEngine(Engine):
    def __init__(self,store,worker_factory=Crawler): super().__init__(store,worker_factory)
    def resume(self,ids):
        for i in ids:
            j=self.store.get(i)
            if j and i not in self.workers and j['state'] in ('Queued','Paused','Failed','Retry wait','Completed with errors'):
                self.store.update(i,state='Queued',error='',due=0,attempts=0)
        self.hold_schedule(False); self.running=True
    def revise(self,ids):
        for i in ids:
            j=self.store.get(i)
            if j and i not in self.workers:
                self.store.update(i,revision=time.time_ns(),state='Queued',pct=-1,error='',due=0)
        self.hold_schedule(False); self.running=True
    def tick(self):
        allowed=self.schedule_gate()
        for i,k,v in self.event_batch():
            if i not in self.workers: continue
            j=self.store.get(i)
            if k=='log': self.log(i,v)
            elif k=='phase' and j['state']!='Pausing' and i not in self.schedule_stops:
                self.store.update(i,state='Finalizing',speed=0)
            elif k=='progress':
                done,total,failed,received,speed=v; self.store.update(i,done=done,total=total,failed=failed,received=received,speed=speed,pct=min(99.9,100*done/total) if total else -1)
            elif k=='done':
                self.workers.pop(i); auto=self.scheduled_done(i); canceled,error=v
                if auto: state='Queued'
                elif canceled: state='Paused'
                elif error: state='Failed'
                else: state='Completed with errors' if j['failed'] else 'Completed'
                self.store.update(i,state=state,error=error,speed=0,**({'pct':100} if state.startswith('Completed') else {}))
        if not self.running or not allowed: return
        slots=int(self.settings['parallel'])-len(self.workers)
        for j in self.store.rows():
            if slots<=0: break
            if j['id'] in self.workers or j['state']!='Queued': continue
            # Avoid concurrent projects against the same host, honoring per-host politeness.
            if any(urlsplit(w.j['url']).hostname==urlsplit(j['url']).hostname for w in self.workers.values()): continue
            i=j['id']; self.store.update(i,state='Downloading',error='',attempts=j['attempts']+1)
            w=self.worker_factory(j,self.settings,self.events); self.workers[i]=w
            try: w.start(); slots-=1
            except Exception as e: self.workers.pop(i); self.store.update(i,state='Failed',error=str(e))
