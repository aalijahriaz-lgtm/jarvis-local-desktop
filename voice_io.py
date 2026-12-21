"""Local multilingual Whisper + lightweight VAD, and cancellable sentence TTS."""
from __future__ import annotations
import asyncio
from collections import deque
import logging
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time

from fast_router import roman_urdu, urdu_script, wake_match
from safety import sensitive_text

log = logging.getLogger("jarvis")
SAMPLE_RATE = 16000
BLOCK = 480  # 30 ms


class Speech:
    def __init__(self, cfg, safety):
        self.cfg, self.safety = cfg, safety
        self.queue = queue.Queue(maxsize=40)
        self.speaking = threading.Event()
        self.stop_event = threading.Event()
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._worker, daemon=True, name="tts")
        self.thread.start()

    def say(self, text, language_hint=""):
        if self.cfg.tts_mode == "off" or self.stop_event.is_set() or self.safety.cancel.is_set() or self.closed.is_set():
            return
        text = text.strip()
        if not text or sensitive_text(text):
            return
        voice = self.cfg.voice_ur if (urdu_script(text) or roman_urdu(text) or
                    (not re.search(r"[A-Za-z]", text) and urdu_script(language_hint))) else self.cfg.voice_en
        self.speaking.set()
        try:
            self.queue.put_nowait((text[:700], voice))
        except queue.Full:
            log.warning("tts_queue_full")

    def stop(self):
        self.stop_event.set()
        while True:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                break

    def resume(self):
        self.stop_event.clear()

    def _aborted(self):
        return self.stop_event.is_set() or self.safety.cancel.is_set() or self.closed.is_set()

    async def _edge_download(self, text, voice, path):
        import edge_tts
        job = asyncio.create_task(edge_tts.Communicate(text, voice).save(str(path)))
        try:
            deadline = time.monotonic() + 12
            while not job.done():
                if self._aborted() or time.monotonic() >= deadline:
                    job.cancel()
                    await asyncio.gather(job, return_exceptions=True)
                    return False
                await asyncio.sleep(.05)
            await job
            return True
        finally:
            if not job.done():
                job.cancel()
                await asyncio.gather(job, return_exceptions=True)

    def _edge(self, text, voice):
        import pygame
        with tempfile.TemporaryDirectory(prefix="jarvis-tts-") as tmp:
            path = Path(tmp) / "speech.mp3"
            if not asyncio.run(self._edge_download(text, voice, path)):
                return False
            if self._aborted():
                return True
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.music.load(str(path))
            try:
                pygame.mixer.music.play()
                while pygame.mixer.music.get_busy() and not self._aborted():
                    time.sleep(.035)
            finally:
                pygame.mixer.music.stop()
                pygame.mixer.music.unload()
        return True

    def _offline(self, text, voice):
        # A separate SAPI/pyttsx3 process is interruptible even if SAPI hangs.
        args = [sys.executable, str(Path(__file__).resolve()), "--offline-worker", voice]
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, creationflags=flags)
        try:
            p.stdin.write(text.encode("utf-8"))
            p.stdin.close()
            deadline = time.monotonic() + 40
            while p.poll() is None and not self._aborted() and time.monotonic() < deadline:
                time.sleep(.04)
        finally:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(1)
                except subprocess.TimeoutExpired:
                    p.kill()

    def _worker(self):
        while not self.closed.is_set():
            try:
                text, voice = self.queue.get(timeout=.12)
            except queue.Empty:
                self.speaking.clear()
                continue
            self.speaking.set()
            if self._aborted():
                continue
            try:
                success = self.cfg.tts_mode == "edge" and self._edge(text, voice)
                if not success and not self._aborted():
                    self._offline(text, voice)
            except Exception as exc:
                log.warning("tts_fallback type=%s", type(exc).__name__)
                if not self._aborted():
                    try:
                        self._offline(text, voice)
                    except Exception as inner:
                        log.warning("tts_unavailable type=%s", type(inner).__name__)
        self.speaking.clear()

    def close(self):
        self.closed.set()
        self.stop()
        self.thread.join(timeout=2)


