"""
planner_setup_dialog.py
────────────────────────
Two dialogs:
  1. PlannerSetupDialog  — collect user work preferences (shown on first run / from settings)
  2. RecommendationDialog — show analysis results + per-day plan after clicking Start
"""

from datetime import date, timedelta
from core.date_utils import fmt_day_header, fmt_deadline_str
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QDoubleSpinBox, QCheckBox, QSlider, QFrame,
    QScrollArea, QWidget, QFormLayout, QGroupBox, QTabWidget,
    QProgressBar, QComboBox, QRadioButton, QButtonGroup
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

from core.db_manager import DatabaseManager
from core.smart_scheduler import SmartScheduler, UserProfile, ScheduleResult
from core.theme import Theme
from ui.base_dialog import BaseDialog

# ══════════════════════════════════════════════════════════════════════════════
# Planner Setup Dialog
# ══════════════════════════════════════════════════════════════════════════════

class PlannerSetupDialog(BaseDialog):
    """
    Collects user work preferences.
    Shown on first run and accessible from Settings.
    """

    def __init__(self, db: DatabaseManager, parent=None):
        super().__init__(parent, title="Work Preferences Setup", icon="⚙️")
        self.db        = db
        self.scheduler = SmartScheduler(db)
        self.profile   = self.scheduler.get_profile()

        self.setMinimumSize(540, 640)
        self.setStyleSheet(Theme.get("setup"))
        self._build()
        self._populate()

    def _build(self):
        main = self.content_layout
        main.setContentsMargins(24, 20, 24, 20)
        main.setSpacing(14)

        title = QLabel("Work Preferences")
        title.setObjectName("h1"); title.setAlignment(Qt.AlignCenter)
        main.addWidget(title)

        sub = QLabel("Help the planner understand how you work so it can schedule smarter.")
        sub.setObjectName("sub"); sub.setAlignment(Qt.AlignCenter); sub.setWordWrap(True)
        main.addWidget(sub)

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget(); container.setStyleSheet("background:transparent;")
        form_layout = QVBoxLayout(container); form_layout.setSpacing(14)

        # ── Work Hours ───────────────────────────────────────────────────────
        grp_hours = QGroupBox("🕐 Daily Work Hours")
        f1 = QFormLayout(grp_hours)
        self.spin_hours = QDoubleSpinBox()
        self.spin_hours.setRange(1, 16); self.spin_hours.setSingleStep(0.5)
        self.spin_hours.setSuffix(" hours"); self.spin_hours.setDecimals(1)
        f1.addRow("Available work hours per day:", self.spin_hours)
        self.spin_start = QSpinBox()
        self.spin_start.setRange(0, 23); self.spin_start.setSuffix(":00")
        f1.addRow("Typical work start time:", self.spin_start)
        form_layout.addWidget(grp_hours)

        # ── Work Days ────────────────────────────────────────────────────────
        grp_days = QGroupBox("📅 Work Days")
        days_layout = QHBoxLayout(grp_days)
        self.day_checks = {}
        day_names = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]
        for i, name in enumerate(day_names):
            chk = QCheckBox(name); self.day_checks[i] = chk; days_layout.addWidget(chk)
        form_layout.addWidget(grp_days)

        # ── Pomodoro Timing ──────────────────────────────────────────────────
        grp_pomo = QGroupBox("⏱️ Focus Intervals (Pomodoro)")
        f2 = QFormLayout(grp_pomo)
        self.spin_work_slot  = QSpinBox(); self.spin_work_slot.setRange(5, 90);  self.spin_work_slot.setSuffix(" min")
        self.spin_short_brk  = QSpinBox(); self.spin_short_brk.setRange(1, 20);  self.spin_short_brk.setSuffix(" min")
        self.spin_long_brk   = QSpinBox(); self.spin_long_brk.setRange(5, 60);   self.spin_long_brk.setSuffix(" min")
        self.spin_long_after  = QSpinBox(); self.spin_long_after.setRange(1, 8)
        self.spin_max_consec  = QSpinBox(); self.spin_max_consec.setRange(1, 6)
        self.spin_max_consec.setToolTip(
            "Max slots on the same task before switching\n"
            "1 = always switch after 1 slot (high variety)\n"
            "2 = classic strategic interleaving (recommended)\n"
            "4+ = deep focus, minimal switching"
        )
        f2.addRow("Work slot duration:", self.spin_work_slot)
        f2.addRow("Short break:", self.spin_short_brk)
        f2.addRow("Long break:", self.spin_long_brk)
        f2.addRow("Slots before long break:", self.spin_long_after)
        f2.addRow("Max consecutive slots (same task):", self.spin_max_consec)

        self.spin_pause_threshold = QSpinBox()
        self.spin_pause_threshold.setRange(0, 60)
        self.spin_pause_threshold.setSuffix(" min")
        self.spin_pause_threshold.setSpecialValueText("Always ask")   # وقتی 0 بود
        self.spin_pause_threshold.setToolTip(
            "If a pause lasts longer than this, ask for a reason after resuming.\n"
            "Set to 0 to always ask, regardless of pause length."
        )
        f2.addRow("Ask pause reason after:", self.spin_pause_threshold)
        form_layout.addWidget(grp_pomo)

        # ── Task Selection Strategy ───────────────────────────────────────────────
        grp_sel = QGroupBox("🎯 Daily Task Selection")
        sel_layout = QVBoxLayout(grp_sel)

        # --- Mode ---
        mode_lbl = QLabel("Selection Mode:")
        mode_lbl.setObjectName("info")
        sel_layout.addWidget(mode_lbl)

        self.radio_score    = QRadioButton("⭐ Score-Based  —  best-scored tasks first (recommended)")
        self.radio_balanced = QRadioButton("⚖️  Balanced  —  round-robin across categories")
        self.radio_free     = QRadioButton("🌊 Free  —  no filtering, all pending tasks")

        for rb in (self.radio_score, self.radio_balanced, self.radio_free):
            sel_layout.addWidget(rb)

        self._mode_group = QButtonGroup(self)
        self._mode_group.addButton(self.radio_score,    0)
        self._mode_group.addButton(self.radio_balanced, 1)
        self._mode_group.addButton(self.radio_free,     2)
        self._mode_group.setExclusive(True)

        mode_info = QLabel("Score-Based: urgent + high-priority tasks fill the day.\n"
                        "Balanced: every category gets a slot before any repeats.\n"
                        "Free: scheduler picks greedily, ignoring diversity.")
        mode_info.setObjectName("info"); mode_info.setWordWrap(True)
        sel_layout.addWidget(mode_info)

        # ── separator ──────────────────────────────────────────────────────
        sep1 = QFrame(); sep1.setFrameShape(QFrame.HLine)
        sep1.setStyleSheet(f"color:{Theme.color('border')};")
        sel_layout.addWidget(sep1)

        # ── counts from DB (computed at populate time) ─────────────────────
        # stored as labels so _populate() can refresh them
        self._lbl_avail_tasks = QLabel("")   # e.g. "7 tasks available"
        self._lbl_avail_cats  = QLabel("")   # e.g. "3 categories available"
        for lbl in (self._lbl_avail_tasks, self._lbl_avail_cats):
            lbl.setObjectName("info")
            lbl.setStyleSheet(f"color:{Theme.color('text_sub')};font-size:11px;")

        sel_layout.addWidget(self._lbl_avail_tasks)
        sel_layout.addWidget(self._lbl_avail_cats)

        # ── separator ──────────────────────────────────────────────────────
        sep2 = QFrame(); sep2.setFrameShape(QFrame.HLine)
        sep2.setStyleSheet(f"color:{Theme.color('border')};")
        sel_layout.addWidget(sep2)

        # ── MAX task limit ─────────────────────────────────────────────────
        task_max_row = QHBoxLayout()
        self.chk_limit_tasks = QCheckBox("Max tasks per day")
        self.spin_max_tasks  = QSpinBox()
        self.spin_max_tasks.setRange(1, 20); self.spin_max_tasks.setSuffix(" tasks")
        self.spin_max_tasks.setToolTip("Hard cap: no more than N distinct tasks in one day.")
        self.chk_limit_tasks.toggled.connect(self.spin_max_tasks.setEnabled)
        task_max_row.addWidget(self.chk_limit_tasks)
        task_max_row.addWidget(self.spin_max_tasks)
        task_max_row.addStretch()
        sel_layout.addLayout(task_max_row)

        # ── MIN task floor ─────────────────────────────────────────────────
        task_min_row = QHBoxLayout()
        self.chk_min_tasks  = QCheckBox("Min distinct tasks per day")
        self.spin_min_tasks = QSpinBox()
        self.spin_min_tasks.setRange(2, 20); self.spin_min_tasks.setSuffix(" tasks")
        self.spin_min_tasks.setToolTip(
            "If at least this many different tasks exist, the scheduler\n"
            "guarantees they all appear — no single-task days.\n"
            "Silently ignored when fewer tasks are available."
        )
        self.chk_min_tasks.toggled.connect(self.spin_min_tasks.setEnabled)
        task_min_row.addWidget(self.chk_min_tasks)
        task_min_row.addWidget(self.spin_min_tasks)
        task_min_row.addStretch()
        sel_layout.addLayout(task_min_row)

        # ── MAX category limit ─────────────────────────────────────────────
        cat_max_row = QHBoxLayout()
        self.chk_limit_cats = QCheckBox("Max categories per day")
        self.spin_max_cats  = QSpinBox()
        self.spin_max_cats.setRange(1, 10); self.spin_max_cats.setSuffix(" categories")
        self.spin_max_cats.setToolTip("Hard cap: drop lowest-score categories beyond this limit.")
        self.chk_limit_cats.toggled.connect(self.spin_max_cats.setEnabled)
        cat_max_row.addWidget(self.chk_limit_cats)
        cat_max_row.addWidget(self.spin_max_cats)
        cat_max_row.addStretch()
        sel_layout.addLayout(cat_max_row)

        # ── MIN category floor ─────────────────────────────────────────────
        cat_min_row = QHBoxLayout()
        self.chk_min_cats  = QCheckBox("Min distinct categories per day")
        self.spin_min_cats = QSpinBox()
        self.spin_min_cats.setRange(2, 10); self.spin_min_cats.setSuffix(" categories")
        self.spin_min_cats.setToolTip(
            "If at least this many different categories exist, each one\n"
            "gets at least one task slot — no single-category days.\n"
            "Silently ignored when fewer categories are available."
        )
        self.chk_min_cats.toggled.connect(self.spin_min_cats.setEnabled)
        cat_min_row.addWidget(self.chk_min_cats)
        cat_min_row.addWidget(self.spin_min_cats)
        cat_min_row.addStretch()
        sel_layout.addLayout(cat_min_row)

        # conflict hint (shown dynamically when min > max)
        self._lbl_conflict = QLabel("")
        self._lbl_conflict.setObjectName("warn")
        self._lbl_conflict.setWordWrap(True)
        self._lbl_conflict.setVisible(False)
        sel_layout.addWidget(self._lbl_conflict)

        # wire conflict check
        for widget in (self.chk_limit_tasks, self.spin_max_tasks,
                       self.chk_min_tasks,   self.spin_min_tasks,
                       self.chk_limit_cats,  self.spin_max_cats,
                       self.chk_min_cats,    self.spin_min_cats):
            if isinstance(widget, QCheckBox):
                widget.toggled.connect(self._check_conflicts)
            else:
                widget.valueChanged.connect(self._check_conflicts)

        form_layout.addWidget(grp_sel)

        # ── Other ────────────────────────────────────────────────────────────
        grp_other = QGroupBox("🔧 Other")
        f3 = QFormLayout(grp_other)
        self.chk_sound    = QCheckBox("Enabled")
        self.spin_opacity = QDoubleSpinBox()
        self.spin_opacity.setRange(0.3, 1.0); self.spin_opacity.setSingleStep(0.05)
        self.chk_learning = QCheckBox("Learn from my actual work times")
        f3.addRow("Notification sound:", self.chk_sound)
        f3.addRow("Widget opacity:", self.spin_opacity)
        f3.addRow("Smart estimation:", self.chk_learning)
        form_layout.addWidget(grp_other)

        scroll.setWidget(container)
        main.addWidget(scroll)

        # Buttons
        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("Cancel"); btn_cancel.setObjectName("btn_secondary")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("💾 Save Preferences"); btn_save.setObjectName("btn_primary")
        btn_save.clicked.connect(self._save)
        btn_row.addWidget(btn_cancel); btn_row.addStretch(); btn_row.addWidget(btn_save)
        main.addLayout(btn_row)

    def _populate(self):
        p = self.profile
        self.spin_hours.setValue(p.work_hours_per_day)
        self.spin_start.setValue(p.work_start_hour)
        for day_idx, chk in self.day_checks.items():
            chk.setChecked(day_idx in p.work_days)
        self.spin_work_slot.setValue(p.work_slot_min)
        self.spin_short_brk.setValue(p.short_break_min)
        self.spin_long_brk.setValue(p.long_break_min)
        self.spin_long_after.setValue(p.slots_before_long)
        self.spin_max_consec.setValue(p.max_consecutive_slots)

        # Radio buttons — selection mode
        _mode_map = {
            "score":    self.radio_score,
            "balanced": self.radio_balanced,
            "free":     self.radio_free,
        }
        _mode_map.get(p.selection_mode, self.radio_score).setChecked(True)

        # Disconnect signals during bulk populate to avoid side-effects
        def _set_check_spin(chk, spin, enabled, value):
            chk.toggled.disconnect()
            chk.setChecked(enabled)
            spin.setValue(value)
            spin.setEnabled(enabled)
            chk.toggled.connect(spin.setEnabled)

        _set_check_spin(self.chk_limit_tasks, self.spin_max_tasks,
                        p.limit_tasks_enabled,    p.max_tasks_per_day_cfg)
        _set_check_spin(self.chk_min_tasks,   self.spin_min_tasks,
                        p.min_distinct_tasks_enabled, p.min_distinct_tasks)
        _set_check_spin(self.chk_limit_cats,  self.spin_max_cats,
                        p.limit_cats_enabled,     p.max_categories_per_day)
        _set_check_spin(self.chk_min_cats,    self.spin_min_cats,
                        p.min_distinct_cats_enabled,  p.min_distinct_cats)

        self.chk_sound.setChecked(p.sound_enabled)
        self.spin_opacity.setValue(p.widget_opacity)
        self.chk_learning.setChecked(p.learning_enabled)
        self.spin_pause_threshold.setValue(
            self.db.get_config().get("pause_reason_threshold_min", 5)
        )

        # Live availability counts from DB
        pending = self.db.get_schedulable_tasks()
        n_tasks = len(pending)
        n_cats  = len({t.get("category", "General") for t in pending})
        self._lbl_avail_tasks.setText(
            f"📋 {n_tasks} schedulable task{'s' if n_tasks != 1 else ''} currently pending"
        )
        self._lbl_avail_cats.setText(
            f"📁 {n_cats} distinct categor{'ies' if n_cats != 1 else 'y'} in pending tasks"
        )

        self._check_conflicts()


    def _check_conflicts(self):
        """نمایش هشدار اگه min > max باشه برای tasks یا categories."""
        msgs = []
        if (self.chk_limit_tasks.isChecked() and self.chk_min_tasks.isChecked()
                and self.spin_min_tasks.value() > self.spin_max_tasks.value()):
            msgs.append(
                f"⚠️ Min tasks ({self.spin_min_tasks.value()}) "
                f"> Max tasks ({self.spin_max_tasks.value()}). "
                "Min will be capped at Max when saving."
            )
        if (self.chk_limit_cats.isChecked() and self.chk_min_cats.isChecked()
                and self.spin_min_cats.value() > self.spin_max_cats.value()):
            msgs.append(
                f"⚠️ Min categories ({self.spin_min_cats.value()}) "
                f"> Max categories ({self.spin_max_cats.value()}). "
                "Min will be capped at Max when saving."
            )
        if msgs:
            self._lbl_conflict.setText("\n".join(msgs))
            self._lbl_conflict.setVisible(True)
        else:
            self._lbl_conflict.setVisible(False)

    def _save(self):
        work_days = [d for d, chk in self.day_checks.items() if chk.isChecked()]
        if not work_days:
            work_days = [0, 1, 2, 3, 4]

        # Enforce min ≤ max when both constraints are active
        min_tasks_val = self.spin_min_tasks.value()
        max_tasks_val = self.spin_max_tasks.value()
        if (self.chk_min_tasks.isChecked() and self.chk_limit_tasks.isChecked()
                and min_tasks_val > max_tasks_val):
            min_tasks_val = max_tasks_val

        min_cats_val = self.spin_min_cats.value()
        max_cats_val = self.spin_max_cats.value()
        if (self.chk_min_cats.isChecked() and self.chk_limit_cats.isChecked()
                and min_cats_val > max_cats_val):
            min_cats_val = max_cats_val

        profile = UserProfile(
            work_hours_per_day     = self.spin_hours.value(),
            work_start_hour        = self.spin_start.value(),
            work_days              = work_days,
            short_break_min        = self.spin_short_brk.value(),
            long_break_min         = self.spin_long_brk.value(),
            work_slot_min          = self.spin_work_slot.value(),
            slots_before_long      = self.spin_long_after.value(),
            max_consecutive_slots  = self.spin_max_consec.value(),
            sound_enabled          = self.chk_sound.isChecked(),
            widget_opacity         = self.spin_opacity.value(),
            learning_enabled       = self.chk_learning.isChecked(),
            selection_mode         = ("balanced" if self.radio_balanced.isChecked()
                                      else "free" if self.radio_free.isChecked()
                                      else "score"),
            limit_tasks_enabled        = self.chk_limit_tasks.isChecked(),
            max_tasks_per_day_cfg      = max_tasks_val,
            limit_cats_enabled         = self.chk_limit_cats.isChecked(),
            max_categories_per_day     = max_cats_val,
            min_distinct_tasks_enabled = self.chk_min_tasks.isChecked(),
            min_distinct_tasks         = min_tasks_val,
            min_distinct_cats_enabled  = self.chk_min_cats.isChecked(),
            min_distinct_cats          = min_cats_val,
        )
        self.scheduler.save_profile(profile)
        self.db.update_config(
            pause_reason_threshold_min=self.spin_pause_threshold.value(),
            setup_completed=True
        )
        self.accept()


