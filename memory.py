"""Small, atomic local text memory and personal organizer."""
from __future__ import annotations
import json
import os
import threading
import time
from pathlib import Path
from safety import safe_text


class Memory:
    def __init__(self, cfg):
        self.path = cfg.data_dir / "memory.txt"
        self.lock = threading.RLock()
        self.state = {"preferences": {}, "aliases": {}, "notes": [], "tasks": [], "reminders": []}
        self.turns: list[dict] = []
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                for key in self.state:
                    if type(loaded.get(key)) is type(self.state[key]):
                        self.state[key] = loaded[key]
            except (ValueError, OSError):
                print("Memory could not be loaded; using empty session memory.")

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def add_turn(self, user: str, assistant: str):
        try:
            safe_text(user)
            safe_text(assistant)
        except (PermissionError, ValueError):
            return
        with self.lock:
            self.turns += [{"role": "user", "text": user[:4000]}, {"role": "model", "text": assistant[:6000]}]
            self.turns = self.turns[-20:]

    def context(self):
        with self.lock:
            return list(self.turns), dict(self.state["preferences"])

    def preference(self, key: str, value: str):
        with self.lock:
            safe_text(key, 80)
            safe_text(value, 1000)
            self.state["preferences"][key] = value
            self._save()
        return {"saved": key}

    def alias(self, name: str, path: str):
        safe_text(name, 80)
        safe_text(path, 1024)
        with self.lock:
            self.state["aliases"][name.casefold()] = path
            self._save()
        return {"alias": name, "path": path}

    def aliases(self):
        with self.lock:
            return dict(self.state["aliases"])

    def add_item(self, kind: str, text: str, minutes: int = 0):
        if kind not in {"notes", "tasks", "reminders"}:
            raise ValueError("Use notes, tasks or reminders.")
        safe_text(text, 3000)
        with self.lock:
            entries = self.state[kind]
            ident = max((int(x["id"]) for x in entries), default=0) + 1
            item = {"id": ident, "text": text, "created": int(time.time()), "done": False}
            if kind == "reminders":
                if not 1 <= minutes <= 525600:
                    raise ValueError("Reminder minutes must be 1 to 525600.")
                item["due"] = int(time.time() + minutes * 60)
            entries.append(item)
            self._save()
        return item

    def list_items(self, kind: str):
        if kind not in {"notes", "tasks", "reminders"}:
            raise ValueError("Unknown organizer category.")
        with self.lock:
            return [dict(x) for x in self.state[kind][-50:]]

    def finish(self, kind: str, item_id: int):
        if kind not in {"notes", "tasks", "reminders"}:
            raise ValueError("Unknown organizer category.")
        with self.lock:
            for item in self.state[kind]:
                if item["id"] == item_id:
                    item["done"] = True
                    self._save()
                    return {"completed": item_id}
        raise ValueError("Item not found.")

    def due(self):
        with self.lock:
            now = time.time()
            due = [x for x in self.state["reminders"] if not x["done"] and x["due"] <= now]
            for item in due:
                item["done"] = True
            if due:
                self._save()
            return [dict(x) for x in due]
