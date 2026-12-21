"""Native Windows desktop companion for the real OpenJarvis local inference stack."""
from __future__ import annotations
import argparse
from datetime import datetime
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import time

from config import Config
from safety import Safety, safe_text, Cancelled
from memory import Memory
from tools_os import OSTools
from voice_io import Speech
from local_skills import execute, clean_text
from microphone import Microphone
from engine import LocalEngine, DEFAULT_MODEL

BG="#101821"; PANEL="#182532"; TEXT="#e4ecf4"; SUB="#9aafbf"
ACCENT="#43c8ae"; BLUE="#6f9dff"; ORANGE="#f5ba6b"; RED="#ea7981"

class Desktop:
    def __init__(self,root):
        self.root=root
        self.events=queue.Queue()
        self.cfg=Config();self.cfg.prepare()
        self.safety=Safety(self.cfg,lambda msg:self.emit("approval",msg))
        self.memory=Memory(self.cfg)
        self.tools=OSTools(self.cfg,self.safety,self.memory)
        self.speech=Speech(self.cfg,self.safety)
        self.mic=Microphone(self.cfg,self.emit)
        self.engine=LocalEngine(self.cfg,self.tools,self.safety,self.memory,self.emit)
        self.log=logging.getLogger("jarvis")
        self.log.setLevel(logging.INFO)
        handler=RotatingFileHandler(self.cfg.data_dir/"jarvis-desktop.log",maxBytes=1_000_000,backupCount=2,encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        self.log.addHandler(handler)
        self.task_active=False
        self.record_active=False
        self.closed=False
        self.hotkeys=[]
        self.last_reminder_check=0.
        self.device_map={"Windows default":None}
        self._build()
        self.refresh_devices()
        self._hotkeys()
        self._append("Jarvis","Ready. Type a command, or click Listen. Try “Chrome kholo aur us mein YouTube open karo” — this works even without a model.")
        self.root.after(60,self._poll)
    def emit(self,kind,value):
        self.events.put((kind,value))
    def _label(self,parent,text,**kwargs):
        return tk.Label(parent,text=text,bg=kwargs.pop("bg",PANEL),fg=kwargs.pop("fg",TEXT),
                        font=kwargs.pop("font",("Segoe UI",10)),**kwargs)
    def _button(self,parent,text,command,primary=False,danger=False):
        bg=RED if danger else ACCENT if primary else "#263849"
        fg="#101821" if primary or danger else TEXT
        return tk.Button(parent,text=text,command=command,bg=bg,fg=fg,activebackground="#52717d",
                         activeforeground=TEXT,relief="flat",font=("Segoe UI",10,"bold"),padx=12,pady=8,cursor="hand2")
    def _build(self):
        r=self.root;r.title("Jarvis Local Desktop");r.configure(bg=BG);r.geometry("1120x700");r.minsize(900,680)
        r.protocol("WM_DELETE_WINDOW",self.close)
        style=ttk.Style(r);style.theme_use("clam")
        style.configure("TCombobox",fieldbackground="#223444",background="#263849",foreground=TEXT,arrowcolor=TEXT)
        style.map("TCombobox",fieldbackground=[("readonly","#223444")],foreground=[("readonly",TEXT)])
        style.configure("Horizontal.TProgressbar",troughcolor="#263849",background=ACCENT,bordercolor=PANEL,lightcolor=ACCENT,darkcolor=ACCENT)
        header=tk.Frame(r,bg=BG);header.pack(fill="x",padx=24,pady=(18,12))
        self._label(header,"JARVIS",bg=BG,font=("Segoe UI",26,"bold"),fg=TEXT).pack(side="left")
        self._label(header,"  Personal assistant",bg=BG,fg=SUB,font=("Segoe UI",13)).pack(side="left",pady=10)
        self.status=tk.StringVar(value="Ready")
        self._label(header,"●",bg=BG,fg=ACCENT,font=("Segoe UI",16)).pack(side="right")
        tk.Label(header,textvariable=self.status,bg=BG,fg=SUB,font=("Segoe UI",10),wraplength=450,justify="right").pack(side="right",padx=8)
        body=tk.Frame(r,bg=BG);body.pack(fill="both",expand=True,padx=24,pady=(0,20))
        sidebar=tk.Frame(body,bg=PANEL,width=295);sidebar.pack(side="left",fill="y",padx=(0,16));sidebar.pack_propagate(False)
        right=tk.Frame(body,bg=BG);right.pack(side="left",fill="both",expand=True)
        self._label(sidebar,"MICROPHONE",fg=SUB,font=("Segoe UI",10,"bold")).pack(anchor="w",padx=16,pady=(18,7))
        self.device=tk.StringVar(value="Windows default")
        self.devices_combo=ttk.Combobox(sidebar,textvariable=self.device,state="readonly",width=25)
        self.devices_combo.pack(fill="x",padx=16,pady=4)
        self._button(sidebar,"Refresh devices",self.refresh_devices).pack(fill="x",padx=16,pady=4)
        self.level=tk.IntVar(value=0)
        ttk.Progressbar(sidebar,variable=self.level,maximum=100).pack(fill="x",padx=16,pady=(12,4))
        self._label(sidebar,"Live input level",fg=SUB).pack(anchor="w",padx=16)
        self.listen_btn=self._button(sidebar,"🎙  Listen",self.listen,primary=True)
        self.listen_btn.pack(fill="x",padx=16,pady=(12,5))
        self._button(sidebar,"Test microphone",lambda:self.listen(test=True)).pack(fill="x",padx=16,pady=4)
        self.continuous=tk.BooleanVar(value=False)
        self._check(sidebar,"Hands-free listening",self.continuous,self.continuous_changed)
        self.speak=tk.BooleanVar(value=True)
        self._check(sidebar,"Speak replies",self.speak,self.speech_toggle)
        self._label(sidebar,"LANGUAGE",fg=SUB,font=("Segoe UI",10,"bold")).pack(anchor="w",padx=16,pady=(14,5))
        self.language=tk.StringVar(value="Auto / mixed")
        ttk.Combobox(sidebar,textvariable=self.language,values=["Auto / mixed","English","Urdu"],state="readonly").pack(fill="x",padx=16,pady=4)
        self.provider=tk.StringVar(value="Whisper (local)")
        combo=ttk.Combobox(sidebar,textvariable=self.provider,values=["Whisper (local)","Google speech (online)"],state="readonly")
        combo.pack(fill="x",padx=16,pady=4);combo.bind("<<ComboboxSelected>>",self.provider_changed)
        self._label(sidebar,"AI ENGINE",fg=SUB,font=("Segoe UI",10,"bold")).pack(anchor="w",padx=16,pady=(14,5))
        self.mode=tk.StringVar(value="OpenJarvis local")
        combo=ttk.Combobox(sidebar,textvariable=self.mode,values=["OpenJarvis local","Ollama local","Gemini cloud"],state="readonly");combo.pack(fill="x",padx=16,pady=4)
        combo.bind("<<ComboboxSelected>>",self.mode_changed)
        self._label(sidebar,f"Local model: {DEFAULT_MODEL}",fg=SUB,wraplength=245,justify="left").pack(anchor="w",padx=16,pady=3)
        self._button(sidebar,"Check AI connection",self.check_engine).pack(fill="x",padx=16,pady=6)
        self._button(sidebar,"STOP  •  Pause/Break",self.stop,danger=True).pack(fill="x",padx=16,pady=(12,14))
        chatpanel=tk.Frame(right,bg=PANEL);chatpanel.pack(fill="both",expand=True)
        self._label(chatpanel,"Conversation",font=("Segoe UI",14,"bold")).pack(anchor="w",padx=15,pady=(12,4))
        self.chat=tk.Text(chatpanel,wrap="word",bg=PANEL,fg=TEXT,relief="flat",font=("Segoe UI",12),
                          padx=16,pady=10,state="disabled",cursor="arrow",highlightthickness=0)
        self.chat.pack(fill="both",expand=True)
        for tag,color,weight in (("Jarvis",ACCENT,"bold"),("You",BLUE,"bold"),("Review",ORANGE,"bold"),("Error",RED,"bold")):
            self.chat.tag_config(tag,foreground=color,font=("Segoe UI",11,weight))
        entryrow=tk.Frame(chatpanel,bg=PANEL);entryrow.pack(fill="x",padx=14,pady=14)
        self.entry=tk.Entry(entryrow,bg="#223444",fg=TEXT,insertbackground=TEXT,font=("Segoe UI",12),relief="flat")
        self.entry.pack(side="left",fill="x",expand=True,ipady=10,padx=(0,10));self.entry.bind("<Return>",lambda _:self.send())
        self._button(entryrow,"Send",self.send,primary=True).pack(side="right")
        logpanel=tk.Frame(right,bg=PANEL);logpanel.pack(fill="x",pady=(12,0))
        self._label(logpanel,"Activity",font=("Segoe UI",11,"bold")).pack(anchor="w",padx=12,pady=(8,2))
        self.activity=tk.Text(logpanel,height=4,wrap="word",bg=PANEL,fg=SUB,font=("Consolas",10),
                              state="disabled",borderwidth=0,padx=12,pady=5)
        self.activity.pack(fill="x")
        self.entry.focus_set()
    def _check(self,parent,text,var,command):
        tk.Checkbutton(parent,text=text,variable=var,command=command,bg=PANEL,fg=TEXT,
                       selectcolor="#263849",activebackground=PANEL,activeforeground=TEXT,
                       font=("Segoe UI",10),anchor="w").pack(fill="x",padx=14,pady=3)
    def _append(self,who,text):
        self.chat.configure(state="normal")
        self.chat.insert("end",who+"\n",who)
        self.chat.insert("end",str(text)+"\n\n")
        self.chat.configure(state="disabled");self.chat.see("end")
    def _activity(self,text):
        self.activity.configure(state="normal")
        self.activity.insert("end",datetime.now().strftime("%H:%M:%S")+"  "+str(text)+"\n")
        self.activity.configure(state="disabled");self.activity.see("end")
        self.log.info("activity=%s",str(text)[:200])
    def _hotkeys(self):
        try:
            import keyboard
            self.hotkeys.append(keyboard.add_hotkey(self.cfg.ptt_key,lambda:self.emit("hotkey",None),trigger_on_release=True))
            self.hotkeys.append(keyboard.add_hotkey(self.cfg.emergency_key,lambda:self.emit("stop",None),trigger_on_release=True))
        except Exception:
            self._activity("Global shortcuts unavailable; desktop buttons still work.")
    def refresh_devices(self):
        if self.record_active:return
        try:
            old=self.device.get()
            self.device_map={"Windows default":None}
            for index,name in self.mic.devices():
                self.device_map[f"{index}: {name}"]=index
            values=list(self.device_map)
            self.devices_combo.configure(values=values)
            self.device.set(old if old in values else values[0])
        except Exception as exc:
            self._append("Error","Could not list microphone inputs. "+str(exc)[:300])
    def provider_changed(self,_=None):
        if self.provider.get()=="Google speech (online)":
            if not messagebox.askyesno("Online speech","Recorded audio will be sent to Google's online speech service. Enable it?"):
                self.provider.set("Whisper (local)")
    def mode_changed(self,_=None):
        if self.mode.get()=="Gemini cloud":
            if not messagebox.askyesno("Cloud AI","Your prompts and approved tool results will be sent to Gemini; API quota and pricing apply. Enable it?"):
                self.mode.set("OpenJarvis local")
    def continuous_changed(self):
        if self.continuous.get():
            if not messagebox.askyesno("Hands-free mode","Listen without a wake word? Nearby speech may be interpreted as commands. You can stop using Pause/Break."):
                self.continuous.set(False);return
            self.listen()
    def speech_toggle(self):
        if self.speak.get() and not self.safety.cancel.is_set():self.speech.resume()
        else:self.speech.stop()
    def listen(self,test=False):
        if self.closed:return
        if self.record_active:
            if self.mic.phase=="recording":
                self.mic.request_finish();self.status.set("Finishing recording…")
            return
        if self.task_active:
            self.status.set("Please wait for the current task");return
        if self.speech.speaking.is_set() and not test:
            self.status.set("Waiting for speech to finish");return
        self.safety.reset()
        self.record_active=True
        self.listen_btn.configure(text="■  Finish recording")
        device=self.device_map.get(self.device.get())
        language=self.language.get();provider=self.provider.get()
        def work():
            try:
                result=self.mic.record(device,language,provider,test=test)
                self.emit("record_result",(result,test))
            except Exception as exc:
                self.emit("record_error",str(exc)[:500])
        threading.Thread(target=work,daemon=True).start()
    def send(self):
        text=self.entry.get().strip()
        if not text:return
        self.entry.delete(0,"end")
        if self.safety.handle_input(text):
            self._activity("Review response received");return
        self.submit(text,"typed")
    def submit(self,text,source):
        if self.closed:return
        if self.task_active:
            self.status.set("A task is running; stop it or wait.");return
        if self.record_active:
            self.status.set("Finish recording first.");return
        text=clean_text(text)
        if not text:
            self.status.set("Say a command, not only the wake word");return
        try:safe_text(text)
        except Exception as exc:self._append("Error",str(exc));return
        self.task_active=True;self.safety.reset()
        if self.speak.get():self.speech.resume()
        self._append("You",text)
        mode=self.mode.get()
        self.status.set("Working…")
        def work():
            try:
                if text.startswith("/shell "):
                    if source!="typed":raise PermissionError("Shell commands require typed input.")
                    _,shell,command=text.split(" ",2)
                    result=str(self.tools.shell(shell,command,explicit=True))
                else:
                    result=execute(text,self.tools,lambda v:self.emit("activity",v))
                    if result is None:
                        self.emit("activity","Using "+mode)
                        result=self.engine.ask(mode,text,lambda _:None)
                self.safety.check()
                self.memory.add_turn(text,result)
                self.emit("answer",(result,text))
            except Cancelled:
                self.emit("task_error","Task stopped.")
            except Exception as exc:
                msg=str(exc)[:450]
                try:safe_text(msg)
                except Exception:msg=type(exc).__name__
                if "Connection refused" in msg or "actively refused" in msg or "connect" in type(exc).__name__.lower():
                    msg="Local model engine is not reachable. Start Ollama or run the official OpenJarvis setup. Basic commands still work."
                self.emit("task_error",msg or type(exc).__name__)
        threading.Thread(target=work,daemon=True).start()
    def check_engine(self):
        if self.task_active or self.record_active:return
        self.task_active=True;mode=self.mode.get()
        self.status.set("Checking engine…")
        def work():
            try:self.emit("check_result",self.engine.check(mode))
            except Exception as exc:self.emit("check_result","Engine unavailable. "+str(exc)[:320])
        threading.Thread(target=work,daemon=True).start()
    def stop(self):
        self.continuous.set(False)
        self.mic.stop();self.safety.stop();self.speech.stop()
        self.status.set("Stopped")
        self._activity("Emergency stop requested; completed actions are not undone.")
    def _poll(self):
        if self.closed:return
        while True:
            try:kind,value=self.events.get_nowait()
            except queue.Empty:break
            if kind=="status":self.status.set(value)
            elif kind=="meter":self.level.set(value)
            elif kind=="activity":self._activity(value)
            elif kind=="approval":
                self._append("Review",value.replace("Jarvis terminal","message box below"));self.status.set("Waiting for your approval")
            elif kind=="hotkey":self.listen()
            elif kind=="stop":self.stop()
            elif kind=="record_error":
                self.record_active=False;self.listen_btn.configure(text="🎙  Listen")
                self.continuous.set(False);self.status.set("Microphone error");self._append("Error",value)
            elif kind=="record_result":
                self.record_active=False;self.listen_btn.configure(text="🎙  Listen")
                result,test=value
                if self.safety.cancel.is_set() or result is None:self.status.set("Stopped")
                elif test:self._append("Jarvis",result);self.status.set("Microphone test complete")
                elif result.strip():self.submit(result,"voice")
                else:self._append("Error","No speech recognized. Check the live meter, select another microphone, or try Urdu / English mode.");self.status.set("No speech recognized");self.continuous.set(False)
            elif kind=="answer":
                self.task_active=False
                if not self.safety.cancel.is_set():
                    answer,hint=value;self._append("Jarvis",answer);self.status.set("Ready")
                    if self.speak.get():self.speech.say(answer,hint)
            elif kind=="task_error":
                self.task_active=False;self._append("Error",value);self.status.set("Ready");self.continuous.set(False)
            elif kind=="check_result":
                self.task_active=False;self._append("Jarvis",value);self.status.set("Ready")
        if not self.task_active and not self.record_active and not self.safety.cancel.is_set() and time.monotonic()-self.last_reminder_check>1:
            self.last_reminder_check=time.monotonic()
            try:
                for item in self.memory.due():
                    msg="Reminder: "+item["text"]
                    self._append("Jarvis",msg)
                    if self.speak.get():self.speech.say(msg)
            except Exception as exc:
                self._activity("Reminder check failed: "+type(exc).__name__)
        if self.continuous.get() and not self.task_active and not self.record_active and not self.safety.cancel.is_set() and not self.speech.speaking.is_set():
            self.listen()
        self.root.after(60,self._poll)
    def close(self):
        if self.closed:return
        self.closed=True
        self.stop()
        try:
            import keyboard
            for h in self.hotkeys:keyboard.remove_hotkey(h)
        except Exception:pass
        self.speech.close()
        if self.engine.proc and self.engine.proc.poll() is None:
            try:self.engine.proc.terminate()
            except OSError:pass
        if not self.task_active:
            self.engine.close()
        self.root.destroy()

def main():
    root=tk.Tk()
    Desktop(root)
    root.mainloop()
if __name__=="__main__":
    main()
