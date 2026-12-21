"""Configuration defaults; never log the API key."""
from dataclasses import dataclass
from pathlib import Path
import os

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env", override=False)


def flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def integer(name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(os.getenv(name, str(default)))))
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    api_key: str = os.getenv("GEMINI_API_KEY", "")
    model: str = os.getenv("MODEL_NAME", "gemini-3.8-flash")
    thinking_level: str = os.getenv("THINKING_LEVEL", "low")
    wake_word: str = os.getenv("WAKE_WORD", "Jarvis")
    voice_en: str = os.getenv("VOICE_EN", "en-US-GuyNeural")
    voice_ur: str = os.getenv("VOICE_UR", "ur-PK-AsadNeural")
    tts_mode: str = os.getenv("TTS_MODE", "edge")
    stt_model: str = os.getenv("WHISPER_MODEL", "base")
    stt_language: str = os.getenv("STT_LANGUAGE", "auto")
    stt_threads: int = integer("STT_THREADS", 4, 1, 12)
    cloud_stt: bool = flag("ALLOW_CLOUD_STT")
    wake_enabled: bool = flag("WAKE_ENABLED", True)
    vad_threshold: int = integer("VAD_THRESHOLD", 160, 50, 4000)
    mic_device: str = os.getenv("MIC_DEVICE", "").strip()
    continuous_listening: bool = flag("CONTINUOUS_LISTENING", False)
    ptt_key: str = os.getenv("PTT_HOTKEY", "ctrl+shift+space")
    emergency_key: str = os.getenv("KILL_HOTKEY", "pause")
    allow_permanent_delete: bool = flag("ALLOW_PERMANENT_DELETE")
    allow_shell: bool = flag("ALLOW_SHELL", True)
    max_actions: int = integer("MAX_TOOL_ACTIONS", 16, 1, 30)
    max_rounds: int = integer("MAX_TOOL_ROUNDS", 8, 1, 15)
    approval_seconds: int = integer("APPROVAL_TIMEOUT", 60, 10, 180)
    api_timeout_ms: int = integer("API_TIMEOUT_MS", 30000, 5000, 120000)
    shell_timeout: int = integer("SHELL_TIMEOUT", 45, 5, 180)
    workspace: Path = Path(os.path.expandvars(os.path.expanduser(
        os.getenv("JARVIS_WORKSPACE", str(Path.home() / "Documents" / "Jarvis"))))).resolve()
    data_dir: Path = Path(os.path.expandvars(os.path.expanduser(
        os.getenv("JARVIS_DATA", str(Path.home() / ".jarvis-assistant"))))).resolve()

    def prepare(self) -> None:
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
