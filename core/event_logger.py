"""
event_logger.py
───────────────
Append-only event log for WorkCoach sessions.

Event Types:
  SESSION_START    SESSION_END    SLOT_START     SLOT_COMPLETE
  SLOT_SKIP        PAUSE          RESUME         BREAK_WAITING
  USER_READY       STOP           PROGRESS_SAVED PAUSE_REASON
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path


class E:
    SESSION_START  = "SESSION_START"
    SESSION_END    = "SESSION_END"
    SLOT_START     = "SLOT_START"
    SLOT_COMPLETE  = "SLOT_COMPLETE"
    SLOT_SKIP      = "SLOT_SKIP"
    PAUSE          = "PAUSE"
    RESUME         = "RESUME"
    BREAK_WAITING  = "BREAK_WAITING"
    USER_READY     = "USER_READY"
    STOP           = "STOP"
    PROGRESS_SAVED = "PROGRESS_SAVED"
    PAUSE_REASON   = "PAUSE_REASON"   # ← جدید: بعد از RESUME اگه pause طولانی بود


# ─────────────────────────────────────────────────────────────────────────────
# Pause reason categories
# ─────────────────────────────────────────────────────────────────────────────

PAUSE_REASONS = [
    ("distraction",  "😵 Distracted"),
    ("fatigue",      "😴 Tired"),
    ("emergency",    "🚨 Emergency"),
    ("meeting",      "📅 Meeting / call"),
    ("environment",  "🔊 Environment"),
    ("health",       "💊 Health break"),
    ("meal",         "🍽️ Meal / snack"),
    ("other",        "💬 Other…"),
]

PAUSE_REASON_LABELS = {k: v for k, v in PAUSE_REASONS}


# ─────────────────────────────────────────────────────────────────────────────
# EventLogger
# ─────────────────────────────────────────────────────────────────────────────

class EventLogger:
    """Thread-safe append-only JSONL event logger."""

    LOG_FILENAME = "events.jsonl"

    def __init__(self, data_dir: Path):
        self._path = Path(data_dir) / self.LOG_FILENAME
        self._lock = threading.Lock()

    # ── Core ──────────────────────────────────────────────────────────────────

    def log(self, session_id: str, event_type: str, data: dict | None = None) -> dict:
        """Append one event. Never raises."""
        event = {
            "ts":         datetime.now().isoformat(timespec="milliseconds"),
            "session_id": session_id,
            "type":       event_type,
        }
        if data:
            event["data"] = data
        try:
            with self._lock:
                with open(self._path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(event, ensure_ascii=False) + "\n")
        except Exception as exc:
            print(f"[EventLogger] write failed: {exc}")
        return event

    # ── Typed wrappers ────────────────────────────────────────────────────────

    def log_pause_reason(self, session_id: str, category: str, notes: str,
                         pause_duration_sec: int, pause_started_at: str,
                         slot_type: str) -> dict:
        """
        Log why the user paused — emitted AFTER resume, linked to the pause.

        pause_started_at: ISO timestamp of when the PAUSE event happened.
                          Used to join PAUSE_REASON with its parent PAUSE in reports.
        pause_duration_sec: actual pause length (already computed by engine on resume).
        """
        return self.log(session_id, E.PAUSE_REASON, {
            "category":          category,
            "label":             PAUSE_REASON_LABELS.get(category, category),
            "notes":             notes.strip(),
            "pause_duration_sec": pause_duration_sec,
            "pause_started_at":  pause_started_at,   # ← join key
            "slot_type":         slot_type,
        })

    def log_progress_saved(self, session_id: str, task_id: str, task_title: str,
                           progress_before: int, progress_after: int,
                           marked_done: bool) -> dict:
        return self.log(session_id, E.PROGRESS_SAVED, {
            "task_id":         task_id,
            "task_title":      task_title,
            "progress_before": progress_before,
            "progress_after":  progress_after,
            "delta":           progress_after - progress_before,
            "marked_done":     marked_done,
            "source":          "manual",
        })

    # ── Read ──────────────────────────────────────────────────────────────────

    def read_all(self) -> list[dict]:
        if not self._path.exists():
            return []
        events = []
        with self._lock:
            with open(self._path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            events.append(json.loads(line))
                        except json.JSONDecodeError:
                            pass
        return events

    def read_session(self, session_id: str) -> list[dict]:
        return [e for e in self.read_all() if e.get("session_id") == session_id]

    def read_range(self, start: datetime, end: datetime) -> list[dict]:
        result = []
        for e in self.read_all():
            try:
                if start <= datetime.fromisoformat(e["ts"]) <= end:
                    result.append(e)
            except Exception:
                pass
        return result

    def session_ids_recent(self, limit: int = 50) -> list[str]:
        seen: list[str] = []
        for e in reversed(self.read_all()):
            sid = e.get("session_id", "")
            if sid and sid not in seen:
                seen.append(sid)
            if len(seen) >= limit:
                break
        return seen

    def path(self) -> Path:
        return self._path
