import dataclasses
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from config import Config
from safety import Safety, Denied, Cancelled, sensitive_text
from memory import Memory
from fast_router import route, roman_urdu, urdu_script, wake_match, website_plan
from tools_os import OSTools, public_url
from brain import Brain, Dispatcher, descriptors, validate_args
from voice_io import SentenceSpeaker, VoiceInput


class LocalCase(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cfg = dataclasses.replace(Config(), workspace=root / "workspace",
                                       data_dir=root / "data", approval_seconds=1, api_key="test-only")
        self.cfg.prepare()
        self.logs = []
        self.safety = Safety(self.cfg, self.logs.append)
        self.memory = Memory(self.cfg)
        self.tools = OSTools(self.cfg, self.safety, self.memory)

    def tearDown(self):
        self.tmp.cleanup()

    def wait_pending(self):
        deadline = time.monotonic() + .75
        while self.safety.pending is None and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertIsNotNone(self.safety.pending)

    def test_approval_exact(self):
        completed = []
        t = threading.Thread(target=lambda: (self.safety.require("test","detail"), completed.append(True)))
        t.start()
        self.wait_pending()
        self.safety.handle_input("yes")
        self.assertFalse(completed)
        self.safety.handle_input("APPROVE " + self.safety.pending[0])
        t.join(2)
        self.assertEqual(completed, [True])

    def test_approval_denied(self):
        errors = []
        def job():
            try:
                self.safety.require("test","detail")
            except Exception as exc:
                errors.append(type(exc))
        t = threading.Thread(target=job)
        t.start()
        self.wait_pending()
        self.safety.handle_input("deny")
        t.join(2)
        self.assertEqual(errors, [Denied])

    def test_emergency_interrupt(self):
        errors = []
        def job():
            try:
                self.safety.require("test","detail")
            except Exception as exc:
                errors.append(type(exc))
        t = threading.Thread(target=job)
        t.start()
        self.wait_pending()
        self.safety.stop()
        t.join(2)
        self.assertEqual(errors, [Cancelled])

    def test_credentials_and_path(self):
        with self.assertRaises(Denied):
            self.safety.path(".env")
        with self.assertRaises(Denied):
            self.safety.path(".ssh/id_rsa")
        with self.assertRaises(Denied):
            self.safety.path(str(self.cfg.workspace), write=True, destructive=True)
        self.assertTrue(sensitive_text("password=secret123"))
        self.assertTrue(sensitive_text("ghp_" + "a"*30))
        self.assertFalse(sensitive_text("My assignment is due tomorrow."))

    def test_file_create_and_no_overwrite(self):
        self.tools.write_file("hello.txt", "سلام")
        self.assertEqual((self.cfg.workspace/"hello.txt").read_text(encoding="utf-8"), "سلام")
        with self.assertRaises(FileExistsError):
            self.tools.write_file("hello.txt", "replacement")

    def test_edit_copy_search(self):
        with patch.object(self.safety, "require"):
            self.tools.write_file("hello.txt", "one two")
            self.tools.edit_file("hello.txt", "two", "three")
            self.tools.file_action("copy","hello.txt","sub/copy.txt")
            report = self.tools.list_files(".", "*.txt", True)
            self.assertEqual(len(report["matches"]), 2)
            self.assertEqual((self.cfg.workspace/"sub/copy.txt").read_text(), "one three")

    def test_docx_excel(self):
        with patch.object(self.safety, "require"):
            self.tools.write_file("report.docx","Jarvis\nUrdu and English")
            self.assertIn("Urdu",self.tools.read_file("report.docx")["text"])
            self.tools.write_file("marks.xlsx","Name,Marks\nAali,85")
            self.assertIn("Aali",self.tools.read_file("marks.xlsx")["text"])

    def test_path_filter(self):
        (self.cfg.workspace/".env").write_text("secret")
        (self.cfg.workspace/"safe.txt").write_text("public")
        results = self.tools.list_files(".","*")
        self.assertEqual(len(results["matches"]), 1)

    def test_permanent_deletion_disabled(self):
        self.tools.write_file("example.txt", "hello")
        with self.assertRaises(Denied):
            self.tools.file_action("permanent_delete", "example.txt")
        self.assertTrue((self.cfg.workspace/"example.txt").exists())

    def test_persistent_preferences_notes_and_reminders(self):
        self.memory.preference("language","Roman Urdu")
        self.memory.alias("editor","C:/Tools/editor.exe")
        task = self.memory.add_item("tasks", "Submit assignment")
        self.memory.finish("tasks", task["id"])
        self.memory.add_item("reminders","Stretch",1)
        reloaded = Memory(self.cfg)
        self.assertEqual(reloaded.aliases()["editor"],"C:/Tools/editor.exe")
        self.assertTrue(reloaded.list_items("tasks")[0]["done"])
        self.assertEqual(len(reloaded.list_items("reminders")),1)
        for i in range(15):
            self.memory.add_turn("hello","hi")
        self.assertEqual(len(self.memory.context()[0]),20)

    def test_route_bilingual_and_compound(self):
        fake = MagicMock()
        self.assertIn("Abhi", route("time kya hua hai", fake))
        self.assertIn("ابھی",route("وقت کیا ہوا ہے",fake))
        self.assertIsNone(route("open Chrome and search YouTube",fake))
        route("Chrome kholo",fake)
        fake.app_control.assert_called_once_with("launch","chrome")
        self.assertTrue(roman_urdu("mera folder kholo"))
        self.assertTrue(urdu_script("السلام علیکم"))

    def test_youtube_multistep_router(self):
        variants = [
            "chrome kholo or os ma youtube open karo",
            "chrome kholo aur usmein youtube open karo",
            "chrome ma youtube open karo",
            "Chrome kholo aur phir YouTube open karo",
            "Open Chrome and open YouTube",
            "کروم کھولو اور اس میں یوٹیوب اوپن کرو",
            "Jarvis, Chrome kholo or os ma youtube open karo",
        ]
        for text in variants:
            with self.subTest(text=text):
                fake = MagicMock()
                self.assertIsNotNone(route(text, fake))
                fake.open_known_site.assert_called_once_with("youtube", "chrome")
        fake = MagicMock()
        self.assertIsNotNone(route("youtube open karo", fake))
        fake.open_known_site.assert_called_once_with("youtube", "")
        self.assertIsNone(website_plan("Chrome kholo aur youtube open karo then delete files"))
        self.assertIsNone(website_plan("Open YouTube and search for Python"))

    def test_known_site_safety(self):
        with patch("tools_os.webbrowser.open", return_value=True) as browser:
            result = self.tools.open_known_site("youtube")
            self.assertEqual(result["opened"], "https://www.youtube.com/")
            browser.assert_called_once_with("https://www.youtube.com/", new=2)
            with self.assertRaises(Denied):
                self.tools.open_known_site("not-allowlisted")
        self.safety.stop()
        with self.assertRaises(Cancelled):
            self.tools.open_known_site("youtube")

    def test_wake_word_aliases(self):
        for voice in ["Hey Jarvis, open Chrome", "HRVs, open Chrome",
                      "Jervis open Chrome", "Jarves open Chrome", "جارویس open Chrome"]:
            self.assertEqual(wake_match(voice).group(1), "open Chrome")
        self.assertIsNone(wake_match("Jarvisian animal"))
        self.assertIsNone(wake_match("My name is Jarvis"))

    def test_ptt_buffer_and_modes(self):
        speech = MagicMock()
        speech.speaking = threading.Event()
        voice = VoiceInput(self.cfg, self.safety, speech, threading.Event(), lambda _: None)
        voice.listening.set()
        voice.ready.set()
        voice.toggle_ptt()
        self.assertTrue(voice.ptt.is_set())
        frames = [b"\x01\x02" * 480] * 12
        voice.ptt_blocks.extend(frames)
        voice.toggle_ptt()
        data, forced, generation = voice.jobs.get_nowait()
        self.assertEqual(data, b"".join(frames))
        self.assertTrue(forced)
        self.assertEqual(generation, voice.generation)
        self.assertFalse(voice.ptt.is_set())
        voice.resume(continuous=True)
        self.assertEqual(voice.mode(), "continuous")
        voice.resume(continuous=False)
        self.assertEqual(voice.mode(), "wake word")
        voice.pause()
        self.assertIn("paused", voice.mode())

    def test_ptt_disables_second_vad(self):
        import numpy as np
        speech = MagicMock()
        speech.speaking = threading.Event()
        voice = VoiceInput(self.cfg, self.safety, speech, threading.Event(), lambda _: None)
        voice.model = MagicMock()
        voice.model.transcribe.return_value = (
            [MagicMock(text="Open YouTube")], MagicMock(language="en"))
        result = voice._recognize(np.full(16000, 200, dtype=np.int16).tobytes(), True)
        self.assertEqual(result, "Open YouTube")
        self.assertIs(voice.model.transcribe.call_args.kwargs["vad_filter"], False)

    def test_real_developer_sdk_request(self):
        # Exercise the real SDK's Developer API request conversion and stream
        # parsing against an in-process fake HTTP endpoint (not a live API call).
        import httpx
        from google import genai
        from google.genai import types
        observed = []
        def handler(request):
            body = json.loads(request.content)
            observed.append(body)
            self.assertEqual(body["toolConfig"]["functionCallingConfig"], {"mode": "AUTO"})
            if len(observed) == 1:
                part = {"functionCall": {"name": "list_files", "args": {"folder": "."}}}
            else:
                self.assertEqual(body["contents"][-1]["parts"][0]["functionResponse"]["name"], "list_files")
                part = {"text": "Folder checked."}
            event = {"candidates": [{"content": {"role":"model", "parts":[part]},
                                      "finishReason":"STOP"}]}
            return httpx.Response(200, headers={"content-type":"text/event-stream"},
                                  content="data: " + json.dumps(event) + "\n\n")
        http = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False)
        b = Brain(self.cfg, self.tools, self.safety, self.memory)
        b.client = genai.Client(api_key="test-only", vertexai=False,
                                http_options=types.HttpOptions(httpx_client=http,
                                                              async_client_args={"trust_env":False}))
        b.model_tools = descriptors(self.tools)
        try:
            self.assertEqual(b.ask("List my workspace", lambda _: None), "Folder checked.")
            self.assertEqual(len(observed), 2)
        finally:
            b.close()
            http.close()

    def test_dispatcher_validates(self):
        d = Dispatcher(self.tools,self.safety)
        self.assertEqual(d.call("not_a_tool",{}, "test")["type"],"Denied")
        self.assertEqual(d.call("shell",{"shell":"cmd","command":"whoami","explicit":True},"test")["type"],"Denied")
        self.assertEqual(d.call("list_files",{"recursive":"true"},"test")["type"],"TypeError")
        self.assertIn("matches", d.call("list_files",{}, "list folder"))

    def test_url_restrictions(self):
        self.assertEqual(public_url("example.com"),"https://example.com")
        for url in ["file:///C:/secret","https://user:pass@example.com","http://127.0.0.1","http://localhost"]:
            with self.assertRaises(Denied):
                public_url(url)

    def test_sentence_streaming(self):
        sink = MagicMock()
        s = SentenceSpeaker(sink,"English")
        s.feed("First sentence. ")
        sink.say.assert_called_once_with("First sentence. ","English")
        s.feed("The second")
        s.finish()
        self.assertEqual(sink.say.call_count, 2)

    def test_actual_sdk_declarations(self):
        t = descriptors(self.tools)
        self.assertEqual(len(t.function_declarations),20)
        dec = next(x for x in t.function_declarations if x.name=="shell")
        self.assertNotIn("explicit",dec.parameters_json_schema["properties"])

    def test_streaming_tool_round_trip(self):
        from google.genai import types
        def chunk(*parts):
            return types.GenerateContentResponse(candidates=[types.Candidate(
                content=types.Content(role="model",parts=list(parts)))])
        call = types.Part(function_call=types.FunctionCall(name="list_files",args={"folder":"."},id="call-1"))
        streams = iter([iter([chunk(call)]),iter([chunk(types.Part.from_text(text="Folder is empty."))])])
        client=MagicMock()
        client.models.generate_content_stream.side_effect=lambda **kwargs: next(streams)
        b=Brain(self.cfg,self.tools,self.safety,self.memory)
        b.client=client
        b.model_tools=descriptors(self.tools)
        observed=[]
        self.assertEqual(b.ask("List my workspace",observed.append),"Folder is empty.")
        self.assertEqual(observed,["Folder is empty."])
        sent=client.models.generate_content_stream.call_args.kwargs["contents"]
        self.assertEqual(sent[-1].parts[0].function_response.id,"call-1")
        self.assertEqual(sent[-1].parts[0].function_response.response,{"matches":[],"truncated":False})

    def test_multimodal_response(self):
        from google.genai import types
        def chunk(*parts):
            return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model",parts=list(parts)))])
        call=types.Part(function_call=types.FunctionCall(name="screen_vision",args={}))
        responses=iter([iter([chunk(call)]),iter([chunk(types.Part.from_text(text="Image received."))])])
        client=MagicMock()
        client.models.generate_content_stream.side_effect=lambda **kwargs: next(responses)
        b=Brain(self.cfg,self.tools,self.safety,self.memory)
        b.client=client
        b.model_tools=descriptors(self.tools)
        b.dispatch.call=MagicMock(return_value=({"original_pixels":[100,100]},b"mock-jpeg"))
        self.assertEqual(b.ask("Describe screen", lambda _:None),"Image received.")
        image=client.models.generate_content_stream.call_args.kwargs["contents"][-1].parts[0].function_response.parts[0].inline_data
        self.assertEqual(image.mime_type,"image/jpeg")
        self.assertEqual(image.data,b"mock-jpeg")

    def test_denied_tool_ends_round(self):
        from google.genai import types
        client=MagicMock()
        call=types.Part(function_call=types.FunctionCall(name="invalid",args={}))
        client.models.generate_content_stream.return_value=iter([types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(role="model",parts=[call]))])])
        b=Brain(self.cfg,self.tools,self.safety,self.memory)
        b.client=client
        b.model_tools=descriptors(self.tools)
        self.assertIn("Action stopped",b.ask("Check directory",lambda _:None))
        self.assertEqual(client.models.generate_content_stream.call_count,1)


if __name__ == "__main__":
    unittest.main()
