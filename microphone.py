"""Native sample-rate recording, visible input meter, endpointing and bilingual STT.
Manual stop retains the whole clip; no hidden background hotkey/queue race.
"""
from __future__ import annotations
import math
import threading
import time
import numpy as np

class Microphone:
    def __init__(self,cfg,emit):
        self.cfg,self.emit=cfg,emit
        self.finish=threading.Event()
        self.cancel=threading.Event()
        self.lock=threading.Lock()
        self.model=None
        self.active=False
        self.phase="idle"
    @staticmethod
    def devices():
        import sounddevice as sd
        return [(i,d["name"]) for i,d in enumerate(sd.query_devices()) if d["max_input_channels"]>0]
    @staticmethod
    def resample(data,rate):
        if rate==16000:
            return data.astype(np.float32,copy=False)
        n=max(1,round(len(data)*16000/rate))
        return np.interp(np.arange(n)*rate/16000,np.arange(len(data)),data).astype(np.float32)
    def request_finish(self):
        self.finish.set()
    def stop(self):
        self.cancel.set()
        self.finish.set()
    def record(self,device,language,provider,test=False):
        import sounddevice as sd
        with self.lock:
            if self.active:
                raise RuntimeError("Microphone is already in use")
            self.active=True
            self.cancel.clear();self.finish.clear()
        self.phase="recording"
        chunks=[]
        try:
            native=sd.query_devices(device,"input")
            rate=int(native["default_samplerate"])
            block=max(1,int(rate*.03))
            levels=[]
            noise=[]
            threshold=None
            talking=False
            silence=0
            voiced=0
            start=time.monotonic()
            self.emit("status","Testing microphone — speak normally" if test else "Opening microphone…")
            with sd.InputStream(device=device, samplerate=rate, channels=1,dtype="float32",blocksize=block) as stream:
                while not self.finish.is_set() and not self.cancel.is_set():
                    data,overflow=stream.read(block)
                    frame=data[:,0].copy()
                    rms=float(np.sqrt(np.mean(frame*frame))) if len(frame) else 0.
                    peak=float(np.max(np.abs(frame))) if len(frame) else 0.
                    levels.append(rms)
                    self.emit("meter",min(100,max(0,round((20*math.log10(max(rms,1e-6))+60)*100/60))))
                    if not test:
                        chunks.append(frame)
                    elapsed=time.monotonic()-start
                    if threshold is None:
                        noise.append(rms)
                        if len(noise)>=10:
                            baseline=float(np.median(noise))
                            threshold=min(.035,max(.0015,baseline*2.1+.001))
                            self.emit("status","Speak now — recording" if not test else "Microphone test — speak now")
                    else:
                        if rms>=threshold:
                            voiced+=1
                            if voiced>=3:
                                talking=True
                            silence=0
                        else:
                            voiced=0
                            if talking:silence+=1
                    if test and elapsed>=5:
                        break
                    if not test and ((talking and silence>=33) or elapsed>=14 or (not talking and elapsed>=9)):
                        break
            self.emit("meter",0)
            if self.cancel.is_set():
                return None
            max_rms=max(levels,default=0.)
            if test:
                return f"Input: {native['name']} | Peak RMS: {max_rms:.4f} | "+("Signal detected." if max_rms>.0015 else "Very little signal — select a different microphone or check Windows permissions.")
            if not chunks or sum(len(x) for x in chunks)<rate*.2 or max_rms<.0007:
                return ""
            audio=self.resample(np.concatenate(chunks),rate)
            if self.cancel.is_set():
                return None
            self.phase="recognizing"
            self.emit("status","Recognizing speech…")
            if provider=="Google speech (online)":
                return self._google(audio,language)
            return self._whisper(audio,language)
        finally:
            with self.lock:
                self.active=False
            self.phase="idle"
            self.emit("meter",0)
    def _whisper(self,audio,language):
        from faster_whisper import WhisperModel
        if self.model is None:
            self.emit("status","Loading Whisper — first run may download the local model")
            self.model=WhisperModel(self.cfg.stt_model,device="cpu",compute_type="int8",
                                    cpu_threads=self.cfg.stt_threads,num_workers=1)
        if self.cancel.is_set():
            return None
        # Modest gain for quiet mics; avoid amplifying clearly silent recordings.
        peak=float(np.max(np.abs(audio)))
        gain=min(3.,.8/max(peak,.01))
        audio=np.clip(audio*gain,-1,1)
        lang={"English":"en","Urdu":"ur","Auto / mixed":None}[language]
        opts=dict(language=lang,task="transcribe",beam_size=2,best_of=1,
                  vad_filter=False,condition_on_previous_text=False,
                  hotwords="Jarvis Chrome YouTube Instagram VS Code Google GitHub open kholo karo")
        segments,info=self.model.transcribe(audio,**opts)
        text=" ".join(p.text.strip() for p in segments).strip()
        if self.cancel.is_set():
            return None
        if lang is None and getattr(info,"language","")=="hi" and any("\u0900"<=c<="\u097f" for c in text):
            opts["language"]="ur"
            segments,_=self.model.transcribe(audio,**opts)
            alternative=" ".join(p.text.strip() for p in segments).strip()
            if alternative:text=alternative
        return None if self.cancel.is_set() else text
    def _google(self,audio,language):
        import speech_recognition as sr
        pcm=np.clip(audio*32767,-32768,32767).astype("<i2").tobytes()
        clip=sr.AudioData(pcm,16000,2)
        recognizer=sr.Recognizer()
        recognizer.operation_timeout=10
        regions=["ur-PK"] if language=="Urdu" else ["en-US"] if language=="English" else ["ur-PK","en-US"]
        for region in regions:
            if self.cancel.is_set():return None
            try:return recognizer.recognize_google(clip,language=region)
            except sr.UnknownValueError:continue
        return ""
