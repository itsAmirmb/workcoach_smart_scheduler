"""
session_log_dialog.py
─────────────────────
Full session log & analytics viewer.

Tabs:
  1. Sessions List  — all sessions + key metrics (incl. pause reasons & progress)
  2. Session Detail — click any session → full breakdown
  3. Period Report  — 7 / 14 / 30 day aggregated stats
"""

from __future__ import annotations
from datetime import datetime
from core.date_utils import fmt_date, fmt_datetime as _fmt_dt_jalali

from PyQt5.QtCore    import Qt
from PyQt5.QtGui     import QFont, QColor
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTabWidget, QWidget, QScrollArea, QFrame, QTableWidget,
    QTableWidgetItem, QHeaderView, QComboBox,
)

from core.event_logger  import EventLogger, PAUSE_REASON_LABELS
from core.report_engine import ReportEngine, SessionReport, SessionSummary
from core.theme import Theme
from ui.base_dialog import BaseDialog

# ─────────────────────────────────────────────────────────────────────────────
# Style helpers
# ─────────────────────────────────────────────────────────────────────────────


def COLORS() -> dict:
    return {
        "green":  Theme.color("green"),
        "blue":   Theme.color("accent"),
        "orange": Theme.color("peach"),
        "red":    Theme.color("red"),
        "purple": Theme.color("lavender"),
        "gray":   Theme.color("text_muted"),
        "yellow": Theme.color("yellow"),
        "teal":   Theme.color("teal"),
    }


def _fmt_sec(sec: int) -> str:
    if sec < 60:
        return f"{sec}s"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m}m {s}s" if s else f"{m}m"
    h, m = divmod(m, 60)
    return f"{h}h {m}m"


