"""Local authorization, cancellation, and credential-aware filesystem policy."""
from __future__ import annotations
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Callable


class Cancelled(RuntimeError):
    pass


class Denied(PermissionError):
    pass


def sensitive_text(value: str) -> bool:
    """Heuristic, not a reliable DLP system. Keep private data out of prompts."""
    patterns = (
        r"(?i)\b(?:password|passwd|api[_ -]?key|access[_ -]?token|client[_ -]?secret|recovery[_ -]?code|otp|cvv|private[_ -]?key)\s*[:=]\s*\S+",
        r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----",
        r"\bAIza[\w-]{30,}\b",
        r"\b(?:ghp_|github_pat_|sk-proj-|sk-)[\w-]{16,}\b",
        r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)",
    )
    return any(re.search(p, value) for p in patterns)


def safe_text(value: str, limit: int = 16000) -> str:
    if sensitive_text(value):
        raise Denied("Text appears to contain a credential or payment number. Handle it manually.")
    if len(value) > limit:
        raise ValueError(f"Text exceeds the {limit}-character limit.")
    return value


class Safety:
    """Approval cannot be granted by Gemini, audio, a page, or a file."""
    def __init__(self, cfg, display: Callable[[str], None] = print):
        self.cfg = cfg
        self.display = display
        self.cancel = threading.Event()
        self.lock = threading.Lock()
        self.pending: tuple[str, threading.Event] | None = None
        self.approved = False

    def check(self):
        if self.cancel.is_set():
            raise Cancelled("Emergency stop activated. Use /resume for a new task.")

    def stop(self):
        self.cancel.set()
        with self.lock:
            self.approved = False
            if self.pending:
                self.pending[1].set()

    def reset(self):
        self.cancel.clear()

    def handle_input(self, line: str) -> bool:
        with self.lock:
            if not self.pending:
                return False
            code, event = self.pending
            command = line.strip()
            if command.casefold() in {"no", "deny", "/deny", "cancel", "nahi", "نہیں"}:
                self.approved = False
                event.set()
            elif command == f"APPROVE {code}":
                self.approved = True
                event.set()
            else:
                self.display("Approval pending. Type the displayed APPROVE code exactly, or DENY.")
            return True

    def require(self, action: str, detail: str):
        self.check()
        token = secrets.token_hex(3).upper()
        event = threading.Event()
        with self.lock:
            if self.pending:
                raise Denied("Another approval is pending.")
            self.pending = (token, event)
            self.approved = False
        try:
            # This output is local only, never included in Gemini tool results.
            self.display(f"\n[REVIEW REQUIRED / Ijazat chahiye]\n{action}\n{detail}\n"
                         f"Type APPROVE {token} in the Jarvis terminal, or DENY.")
            event.wait(self.cfg.approval_seconds)
            with self.lock:
                allowed = self.approved and event.is_set()
            self.check()
            if not allowed:
                raise Denied("Action rejected or approval expired. Nothing was authorized.")
        finally:
            with self.lock:
                self.pending = None
                self.approved = False

    @staticmethod
    def _under(path: Path, root: Path) -> bool:
        try:
            path.relative_to(root)
            return True
        except ValueError:
            return False

    def path(self, raw: str, *, write: bool = False, destructive: bool = False) -> Path:
        raw = os.path.expanduser(os.path.expandvars(raw))
        if not raw or "\x00" in raw or raw.startswith(("\\\\", "//")):
            raise Denied("Network/UNC or device paths are not supported.")
        p = Path(raw)
        if not p.is_absolute():
            p = self.cfg.workspace / p
        p = p.resolve(strict=False)
        if os.name == "nt":
            # Reject alternate data streams and reserved device names.
            drive, tail = os.path.splitdrive(str(p))
            if ":" in tail or any(re.fullmatch(r"(?i)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part) for part in p.parts[1:]):
                raise Denied("Device paths and alternate data streams are not supported.")
        parts = {s.casefold() for s in p.parts}
        basename = p.name.casefold()
        protected = {".ssh", ".gnupg", ".aws", ".azure", ".git", ".kube", ".config", "appdata",
                     "system volume information", "$recycle.bin"}
        if parts & protected or self._under(p, self.cfg.data_dir):
            raise Denied("Private configuration/credential directories are protected.")
        if basename in {"credentials", "cookies", "login data", "id_rsa", "id_ed25519",
                        "shadow", "sam", "ntuser.dat", "web data"} or basename.startswith(".env"):
            raise Denied("Credentials and environment files are protected.")
        if p.suffix.casefold() in {".pem", ".pfx", ".p12", ".key", ".kdbx", ".rdp"}:
            raise Denied("Credential or remote-access files are protected.")
        if write:
            roots = [Path.home(), self.cfg.workspace]
            if os.name == "nt":
                for env in ("WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
                    value = os.environ.get(env)
                    if value and self._under(p, Path(value).resolve()):
                        raise Denied("Windows and installed application system files are protected.")
            if destructive and (p == Path.home().resolve() or p == self.cfg.workspace or p.parent == p):
                raise Denied("Cannot remove a root, home, or the whole Jarvis workspace.")
            if not any(self._under(p, root.resolve()) for root in roots):
                self.require("Access outside your home/workspace", str(p))
        return p

    def tree_check(self, root: Path, limit: int = 10000):
        if not root.is_dir():
            return
        count = 0
        for directory, dirs, files in os.walk(root, followlinks=False):
            self.check()
            for name in dirs + files:
                count += 1
                if count > limit:
                    raise Denied("Folder is too large for a reviewed recursive operation.")
                child = Path(directory) / name
                if child.is_symlink() or (hasattr(child, "is_junction") and child.is_junction()):
                    raise Denied("Folder contains a symbolic link or junction. Operate manually.")
                self.path(str(child))
