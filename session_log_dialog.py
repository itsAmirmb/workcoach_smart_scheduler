"""
session_log_dialog.py
─────────────────────
Full session log & analytics viewer.

Tabs:
  1. Sessions List  — all sessions with key metrics
  2. Session Detail — click any session → full breakdown
  3. Period Report  — 7 / 14 / 30 day aggregated stats
"""

from __future__ import annotations

from datetime import datetime

from PyQt5.QtCore    import Qt, QTimer
from PyQt5.QtGui     import QFont, QColor
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTabWidget, QWidget, QScrollArea, QFrame, QTableWidget,
    QTableWidgetItem, QHeaderView, QComboBox, QSplitter,
    QTextEdit,
)

from event_logger  import EventLogger
from report_engine import ReportEngine, SessionReport, SessionSummary


# ─────────────────────────────────────────────────────────────────────────────
# Style
# ─────────────────────────────────────────────────────────────────────────────

STYLE = """
QDialog, QWidget       { background:#1e1e2e; color:#cdd6f4; font-family:'Segoe UI'; }
QTabWidget::pane       { border:1px solid #313244; border-radius:8px; }
QTabBar::tab           { background:#313244; color:#a6adc8; padding:8px 18px;
                         border-radius:6px 6px 0 0; margin-right:2px; }
QTabBar::tab:selected  { background:#45475a; color:#cdd6f4; }
QScrollArea            { background:transparent; border:none; }
QLabel                 { background:transparent; }
QTableWidget           { background:#181825; border:none; gridline-color:#313244;
                         selection-background-color:#313244; }
QTableWidget::item     { padding:6px; border-bottom:1px solid #313244; }
QHeaderView::section   { background:#313244; color:#a6adc8; padding:8px;
                         border:none; font-weight:bold; }
QComboBox              { background:#313244; color:#cdd6f4;
                         border:1px solid #45475a; border-radius:6px; padding:5px; }
QComboBox::drop-down   { border:none; }
QPushButton#btn_primary {
    background:#89b4fa; color:#1e1e2e; border:none;
    border-radius:8px; padding:8px 20px; font-weight:bold;
}
QPushButton#btn_primary:hover { background:#b4d0fa; }
QPushButton#btn_secondary {
    background:#313244; color:#cdd6f4; border:none;
    border-radius:8px; padding:8px 16px;
}
QPushButton#btn_secondary:hover { background:#45475a; }
QFrame#card  { background:#313244; border-radius:10px; }
QFrame#sep   { background:#45475a; max-height:1px; }
QTextEdit    { background:#181825; border:none; color:#cdd6f4;
               font-family:'Consolas','Courier New'; font-size:12px; }
"""

COLORS = {
    "green":  "#a6e3a1",
    "blue":   "#89b4fa",
    "orange": "#fab387",
    "red":    "#f38ba8",
    "purple": "#cba6f7",
    "gray":   "#6c7086",
    "yellow": "#f9e2af",
}


def _fmt_sec(sec: int) -> str:
    """Format seconds → '2m 15s' or '1h 3m'."""
    if sec < 60:
        return f"{sec}s"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m}m {s}s" if s else f"{m}m"
    h, m = divmod(m, 60)
    return f"{h}h {m}m"