class SentenceSpeaker:
    """Turn streaming chunks into early, ordered, natural speech segments."""
    def __init__(self, speech, hint=""):
        self.speech, self.hint, self.buffer = speech, hint, ""

    def feed(self, chunk):
        self.buffer += chunk
        while True:
            # Requires whitespace after sentence punctuation to avoid splitting decimal prices.
            match = re.search(r"[.!?۔؟](?:[\"'’”])?\s+|\n+", self.buffer)
            if match:
                end = match.end()
            elif len(self.buffer) >= 240:
                end = self.buffer.rfind(" ", 0, 240)
                if end <= 0:
                    end = 240
            else:
                return
            phrase, self.buffer = self.buffer[:end], self.buffer[end:]
            self.speech.say(phrase, self.hint)

    def finish(self):
        self.speech.say(self.buffer, self.hint)
        self.buffer = ""


class VoiceInput:
    def __init__(self, cfg, safety, speech, busy, on_command):
        self.cfg, self.safety, self.speech, self.busy = cfg, safety, speech, busy
        self.on_command = on_command
        self.frames = queue.Queue(maxsize=160)
        self.jobs = queue.Queue(maxsize=2)
        self.enabled = threading.Event()
        if cfg.wake_enabled:
            self.enabled.set()
        self.ptt = threading.Event()
        self.continuous = threading.Event()
        if cfg.continuous_listening:
            self.continuous.set()
        self.capture_lock = threading.Lock()
        self.ptt_blocks = []
        self.generation = 0
        self.level = 0.0
        self.peak = 0.0
        self.device_name = "(not started)"
        self.last_notice = 0.0
        self.closed = threading.Event()
        self.awake_until = 0.0
        self.stream = None
        self.model = None
        self.lang = "ur" if cfg.stt_language == "ur" else "en"
        self.listener = threading.Thread(target=self._segment, daemon=True, name="vad")
        self.transcriber = threading.Thread(target=self._transcribe, daemon=True, name="stt")
        self.listening = threading.Event()
        self.ready = threading.Event()

    def _blocked(self):
        return self.closed.is_set() or self.safety.cancel.is_set() or self.busy.is_set() or self.speech.speaking.is_set()

    def start(self):
        import sounddevice as sd
        import numpy as np

        def callback(indata, frames, timestamp, status):
            # PortAudio calls this on its own thread. PTT has an independent
            # buffer, so releasing the key cannot strand its last frames in VAD.
            frame = bytes(indata)
            values = np.frombuffer(frame, dtype=np.int16).astype(np.float32)
            self.level = float(np.sqrt(np.mean(values ** 2))) if len(values) else 0.
            self.peak = max(self.level, self.peak * .98)
            if self._blocked():
                return
            with self.capture_lock:
                if self.ptt.is_set():
                    if len(self.ptt_blocks) < 500:
                        self.ptt_blocks.append(frame)
                    return
                if self.enabled.is_set() and self.ready.is_set():
                    try:
                        self.frames.put_nowait((frame, self.level, self.generation))
                    except queue.Full:
                        pass

        selected = self.cfg.mic_device
        device = int(selected) if selected.isdecimal() else selected or None
        info = sd.query_devices(device, "input")
        self.device_name = str(info["name"])
        self.stream = sd.RawInputStream(samplerate=SAMPLE_RATE, channels=1,
                                        device=device, dtype="int16", blocksize=BLOCK,
                                        callback=callback)
        self.stream.start()
        self.listening.set()
        self.listener.start()
        self.transcriber.start()
        print(f"[Microphone: {self.device_name}; mode={self.mode()}]")

    def mode(self):
        if not self.enabled.is_set():
            return "paused (push-to-talk available)"
        return "continuous" if self.continuous.is_set() else "wake word"

    def status(self):
        return (f"Microphone: {self.device_name} | Level: {self.level:.0f} RMS | "
                f"Recent peak: {self.peak:.0f} RMS | VAD threshold: {self.cfg.vad_threshold} | Mode: {self.mode()} | "
                f"Whisper: {'ready' if self.model is not None else 'loading/unavailable'}")

    def _drain(self, q):
        while True:
            try:
                q.get_nowait()
            except queue.Empty:
                return

    def toggle_ptt(self):
        if not self.listening.is_set():
            print("Microphone is unavailable. Use the terminal.")
            return
        if self.ptt.is_set():
            self._finish_ptt()
            return
        if not self.ready.is_set() and not self.cfg.cloud_stt:
            print("[Voice: Whisper is still loading or unavailable. Wait for Voice: ready.]")
            return
        if self._blocked():
            print("\n[Voice: Jarvis is busy or speaking. Wait for the response, or type /mute to stop speech.]")
            return
        with self.capture_lock:
            self.generation += 1
            self.ptt_blocks = []
            self._drain(self.frames)
            self._drain(self.jobs)
            self.ptt.set()
        print("\n[Jarvis: recording; speak now, then press Ctrl+Shift+Space again]")

    def _finish_ptt(self):
        with self.capture_lock:
            if not self.ptt.is_set():
                return
            self.ptt.clear()
            blocks, self.ptt_blocks = self.ptt_blocks, []
            generation = self.generation
        print("\n[Jarvis: processing push-to-talk]")
        self._put(blocks, True, generation)

    def pause(self):
        with self.capture_lock:
            self.enabled.clear()
            self.ptt.clear()
            self.ptt_blocks = []
            self.awake_until = 0
            self.generation += 1
            self._drain(self.frames)
            self._drain(self.jobs)

    def resume(self, continuous=None):
        with self.capture_lock:
            if continuous is True:
                self.continuous.set()
            elif continuous is False:
                self.continuous.clear()
            self.generation += 1
            self.awake_until = 0
            self._drain(self.frames)
            self._drain(self.jobs)
            self.enabled.set()

    def _put(self, blocks, forced, generation):
        if len(blocks) < 5:
            if forced:
                print("[Voice: recording too short; speak for at least half a second.]")
            return
        try:
            self.jobs.put_nowait((b"".join(blocks), forced, generation))
        except queue.Full:
            if forced:
                print("[Voice: recognizer is busy; retry in a moment.]")

    def _segment(self):
        pre = deque(maxlen=10)
        blocks, talking, silent, generation = [], False, 0, -1
        recent = deque(maxlen=5)
        while not self.closed.is_set():
            if self.ptt.is_set() and len(self.ptt_blocks) >= 500:
                self._finish_ptt()
            try:
                frame, rms, token = self.frames.get(timeout=.08)
            except queue.Empty:
                if self._blocked() or self.ptt.is_set() or not self.enabled.is_set():
                    pre.clear()
                    recent.clear()
                    blocks, talking, silent = [], False, 0
                continue
            if self._blocked() or self.ptt.is_set() or not self.enabled.is_set() or token != self.generation:
                pre.clear()
                recent.clear()
                blocks, talking, silent = [], False, 0
                continue
            if token != generation:
                generation = token
                pre.clear()
                recent.clear()
                blocks, talking, silent = [], False, 0
            voiced = rms >= self.cfg.vad_threshold
            recent.append(voiced)
            if not talking:
                pre.append(frame)
                # Require more than one voice frame; avoid keyboard clicks/noise spikes.
                if sum(recent) >= 2:
                    talking = True
                    blocks = list(pre)
                    silent = 0
                continue
            blocks.append(frame)
            silent = 0 if voiced else silent + 1
            # Give natural Urdu/English pauses time before ending the phrase.
            if silent >= 27 or len(blocks) >= 400:
                self._put(blocks, False, token)
                pre.clear()
                recent.clear()
                blocks, talking, silent = [], False, 0

    def _recognize(self, audio, forced):
        import numpy as np
        if self.model is None:
            from faster_whisper import WhisperModel
            self.model = WhisperModel(self.cfg.stt_model, device="cpu", compute_type="int8",
                                      cpu_threads=self.cfg.stt_threads, num_workers=1)
        data = np.frombuffer(audio, dtype=np.int16).astype("float32") / 32768.0
        lang = None if self.cfg.stt_language == "auto" else self.cfg.stt_language
        # PTT is already segmented by the user. Whisper's second VAD pass
        # previously discarded quiet/brief commands without a visible error.
        opts = dict(task="transcribe", beam_size=1, best_of=1,
                    vad_filter=not forced, condition_on_previous_text=False,
                    hotwords="Jarvis, Hey Jarvis, Chrome, YouTube, Instagram, Urdu, Python, VS Code")
        segs, info = self.model.transcribe(data, language=lang, **opts)
        result = " ".join(x.text.strip() for x in segs).strip()
        # Urdu/code-switched speech is often classified as Hindi by Whisper.
        # Retry in Urdu if auto detection produced Devanagari.
        if lang is None and getattr(info, "language", None) == "hi" and re.search(r"[\u0900-\u097f]", result):
            segs, info = self.model.transcribe(data, language="ur", **opts)
            alternative = " ".join(x.text.strip() for x in segs).strip()
            if alternative:
                result = alternative
        if getattr(info, "language", None) in {"en", "ur"}:
            self.lang = info.language
        return result

    def _cloud(self, audio):
        # Off by default; never use cloud for background wake-word detection.
        import speech_recognition as sr
        recog = sr.Recognizer()
        recog.operation_timeout = 6
        clip = sr.AudioData(audio, SAMPLE_RATE, 2)
        preferred = "ur-PK" if self.lang == "ur" else "en-US"
        for region in (preferred, "en-US" if preferred == "ur-PK" else "ur-PK"):
            try:
                return recog.recognize_google(clip, language=region)
            except (sr.UnknownValueError, sr.RequestError):
                continue
        return ""

    def _wake(self, text):
        return wake_match(text, self.cfg.wake_word)

    def _transcribe(self):
        # Warm the model as soon as voice mode starts, without blocking text mode.
        try:
            from faster_whisper import WhisperModel
            print("\n[Voice: loading local Whisper model; first run may download it.]")
            self.model = WhisperModel(self.cfg.stt_model, device="cpu", compute_type="int8",
                                      cpu_threads=self.cfg.stt_threads, num_workers=1)
            self.ready.set()
            print(f"[Voice: ready — {self.mode()}; say {self.cfg.wake_word} or press Ctrl+Shift+Space]")
        except Exception as exc:
            log.warning("stt_initialization_failed type=%s", type(exc).__name__)
            print("[Voice: model failed to load. Typed input is available; optional cloud STT only for push-to-talk.]")
        while not self.closed.is_set():
            try:
                audio, forced, generation = self.jobs.get(timeout=.15)
            except queue.Empty:
                continue
            if self._blocked() or generation != self.generation:
                if forced and not self.closed.is_set():
                    print("[Voice: recording interrupted; please try again.]")
                continue
            # Silence should not become a guessed command when PTT disables VAD.
            if forced:
                import numpy as np
                samples = np.frombuffer(audio, dtype=np.int16).astype(np.float32)
                if not len(samples) or float(np.max(np.abs(samples))) < 60:
                    print("[Voice: no microphone signal recognized. Check input device with /mic.]")
                    continue
            text = ""
            try:
                if self.model is not None:
                    text = self._recognize(audio, forced)
            except Exception as exc:
                log.warning("stt_error type=%s", type(exc).__name__)
            if not text and self.cfg.cloud_stt and (forced or self.awake_until > time.monotonic()):
                try:
                    text = self._cloud(audio)
                except Exception as exc:
                    log.warning("cloud_stt_error type=%s", type(exc).__name__)
            if self._blocked() or generation != self.generation:
                continue
            if not text.strip():
                if forced:
                    print("[Voice: no speech recognized. Check /mic, speak closer, and try again.]")
                continue
            text = text.strip()
            matched = self._wake(text)
            if forced or matched or self.continuous.is_set() or self.awake_until > time.monotonic():
                if matched:
                    text = matched.group(1).strip()
                if not text:
                    self.awake_until = time.monotonic() + 12
                    print("\n[Jarvis listening for your command]")
                    continue
                self.awake_until = 0.0
                self.on_command(text)
            elif time.monotonic() - self.last_notice > 8:
                # Do not print or send ambient conversations that lack the wake word.
                self.last_notice = time.monotonic()
                print(f"[Voice: speech detected. Say '{self.cfg.wake_word}' before your command, or use /continuous.]")

    def close(self):
        self.closed.set()
        self.pause()
        self.listening.clear()
        if self.stream is not None:
            try:
                self.stream.stop()
            finally:
                self.stream.close()


def offline_worker(voice):
    import pyttsx3
    text = sys.stdin.buffer.read(25000).decode("utf-8", "replace")
    engine = pyttsx3.init()
    try:
        voices = engine.getProperty("voices")
        prefer_ur = voice.lower().startswith("ur-")
        for candidate in voices:
            marker = (candidate.name + " " + candidate.id + " " + str(candidate.languages)).lower()
            if (prefer_ur and ("urdu" in marker or "ur-pk" in marker)) or (not prefer_ur and "english" in marker):
                engine.setProperty("voice", candidate.id)
                break
        engine.setProperty("rate", 185)
        engine.say(text)
        engine.runAndWait()
    finally:
        engine.stop()


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--offline-worker":
    offline_worker(sys.argv[2])
