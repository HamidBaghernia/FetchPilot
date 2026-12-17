"""Small periodic UI checkpoints; applied download settings stay in SQLite."""
import json
import os
from pathlib import Path
import re
import tempfile


class SessionState:
    def __init__(self, app):
        self.app=app; self.path=app.folder/'session_state.json'; self.last=None

    def snapshot(self):
        app=self.app; panes={}
        for key,pane in (('video',app),('file',app.files),('website',app.websites)):
            drafts={k:v.get() for k,v in pane.vars.items()
                    if v.get()!=str(pane.engine.settings.get(k,''))}
            flags=pane.flags if key=='website' else {'auto_start':pane.auto}
            drafts.update({k:v.get() for k,v in flags.items() if v.get()!=pane.engine.settings.get(k)})
            panes[key]={'urls':pane.paste.get('1.0','end-1c'),'drafts':drafts,
                        'filter':pane.filter.get(),'search':pane.search.get()}
        schedules=[]
        for panel in app.schedule_panels:
            s=panel.engine.settings
            current={'enabled':panel.enabled.get(),'start':panel.start.get(),'end':panel.end.get(),
                     'days':[v.get() for v in panel.days]}
            baseline={'enabled':s['schedule_enabled'],'start':s['schedule_start'],'end':s['schedule_end'],
                      'days':[str(i) in s['schedule_days'].split(',') for i in range(7)]}
            schedules.append(current if current!=baseline else None)
        geometry=app.root.geometry() if app.root.state()=='normal' else getattr(self,'geometry',None)
        if geometry: self.geometry=geometry
        return {'version':1,'panes':panes,'schedules':schedules,'geometry':geometry,
                'selected_tab':app.tabs.tab_ids.get(app.tabs.select())}

    def save(self):
        value=self.snapshot()
        if value==self.last: return
        temporary=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=self.path.parent,
                    prefix='session-',suffix='.tmp',delete=False) as stream:
                temporary=Path(stream.name); json.dump(value,stream,ensure_ascii=False)
                stream.flush(); os.fsync(stream.fileno())
            os.replace(temporary,self.path); self.last=value
        finally:
            if temporary: temporary.unlink(missing_ok=True)

    def restore(self):
        try: saved=json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError,ValueError): return
        if not isinstance(saved,dict) or saved.get('version')!=1: return
        app=self.app
        panes=saved.get('panes',{})
        if isinstance(panes,dict):
            for key,pane in (('video',app),('file',app.files),('website',app.websites)):
                data=panes.get(key,{})
                if not isinstance(data,dict): continue
                urls=data.get('urls')
                if isinstance(urls,str): pane.paste.insert('1.0',urls)
                drafts=data.get('drafts',{})
                if isinstance(drafts,dict):
                    for name,value in drafts.items():
                        if name in pane.vars and isinstance(value,str): pane.vars[name].set(value)
                        flags=pane.flags if key=='website' else {'auto_start':pane.auto}
                        if name in flags and type(value) is bool: flags[name].set(value)
                for name in ('filter','search'):
                    if isinstance(data.get(name),str): getattr(pane,name).set(data[name])
        schedules=saved.get('schedules',[])
        if isinstance(schedules,list):
            for panel,draft in zip(app.schedule_panels,schedules):
                if not isinstance(draft,dict): continue
                for name in ('start','end'):
                    if isinstance(draft.get(name),str): getattr(panel,name).set(draft[name])
                if type(draft.get('enabled')) is bool: panel.enabled.set(draft['enabled'])
                days=draft.get('days')
                if isinstance(days,list) and len(days)==7 and all(type(v) is bool for v in days):
                    for var,value in zip(panel.days,days): var.set(value)
        geometry=saved.get('geometry')
        if isinstance(geometry,str) and re.fullmatch(r'\d{2,4}x\d{2,4}[+-]\d{1,5}[+-]\d{1,5}',geometry):
            app.root.geometry(geometry); self.geometry=geometry
        selected=saved.get('selected_tab')
        for widget,key in app.tabs.tab_ids.items():
            if key==selected: app.tabs.select(widget); break
