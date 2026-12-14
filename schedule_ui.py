import tkinter as tk
from tkinter import ttk, messagebox
import schedule as weekly

class SchedulePanel:
    def __init__(self,parent,engine,title):
        self.engine=engine; s=engine.settings
        self.frame=ttk.LabelFrame(parent,text=title,padding=9)
        self.enabled=tk.BooleanVar(value=s['schedule_enabled']); self.start=tk.StringVar(value=s['schedule_start']); self.end=tk.StringVar(value=s['schedule_end'])
        selected={int(x) for x in s['schedule_days'].split(',') if x}
        self.days=[tk.BooleanVar(value=i in selected) for i in range(7)]
        self.status=tk.StringVar()
        ttk.Checkbutton(self.frame,text='Enable weekly schedule',variable=self.enabled).grid(row=0,column=0,sticky='w')
        times=ttk.Frame(self.frame); times.grid(row=0,column=1,sticky='w',padx=(16,0))
        ttk.Label(times,text='Start (24h):').pack(side='left'); ttk.Entry(times,textvariable=self.start,width=7).pack(side='left',padx=(5,18))
        ttk.Label(times,text='End (24h):').pack(side='left'); ttk.Entry(times,textvariable=self.end,width=7).pack(side='left',padx=5)
        weekdays=ttk.Frame(self.frame); weekdays.grid(row=1,column=0,columnspan=2,sticky='w',pady=(7,5))
        for i,day in enumerate(weekly.DAYS): ttk.Checkbutton(weekdays,text=day[:3],variable=self.days[i]).pack(side='left',padx=(0,9))
        ttk.Button(self.frame,text='Save schedule',style='Primary.TButton',command=self.save).grid(row=2,column=0,sticky='w')
        ttk.Label(self.frame,textvariable=self.status,style='Muted.TLabel').grid(row=2,column=1,sticky='w',padx=12)
        self.refresh()
    def save(self):
        changes=dict(schedule_enabled=self.enabled.get(),schedule_start=self.start.get().strip(),schedule_end=self.end.get().strip(),schedule_days=','.join(str(i) for i,v in enumerate(self.days) if v.get()))
        try: self.engine.configure_schedule(changes)
        except Exception as e: messagebox.showerror('Schedule',str(e),parent=self.frame); return
        self.refresh()
    def refresh(self): self.status.set(self.engine.schedule_status())