def _fmt_dt(dt: datetime | None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    return dt.strftime(fmt) if dt else "—"


def _color_label(text: str, color: str, size: int = 11, bold: bool = False) -> QLabel:
    lbl = QLabel(text)
    weight = "bold" if bold else "normal"
    lbl.setStyleSheet(
        f"color:{color}; font-size:{size}px; font-weight:{weight}; background:transparent;")
    return lbl


def _sep() -> QFrame:
    f = QFrame(); f.setObjectName("sep"); f.setFrameShape(QFrame.HLine)
    return f


# ─────────────────────────────────────────────────────────────────────────────
# Main Dialog
# ─────────────────────────────────────────────────────────────────────────────

class SessionLogDialog(QDialog):

    def __init__(self, logger: EventLogger, db=None, parent=None):
        super().__init__(parent)
        self.logger = logger
        self.engine = ReportEngine(logger, db=db)
        self._selected_sid: str | None = None

        self.setWindowTitle("📊 Session Logs & Analytics")
        self.setMinimumSize(900, 620)
        self.setWindowFlags(Qt.Window | Qt.WindowCloseButtonHint)
        self.setStyleSheet(STYLE)
        self._build()
        self._load_list()

    # ── Build UI ──────────────────────────────────────────────────────────────

    def _build(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(20, 16, 20, 16)
        main.setSpacing(12)

        # Title
        title = QLabel("📊 Session Logs & Analytics")
        title.setFont(QFont("Segoe UI", 16, QFont.Bold))
        title.setStyleSheet("color:#89b4fa;")
        main.addWidget(title)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_list_tab(),   "📋 Sessions")
        self.tabs.addTab(self._build_detail_tab(), "🔍 Detail")
        self.tabs.addTab(self._build_period_tab(), "📈 Period Report")
        main.addWidget(self.tabs)

        # Bottom bar
        bar = QHBoxLayout()
        btn_refresh = QPushButton("🔄 Refresh")
        btn_refresh.setObjectName("btn_secondary")
        btn_refresh.clicked.connect(self._load_list)
        btn_close = QPushButton("Close")
        btn_close.setObjectName("btn_primary")
        btn_close.clicked.connect(self.accept)
        bar.addWidget(btn_refresh); bar.addStretch(); bar.addWidget(btn_close)
        main.addLayout(bar)

    # ── Tab 1: Session List ───────────────────────────────────────────────────

    def _build_list_tab(self) -> QWidget:
        w = QWidget()
        vl = QVBoxLayout(w); vl.setContentsMargins(0, 8, 0, 0); vl.setSpacing(8)

        cols = ["Date", "Start", "End", "Duration",
                "Work Slots", "Pauses", "Total Pause", "Avg Wait",
                "Efficiency", "Progress ✏️", "Result"]
        self.tbl = QTableWidget(0, len(cols))
        self.tbl.setHorizontalHeaderLabels(cols)
        self.tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.setStyleSheet(
            "QTableWidget {alternate-background-color:#1e1e2e;}"
        )
        self.tbl.doubleClicked.connect(self._on_row_double_click)
        vl.addWidget(self.tbl)

        hint = QLabel("💡 Double-click a row to see full session detail")
        hint.setStyleSheet("color:#6c7086; font-size:11px;")
        vl.addWidget(hint)
        return w

    def _load_list(self):
        self.tbl.setRowCount(0)
        summaries = self.engine.all_session_summaries()
        self.tbl.setRowCount(len(summaries))

        for row, s in enumerate(summaries):
            end_color = COLORS["green"] if s.end_reason == "completed" else COLORS["red"]

            def cell(text: str, color: str = "#cdd6f4", align=Qt.AlignCenter) -> QTableWidgetItem:
                item = QTableWidgetItem(text)
                item.setForeground(QColor(color))
                item.setTextAlignment(align)
                return item

            date_str = _fmt_dt(s.started_at, "%Y-%m-%d")
            self.tbl.setItem(row, 0, cell(date_str,                          align=Qt.AlignLeft | Qt.AlignVCenter))
            self.tbl.setItem(row, 1, cell(_fmt_dt(s.started_at, "%H:%M")))
            self.tbl.setItem(row, 2, cell(_fmt_dt(s.ended_at,   "%H:%M")))
            self.tbl.setItem(row, 3, cell(f"{s.duration_min}m"))
            self.tbl.setItem(row, 4, cell(f"{s.work_slots_done}/{s.work_slots_total}",
                                          COLORS["blue"]))
            self.tbl.setItem(row, 5, cell(str(s.pause_count),
                                          COLORS["orange"] if s.pause_count > 0 else COLORS["gray"]))
            self.tbl.setItem(row, 6, cell(_fmt_sec(s.total_pause_sec),
                                          COLORS["orange"] if s.total_pause_sec > 0 else COLORS["gray"]))
            self.tbl.setItem(row, 7, cell(_fmt_sec(int(s.avg_wait_sec))))
            eff_color = COLORS["green"] if s.efficiency_pct >= 80 else (
                COLORS["yellow"] if s.efficiency_pct >= 50 else COLORS["red"])
            self.tbl.setItem(row, 8, cell(f"{s.efficiency_pct:.0f}%", eff_color))

            # Progress column — shows "N tasks · +X%" or "—"
            if s.tasks_reviewed > 0:
                prog_text  = f"{s.tasks_reviewed} tasks  +{s.total_progress_gained}%"
                prog_color = COLORS["green"]
            else:
                prog_text  = "—"
                prog_color = COLORS["gray"]
            self.tbl.setItem(row, 9, cell(prog_text, prog_color))

            self.tbl.setItem(row, 10, cell(
                "✅ Done" if s.end_reason == "completed" else "⏹ Stopped",
                end_color))

            # store session_id in row 0
            self.tbl.item(row, 0).setData(Qt.UserRole, s.session_id)

        self._load_period()

    def _on_row_double_click(self, idx):
        item = self.tbl.item(idx.row(), 0)
        if item:
            sid = item.data(Qt.UserRole)
            self._show_detail(sid)

    # ── Tab 2: Session Detail ─────────────────────────────────────────────────

    def _build_detail_tab(self) -> QWidget:
        self._detail_widget = QWidget()
        vl = QVBoxLayout(self._detail_widget)
        vl.setContentsMargins(0, 8, 0, 0); vl.setSpacing(0)

        hint = QLabel("Double-click a session in the list to view its full detail.")
        hint.setAlignment(Qt.AlignCenter)
        hint.setStyleSheet("color:#6c7086; font-size:13px; padding:40px;")
        vl.addWidget(hint)
        return self._detail_widget

    def _show_detail(self, sid: str):
        rpt = self.engine.session_report(sid)
        # Replace detail tab content
        old = self.tabs.widget(1)
        new = self._render_detail(rpt)
        self.tabs.removeTab(1)
        self.tabs.insertTab(1, new, "🔍 Detail")
        self.tabs.setCurrentIndex(1)
        if old:
            old.deleteLater()

    def _render_detail(self, rpt: SessionReport) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        container.setStyleSheet("background:transparent;")
        vl = QVBoxLayout(container)
        vl.setContentsMargins(8, 8, 8, 16)
        vl.setSpacing(14)

        # ── Header ────────────────────────────────────────────────────────────
        h = QHBoxLayout()
        h.addWidget(_color_label(f"Session  {rpt.session_id}", COLORS["blue"], 14, True))
        h.addStretch()
        end_color = COLORS["green"] if rpt.end_reason == "completed" else COLORS["red"]
        h.addWidget(_color_label(
            "✅ Completed" if rpt.end_reason == "completed" else "⏹ Stopped early",
            end_color, 12, True))
        vl.addLayout(h)
        vl.addWidget(_sep())

        # ── Overview cards ────────────────────────────────────────────────────
        cards_row = QHBoxLayout(); cards_row.setSpacing(10)
        overview = [
            ("🕐 Start",        _fmt_dt(rpt.started_at, "%H:%M:%S"), COLORS["blue"]),
            ("🕐 End",          _fmt_dt(rpt.ended_at,   "%H:%M:%S"), COLORS["blue"]),
            ("⏱ Duration",      _fmt_sec(rpt.session_duration_sec),  COLORS["purple"]),
            ("💼 Work Slots",   f"{rpt.work_slots_done}/{rpt.work_slots_total}", COLORS["green"]),
            ("⏸ Pauses",        str(rpt.pause_count),               COLORS["orange"]),
            ("⏳ Total Paused", _fmt_sec(rpt.total_pause_sec),       COLORS["orange"]),
            ("⚡ Efficiency",   f"{rpt.efficiency_pct:.0f}%",        COLORS["yellow"]),
        ]
        for label, value, color in overview:
            card = QFrame(); card.setObjectName("card")
            cl = QVBoxLayout(card); cl.setContentsMargins(12, 10, 12, 10); cl.setSpacing(2)
            lbl_v = QLabel(value)
            lbl_v.setStyleSheet(f"color:{color}; font-size:18px; font-weight:bold;")
            lbl_v.setAlignment(Qt.AlignCenter)
            lbl_l = QLabel(label)
            lbl_l.setStyleSheet("color:#6c7086; font-size:10px;")
            lbl_l.setAlignment(Qt.AlignCenter)
            cl.addWidget(lbl_v); cl.addWidget(lbl_l)
            cards_row.addWidget(card)
        vl.addLayout(cards_row)

        # ── Pauses ────────────────────────────────────────────────────────────
        if rpt.pauses:
            vl.addWidget(_sep())
            vl.addWidget(_color_label(f"⏸ Pauses  ({rpt.pause_count})", COLORS["orange"], 13, True))
            for i, p in enumerate(rpt.pauses, 1):
                row = QHBoxLayout()
                row.addWidget(QLabel(f"#{i}"))
                row.addWidget(_color_label(f"Paused at: {_fmt_dt(p.paused_at, '%H:%M:%S')}",
                                           COLORS["blue"]))
                row.addWidget(_color_label(
                    f"Resumed: {_fmt_dt(p.resumed_at, '%H:%M:%S')}" if p.resumed_at
                    else "Never resumed (session ended)", COLORS["gray"]))
                row.addWidget(_color_label(f"Duration: {_fmt_sec(p.duration_sec)}",
                                           COLORS["orange"], bold=True))
                row.addStretch()
                vl.addLayout(row)

        # ── Break waits ───────────────────────────────────────────────────────
        if rpt.break_waits:
            vl.addWidget(_sep())
            avg_w = int(rpt.avg_break_wait_sec)
            max_w = rpt.max_break_wait_sec
            vl.addWidget(_color_label(
                f"☕ Break Wait Times  (avg: {_fmt_sec(avg_w)}  ·  max: {_fmt_sec(max_w)})",
                COLORS["purple"], 13, True))
            for i, w in enumerate(rpt.break_waits, 1):
                row = QHBoxLayout()
                row.addWidget(QLabel(f"#{i}"))
                btype = "☕ Short" if "short" in w.break_type else "🌙 Long"
                row.addWidget(_color_label(btype, COLORS["gray"]))
                row.addWidget(_color_label(f"Waited: {_fmt_sec(w.wait_duration_sec)}",
                                           COLORS["purple"], bold=True))
                row.addWidget(_color_label(
                    f"Ready at: {_fmt_dt(w.ready_at, '%H:%M:%S')}" if w.ready_at
                    else "Never confirmed (session ended)", COLORS["gray"]))
                row.addStretch()
                vl.addLayout(row)

        # ── Slot timeline ─────────────────────────────────────────────────────
        if rpt.slots:
            vl.addWidget(_sep())
            vl.addWidget(_color_label("📅 Slot Timeline", COLORS["blue"], 13, True))
            for s in rpt.slots:
                row = QHBoxLayout()
                type_colors = {
                    "work":        COLORS["blue"],
                    "short_break": COLORS["green"],
                    "long_break":  COLORS["purple"],
                }
                type_icons = {"work": "💼", "short_break": "☕", "long_break": "🌙"}
                tc = type_colors.get(s.slot_type, COLORS["gray"])
                ic = type_icons.get(s.slot_type, "▪")

                lbl_type = _color_label(f"{ic} #{s.slot_index} {s.slot_type.replace('_',' ').title()}",
                                        tc, 11)
                lbl_type.setFixedWidth(170)
                row.addWidget(lbl_type)

                if s.task_title:
                    row.addWidget(_color_label(s.task_title, COLORS["gray"], 11))

                row.addWidget(_color_label(f"{_fmt_dt(s.started_at, '%H:%M:%S')}",
                                           COLORS["gray"], 11))
                row.addWidget(QLabel("→"))
                row.addWidget(_color_label(
                    _fmt_dt(s.ended_at, '%H:%M:%S') if s.ended_at else "—",
                    COLORS["gray"], 11))

                actual = _fmt_sec(s.actual_duration_sec)
                planned = f"{s.planned_duration_min}m"
                row.addWidget(_color_label(f"({actual} / {planned})", COLORS["gray"], 10))

                outcome_c = {
                    "completed":   COLORS["green"],
                    "skipped":     COLORS["yellow"],
                    "interrupted": COLORS["red"],
                }
                row.addWidget(_color_label(
                    s.outcome.upper(), outcome_c.get(s.outcome, COLORS["gray"]), 10, True))
                row.addStretch()
                vl.addLayout(row)

        # ── Manual Progress Entries ───────────────────────────────────────────
        if rpt.progress_entries:
            vl.addWidget(_sep())

            # Section header with summary stats
            gained  = rpt.total_progress_gained
            n_tasks = rpt.tasks_with_progress
            n_done  = rpt.tasks_completed_manually
            avg_d   = rpt.avg_progress_delta
            header_parts = [f"{n_tasks} task{'s' if n_tasks != 1 else ''}"]
            if gained > 0:
                header_parts.append(f"+{gained}% total")
            if avg_d != 0:
                header_parts.append(f"avg {avg_d:+.0f}%/task")
            if n_done:
                header_parts.append(f"{n_done} completed ✅")
            vl.addWidget(_color_label(
                "✏️ Manual Progress  (" + "  ·  ".join(header_parts) + ")",
                COLORS["green"], 13, True))

            for entry in rpt.progress_entries:
                row = QHBoxLayout()
                row.setSpacing(12)

                # Task name — fixed width so columns align
                lbl_name = _color_label(f"📌 {entry.task_title}", COLORS["gray"], 11)
                lbl_name.setFixedWidth(200)
                lbl_name.setWordWrap(False)
                row.addWidget(lbl_name)

                # before → after
                row.addWidget(_color_label(
                    f"{entry.progress_before}%", COLORS["gray"], 11))
                row.addWidget(_color_label("→", COLORS["gray"], 11))
                row.addWidget(_color_label(
                    f"{entry.progress_after}%", COLORS["blue"], 11, True))

                # delta badge
                if entry.delta > 0:
                    delta_color = COLORS["green"]
                    delta_text  = f"(+{entry.delta}%)"
                elif entry.delta < 0:
                    delta_color = COLORS["red"]
                    delta_text  = f"({entry.delta}%)"
                else:
                    delta_color = COLORS["gray"]
                    delta_text  = "(±0%)"
                row.addWidget(_color_label(delta_text, delta_color, 11, True))

                # done badge
                if entry.marked_done:
                    row.addWidget(_color_label("  ✅ DONE", COLORS["green"], 11, True))

                # source badge — useful when "auto" source is added later
                if entry.source != "manual":
                    row.addWidget(_color_label(
                        f"[{entry.source}]", COLORS["gray"], 10))

                row.addStretch()
                vl.addLayout(row)
        elif rpt.work_slots_done > 0:
            # Session had work but user skipped the review dialog
            vl.addWidget(_sep())
            vl.addWidget(_color_label(
                "✏️ Manual Progress  —  review dialog was skipped",
                COLORS["gray"], 12))

        vl.addStretch()
        scroll.setWidget(container)
        return scroll

    # ── Tab 3: Period Report ──────────────────────────────────────────────────

    def _build_period_tab(self) -> QWidget:
        w = QWidget()
        vl = QVBoxLayout(w); vl.setContentsMargins(0, 8, 0, 0); vl.setSpacing(12)

        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel("Show last:"))
        self.cmb_period = QComboBox()
        for label, val in [("7 days", 7), ("14 days", 14), ("30 days", 30)]:
            self.cmb_period.addItem(label, val)
        self.cmb_period.currentIndexChanged.connect(self._load_period)
        btn_go = QPushButton("Apply")
        btn_go.setObjectName("btn_secondary")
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
        cards = QHBoxLayout(); cards.setSpacing(10)
        summary = [
            ("📅 Sessions",           str(p.total_sessions),                       COLORS["blue"]),
            ("💼 Total Work",          f"{p.total_work_min}m",                      COLORS["green"]),
            ("⏱ Avg Session",          f"{p.avg_session_min:.0f}m",                COLORS["purple"]),
            ("⏸ Avg Pauses/Session",   f"{p.avg_pauses_per_session:.1f}",          COLORS["orange"]),
            ("⏳ Avg Pause Length",    _fmt_sec(int(p.avg_pause_duration_sec)),     COLORS["orange"]),
            ("☕ Avg Break Wait",      _fmt_sec(int(p.avg_break_wait_sec)),         COLORS["purple"]),
            ("✏️ Avg Progress/Session", f"+{p.avg_progress_per_session:.0f}%",      COLORS["green"]),
            ("🏆 Best Day",            p.most_productive_day or "—",                COLORS["yellow"]),
        ]
        for label, value, color in summary:
            card = QFrame(); card.setObjectName("card")
            cl = QVBoxLayout(card); cl.setContentsMargins(12, 10, 12, 10); cl.setSpacing(2)
            lbl_v = QLabel(value)
            lbl_v.setStyleSheet(f"color:{color}; font-size:18px; font-weight:bold;")
            lbl_v.setAlignment(Qt.AlignCenter)
            lbl_l = QLabel(label)
            lbl_l.setStyleSheet("color:#6c7086; font-size:10px;")
            lbl_l.setAlignment(Qt.AlignCenter)
            cl.addWidget(lbl_v); cl.addWidget(lbl_l)
            cards.addWidget(card)
        self._period_vl.addLayout(cards)

        if not p.sessions:
            lbl = QLabel(f"No sessions found in the last {days} days.")
            lbl.setStyleSheet("color:#6c7086; font-size:13px; padding:20px;")
            lbl.setAlignment(Qt.AlignCenter)
            self._period_vl.addWidget(lbl)
        else:
            # Most improved task callout
            if p.most_improved_task:
                callout = QFrame(); callout.setObjectName("card")
                cl = QHBoxLayout(callout); cl.setContentsMargins(14, 10, 14, 10)
                cl.addWidget(_color_label("🥇 Most improved task:", COLORS["gray"], 11))
                cl.addWidget(_color_label(p.most_improved_task, COLORS["green"], 12, True))
                cl.addStretch()
                self._period_vl.addWidget(callout)

            self._period_vl.addWidget(_sep())
            self._period_vl.addWidget(
                _color_label(f"Sessions in last {days} days:", COLORS["gray"], 11))
            for s in p.sessions:
                row = QHBoxLayout()
                row.addWidget(_color_label(_fmt_dt(s.started_at, "%Y-%m-%d %H:%M"),
                                           COLORS["gray"], 11))
                row.addWidget(_color_label(f"{s.work_slots_done}/{s.work_slots_total} slots",
                                           COLORS["blue"], 11))
                row.addWidget(_color_label(f"{s.pause_count} pause(s)", COLORS["orange"], 11))
                row.addWidget(_color_label(f"{s.efficiency_pct:.0f}% eff", COLORS["yellow"], 11))
                if s.tasks_reviewed > 0:
                    row.addWidget(_color_label(
                        f"✏️ {s.tasks_reviewed} tasks +{s.total_progress_gained}%",
                        COLORS["green"], 11))
                ec = COLORS["green"] if s.end_reason == "completed" else COLORS["red"]
                row.addWidget(_color_label(s.end_reason, ec, 11))
                row.addStretch()
                self._period_vl.addLayout(row)

        self._period_vl.addStretch()
