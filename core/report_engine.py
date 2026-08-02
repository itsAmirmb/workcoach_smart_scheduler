"""
report_engine.py
────────────────
Derives structured reports from raw EventLogger events.

Changes in this version:
  - PauseEvent has reason_category / reason_label / reason_notes / slot_type
  - PAUSE_REASON events are joined to their parent PAUSE via pause_started_at key
  - SessionReport has pause_reasons_logged, most_common_pause_reason
  - PeriodReport has most_common_pause_reason across all sessions
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime   import datetime, timedelta
from typing     import Optional

from core.event_logger import EventLogger, E


# ─────────────────────────────────────────────────────────────────────────────
# Data classes
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class PauseEvent:
    paused_at:       datetime
    resumed_at:      Optional[datetime]
    duration_sec:    int
    # Filled in if user logged a reason after resuming
    reason_category: str = ""   # "fatigue" | "distraction" | ... | ""
    reason_label:    str = ""   # human-readable label
    reason_notes:    str = ""   # optional free text from user
    slot_type:       str = ""   # work | short_break | long_break


@dataclass
class BreakWaitEvent:
    break_type:        str
    waiting_since:     datetime
    ready_at:          Optional[datetime]
    wait_duration_sec: int


@dataclass
class SlotRecord:
    slot_index:           int
    slot_type:            str
    task_id:              Optional[str]
    task_title:           Optional[str]
    planned_duration_min: int
    started_at:           datetime
    ended_at:             Optional[datetime]
    actual_duration_sec:  int
    outcome:              str   # "completed" | "skipped" | "interrupted"


@dataclass
class ProgressEntry:
    task_id:         str
    task_title:      str
    progress_before: int
    progress_after:  int
    delta:           int
    marked_done:     bool
    source:          str


@dataclass
class SessionReport:
    session_id:           str
    started_at:           Optional[datetime]
    ended_at:             Optional[datetime]
    end_reason:           str

    # Slots
    slots:                list[SlotRecord]     = field(default_factory=list)
    work_slots_done:      int                  = 0
    work_slots_total:     int                  = 0
    work_seconds_actual:  int                  = 0

    # Pauses — each PauseEvent may have a reason attached
    pauses:               list[PauseEvent]     = field(default_factory=list)
    total_pause_sec:      int                  = 0
    pause_count:          int                  = 0
    pause_reasons_logged: int                  = 0   # pauses with a reason
    most_common_pause_reason: str              = ""  # category key

    # Break waits
    break_waits:          list[BreakWaitEvent] = field(default_factory=list)
    avg_break_wait_sec:   float                = 0.0
    max_break_wait_sec:   int                  = 0

    # Skips
    skipped_slots:        int                  = 0

    # Manual progress
    progress_entries:         list[ProgressEntry] = field(default_factory=list)
    tasks_with_progress:      int                 = 0
    avg_progress_delta:       float               = 0.0
    total_progress_gained:    int                 = 0
    tasks_completed_manually: int                 = 0

    # Timing
    session_duration_sec: int   = 0
    active_work_sec:      int   = 0
    efficiency_pct:       float = 0.0


@dataclass
class SessionSummary:
    session_id:            str
    started_at:            Optional[datetime]
    ended_at:              Optional[datetime]
    duration_min:          int
    work_slots_done:       int
    work_slots_total:      int
    pause_count:           int
    total_pause_sec:       int
    pause_reasons_logged:  int
    avg_wait_sec:          float
    end_reason:            str
    efficiency_pct:        float
    tasks_reviewed:        int   = 0
    total_progress_gained: int   = 0


@dataclass
class PeriodReport:
    days:                     int
    total_sessions:           int
    total_work_min:           int
    avg_session_min:          float
    avg_pauses_per_session:   float
    avg_pause_duration_sec:   float
    avg_break_wait_sec:       float
    most_productive_day:      Optional[str]
    avg_progress_per_session: float        = 0.0
    most_improved_task:       Optional[str] = None
    most_common_pause_reason: Optional[str] = None  # across all sessions
    sessions:                 list[SessionSummary] = field(default_factory=list)


# ─────────────────────────────────────────────────────────────────────────────
# ReportEngine
# ─────────────────────────────────────────────────────────────────────────────

class ReportEngine:

    def __init__(self, logger: EventLogger, db=None):
        self._logger = logger
        self._db     = db

    # ── Public ────────────────────────────────────────────────────────────────

    def session_report(self, session_id: str) -> SessionReport:
        events = self._logger.read_session(session_id)
        return self._build_session_report(session_id, events)

    def all_session_summaries(self, limit: int = 100) -> list[SessionSummary]:
        summaries = []
        for sid in self._logger.session_ids_recent(limit):
            events = self._logger.read_session(sid)
            rpt    = self._build_session_report(sid, events)
            summaries.append(self._to_summary(rpt))
        return summaries

    def period_report(self, days: int = 7) -> PeriodReport:
        cutoff  = datetime.now() - timedelta(days=days)
        events  = self._logger.read_range(cutoff, datetime.now())
        sid_set = dict.fromkeys(e["session_id"] for e in events)

        summaries: list[SessionSummary] = []
        for sid in sid_set:
            ses_ev = [e for e in events if e["session_id"] == sid]
            rpt    = self._build_session_report(sid, ses_ev)
            summaries.append(self._to_summary(rpt))

        if not summaries:
            return PeriodReport(
                days=days, total_sessions=0, total_work_min=0,
                avg_session_min=0, avg_pauses_per_session=0,
                avg_pause_duration_sec=0, avg_break_wait_sec=0,
                most_productive_day=None,
            )

        total_work_min = sum(s.duration_min for s in summaries)
        avg_pauses     = sum(s.pause_count for s in summaries) / len(summaries)
        pause_secs     = [s.total_pause_sec for s in summaries if s.pause_count]
        avg_pause_dur  = sum(pause_secs) / max(len(pause_secs), 1)
        waits          = [s.avg_wait_sec for s in summaries if s.avg_wait_sec > 0]
        avg_wait       = sum(waits) / max(len(waits), 1)

        # Most productive day
        day_work: dict[str, int] = {}
        for s in summaries:
            if s.started_at:
                day = s.started_at.strftime("%A")
                day_work[day] = day_work.get(day, 0) + s.duration_min
        best_day = max(day_work, key=day_work.get) if day_work else None

        # Progress
        total_progress   = sum(s.total_progress_gained for s in summaries)
        avg_progress_ses = total_progress / max(len(summaries), 1)

        # Most improved task
        task_deltas: dict[str, int] = {}
        for sid in sid_set:
            for ev in [e for e in events if e["session_id"] == sid
                       and e["type"] == E.PROGRESS_SAVED]:
                d = ev.get("data", {})
                title = d.get("task_title", d.get("task_id", ""))
                task_deltas[title] = task_deltas.get(title, 0) + d.get("delta", 0)
        most_improved = max(task_deltas, key=task_deltas.get) if task_deltas else None

        # Most common pause reason across the period
        reason_counts: dict[str, int] = {}
        for ev in events:
            if ev["type"] == E.PAUSE_REASON:
                cat = ev.get("data", {}).get("category", "")
                if cat:
                    reason_counts[cat] = reason_counts.get(cat, 0) + 1
        top_reason = max(reason_counts, key=reason_counts.get) if reason_counts else None

        return PeriodReport(
            days=days, total_sessions=len(summaries),
            total_work_min=total_work_min,
            avg_session_min=total_work_min / len(summaries),
            avg_pauses_per_session=avg_pauses,
            avg_pause_duration_sec=avg_pause_dur,
            avg_break_wait_sec=avg_wait,
            most_productive_day=best_day,
            avg_progress_per_session=avg_progress_ses,
            most_improved_task=most_improved,
            most_common_pause_reason=top_reason,
            sessions=summaries,
        )

    # ── Builder ───────────────────────────────────────────────────────────────

    def _build_session_report(self, session_id: str, events: list[dict]) -> SessionReport:
        rpt = SessionReport(session_id=session_id, started_at=None,
                            ended_at=None, end_reason="unknown")

        pause_start:     Optional[datetime] = None
        wait_start:      Optional[datetime] = None
        wait_break_type: str                = ""
        active_slots:    dict[int, SlotRecord] = {}

        # pause_started_at (ISO str) → PauseEvent index in rpt.pauses
        # used to join PAUSE_REASON to its parent PAUSE
        pause_ts_index:  dict[str, int] = {}

        for ev in events:
            ts    = self._parse_ts(ev["ts"])
            etype = ev["type"]
            data  = ev.get("data", {})

            if etype == E.SESSION_START:
                rpt.started_at       = ts
                rpt.work_slots_total = data.get("total_work_slots", 0)

            elif etype == E.SESSION_END:
                rpt.ended_at   = ts
                rpt.end_reason = data.get("reason", "completed")

            elif etype == E.STOP:
                rpt.ended_at   = ts
                rpt.end_reason = "stopped"

            elif etype == E.SLOT_START:
                idx = data.get("slot_index", -1)
                rec = SlotRecord(
                    slot_index           = idx,
                    slot_type            = data.get("slot_type", "work"),
                    task_id              = data.get("task_id"),
                    task_title           = self._resolve_title(data.get("task_id")),
                    planned_duration_min = data.get("duration_min", 0),
                    started_at           = ts,
                    ended_at             = None,
                    actual_duration_sec  = 0,
                    outcome              = "interrupted",
                )
                active_slots[idx] = rec
                rpt.slots.append(rec)

            elif etype in (E.SLOT_COMPLETE, E.SLOT_SKIP):
                idx = data.get("slot_index", -1)
                rec = active_slots.get(idx)
                if rec:
                    rec.ended_at            = ts
                    rec.actual_duration_sec = data.get("actual_seconds", 0)
                    rec.outcome = "completed" if etype == E.SLOT_COMPLETE else "skipped"
                    if rec.slot_type == "work" and etype == E.SLOT_COMPLETE:
                        rpt.work_slots_done += 1

            elif etype == E.PAUSE:
                pause_start = ts

            elif etype == E.RESUME:
                if pause_start:
                    dur = int((ts - pause_start).total_seconds())
                    p_event = PauseEvent(
                        paused_at    = pause_start,
                        resumed_at   = ts,
                        duration_sec = dur,
                        slot_type    = data.get("slot_type", ""),
                    )
                    pause_ts_index[pause_start.isoformat(timespec="milliseconds")] = len(rpt.pauses)
                    rpt.pauses.append(p_event)
                    rpt.total_pause_sec += dur
                    pause_start = None

            elif etype == E.BREAK_WAITING:
                wait_start      = ts
                wait_break_type = data.get("break_type", "short_break")

            elif etype == E.USER_READY:
                if wait_start:
                    dur = int((ts - wait_start).total_seconds())
                    rpt.break_waits.append(BreakWaitEvent(
                        break_type=wait_break_type, waiting_since=wait_start,
                        ready_at=ts, wait_duration_sec=dur))
                    wait_start = None

            # ── PAUSE_REASON — join to parent PauseEvent ──────────────────────
            elif etype == E.PAUSE_REASON:
                parent_ts  = data.get("pause_started_at", "")
                parent_idx = pause_ts_index.get(parent_ts)
                if parent_idx is not None:
                    p = rpt.pauses[parent_idx]
                    p.reason_category = data.get("category", "")
                    p.reason_label    = data.get("label", "")
                    p.reason_notes    = data.get("notes", "")
                    # slot_type may already be set from PAUSE event; prefer PAUSE_REASON's
                    if data.get("slot_type"):
                        p.slot_type = data["slot_type"]

            elif etype == E.PROGRESS_SAVED:
                rpt.progress_entries.append(ProgressEntry(
                    task_id         = data.get("task_id", ""),
                    task_title      = data.get("task_title", data.get("task_id", "")),
                    progress_before = data.get("progress_before", 0),
                    progress_after  = data.get("progress_after", 0),
                    delta           = data.get("delta", 0),
                    marked_done     = data.get("marked_done", False),
                    source          = data.get("source", "manual"),
                ))

        # ── Unfinished pauses (session ended while paused) ────────────────────
        if pause_start and rpt.ended_at:
            dur = int((rpt.ended_at - pause_start).total_seconds())
            rpt.pauses.append(PauseEvent(
                paused_at=pause_start, resumed_at=None, duration_sec=dur))
            rpt.total_pause_sec += dur

        if wait_start and rpt.ended_at:
            dur = int((rpt.ended_at - wait_start).total_seconds())
            rpt.break_waits.append(BreakWaitEvent(
                break_type=wait_break_type, waiting_since=wait_start,
                ready_at=None, wait_duration_sec=dur))

        # ── Derived ───────────────────────────────────────────────────────────
        rpt.pause_count          = len(rpt.pauses)
        rpt.pause_reasons_logged = sum(1 for p in rpt.pauses if p.reason_category)
        rpt.skipped_slots        = sum(1 for s in rpt.slots if s.outcome == "skipped")

        # Most common pause reason this session
        reason_counts: dict[str, int] = {}
        for p in rpt.pauses:
            if p.reason_category:
                reason_counts[p.reason_category] = reason_counts.get(p.reason_category, 0) + 1
        rpt.most_common_pause_reason = (
            max(reason_counts, key=reason_counts.get) if reason_counts else "")

        waits = [w.wait_duration_sec for w in rpt.break_waits]
        rpt.avg_break_wait_sec = sum(waits) / max(len(waits), 1)
        rpt.max_break_wait_sec = max(waits, default=0)

        if rpt.started_at and rpt.ended_at:
            rpt.session_duration_sec = int((rpt.ended_at - rpt.started_at).total_seconds())

        rpt.active_work_sec = sum(
            s.actual_duration_sec for s in rpt.slots
            if s.slot_type == "work" and s.outcome == "completed"
        )
        planned_work_sec = sum(
            s.planned_duration_min * 60 for s in rpt.slots if s.slot_type == "work"
        )
        rpt.efficiency_pct = (
            rpt.active_work_sec / planned_work_sec * 100 if planned_work_sec else 0.0
        )
        rpt.work_seconds_actual = rpt.active_work_sec

        if rpt.progress_entries:
            rpt.tasks_with_progress      = len(rpt.progress_entries)
            rpt.tasks_completed_manually = sum(1 for e in rpt.progress_entries if e.marked_done)
            rpt.total_progress_gained    = sum(e.delta for e in rpt.progress_entries if e.delta > 0)
            rpt.avg_progress_delta       = (
                sum(e.delta for e in rpt.progress_entries) / len(rpt.progress_entries))

        return rpt

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _to_summary(rpt: SessionReport) -> SessionSummary:
        return SessionSummary(
            session_id            = rpt.session_id,
            started_at            = rpt.started_at,
            ended_at              = rpt.ended_at,
            duration_min          = rpt.session_duration_sec // 60,
            work_slots_done       = rpt.work_slots_done,
            work_slots_total      = rpt.work_slots_total,
            pause_count           = rpt.pause_count,
            total_pause_sec       = rpt.total_pause_sec,
            pause_reasons_logged  = rpt.pause_reasons_logged,
            avg_wait_sec          = rpt.avg_break_wait_sec,
            end_reason            = rpt.end_reason,
            efficiency_pct        = rpt.efficiency_pct,
            tasks_reviewed        = rpt.tasks_with_progress,
            total_progress_gained = rpt.total_progress_gained,
        )

    @staticmethod
    def _parse_ts(ts_str: str) -> datetime:
        try:
            return datetime.fromisoformat(ts_str)
        except Exception:
            return datetime.now()

    def _resolve_title(self, task_id: Optional[str]) -> Optional[str]:
        if not task_id or not self._db:
            return None
        try:
            task = self._db.get_task_by_id(task_id)
            return task["title"] if task else None
        except Exception:
            return None
