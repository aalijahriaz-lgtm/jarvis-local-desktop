# Jarvis Local Desktop

A new Windows-native companion for the real [OpenJarvis](https://github.com/open-jarvis/OpenJarvis) AI stack, customized for English, Urdu and Roman Urdu and practical PC control. This package is independent source that calls the upstream SDK; it is not a copy of the upstream desktop interface or a claim to ship the entire OpenJarvis repository. OpenJarvis is licensed under Apache-2.0 and installs separately from its official distribution.

## Quick start: use your existing project

If you already ran the previous Jarvis project on your Windows PC:

1. Stop the old running program.
2. Back up your old project folder. Extract this ZIP into that same project folder. Overwrite the matching source files. The archive contains **no .env, .venv, keys, personal memory, or logs**. Keep the ones you already have.
3. In your VS Code terminal, with the same virtual environment activated, run:

```powershell
python main.py
```

If no virtual environment is activated, run ` .\.venv\Scripts\python.exe main.py ` instead, or double-click Start.bat.

The graphical window should appear. **You do not need Gemini, OpenJarvis, Ollama or an account for basic local Windows skills.**

For a fresh installation: install Python 3.11 (64-bit) with Tkinter and the Windows launcher, extract into a new folder, double-click **Setup.bat**, then **Start.bat**. Setup installs the pinned dependencies and runs the tests. Alternatively, from PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe main.py
```

## Test the three pieces separately

1. **Windows control:** enter `Chrome kholo aur us mein YouTube open karo` in the conversation box and click Send. Chrome should open YouTube without a model. Then try `create folder named Jarvis Test` and look in Documents\Jarvis. The Activity pane reports the actual attempted operation.
2. **Microphone:** select the correct input device. Click Test microphone and speak normally. The green meter should move; at the end the conversation reports the input and measured level. If the meter does not move, select another listed input and test again. In Windows Settings → Privacy & security → Microphone, allow desktop app microphone access.
3. **Voice:** click Listen, wait for "Speak now — recording", and say `Chrome kholo aur us mein YouTube open karo`. Click Finish recording to send immediately, or let the endpoint detector send after a short quiet pause. The first Whisper use can download the local speech model and show a loading message. The transcript appears in the conversation. Recognition is paused during an action or spoken reply. Ctrl+Shift+Space also toggles recording on keyboards where global hotkeys work. A microphone test uses only the local recording buffer and never sends audio to an AI service.

For continuous conversation, turn on Hands-free listening and accept the explicit warning. It does not need a wake word; bystanders' speech may trigger commands, so keep it off around other people. Pause/Break or the red Stop button cancels capture, queued speech, approvals and future tool actions. It does not undo completed actions or interrupt every native blocking call instantly.

If mixed speech is difficult, select Urdu or English in the language dropdown. Auto/mixed attempts automatic language detection and an Urdu retry when appropriate. Whisper (local) is the default. Google speech (online) is optional, is not guaranteed free/available indefinitely, and transmits the captured audio to the online service only after your opt-in. Set `WHISPER_MODEL=small` if the base model cannot understand you and you have enough RAM; this is slower and needs another download. For a quiet or unsupported microphone select a different Windows audio device and test again. This version captures at the input device's native sample rate and resamples to 16 kHz for Whisper.

## Add real local AI: official OpenJarvis

The repo you requested is a local-first framework; its installer sets up its Python environment and local inference backend. The companion uses its **actual `openjarvis.Jarvis` SDK** in a separate subprocess, explicitly selecting Ollama, with direct loopback Ollama structured JSON as fallback if SDK is unavailable or returns invalid output. All desktop actions are independently validated and executed by this companion.

**No subscription, credit card, or Gemini API key is needed for local inference.** There is an initial model/software download, disk use and local CPU/RAM cost.

1. Double-click **Install-OpenJarvis.bat**. It downloads the official installer to a local file and opens it for review. Read it, then type INSTALL in the terminal if you want to run it. You can decline optional analytics and scheduled services in the official installer's interface. The helper does not use an unreviewed download-and-execute pipeline.
2. Open a new PowerShell window. Check:

```powershell
jarvis doctor
ollama list
```

If Ollama is absent, obtain its official Windows installer at https://ollama.com/download/windows. Launch Ollama and pull the small starter model:

```powershell
ollama pull qwen3.5:2b
```

If Ollama is already running, don't start a second server. Otherwise start the Ollama app or run `ollama serve`.

3. In the companion choose **OpenJarvis local** and click **Check AI connection**. It will report installed Ollama models and whether the upstream Python environment was found. If the SDK isn't detected, the companion can still use Ollama using **Ollama local**.
4. If your upstream install uses a custom path, put the full path to its Python executable in the existing .env file using `OPENJARVIS_PYTHON=...`. Automatic discovery checks the standard %USERPROFILE%\.openjarvis and %LOCALAPPDATA%\OpenJarvis\src virtual-environment paths. Restart the desktop after changing .env.

The starter model is qwen3.5:2b by default, matching a small local model suitable as a starting point for an i5 laptop. Actual speed and quality depend on CPU, available RAM and the task. With more RAM, download qwen3.5:4b and set `LOCAL_MODEL=qwen3.5:4b` in .env. Larger local models are slower and more capable; no model can guarantee correct arbitrary multi-step automation. Use the Activity pane to inspect progress.

If you want to run the upstream project itself rather than this companion, use its official documentation and release:
- Repository and installer: https://github.com/open-jarvis/OpenJarvis
- Installation and review: https://open-jarvis.github.io/OpenJarvis/getting-started/install/
- Windows guide: https://open-jarvis.github.io/OpenJarvis/getting-started/windows-native/
- Official desktop releases: https://github.com/open-jarvis/OpenJarvis/releases/latest
- Official interactive voice mode after installing: `jarvis chat --voice`

Optional Gemini cloud mode uses the existing `.env` and requires explicit selection. It is not an automatic fallback from the local modes. Gemini free quota and available models depend on your account. The earlier incompatible stream_function_call_arguments field is not present.

## Try these exact local commands before using AI

- Chrome kholo aur us mein YouTube open karo
- Chrome ma youtube open karo
- Instagram open karo
- Open Chrome and open Instagram
- Open VS Code and open Notepad
- YouTube ma Python search karo
- Mera Downloads folder kholo
- Open Documents
- Create folder named Demo Project
- Save note: Finish assignment
- Add task: Prepare for quiz
- List notes
- List tasks
- Remind me in 10 minutes to submit my assignment
- Battery kitni hai
- Time kya hua hai
- Volume up
- Screenshot

The parser only runs a compound request locally when it understands every part. Arbitrary questions and multi-step work not handled by the exact local skill parser go to the selected AI model. It executes validated tool calls one at a time; a tool error or rejection stops the plan. The existing Windows tools cover file I/O, Word/Excel creation, PDF reading, desktop input, application control, system information, screen capture/analysis, website visits, notes, tasks and reminders. For local AI, image analysis uses the local Ollama vision-capable model after explicit screen-share approval; a model lacking vision support will report an error instead. General GUI clicks and key sequences need the intended foreground window; use voice while the target app is focused and review the exact action when the approval appears.

## Safety and data

- Delete, overwrite, shell, power, radio, desktop input and sensitive transfers retain confirmation gates. Type the displayed APPROVE code in the conversation input, or DENY. Audio/model text cannot approve.
- Basic explicitly requested fixed website openings and search commands run directly; searches send your query to that public site. This is not a browser login bypass. For passwords, OTP, CAPTCHA, payment, account submission and consequential actions, complete the sensitive steps manually.
- Use only your own computer/accounts. Do not run as administrator. PyAutoGUI's top-left fail-safe remains enabled.
- The local inference adapter uses loopback and an explicit Ollama engine. The genuine OpenJarvis SDK subprocess uses its own local model configuration and disables SDK telemetry settings. The official installer has its own choices and may download prerequisites; review them. The companion never automatically selects a cloud AI mode.
- Edge neural TTS is online by default. Set TTS_MODE=offline in .env for installed Windows pyttsx3/SAPI voices; Urdu offline voice availability depends on Windows. Uncheck Speak replies to disable TTS.
- Notes, aliases, tasks and preferences remain in the prior assistant's data folder (%USERPROFILE%\.jarvis-assistant by default). Reminders fire while the desktop is open. Conversation context is limited to recent in-memory turns, and the rotating jarvis-desktop.log contains activity/status information. Keep it private.
- Permanent delete is disabled by default. Existing credential path and shell command restrictions remain. No security boundary or AI speech accuracy is infallible.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

34 tests passed in the development environment, including real Google SDK request serialization with mocked HTTP, a loopback Ollama HTTP contract simulation, 48 kHz simulated microphone capture and endpointing, exact user phrases, real filesystem folder creation, task/note memory and multi-step tool execution. The real OpenJarvis source and SDK signature were inspected; the upstream installation, actual Ollama inference, native Tk window rendering, Windows GUI automation, microphone drivers and real speech accuracy cannot be verified on the Linux build host. Start with the three separate tests above on Windows. If any step fails, use the displayed terminal error/microphone status to identify the specific layer rather than reinstalling everything.

## Portfolio and attribution

This repository includes a static portfolio/download page under `site/`, configured for Netlify and Vercel. It hosts the documentation and source-download link only; Windows microphone, AI inference and desktop actions run on your own PC. See [third-party notices](THIRD_PARTY_NOTICES.md) for upstream attribution.

If Whisper reports `No module named 'faster_whisper'`, install dependencies using the same Python interpreter used to launch the app: ` .\.venv\Scripts\python.exe -m pip install -r requirements.txt `, then restart. Never push your .env or API keys.

- [Vercel project website](https://jarvis-local-desktop.vercel.app/)
- [Netlify project website](https://cute-scone-616428.netlify.app/)
- [Download source code](https://github.com/aalijahriaz-lgtm/jarvis-local-desktop/archive/refs/heads/main.zip)
