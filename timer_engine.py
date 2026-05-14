"""
timer_engine.py
───────────────
Core timer — runs on a separate thread.
Now includes full event logging via EventLogger.
"""

import threading
import time
import uuid
from datetime import datetime
from db_manager import DatabaseManager
from smart_scheduler import SmartScheduler as Scheduler
from event_logger import EventLogger, E


class TimerEngine:

    def __init__(self, db: DatabaseManager, scheduler, logger: EventLogger | None = None):
        self.db        = db
        self.scheduler = scheduler
        self.logger    = logger   # optional — if None, logging is silently skipped

        self.state         = "idle"   # idle / running / paused / finished
        self.schedule      = []
        self.current_index = 0
        self.elapsed_sec   = 0
        self.session_start = None
        self.session_id    = None
        self.task_time: dict = {}
        self._pending_schedule = None

        self._thread     = None
        self._stop_event = threading.Event()

        # Internal tracking for logging
        self._pause_start:   datetime | None = None
        self._wait_start:    datetime | None = None
        self._slot_start:    datetime | None = None
        self._current_break_type: str = ""

        # Callbacks
        self.on_tick           = None
        self.on_slot_complete  = None
        self.on_session_end    = None
        self.on_state_change   = None
        self.on_break_ended    = None
        self._skip_break       = False

    # ── Public API ────────────────────────────────────────────────────────────

    def start(self):
        if self.state not in ("idle", "finished"):
            return
        if self._pending_schedule is not None:
            self.schedule          = self._pending_schedule
            self._pending_schedule = None
        else:
            self.schedule = self.scheduler.build_schedule()
        if not self.schedule:
            return

        self.current_index = 0
        self.elapsed_sec   = 0
        self.session_start = datetime.now()
        self.session_id    = str(uuid.uuid4())[:8]
        self.task_time     = {}

        # ── LOG: SESSION_START ────────────────────────────────────────────────
        work_slots = [s for s in self.schedule if s["type"] == "work"]
        self._log(E.SESSION_START, {
            "total_work_slots": len(work_slots),
            "total_slots":      len(self.schedule),
        })

        self._set_state("running")
        self._start_thread()

    def pause(self):
        if self.state != "running":
            return
        self._pause_start = datetime.now()
        # ── LOG: PAUSE ────────────────────────────────────────────────────────
        slot = self.current_slot
        self._log(E.PAUSE, {
            "elapsed_sec": self.elapsed_sec,
            "slot_index":  slot["slot_index"] if slot else -1,
            "slot_type":   slot["type"]        if slot else "",
        })
        self._set_state("paused")

    def resume(self):
        if self.state != "paused":
            return
        pause_dur = 0
        if self._pause_start:
            pause_dur = int((datetime.now() - self._pause_start).total_seconds())
            self._pause_start = None
        # ── LOG: RESUME ───────────────────────────────────────────────────────
        self._log(E.RESUME, {"pause_duration_sec": pause_dur})
        self._set_state("running")

    def confirm_continue(self):
        """User clicked 'I'm Ready' after a break."""
        if self.state != "waiting":
            return
        wait_dur = 0
        if self._wait_start:
            wait_dur = int((datetime.now() - self._wait_start).total_seconds())
            self._wait_start = None
        # ── LOG: USER_READY ───────────────────────────────────────────────────
        self._log(E.USER_READY, {
            "wait_duration_sec": wait_dur,
            "break_type":        self._current_break_type,
        })
        self._set_state("running")

    def skip_slot(self):
        if self.state not in ("running", "paused", "waiting"):
            return
        cur = self.current_slot
        if cur and cur["type"] in ("short_break", "long_break"):
            self._skip_break = True
        # ── LOG: SLOT_SKIP ────────────────────────────────────────────────────
        if cur:
            self._log(E.SLOT_SKIP, {
                "slot_index":    cur["slot_index"],
                "slot_type":     cur["type"],
                "actual_seconds": self.elapsed_sec,
                "task_id":       cur.get("task_id"),
            })
        self._advance_slot()

    def stop(self):
        """Force stop — log STOP event."""
        # ── LOG: STOP ─────────────────────────────────────────────────────────
        slot = self.current_slot
        self._log(E.STOP, {
            "elapsed_sec":       self.elapsed_sec,
            "slot_index":        slot["slot_index"] if slot else -1,
            "state_at_stop":     self.state,
            "work_slots_done":   sum(
                1 for s in self.schedule
                if s["type"] == "work" and s["slot_index"] < self.current_index
            ),
        })
        self._stop_event.set()
        self.state = "idle"

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def current_slot(self):
        if 0 <= self.current_index < len(self.schedule):
            return self.schedule[self.current_index]
        return None

    @property
    def next_slot(self):
        nxt = self.current_index + 1
        if nxt < len(self.schedule):
            return self.schedule[nxt]
        return None

    def remaining_seconds(self) -> int:
        slot = self.current_slot
        if not slot:
            return 0
        return max(0, slot["duration"] * 60 - self.elapsed_sec)

    def session_progress(self) -> dict:
        work_slots = [s for s in self.schedule if s["type"] == "work"]
        done_work  = [s for s in work_slots if s["slot_index"] < self.current_index]
        pct = int(len(done_work) / max(len(work_slots), 1) * 100)
        return {"done_slots": len(done_work), "total_slots": len(work_slots), "percent": pct}

    def get_worked_tasks(self) -> list:
        return list(self.task_time.keys())

    # ── Internal thread ───────────────────────────────────────────────────────

    def _start_thread(self):
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        # Log first slot start
        self._log_slot_start()

        while not self._stop_event.is_set():
            if self.state == "running":
                time.sleep(1)
                self.elapsed_sec += 1
                slot = self.current_slot
                if slot:
                    if slot["type"] == "work" and slot["task_id"]:
                        tid = slot["task_id"]
                        self.task_time[tid] = self.task_time.get(tid, 0) + 1
                    if self.on_tick:
                        self.on_tick(self.elapsed_sec, slot["duration"] * 60, slot)
                    if self.elapsed_sec >= slot["duration"] * 60:
                        self._advance_slot()
                else:
                    if self.state not in ("finished", "idle"):
                        self._finish_session()
                    break
            else:
                time.sleep(0.2)

    def _advance_slot(self):
        completed = self.current_slot
        was_break = completed is not None and completed["type"] in ("short_break", "long_break")

        # ── LOG: SLOT_COMPLETE (natural finish) ───────────────────────────────
        if completed:
            self._log(E.SLOT_COMPLETE, {
                "slot_index":    completed["slot_index"],
                "slot_type":     completed["type"],
                "actual_seconds": self.elapsed_sec,
                "duration_min":  completed["duration"],
                "task_id":       completed.get("task_id"),
            })

        self.current_index += 1
        self.elapsed_sec    = 0
        next_s = self.current_slot

        if self.on_slot_complete:
            self.on_slot_complete(completed, next_s)

        if next_s is None:
            self._finish_session()
            return

        # Log new slot starting
        self._log_slot_start()

        if was_break:
            if self._skip_break:
                self._skip_break = False
            else:
                # ── LOG: BREAK_WAITING ────────────────────────────────────────
                self._wait_start          = datetime.now()
                self._current_break_type  = completed["type"] if completed else "short_break"
                self._log(E.BREAK_WAITING, {
                    "break_type":  self._current_break_type,
                    "next_slot":   next_s["type"] if next_s else "",
                })
                self._set_state("waiting")
                if self.on_break_ended:
                    self.on_break_ended(completed["type"])

    def _finish_session(self):
        self._set_state("finished")
        self._save_session()
        # ── LOG: SESSION_END ──────────────────────────────────────────────────
        work_slots = [s for s in self.schedule if s["type"] == "work"]
        done_count = sum(1 for s in work_slots if s["slot_index"] < self.current_index)
        self._log(E.SESSION_END, {
            "reason":          "completed",
            "work_slots_done": done_count,
            "work_slots_total": len(work_slots),
        })
        self._stop_event.set()   # fix: thread leak bug
        if self.on_session_end:
            self.on_session_end()

    def _save_session(self):
        work_slots     = [s for s in self.schedule if s["type"] == "work"]
        done_count     = sum(1 for s in work_slots if s["slot_index"] < self.current_index)
        actual_minutes = {tid: sec // 60 for tid, sec in self.task_time.items()}
        session = {
            "id":               self.session_id,
            "started_at":       self.session_start.isoformat(),
            "ended_at":         datetime.now().isoformat(),
            "slots_completed":  done_count,
            "total_slots":      len(work_slots),
            "actual_minutes_per_task": actual_minutes,
            "tasks_progress":   [],
        }
        for tid, mins in actual_minutes.items():
            task = self.db.get_task_by_id(tid)
            if task:
                prev = task.get("actual_minutes", 0)
                self.db.update_task(tid, actual_minutes=prev + mins)
        self.db.save_session(session)

    def _set_state(self, new_state: str):
        self.state = new_state
        if self.on_state_change:
            self.on_state_change(new_state)

    # ── Logging helpers ───────────────────────────────────────────────────────

    def _log(self, event_type: str, data: dict | None = None):
        """Safe log — does nothing if logger is None or session not started."""
        if self.logger and self.session_id:
            self.logger.log(self.session_id, event_type, data)

    def _log_slot_start(self):
        slot = self.current_slot
        if not slot:
            return
        self._slot_start = datetime.now()
        self._log(E.SLOT_START, {
            "slot_index":  slot["slot_index"],
            "slot_type":   slot["type"],
            "duration_min": slot["duration"],
            "task_id":     slot.get("task_id"),
        })
