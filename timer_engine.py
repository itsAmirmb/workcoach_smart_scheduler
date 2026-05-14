"""
timer_engine.py
───────────────
Core timer — runs on a separate thread
"""

import threading
import time
import uuid
from datetime import datetime
from db_manager import DatabaseManager
from smart_scheduler import SmartScheduler as Scheduler


class TimerEngine:

    def __init__(self, db: DatabaseManager, scheduler):
        self.db        = db
        self.scheduler = scheduler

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

        self.on_tick           = None
        self.on_slot_complete  = None
        self.on_session_end    = None
        self.on_state_change   = None
        self.on_break_ended    = None   # called when break finishes — waiting for user
        self._skip_break = False 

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
        self._set_state("running")
        self._start_thread()

    def pause(self):
        if self.state == "running":
            self._set_state("paused")

    def resume(self):
        if self.state == "paused":
            self._set_state("running")

    def confirm_continue(self):
        """User confirmed they are ready after a break. Resume work."""
        if self.state == "waiting":
            self._set_state("running")

    def skip_slot(self):
        if self.state not in ("running", "paused", "waiting"):
            return
        # اگر اسلات فعلی break است، پرچم را بگذار تا پس از advance به waiting نرود
        cur = self.current_slot
        if cur and cur["type"] in ("short_break", "long_break"):
            self._skip_break = True
        self._advance_slot()

    def stop(self):
        self._stop_event.set()
        self.state = "idle"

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

    def _start_thread(self):
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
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
                    # _advance_slot may have already called _finish_session
                    if self.state not in ("finished", "idle"):
                        self._finish_session()
                    break
            else:
                time.sleep(0.2)

    def _advance_slot(self):
        completed = self.current_slot
        was_break = completed is not None and completed["type"] in ("short_break","long_break")

        self.current_index += 1
        self.elapsed_sec    = 0
        next_s = self.current_slot

        if self.on_slot_complete:
            self.on_slot_complete(completed, next_s)

        if next_s is None:
            self._finish_session()
        elif was_break:
            # اگر این break با skip رد شده، نیازی به waiting نیست
            if self._skip_break:
                self._skip_break = False
                # ادامه می‌دهیم (state بدون تغییر می‌ماند - معمولاً running)
                # همچنین نیازی به صدا زدن on_break_ended نیست
            else:
                self._set_state("waiting")
                if self.on_break_ended:
                    self.on_break_ended(completed["type"])

    def _finish_session(self):
        self._set_state("finished")
        self._save_session()
        if self.on_session_end:
            self.on_session_end()

    def _save_session(self):
        work_slots = [s for s in self.schedule if s["type"] == "work"]
        done_count = sum(1 for s in work_slots if s["slot_index"] < self.current_index)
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

    def get_worked_tasks(self) -> list:
        return list(self.task_time.keys())