# ══════════════════════════════════════════════════════════════════════════════
# Recommendation Dialog
# ══════════════════════════════════════════════════════════════════════════════

class RecommendationDialog(BaseDialog):
    """
    Shows after building the schedule (or on demand from Stats tab).
    Displays:
      - Warnings (infeasible/overdue tasks)
      - Recommendations
      - Per-day workload plan
      - Scored task ranking
    """

    def __init__(self, result: ScheduleResult, db=None, parent=None):
        super().__init__(parent, title="Schedule Analysis", icon="📊")
        self.result = result
        self.db = db
        self.setMinimumSize(620, 660)
        self.setStyleSheet(Theme.get("setup"))
        self._build()

    def _build(self):
        main = self.content_layout
        main.setContentsMargins(20, 20, 20, 20)
        main.setSpacing(12)

        title = QLabel("Schedule Analysis & Recommendations")
        title.setObjectName("h1"); title.setAlignment(Qt.AlignCenter)
        main.addWidget(title)

        tabs = QTabWidget()
        tabs.addTab(self._build_summary_tab(),  "📋 Summary")
        tabs.addTab(self._build_dayplan_tab(),   "📅 Day Plan")
        tabs.addTab(self._build_ranking_tab(),   "🏆 Task Ranking")
        main.addWidget(tabs)

        btn_row = QHBoxLayout()
        btn_close = QPushButton("Close"); btn_close.setObjectName("btn_primary")
        btn_close.clicked.connect(self.accept)
        btn_row.addStretch(); btn_row.addWidget(btn_close)
        main.addLayout(btn_row)

    # ── Summary tab ───────────────────────────────────────────────────────────

    def _build_summary_tab(self) -> QWidget:
        w = QWidget(); w.setStyleSheet("background:transparent;")
        layout = QVBoxLayout(w); layout.setSpacing(10)

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget(); container.setStyleSheet("background:transparent;")
        cl = QVBoxLayout(container); cl.setSpacing(8)

        # Warnings first (red)
        for warn in self.result.warnings:
            lbl = QLabel(warn); lbl.setObjectName("warn"); lbl.setWordWrap(True)
            cl.addWidget(lbl)

        # Recommendations (green)
        for rec in self.result.recommendations:
            lbl = QLabel(rec); lbl.setObjectName("rec"); lbl.setWordWrap(True)
            cl.addWidget(lbl)

        if not self.result.warnings and not self.result.recommendations:
            lbl = QLabel("✅ Everything looks great!"); lbl.setObjectName("rec")
            cl.addWidget(lbl)

        cl.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll)
        return w

    # ── Day Plan tab ──────────────────────────────────────────────────────────

    def _build_dayplan_tab(self) -> QWidget:
        w = QWidget(); w.setStyleSheet("background:transparent;")
        layout = QVBoxLayout(w); layout.setSpacing(8)

        if not self.result.day_plans:
            lbl = QLabel("No work days to plan."); lbl.setObjectName("sub")
            layout.addWidget(lbl); layout.addStretch(); return w

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget(); container.setStyleSheet("background:transparent;")
        cl = QVBoxLayout(container); cl.setSpacing(10)

        max_min = max((dp.work_min for dp in self.result.day_plans), default=1)

        for dp in self.result.day_plans:
            card = QFrame(); card.setObjectName("day_card")
            cl2  = QVBoxLayout(card); cl2.setContentsMargins(14, 10, 14, 10); cl2.setSpacing(6)

            # Date header
            is_today = dp.date == date.today()
            day_str  = f"📅 {fmt_day_header(self.db, dp.date)}" + (" — TODAY" if is_today else "")
            lbl_date = QLabel(day_str)
            lbl_date.setStyleSheet(f"font-size:13px;font-weight:bold;color:{Theme.color('accent')};background:transparent;")
            cl2.addWidget(lbl_date)

            # Progress bar
            pb = QProgressBar()
            pb.setRange(0, max(max_min, 1)); pb.setValue(dp.work_min)
            pb.setTextVisible(False); pb.setFixedHeight(6)
            cl2.addWidget(pb)

            # Stats
            h, m = divmod(dp.work_min, 60)
            n_tasks = len(dp.task_ids)
            lbl_stats = QLabel(f"⏱ {h}h {m}m work  ·  📌 {n_tasks} task(s)")
            lbl_stats.setStyleSheet(f"font-size:11px;color:{Theme.color('text_sub')};background:transparent;")
            cl2.addWidget(lbl_stats)

            # Task names
            task_names = []
            for s in dp.slots:
                if s["type"] == "work" and s.get("task_title") and s["task_title"] not in task_names:
                    task_names.append(s["task_title"])
            if task_names:
                lbl_tasks = QLabel("  →  " + "  |  ".join(t[:24] for t in task_names))
                lbl_tasks.setStyleSheet(f"font-size:11px;color:{Theme.color('text_muted')};background:transparent;")
                cl2.addWidget(lbl_tasks)

            cl.addWidget(card)

        cl.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll)
        return w

    # ── Task Ranking tab ──────────────────────────────────────────────────────

    def _build_ranking_tab(self) -> QWidget:
        w = QWidget(); w.setStyleSheet("background:transparent;")
        layout = QVBoxLayout(w); layout.setSpacing(6)

        lbl_hint = QLabel(
            "Tasks ranked by score (Priority × Urgency × Completion boost).\n"
            "Higher score = do it sooner."
        )
        lbl_hint.setObjectName("sub"); lbl_hint.setWordWrap(True)
        layout.addWidget(lbl_hint)

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget(); container.setStyleSheet("background:transparent;")
        cl = QVBoxLayout(container); cl.setSpacing(6)

        COLORS = Theme.priority_colors()
        PRI_LABELS = {1:"Low", 2:"Medium", 3:"High", 4:"Urgent"}

        max_score = max((s.score for s in self.result.scored_tasks), default=1)

        for rank, st in enumerate(self.result.scored_tasks, 1):
            card = QFrame(); card.setObjectName("day_card")
            pri_color = COLORS.get(st.task.get("priority", 2), "#89b4fa")
            card.setStyleSheet(
                f"QFrame#day_card{{background:{Theme.color('bg_card_alt')};border-radius:10px;"
                f"border-left:3px solid {pri_color};}}"
            )
            row = QHBoxLayout(card); row.setContentsMargins(14, 8, 14, 8); row.setSpacing(12)

            # Rank badge
            lbl_rank = QLabel(f"#{rank}")
            lbl_rank.setStyleSheet(f"font-size:15px;font-weight:bold;color:{pri_color};background:transparent;")
            lbl_rank.setFixedWidth(32)
            row.addWidget(lbl_rank)

            # Info
            info = QVBoxLayout(); info.setSpacing(2)

            title_txt = st.task["title"]
            if st.is_overdue:
                title_txt = "⚠️ OVERDUE — " + title_txt
            lbl_title = QLabel(title_txt)
            lbl_title.setStyleSheet(f"font-size:13px;font-weight:bold;color:{Theme.color('text')};background:transparent;")
            info.addWidget(lbl_title)

            # Meta row
            h, m   = divmod(st.remaining_min, 60)
            dl_str = fmt_deadline_str(self.db, st.task.get("deadline",""))
            meta   = f"⏱ {h}h {m}m left  ·  Priority: {PRI_LABELS.get(st.task.get('priority',2),'')}"
            if dl_str:
                meta += f"  ·  Deadline: {dl_str}"
            if not st.feasible:
                dh, dm2 = divmod(st.deficit_min, 60)
                meta += f"  ·  ❌ short {dh}h {dm2}m"
            lbl_meta = QLabel(meta)
            lbl_meta.setStyleSheet(f"font-size:11px;color:{Theme.color('text_muted')};background:transparent;")
            info.addWidget(lbl_meta)
            row.addLayout(info)
            row.addStretch()

            # Score bar
            score_col = QVBoxLayout(); score_col.setSpacing(2)
            pb = QProgressBar()
            pb.setRange(0, max(int(max_score * 10), 1))
            pb.setValue(int(st.score * 10))
            pb.setTextVisible(False); pb.setFixedSize(60, 6)
            pb.setStyleSheet(
                f"QProgressBar{{background:#313244;border-radius:3px;}}"
                f"QProgressBar::chunk{{background:{pri_color};border-radius:3px;}}"
            )
            lbl_score = QLabel(f"{st.score:.1f}")
            lbl_score.setStyleSheet(f"font-size:10px;color:{pri_color};background:transparent;")
            lbl_score.setAlignment(Qt.AlignCenter)
            score_col.addWidget(pb); score_col.addWidget(lbl_score)
            row.addLayout(score_col)

            cl.addWidget(card)

        cl.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll)
        return w