def _fmt_dt(dt: datetime | None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    return dt.strftime(fmt) if dt else "—"


def _lbl(text: str, color: str, size: int = 11, bold: bool = False) -> QLabel:
    w = QLabel(text)
    w.setStyleSheet(
        f"color:{color}; font-size:{size}px;"
        f"font-weight:{'bold' if bold else 'normal'}; background:transparent;")
    return w


def _sep() -> QFrame:
    f = QFrame(); f.setObjectName("sep"); f.setFrameShape(QFrame.HLine)
    return f


def _card_widget(kv_pairs: list[tuple[str, str, str]]) -> QFrame:
    """Small stat cards row: [(label, value, color), ...]"""
    card = QFrame(); card.setObjectName("card")
    row  = QHBoxLayout(card); row.setContentsMargins(14, 10, 14, 10); row.setSpacing(20)
    for label, value, color in kv_pairs:
        col = QVBoxLayout(); col.setSpacing(2)
        lv  = QLabel(value)
        lv.setStyleSheet(f"color:{color}; font-size:17px; font-weight:bold;")
        lv.setAlignment(Qt.AlignCenter)
        ll  = QLabel(label)
        ll.setStyleSheet(f"color:{Theme.color('text_faint')}; font-size:10px;")
        ll.setAlignment(Qt.AlignCenter)
        col.addWidget(lv); col.addWidget(ll)
        row.addLayout(col)
    row.addStretch()
    return card


# ─────────────────────────────────────────────────────────────────────────────
# Shared Logic Mixin
# ─────────────────────────────────────────────────────────────────────────────

class _SessionLogMixin:
    """
    All tab-building and data-loading logic shared between
    SessionLogDialog (popup) and SessionLogWidget (embedded tab).

    Requires subclass to set self.logger, self.db, self.engine
    before calling _build_tabs(layout).
    """

    def _build_tabs(self, layout: QVBoxLayout):
        """Add title + tab widget + refresh button to *layout*."""
        title = QLabel("📊 Session Logs & Analytics")
        title.setFont(QFont("Segoe UI", 16, QFont.Bold))
        title.setStyleSheet(f"color:{Theme.color('accent')};")
        layout.addWidget(title)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_list_tab(),   "📋 Sessions")
        self.tabs.addTab(self._build_detail_tab(), "🔍 Detail")
        self.tabs.addTab(self._build_period_tab(), "📈 Period")
        layout.addWidget(self.tabs)

        bar   = QHBoxLayout()
        btn_r = QPushButton("🔄 Refresh"); btn_r.setObjectName("btn_secondary")
        btn_r.clicked.connect(self._load_list)
        bar.addWidget(btn_r); bar.addStretch()
        layout.addLayout(bar)

    # ── Tab 1: Session List ───────────────────────────────────────────────────

    def _build_list_tab(self) -> QWidget:
        w  = QWidget()
        vl = QVBoxLayout(w); vl.setContentsMargins(0, 8, 0, 0); vl.setSpacing(6)

        cols = ["Date", "Start", "End", "Duration", "Work Slots",
                "Pauses", "Reasons", "Total Pause", "Avg Wait",
                "Progress ✏️", "Efficiency", "Result"]
        self.tbl = QTableWidget(0, len(cols))
        self.tbl.setHorizontalHeaderLabels(cols)
        self.tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.setStyleSheet(f"QTableWidget{{alternate-background-color:{Theme.color('bg_mantle')};}}")
        self.tbl.doubleClicked.connect(self._on_double_click)
        vl.addWidget(self.tbl)

        hint = _lbl("💡 Double-click a row to view the full session detail", COLORS()["gray"])
        vl.addWidget(hint)
        return w

    def _load_list(self):
        self.tbl.setRowCount(0)
        summaries = self.engine.all_session_summaries()
        self.tbl.setRowCount(len(summaries))

        for row, s in enumerate(summaries):
            ec = COLORS()["green"] if s.end_reason == "completed" else COLORS()["red"]

            def cell(text, color=None, align=Qt.AlignCenter) -> QTableWidgetItem:
                if color is None:
                    color = Theme.color("text")
                it = QTableWidgetItem(text)
                it.setForeground(QColor(color))
                it.setTextAlignment(align)
                return it

            self.tbl.setItem(row, 0,  cell(fmt_date(self.db, s.started_at.date()) if s.started_at else "—",
                                           align=Qt.AlignLeft | Qt.AlignVCenter))
            self.tbl.setItem(row, 1,  cell(_fmt_dt(s.started_at, "%H:%M")))
            self.tbl.setItem(row, 2,  cell(_fmt_dt(s.ended_at,   "%H:%M")))
            self.tbl.setItem(row, 3,  cell(f"{s.duration_min}m"))
            self.tbl.setItem(row, 4,  cell(f"{s.work_slots_done}/{s.work_slots_total}",
                                           COLORS()["blue"]))
            # Pauses count
            pc = COLORS()["orange"] if s.pause_count > 0 else COLORS()["gray"]
            self.tbl.setItem(row, 5,  cell(str(s.pause_count), pc))
            # Reasons logged  e.g. "2/3"
            if s.pause_count > 0:
                r_txt   = f"{s.pause_reasons_logged}/{s.pause_count}"
                r_color = COLORS()["teal"] if s.pause_reasons_logged == s.pause_count \
                    else (COLORS()["yellow"] if s.pause_reasons_logged > 0 else COLORS()["gray"])
            else:
                r_txt, r_color = "—", COLORS()["gray"]
            self.tbl.setItem(row, 6,  cell(r_txt, r_color))
            self.tbl.setItem(row, 7,  cell(_fmt_sec(s.total_pause_sec),
                                           COLORS()["orange"] if s.total_pause_sec else COLORS()["gray"]))
            self.tbl.setItem(row, 8,  cell(_fmt_sec(int(s.avg_wait_sec))))
            # Progress
            if s.tasks_reviewed > 0:
                self.tbl.setItem(row, 9, cell(
                    f"{s.tasks_reviewed} tasks  +{s.total_progress_gained}%", COLORS()["green"]))
            else:
                self.tbl.setItem(row, 9, cell("—", COLORS()["gray"]))
            # Efficiency
            eff_c = (COLORS()["green"] if s.efficiency_pct >= 80 else
                     COLORS()["yellow"] if s.efficiency_pct >= 50 else COLORS()["red"])
            self.tbl.setItem(row, 10, cell(f"{s.efficiency_pct:.0f}%", eff_c))
            self.tbl.setItem(row, 11, cell(
                "✅ Done" if s.end_reason == "completed" else "⏹ Stopped", ec))

            self.tbl.item(row, 0).setData(Qt.UserRole, s.session_id)

        self._load_period()

    def _on_double_click(self, idx):
        item = self.tbl.item(idx.row(), 0)
        if item:
            self._show_detail(item.data(Qt.UserRole))

    # ── Tab 2: Session Detail ─────────────────────────────────────────────────

    def _build_detail_tab(self) -> QWidget:
        self._detail_widget = QWidget()
        vl = QVBoxLayout(self._detail_widget)
        hint = QLabel("Double-click a session in the list to view its full detail.")
        hint.setAlignment(Qt.AlignCenter)
        hint.setStyleSheet(f"color:{Theme.color('text_faint')}; font-size:13px; padding:40px;")
        vl.addWidget(hint)
        return self._detail_widget

    def _show_detail(self, sid: str):
        rpt = self.engine.session_report(sid)
        old = self.tabs.widget(1)
        new = self._render_detail(rpt)
        self.tabs.removeTab(1)
        self.tabs.insertTab(1, new, "🔍 Detail")
        self.tabs.setCurrentIndex(1)
        if old:
            old.deleteLater()

    def _render_detail(self, rpt: SessionReport) -> QScrollArea:
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget(); container.setStyleSheet("background:transparent;")
        vl = QVBoxLayout(container)
        vl.setContentsMargins(8, 8, 8, 16); vl.setSpacing(12)

        # ── Header ────────────────────────────────────────────────────────────
        h = QHBoxLayout()
        h.addWidget(_lbl(f"Session  {rpt.session_id}", COLORS()["blue"], 14, True))
        h.addStretch()
        ec = COLORS()["green"] if rpt.end_reason == "completed" else COLORS()["red"]
        h.addWidget(_lbl(
            "✅ Completed" if rpt.end_reason == "completed" else "⏹ Stopped early",
            ec, 12, True))
        vl.addLayout(h)
        vl.addWidget(_sep())

        # ── Overview cards ────────────────────────────────────────────────────
        vl.addWidget(_card_widget([
            ("🕐 Start",        _fmt_dt(rpt.started_at, "%H:%M:%S"), COLORS()["blue"]),
            ("🕐 End",          _fmt_dt(rpt.ended_at,   "%H:%M:%S"), COLORS()["blue"]),
            ("⏱ Duration",      _fmt_sec(rpt.session_duration_sec),  COLORS()["purple"]),
            ("💼 Work Slots",   f"{rpt.work_slots_done}/{rpt.work_slots_total}", COLORS()["green"]),
            ("⏸ Pauses",        str(rpt.pause_count),                COLORS()["orange"]),
            ("⏳ Total Paused", _fmt_sec(rpt.total_pause_sec),        COLORS()["orange"]),
            ("⚡ Efficiency",   f"{rpt.efficiency_pct:.0f}%",         COLORS()["yellow"]),
        ]))

        # ── Pauses ────────────────────────────────────────────────────────────
        if rpt.pauses:
            vl.addWidget(_sep())
            logged   = rpt.pause_reasons_logged
            total_p  = rpt.pause_count
            hdr_text = f"⏸ Pauses  ({total_p}  ·  {logged}/{total_p} reasons logged)"
            vl.addWidget(_lbl(hdr_text, COLORS()["orange"], 13, True))

            for i, p in enumerate(rpt.pauses, 1):
                # Row 1: timing
                r1 = QHBoxLayout(); r1.setSpacing(12)
                r1.addWidget(_lbl(f"#{i}", COLORS()["gray"], 11))
                r1.addWidget(_lbl(f"Paused: {_fmt_dt(p.paused_at, '%H:%M:%S')}",
                                  COLORS()["blue"], 11))
                r1.addWidget(_lbl(
                    f"Resumed: {_fmt_dt(p.resumed_at, '%H:%M:%S')}"
                    if p.resumed_at else "Never resumed",
                    COLORS()["gray"], 11))
                r1.addWidget(_lbl(f"Duration: {_fmt_sec(p.duration_sec)}",
                                  COLORS()["orange"], 11, True))
                if p.slot_type:
                    r1.addWidget(_lbl(f"[{p.slot_type.replace('_',' ')}]",
                                      COLORS()["gray"], 10))
                r1.addStretch()
                vl.addLayout(r1)

                # Row 2: reason (if logged)
                if p.reason_category:
                    r2 = QHBoxLayout(); r2.setSpacing(8)
                    r2.addSpacing(20)   # indent
                    r2.addWidget(_lbl("↳ Reason:", COLORS()["gray"], 10))
                    r2.addWidget(_lbl(p.reason_label or p.reason_category,
                                      COLORS()["teal"], 11, True))
                    if p.reason_notes:
                        r2.addWidget(_lbl(f'"{p.reason_notes}"', COLORS()["gray"], 11))
                    r2.addStretch()
                    vl.addLayout(r2)
                else:
                    r2 = QHBoxLayout()
                    r2.addSpacing(20)
                    r2.addWidget(_lbl("↳ No reason logged", COLORS()["gray"], 10))
                    r2.addStretch()
                    vl.addLayout(r2)

        # ── Break waits ───────────────────────────────────────────────────────
        if rpt.break_waits:
            vl.addWidget(_sep())
            avg_w = int(rpt.avg_break_wait_sec)
            max_w = rpt.max_break_wait_sec
            vl.addWidget(_lbl(
                f"☕ Break Wait Times  (avg: {_fmt_sec(avg_w)}  ·  max: {_fmt_sec(max_w)})",
                COLORS()["purple"], 13, True))
            for i, w in enumerate(rpt.break_waits, 1):
                row = QHBoxLayout(); row.setSpacing(12)
                row.addWidget(_lbl(f"#{i}", COLORS()["gray"], 11))
                row.addWidget(_lbl("☕ Short" if "short" in w.break_type else "🌙 Long",
                                   COLORS()["gray"], 11))
                row.addWidget(_lbl(f"Waited: {_fmt_sec(w.wait_duration_sec)}",
                                   COLORS()["purple"], 11, True))
                row.addWidget(_lbl(
                    f"Ready at: {_fmt_dt(w.ready_at, '%H:%M:%S')}"
                    if w.ready_at else "Never confirmed", COLORS()["gray"], 11))
                row.addStretch()
                vl.addLayout(row)

        # ── Slot timeline ─────────────────────────────────────────────────────
        if rpt.slots:
            vl.addWidget(_sep())
            vl.addWidget(_lbl("📅 Slot Timeline", COLORS()["blue"], 13, True))
            type_colors = {"work": COLORS()["blue"], "short_break": COLORS()["green"],
                           "long_break": COLORS()["purple"]}
            type_icons  = {"work": "💼", "short_break": "☕", "long_break": "🌙"}
            outcome_c   = {"completed": COLORS()["green"], "skipped": COLORS()["yellow"],
                           "interrupted": COLORS()["red"]}
            for s in rpt.slots:
                row = QHBoxLayout(); row.setSpacing(10)
                tc  = type_colors.get(s.slot_type, COLORS()["gray"])
                ic  = type_icons.get(s.slot_type, "▪")
                lbl_type = _lbl(
                    f"{ic} #{s.slot_index} {s.slot_type.replace('_',' ').title()}", tc, 11)
                lbl_type.setFixedWidth(170)
                row.addWidget(lbl_type)
                if s.task_title:
                    row.addWidget(_lbl(s.task_title, COLORS()["gray"], 11))
                row.addWidget(_lbl(_fmt_dt(s.started_at, "%H:%M:%S"), COLORS()["gray"], 11))
                row.addWidget(_lbl("→", COLORS()["gray"], 11))
                row.addWidget(_lbl(
                    _fmt_dt(s.ended_at, "%H:%M:%S") if s.ended_at else "—",
                    COLORS()["gray"], 11))
                row.addWidget(_lbl(
                    f"({_fmt_sec(s.actual_duration_sec)} / {s.planned_duration_min}m)",
                    COLORS()["gray"], 10))
                row.addWidget(_lbl(s.outcome.upper(),
                                   outcome_c.get(s.outcome, COLORS()["gray"]), 10, True))
                row.addStretch()
                vl.addLayout(row)

        # ── Manual Progress Entries ───────────────────────────────────────────
        if rpt.progress_entries:
            vl.addWidget(_sep())
            n       = rpt.tasks_with_progress
            gained  = rpt.total_progress_gained
            n_done  = rpt.tasks_completed_manually
            avg_d   = rpt.avg_progress_delta
            parts   = [f"{n} task{'s' if n != 1 else ''}"]
            if gained > 0: parts.append(f"+{gained}% total")
            if avg_d:      parts.append(f"avg {avg_d:+.0f}%/task")
            if n_done:     parts.append(f"{n_done} completed ✅")
            vl.addWidget(_lbl("✏️ Manual Progress  (" + "  ·  ".join(parts) + ")",
                               COLORS()["green"], 13, True))
            for entry in rpt.progress_entries:
                row = QHBoxLayout(); row.setSpacing(12)
                name = _lbl(f"📌 {entry.task_title}", COLORS()["gray"], 11)
                name.setFixedWidth(200)
                row.addWidget(name)
                row.addWidget(_lbl(f"{entry.progress_before}%", COLORS()["gray"], 11))
                row.addWidget(_lbl("→", COLORS()["gray"], 11))
                row.addWidget(_lbl(f"{entry.progress_after}%", COLORS()["blue"], 11, True))
                dc = COLORS()["green"] if entry.delta > 0 else (
                     COLORS()["red"] if entry.delta < 0 else COLORS()["gray"])
                row.addWidget(_lbl(
                    f"(+{entry.delta}%)" if entry.delta >= 0 else f"({entry.delta}%)",
                    dc, 11, True))
                if entry.marked_done:
                    row.addWidget(_lbl("  ✅ DONE", COLORS()["green"], 11, True))
                row.addStretch()
                vl.addLayout(row)
        elif rpt.work_slots_done > 0:
            vl.addWidget(_sep())
            vl.addWidget(_lbl("✏️ Manual Progress  —  review dialog was skipped",
                               COLORS()["gray"], 12))

        vl.addStretch()
        scroll.setWidget(container)
        return scroll

    # ── Tab 3: Period Report ──────────────────────────────────────────────────

    def _build_period_tab(self) -> QWidget:
        w  = QWidget()
        vl = QVBoxLayout(w); vl.setContentsMargins(0, 8, 0, 0); vl.setSpacing(10)

        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel("Show last:"))
        self.cmb_period = QComboBox()
        for label, val in [("7 days", 7), ("14 days", 14), ("30 days", 30)]:
            self.cmb_period.addItem(label, val)
        btn_go = QPushButton("Apply"); btn_go.setObjectName("btn_secondary")
        btn_go.clicked.connect(self._load_period)
        ctrl.addWidget(self.cmb_period); ctrl.addWidget(btn_go); ctrl.addStretch()
        vl.addLayout(ctrl)

        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self._period_container = QWidget()
        self._period_container.setStyleSheet("background:transparent;")
        self._period_vl = QVBoxLayout(self._period_container)
        self._period_vl.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(self._period_container)
        vl.addWidget(scroll)
        return w

    def _load_period(self):
        days = self.cmb_period.currentData() if hasattr(self, "cmb_period") else 7
        p    = self.engine.period_report(days=days)

        # Clear
        while self._period_vl.count():
            item = self._period_vl.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # Summary cards
        pause_reason_display = (
            PAUSE_REASON_LABELS.get(p.most_common_pause_reason, p.most_common_pause_reason)
            if p.most_common_pause_reason else "—"
        )
        self._period_vl.addWidget(_card_widget([
            ("📅 Sessions",           str(p.total_sessions),                       COLORS()["blue"]),
            ("💼 Total Work",          f"{p.total_work_min}m",                      COLORS()["green"]),
            ("⏱ Avg Session",          f"{p.avg_session_min:.0f}m",                COLORS()["purple"]),
            ("⏸ Avg Pauses/Ses",       f"{p.avg_pauses_per_session:.1f}",          COLORS()["orange"]),
            ("⏳ Avg Pause",           _fmt_sec(int(p.avg_pause_duration_sec)),     COLORS()["orange"]),
            ("☕ Avg Break Wait",      _fmt_sec(int(p.avg_break_wait_sec)),         COLORS()["purple"]),
            ("✏️ Avg Progress/Ses",    f"+{p.avg_progress_per_session:.0f}%",       COLORS()["green"]),
            ("🏆 Best Day",            p.most_productive_day or "—",                COLORS()["yellow"]),
        ]))

        # Callout cards
        callouts = []
        if p.most_improved_task:
            callouts.append(("🥇 Most improved task", p.most_improved_task, COLORS()["green"]))
        if p.most_common_pause_reason:
            callouts.append(("⏸ Top pause reason", pause_reason_display, COLORS()["orange"]))
        if callouts:
            row = QHBoxLayout(); row.setSpacing(10)
            for label, value, color in callouts:
                c = QFrame(); c.setObjectName("card")
                cl = QHBoxLayout(c); cl.setContentsMargins(14, 10, 14, 10); cl.setSpacing(8)
                cl.addWidget(_lbl(label + ":", COLORS()["gray"], 11))
                cl.addWidget(_lbl(value, color, 12, True))
                cl.addStretch()
                row.addWidget(c)
            self._period_vl.addLayout(row)

        if not p.sessions:
            lbl = QLabel(f"No sessions found in the last {days} days.")
            lbl.setStyleSheet(f"color:{Theme.color('text_faint')}; font-size:13px; padding:20px;")
            lbl.setAlignment(Qt.AlignCenter)
            self._period_vl.addWidget(lbl)
        else:
            self._period_vl.addWidget(_sep())
            self._period_vl.addWidget(
                _lbl(f"Sessions — last {days} days", COLORS()["gray"], 11))
            for s in p.sessions:
                row = QHBoxLayout(); row.setSpacing(14)
                row.addWidget(_lbl(_fmt_dt_jalali(self.db, s.started_at) if s.started_at else "—",
                                   COLORS()["gray"], 11))
                row.addWidget(_lbl(f"{s.work_slots_done}/{s.work_slots_total} slots",
                                   COLORS()["blue"], 11))
                # pause summary
                if s.pause_count > 0:
                    row.addWidget(_lbl(
                        f"⏸ {s.pause_count}  ({s.pause_reasons_logged} reasons)",
                        COLORS()["orange"], 11))
                row.addWidget(_lbl(f"{s.efficiency_pct:.0f}% eff", COLORS()["yellow"], 11))
                if s.tasks_reviewed > 0:
                    row.addWidget(_lbl(
                        f"✏️ {s.tasks_reviewed} tasks +{s.total_progress_gained}%",
                        COLORS()["green"], 11))
                ec = COLORS()["green"] if s.end_reason == "completed" else COLORS()["red"]
                row.addWidget(_lbl(s.end_reason, ec, 11))
                row.addStretch()
                self._period_vl.addLayout(row)

        self._period_vl.addStretch()


