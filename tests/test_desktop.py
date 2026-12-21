import dataclasses
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
from config import Config
from safety import Safety, Denied
from memory import Memory
from tools_os import OSTools
from local_skills import plan, execute
from engine import LocalEngine, parse_plan, PLAN_SCHEMA
from microphone import Microphone

class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        root=Path(self.tmp.name)
        self.cfg=dataclasses.replace(Config(),workspace=root/"work",data_dir=root/"data")
        self.cfg.prepare()
        self.safety=Safety(self.cfg)
        self.memory=Memory(self.cfg)
        self.tools=OSTools(self.cfg,self.safety,self.memory)
    def tearDown(self):self.tmp.cleanup()

    def test_exact_user_commands(self):
        for text in (
            "chrome kholo or os ma youtube open karo",
            "chrome kholo aur us mein YouTube open karo",
            "کروم کھولو اور اس میں یوٹیوب اوپن کرو",
            "open Chrome and open YouTube",
            "Jarvis, Chrome ma youtube open karo"):
            self.assertEqual(plan(text),[("site",("youtube","chrome"))])
        self.assertEqual(plan("Instagram open karo"),[("site",("instagram",""))])
        self.assertEqual(plan("open VS Code and open Notepad"),
                         [("app",("launch","vs code")),("app",("launch","notepad"))])
        self.assertIsNone(plan("open chrome and delete all files"))

    def test_real_local_folder_and_memory(self):
        execute("create folder named Demo Project",self.tools)
        self.assertTrue((self.cfg.workspace/"Demo Project").is_dir())
        execute("save note: Finish OS lab",self.tools)
        self.assertEqual(self.memory.list_items("notes")[0]["text"],"Finish OS lab")
        execute("remind me in 10 minutes to submit my assignment",self.tools)
        self.assertEqual(self.memory.list_items("reminders")[0]["text"],"submit my assignment")

    def test_public_search(self):
        with patch("local_skills.webbrowser.open",return_value=True) as browser:
            execute("YouTube ma Python search karo",self.tools)
            browser.assert_called_once_with("https://www.youtube.com/results?search_query=python",new=2)

    def test_actual_local_dispatch(self):
        with patch.object(self.tools,"open_known_site",return_value={"opened":"https://www.youtube.com/"} ) as f:
            result=execute("Chrome kholo aur us mein YouTube open karo",self.tools)
            f.assert_called_once_with("youtube","chrome")
            self.assertIn("YouTube",result)

    def test_plan_validation(self):
        obj={"kind":"tool","text":"","tool":"app_control","args":{"action":"launch","name":"notepad"}}
        self.assertEqual(parse_plan(json.dumps(obj)),obj)
        with self.assertRaises(Denied):
            parse_plan(json.dumps({**obj,"tool":"random_system_function"}))
        with self.assertRaises(ValueError):
            parse_plan("Open application directly!")
        with self.assertRaises(ValueError):
            parse_plan(json.dumps({**obj,"kind":"reply"}))

    def test_local_reasoner_executes_then_replies(self):
        engine=LocalEngine(self.cfg,self.tools,self.safety,self.memory,lambda *_:None)
        choices=[
          {"kind":"tool","text":"","tool":"file_action","args":{"action":"mkdir","path":"AI-created"}},
          {"kind":"reply","text":"Folder created.","tool":"","args":{}}
        ]
        with patch.object(engine,"_generate",side_effect=choices):
            result=engine.ask("Ollama local","Make a new folder called AI-created",lambda _:None)
        self.assertEqual(result,"Folder created.")
        self.assertTrue((self.cfg.workspace/"AI-created").is_dir())

    def test_local_reasoner_stops_on_invalid_tool(self):
        engine=LocalEngine(self.cfg,self.tools,self.safety,self.memory,lambda *_:None)
        with patch.object(engine,"_generate",return_value={"kind":"tool","text":"","tool":"file_action","args":{"action":"permanent_delete","path":"nonexistent"}}) as mocked:
            result=engine.ask("Ollama local","Test failure",lambda _:None)
            self.assertTrue(result.startswith("Action stopped"))
            self.assertEqual(mocked.call_count,1)

    def test_ollama_http_contract(self):
        import httpx
        real=httpx.Client
        answer={"kind":"reply","text":"Hello","tool":"","args":{}}
        def handler(req):
            self.assertEqual(str(req.url),"http://127.0.0.1:11434/api/chat")
            body=json.loads(req.content)
            self.assertEqual(body["format"],PLAN_SCHEMA)
            self.assertFalse(body["stream"])
            return httpx.Response(200,json={"message":{"content":json.dumps(answer)}})
        fake=real(transport=httpx.MockTransport(handler),trust_env=False)
        engine=LocalEngine(self.cfg,self.tools,self.safety,self.memory,lambda *_:None)
        with patch("engine.httpx.Client",return_value=fake):
            self.assertEqual(parse_plan(engine._ollama("Hello")),answer)

    def test_resample(self):
        waveform=np.sin(np.linspace(0,8*np.pi,48000)).astype("float32")
        out=Microphone.resample(waveform,48000)
        self.assertEqual(len(out),16000)
        self.assertGreater(np.max(out),0.9)

    def test_mic_record_path_with_native_sample_rate(self):
        events=[]
        mic=Microphone(self.cfg,lambda kind,value:events.append((kind,value)))
        source=iter([0.0001]*11+[0.045]*12+[0.0001]*40)
        class Stream:
            def __init__(self,**kw):
                assert kw["samplerate"]==48000 and kw["channels"]==1
                self.block=kw["blocksize"]
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def read(self,n):
                amp=next(source,0.0001)
                return np.full((n,1),amp,dtype=np.float32),False
        sd=types.SimpleNamespace(query_devices=lambda d,k:{"name":"Test 48 kHz","default_samplerate":48000},
                                 InputStream=Stream)
        with patch.dict(sys.modules,{"sounddevice":sd}), patch.object(mic,"_whisper",return_value="Open YouTube") as rec:
            text=mic.record(None,"Auto / mixed","Whisper (local)")
            self.assertEqual(text,"Open YouTube")
            audio=rec.call_args.args[0]
            self.assertGreater(len(audio),16000)
            self.assertGreater(np.max(audio),.04)
            self.assertTrue(any(k=="meter" and v>10 for k,v in events))
            self.assertFalse(mic.active)

if __name__=="__main__":unittest.main()
