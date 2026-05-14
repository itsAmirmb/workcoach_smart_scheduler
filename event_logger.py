"""
event_logger.py
───────────────
Append-only event log for WorkCoach sessions.

Design: Event Sourcing pattern
  - Every meaningful action is logged as an immutable event
  - Reports are derived from events (never stored separately)
  - Format: JSONL (one JSON object per line) — fast append, easy to parse

Event Types:
  SESSION_START     — session begins
  SESSION_END       — session ends (completed or stopped)
  SLOT_START        — a work/break slot begins
  SLOT_COMPLETE     — slot finished naturally
  SLOT_SKIP         — user skipped the slot
  PAUSE             — user paused the timer
  RESUME            — user resumed (includes pause duration)
  BREAK_WAITING     — break finished, waiting for user to click "I'm Ready"
  USER_READY        — user clicked "I'm Ready" (includes wait duration)
  STOP              — user force-stopped the session early
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


# ─────────────────────────────────────────────────────────────────────────────
# Event type constants
# ─────────────────────────────────────────────────────────────────────────────

class E:
    SESSION_START   = "SESSION_START"
    SESSION_END     = "SESSION_END"
    SLOT_START      = "SLOT_START"
    SLOT_COMPLETE   = "SLOT_COMPLETE"
    SLOT_SKIP       = "SLOT_SKIP"
    PAUSE           = "PAUSE"
    RESUME          = "RESUME"
    BREAK_WAITING   = "BREAK_WAITING"
    USER_READY      = "USER_READY"
    STOP            = "STOP"


# ─────────────────────────────────────────────────────────────────────────────
# EventLogger
# ─────────────────────────────────────────────────────────────────────────────

class EventLogger:
    """
    Thread-safe append-only event logger.

    Usage:
        logger = EventLogger(data_dir)
        logger.log(session_id, E.SESSION_START, {"total_slots": 6})
        logger.log(session_id, E.PAUSE)
        logger.log(session_id, E.RESUME, {"pause_duration_sec": 42})

    File layout:
        data/workspaces/<ws>/events.jsonl
        data/workspaces/<ws>/events_YYYY-MM.jsonl   (monthly rotation)
    """

    LOG_FILENAME = "events.jsonl"

    def __init__(self, data_dir: Path):
        self._path  = Path(data_dir) / self.LOG_FILENAME
        self._lock  = threading.Lock()

    # ── Public API ────────────────────────────────────────────────────────────

    def log(self, session_id: str, event_type: str, data: dict | None = None) -> dict:
        """
        Append one event. Returns the event dict (useful for testing).
        Never raises — failures are silently ignored to avoid crashing the timer.
        """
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

    # ── Read API ──────────────────────────────────────────────────────────────

    def read_all(self) -> list[dict]:
        """Return all events (oldest first)."""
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
                            pass   # skip corrupted lines
        return events

    def read_session(self, session_id: str) -> list[dict]:
        """Return all events for a specific session."""
        return [e for e in self.read_all() if e.get("session_id") == session_id]

    def read_range(self, start: datetime, end: datetime) -> list[dict]:
        """Return events within a time range."""
        result = []
        for e in self.read_all():
            try:
                ts = datetime.fromisoformat(e["ts"])
                if start <= ts <= end:
                    result.append(e)
            except Exception:
                pass
        return result

    def session_ids_recent(self, limit: int = 50) -> list[str]:
        """Return the most recent N unique session IDs (newest first)."""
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
