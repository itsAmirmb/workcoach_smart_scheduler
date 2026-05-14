"""
report_engine.py
────────────────
Derives structured reports from raw EventLogger events.

All reports are computed on-demand from events — nothing is pre-stored.
This is the "read model" in Event Sourcing terminology.

Public API:
    engine = ReportEngine(event_logger)
    engine.session_report(session_id)   → SessionReport
    engine.period_report(days=7)        → PeriodReport
    engine.all_session_summaries()      → list[SessionSummary]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime   import datetime, timedelta
from typing     import Optional

from event_logger import EventLogger, E


# ─────────────────────────────────────────────────────────────────────────────
# Data classes (what the UI receives)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class PauseEvent:
    paused_at:          datetime
    resumed_at:         Optional[datetime]
    duration_sec:       int        # 0 if session ended while paused

@dataclass
class BreakWaitEvent:
    break_type:         str        # "short_break" | "long_break"
    waiting_since:      datetime
    ready_at:           Optional[datetime]
    wait_duration_sec:  int        # 0 if session ended while waiting

@dataclass
class SlotRecord:
    slot_index:         int
    slot_type:          str        # "work" | "short_break" | "long_break"
    task_id:            Optional[str]
    task_title:         Optional[str]
    planned_duration_min: int
    started_at:         datetime
    ended_at:           Optional[datetime]
    actual_duration_sec: int
    outcome:            str        # "completed" | "skipped" | "interrupted"

@dataclass
class SessionReport:
    """Detailed report for a single session."""
    session_id:         str
    started_at:         Optional[datetime]
    ended_at:           Optional[datetime]
    end_reason:         str                  # "completed" | "stopped" | "unknown"

    # Slots
    slots:              list[SlotRecord]     = field(default_factory=list)
    work_slots_done:    int                  = 0
    work_slots_total:   int                  = 0
    work_seconds_actual: int                 = 0

    # Pauses
    pauses:             list[PauseEvent]     = field(default_factory=list)
    total_pause_sec:    int                  = 0
    pause_count:        int                  = 0

    # Break wait
    break_waits:        list[BreakWaitEvent] = field(default_factory=list)
    avg_break_wait_sec: float                = 0.0
    max_break_wait_sec: int                  = 0

    # Skips
    skipped_slots:      int                  = 0

    # Derived
    session_duration_sec: int                = 0   # wall-clock (includes pauses & waits)
    active_work_sec:      int                = 0   # only running time on work slots
    efficiency_pct:       float              = 0.0 # active_work / planned_work * 100

@dataclass
class SessionSummary:
    """One-line summary for session list view."""
    session_id:       str
    started_at:       Optional[datetime]
    ended_at:         Optional[datetime]
    duration_min:     int
    work_slots_done:  int
    work_slots_total: int
    pause_count:      int
    total_pause_sec:  int
    avg_wait_sec:     float
    end_reason:       str
    efficiency_pct:   float

@dataclass
class PeriodReport:
    """Aggregated stats over N days."""
    days:               int
    total_sessions:     int
    total_work_min:     int
    avg_session_min:    float
    avg_pauses_per_session: float
    avg_pause_duration_sec: float
    avg_break_wait_sec: float
    most_productive_day: Optional[str]   # e.g. "Monday"
    sessions:           list[SessionSummary] = field(default_factory=list)


# ─────────────────────────────────────────────────────────────────────────────
# ReportEngine
# ─────────────────────────────────────────────────────────────────────────────

class ReportEngine:

    def __init__(self, logger: EventLogger, db=None):
        self._logger = logger
        self._db     = db   # optional — used to resolve task titles

    # ── Public ────────────────────────────────────────────────────────────────

    def session_report(self, session_id: str) -> SessionReport:
        events = self._logger.read_session(session_id)
        return self._build_session_report(session_id, events)

    def all_session_summaries(self, limit: int = 100) -> list[SessionSummary]:
        sid_list = self._logger.session_ids_recent(limit)
        summaries = []
        for sid in sid_list:
            events = self._logger.read_session(sid)
            rpt    = self._build_session_report(sid, events)
            summaries.append(self._to_summary(rpt))
        return summaries

    def period_report(self, days: int = 7) -> PeriodReport:
        cutoff    = datetime.now() - timedelta(days=days)
        events    = self._logger.read_range(cutoff, datetime.now())
        sid_set   = dict.fromkeys(e["session_id"] for e in events)   # ordered unique

        summaries: list[SessionSummary] = []
        for sid in sid_set:
            ses_events = [e for e in events if e["session_id"] == sid]
            rpt        = self._build_session_report(sid, ses_events)
            summaries.append(self._to_summary(rpt))

        if not summaries:
            return PeriodReport(days=days, total_sessions=0, total_work_min=0,
                                avg_session_min=0, avg_pauses_per_session=0,
                                avg_pause_duration_sec=0, avg_break_wait_sec=0,
                                most_productive_day=None, sessions=[])

        total_work_min = sum(s.duration_min for s in summaries)
        avg_session    = total_work_min / len(summaries)
        avg_pauses     = sum(s.pause_count for s in summaries) / len(summaries)
        all_pause_secs = [p for s in summaries for p in [s.total_pause_sec] if s.pause_count]
        avg_pause_dur  = sum(all_pause_secs) / max(len(all_pause_secs), 1)
        all_waits      = [s.avg_wait_sec for s in summaries if s.avg_wait_sec > 0]
        avg_wait       = sum(all_waits) / max(len(all_waits), 1)

        # most productive day of week
        day_work: dict[str, int] = {}
        for s in summaries:
            if s.started_at:
                day = s.started_at.strftime("%A")
                day_work[day] = day_work.get(day, 0) + s.duration_min
        best_day = max(day_work, key=day_work.get) if day_work else None

        return PeriodReport(
            days=days, total_sessions=len(summaries),
            total_work_min=total_work_min, avg_session_min=avg_session,
            avg_pauses_per_session=avg_pauses, avg_pause_duration_sec=avg_pause_dur,
            avg_break_wait_sec=avg_wait, most_productive_day=best_day,
            sessions=summaries,
        )

    # ── Internal builders ─────────────────────────────────────────────────────

    def _build_session_report(self, session_id: str, events: list[dict]) -> SessionReport:
        rpt = SessionReport(session_id=session_id, started_at=None, ended_at=None,
                            end_reason="unknown")

        # ── Pass 1: extract timestamps and basic facts ────────────────────────
        pause_start: Optional[datetime] = None
        wait_start:  Optional[datetime] = None
        wait_break_type: str            = ""

        slot_start_map: dict[int, datetime] = {}   # slot_index → start time
        active_slots:   dict[int, SlotRecord] = {}

        for ev in events:
            ts   = self._parse_ts(ev["ts"])
            etype = ev["type"]
            data  = ev.get("data", {})

            if etype == E.SESSION_START:
                rpt.started_at         = ts
                rpt.work_slots_total   = data.get("total_work_slots", 0)

            elif etype == E.SESSION_END:
                rpt.ended_at   = ts
                rpt.end_reason = data.get("reason", "unknown")

            elif etype == E.STOP:
                rpt.ended_at   = ts
                rpt.end_reason = "stopped"

            elif etype == E.SLOT_START:
                idx = data.get("slot_index", -1)
                slot_start_map[idx] = ts
                task_id    = data.get("task_id")
                task_title = self._resolve_title(task_id)
                rec = SlotRecord(
                    slot_index           = idx,
                    slot_type            = data.get("slot_type", "work"),
                    task_id              = task_id,
                    task_title           = task_title,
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
                    rec.outcome             = "completed" if etype == E.SLOT_COMPLETE else "skipped"
                    if rec.slot_type == "work" and etype == E.SLOT_COMPLETE:
                        rpt.work_slots_done += 1

            elif etype == E.PAUSE:
                pause_start = ts

            elif etype == E.RESUME:
                dur = data.get("pause_duration_sec", 0)
                if pause_start:
                    actual_dur = int((ts - pause_start).total_seconds())
                    dur        = actual_dur if actual_dur > 0 else dur
                    rpt.pauses.append(PauseEvent(
                        paused_at=pause_start, resumed_at=ts, duration_sec=dur))
                    rpt.total_pause_sec += dur
                    pause_start = None

            elif etype == E.BREAK_WAITING:
                wait_start      = ts
                wait_break_type = data.get("break_type", "short_break")

            elif etype == E.USER_READY:
                dur = data.get("wait_duration_sec", 0)
                if wait_start:
                    actual_dur = int((ts - wait_start).total_seconds())
                    dur        = actual_dur if actual_dur > 0 else dur
                    rpt.break_waits.append(BreakWaitEvent(
                        break_type=wait_break_type, waiting_since=wait_start,
                        ready_at=ts, wait_duration_sec=dur))
                    wait_start = None

        # ── Handle session that ended while paused/waiting ────────────────────
        if pause_start and rpt.ended_at:
            dur = int((rpt.ended_at - pause_start).total_seconds())
            rpt.pauses.append(PauseEvent(paused_at=pause_start, resumed_at=None, duration_sec=dur))
            rpt.total_pause_sec += dur

        if wait_start and rpt.ended_at:
            dur = int((rpt.ended_at - wait_start).total_seconds())
            rpt.break_waits.append(BreakWaitEvent(
                break_type=wait_break_type, waiting_since=wait_start,
                ready_at=None, wait_duration_sec=dur))

        # ── Derived metrics ───────────────────────────────────────────────────
        rpt.pause_count   = len(rpt.pauses)
        rpt.skipped_slots = sum(1 for s in rpt.slots if s.outcome == "skipped")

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
            (rpt.active_work_sec / planned_work_sec * 100) if planned_work_sec > 0 else 0.0
        )
        rpt.work_seconds_actual = rpt.active_work_sec

        return rpt

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _to_summary(rpt: SessionReport) -> SessionSummary:
        return SessionSummary(
            session_id       = rpt.session_id,
            started_at       = rpt.started_at,
            ended_at         = rpt.ended_at,
            duration_min     = rpt.session_duration_sec // 60,
            work_slots_done  = rpt.work_slots_done,
            work_slots_total = rpt.work_slots_total,
            pause_count      = rpt.pause_count,
            total_pause_sec  = rpt.total_pause_sec,
            avg_wait_sec     = rpt.avg_break_wait_sec,
            end_reason       = rpt.end_reason,
            efficiency_pct   = rpt.efficiency_pct,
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