# ─────────────────────────────────────────────────────────────────────────────
# Dialog (popup — backward compatible)
# ─────────────────────────────────────────────────────────────────────────────

class SessionLogDialog(_SessionLogMixin, BaseDialog):

    def __init__(self, logger: EventLogger, db=None, parent=None):
        super().__init__(parent, title="Session Logs & Analytics", icon="📊", show_minimize=True)
        self.logger = logger
        self.db     = db
        self.engine = ReportEngine(logger, db=db)

        self.setMinimumSize(960, 640)
        self.setStyleSheet(Theme.get("log"))
        self._build()
        self._load_list()

    def _build(self):
        main = self.content_layout
        main.setContentsMargins(20, 16, 20, 16); main.setSpacing(12)
        self._build_tabs(main)

        # Close button — dialog only
        bar   = QHBoxLayout()
        btn_c = QPushButton("Close"); btn_c.setObjectName("btn_primary")
        btn_c.clicked.connect(self.accept)
        bar.addStretch(); bar.addWidget(btn_c)
        main.addLayout(bar)


# ─────────────────────────────────────────────────────────────────────────────
# Embeddable Widget (for use inside a tab/panel — no dialog chrome)
# ─────────────────────────────────────────────────────────────────────────────

class SessionLogWidget(_SessionLogMixin, QWidget):
    """Drop-in widget version — embed directly into any QTabWidget or layout."""

    def __init__(self, logger: EventLogger, db=None, parent=None):
        super().__init__(parent)
        self.logger = logger
        self.db     = db
        self.engine = ReportEngine(logger, db=db)

        self.setStyleSheet(Theme.get("log"))
        main = QVBoxLayout(self)
        main.setContentsMargins(20, 16, 20, 16); main.setSpacing(12)
        self._build_tabs(main)
        self._load_list()

    def refresh_theme(self):
        """Re-apply theme styles — call this whenever the app theme changes."""
        self.setStyleSheet(Theme.get("log"))
        if hasattr(self, "tbl"):
            self.tbl.setStyleSheet(
                f"QTableWidget{{alternate-background-color:{Theme.color('bg_mantle')};}}"
            )
        self._load_list()


# ─────────────────────────────────────────────────────────────────────────────
# Factory — used by panel.py: build_session_log_widget(...)
# ─────────────────────────────────────────────────────────────────────────────

def build_session_log_widget(logger: EventLogger, db=None, parent=None) -> SessionLogWidget:
    """Return an embeddable SessionLogWidget — called by panel._build_logs_tab()."""
    return SessionLogWidget(logger, db=db, parent=parent)