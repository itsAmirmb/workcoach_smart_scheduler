"""
panel_stats_mixin.py
────────────────────
Mixin برای ManagementPanel — همه چیز مربوط به Stats tab:
  • _build_stats_tab
  • _populate_dayplan
  • _populate_ranking
  • _make_placeholder
  • _open_setup
  • _write_debug_log
  • _load_stats
"""

from datetime import datetime, date

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFrame,
    QScrollArea, QProgressBar,
    QTabWidget, QCheckBox,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractScrollArea,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor

from core.date_utils import fmt_date, fmt_datetime, fmt_deadline_str, fmt_day_header
from core.theme import Theme


class StatsMixin:
    """
    هیچ __init__ ای نداره.
    به self.db، self.scheduler، و self._analysis_result دسترسی داره.
    """

    # ── Stats Tab ─────────────────────────────────────────────────────────────

    def _build_stats_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Toolbar ──────────────────────────────────────────────────────────
        self._stats_toolbar_frame = QFrame()
        toolbar_frame = self._stats_toolbar_frame
        toolbar_frame.setStyleSheet(
            f"QFrame{{background:{Theme.color('bg_card_alt')};"
            f"border-bottom:1px solid {Theme.color('border')};padding:0px;}}"
        )
        btn_row_top = QHBoxLayout(toolbar_frame)
        btn_row_top.setContentsMargins(12, 8, 12, 8)
        btn_row_top.setSpacing(8)
        btn_r = QPushButton("🔄 Recalculate")
        btn_r.setObjectName("btn_secondary")
        btn_r.clicked.connect(self._load_stats)
        btn_setup = QPushButton("⚙️ Work Preferences")
        btn_setup.setObjectName("btn_secondary")
        btn_setup.clicked.connect(self._open_setup)
        btn_row_top.addWidget(btn_r)
        btn_row_top.addWidget(btn_setup)
        btn_row_top.addStretch()
        outer.addWidget(toolbar_frame)

        # ── Vertical Tab Widget ───────────────────────────────────────────────
        self._stats_tabs = QTabWidget()
        stats_tabs = self._stats_tabs
        stats_tabs.setTabPosition(QTabWidget.West)
        stats_tabs.setDocumentMode(True)
        stats_tabs.setStyleSheet(f"""
            QTabWidget::pane {{
                border: none;
                background: transparent;
            }}
            QTabBar::tab {{
                background: {Theme.color('bg_card_alt')};
                color: {Theme.color('text_sub')};
                border: none;
                border-right: 2px solid {Theme.color('border')};
                padding: 14px 10px;
                font-size: 12px;
                min-width: 36px;
                min-height: 70px;
            }}
            QTabBar::tab:selected {{
                background: {Theme.color('bg_surface1')};
                color: {Theme.color('accent')};
                border-right: 2px solid {Theme.color('accent')};
                font-weight: bold;
            }}
            QTabBar::tab:hover:!selected {{
                background: {Theme.color('bg_surface0')};
                color: {Theme.color('text')};
            }}
        """)

        # ── Tab 1: Overview ───────────────────────────────────────────────────
        tab_overview = QWidget()
        tab_overview.setStyleSheet("background:transparent;")
        ov_layout = QVBoxLayout(tab_overview)
        ov_layout.setContentsMargins(16, 14, 16, 14)
        ov_layout.setSpacing(10)

        self.lbl_workload = QLabel()
        self.lbl_workload.setWordWrap(True)
        self.lbl_workload.setObjectName("lbl_stats")
        ov_layout.addWidget(self.lbl_workload)

        self.deadline_table = QTableWidget()
        self.deadline_table.setColumnCount(7)
        self.deadline_table.setHorizontalHeaderLabels([
            "Task", "Category", "Deadline", "Days Left",
            "Feasible?", "Shortage", "⚠️ Schedule Warning"
        ])
        self.deadline_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.deadline_table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        header = self.deadline_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.deadline_table.setSizeAdjustPolicy(QAbstractScrollArea.AdjustToContents)
        ov_layout.addWidget(self.deadline_table)

        stats_tabs.addTab(tab_overview, "📊\nOverview")

        # ── Tab 2: Day Plan ───────────────────────────────────────────────────
        tab_dayplan = QWidget()
        tab_dayplan.setStyleSheet("background:transparent;")
        dp_layout = QVBoxLayout(tab_dayplan)
        dp_layout.setContentsMargins(16, 14, 16, 14)
        dp_layout.setSpacing(8)

        self._dayplan_advanced = False
        self._dayplan_detailed = False

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(0)
        ctrl_row.setContentsMargins(0, 0, 0, 0)

        _seg_style = (
            f"QPushButton{{border:1px solid {Theme.color('border')};"
            f"background:{Theme.color('bg_surface0')};color:{Theme.color('text_sub')};"
            f"padding:2px 14px;font-size:12px;}}"
            f"QPushButton:checked{{background:{Theme.color('accent')};"
            f"color:{Theme.color('bg_base')};border-color:{Theme.color('accent')};font-weight:bold;}}"
        )
        self._btn_dp_simple   = QPushButton("Simple")
        self._btn_dp_advanced = QPushButton("Advanced")
        for btn in (self._btn_dp_simple, self._btn_dp_advanced):
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(26)
        self._btn_dp_simple.setStyleSheet(
            _seg_style + "QPushButton{border-radius:5px 0 0 5px;}")
        self._btn_dp_advanced.setStyleSheet(
            _seg_style + "QPushButton{border-radius:0 5px 5px 0;border-left:none;}")
        self._btn_dp_simple.setChecked(True)

        self._chk_dp_detail = QCheckBox("Show detail slots")
        self._chk_dp_detail.setStyleSheet(
            f"color:{Theme.color('text_sub')};font-size:12px;background:transparent;")
        self._chk_dp_detail.setCursor(Qt.PointingHandCursor)

        def _switch_algo(advanced: bool):
            self._dayplan_advanced = advanced
            self._btn_dp_simple.setChecked(not advanced)
            self._btn_dp_advanced.setChecked(advanced)
            self._populate_dayplan()

        def _toggle_detail(state):
            self._dayplan_detailed = bool(state)
            self._populate_dayplan()

        self._btn_dp_simple.clicked.connect(lambda: _switch_algo(False))
        self._btn_dp_advanced.clicked.connect(lambda: _switch_algo(True))
        self._chk_dp_detail.stateChanged.connect(_toggle_detail)

        ctrl_row.addWidget(self._btn_dp_simple)
        ctrl_row.addWidget(self._btn_dp_advanced)
        ctrl_row.addSpacing(16)
        ctrl_row.addWidget(self._chk_dp_detail)
        ctrl_row.addStretch()
        dp_layout.addLayout(ctrl_row)

        self._dayplan_scroll = QScrollArea()
        self._dayplan_scroll.setWidgetResizable(True)
        self._dayplan_scroll.setFrameShape(QFrame.NoFrame)
        self._dayplan_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._dayplan_scroll.setWidget(self._make_placeholder("Click 🔄 Recalculate to load."))
        dp_layout.addWidget(self._dayplan_scroll)

        stats_tabs.addTab(tab_dayplan, "📅\nDay Plan")

        # ── Tab 3: Ranking ────────────────────────────────────────────────────
        tab_ranking = QWidget()
        tab_ranking.setStyleSheet("background:transparent;")
        rk_layout = QVBoxLayout(tab_ranking)
        rk_layout.setContentsMargins(16, 14, 16, 14)
        rk_layout.setSpacing(0)

        self._ranking_scroll = QScrollArea()
        self._ranking_scroll.setWidgetResizable(True)
        self._ranking_scroll.setFrameShape(QFrame.NoFrame)
        self._ranking_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._ranking_scroll.setWidget(self._make_placeholder("Click 🔄 Recalculate to load."))
        rk_layout.addWidget(self._ranking_scroll)

        stats_tabs.addTab(tab_ranking, "🏆\nRanking")

        outer.addWidget(stats_tabs)
        self._load_stats()
        return w

    def _populate_dayplan(self):
        advanced = getattr(self, "_dayplan_advanced", False)
        detailed = getattr(self, "_dayplan_detailed", False)

        container = QWidget(); container.setStyleSheet("background:transparent;")
        cl = QVBoxLayout(container); cl.setSpacing(10)

        simple_plans = self._analysis_result.day_plans
        if not simple_plans:
            lbl = QLabel("No work days to plan."); lbl.setObjectName("sub")
            cl.addWidget(lbl)
            cl.addStretch()
            self._dayplan_scroll.setWidget(container)
            return

        PRIORITY_COLORS = Theme.priority_colors()

        if advanced:
            day_cards = []
            for dp in simple_plans:
                try:
                    slots = self.scheduler.build_slots_for_date(dp.date)
                except Exception:
                    slots = []
                work_min  = sum(s["duration"] for s in slots if s.get("type") == "work")
                task_ids  = list(dict.fromkeys(
                    s["task_id"] for s in slots
                    if s.get("type") == "work" and s.get("task_id")
                ))
                day_cards.append({
                    "date":     dp.date,
                    "slots":    slots,
                    "work_min": work_min,
                    "task_ids": task_ids,
                })
        else:
            day_cards = [
                {
                    "date":     dp.date,
                    "slots":    dp.slots,
                    "work_min": dp.work_min,
                    "task_ids": dp.task_ids,
                }
                for dp in simple_plans
            ]

        total_days  = len(day_cards)
        total_tasks = len(self._analysis_result.scored_tasks)
        total_rem   = sum(s.remaining_min for s in self._analysis_result.scored_tasks)
        th, tm      = divmod(total_rem, 60)
        algo_label  = "Advanced" if advanced else "Simple"
        summary_lbl = QLabel(
            f"📊 {total_tasks} task(s)  ·  {th}h {tm}m remaining"
            f"  ·  {total_days} work day(s)  ·  [{algo_label}]"
        )
        summary_lbl.setStyleSheet(
            f"font-size:12px;color:{Theme.color('text_sub')};background:transparent;padding:4px 0;")
        cl.addWidget(summary_lbl)

        max_min = max((dc["work_min"] for dc in day_cards), default=1)

        for dc in day_cards:
            card = QFrame(); card.setObjectName("day_card")
            cl2  = QVBoxLayout(card)
            cl2.setContentsMargins(14, 10, 14, 10); cl2.setSpacing(6)

            is_today = dc["date"] == date.today()
            lbl_date = QLabel(
                f"📅 {fmt_day_header(self.db, dc['date'])}" + (" — TODAY" if is_today else ""))
            lbl_date.setStyleSheet(
                f"font-size:13px;font-weight:bold;color:{Theme.color('accent')};background:transparent;")
            cl2.addWidget(lbl_date)

            pb = QProgressBar()
            pb.setRange(0, max(max_min, 1)); pb.setValue(dc["work_min"])
            pb.setTextVisible(False); pb.setFixedHeight(6)
            cl2.addWidget(pb)

            h, m = divmod(dc["work_min"], 60)
            lbl_s = QLabel(f"⏱ {h}h {m}m work  ·  📌 {len(dc['task_ids'])} task(s)")
            lbl_s.setStyleSheet(
                f"font-size:11px;color:{Theme.color('text_sub')};background:transparent;")
            cl2.addWidget(lbl_s)

            slots = dc["slots"]

            if not detailed:
                names    = []
                seen_ids = set()
                for s in slots:
                    if s.get("type") == "work" and s.get("task_id") and s["task_id"] not in seen_ids:
                        seen_ids.add(s["task_id"])
                        task_obj  = self.db.get_task_by_id(s["task_id"])
                        blocker   = self.db.get_blocking_task(task_obj) if task_obj else None
                        order_str = (f"#{task_obj.get('order', '')}"
                                     if task_obj and task_obj.get("order") else "")
                        suffix    = " ⛓" if blocker else ""
                        names.append(f"{order_str} {s['task_title'][:22]}{suffix}")
                if names:
                    lbl_t = QLabel("  →  " + "  |  ".join(names))
                    lbl_t.setStyleSheet(
                        f"font-size:11px;color:{Theme.color('text_muted')};background:transparent;")
                    cl2.addWidget(lbl_t)

            else:
                if not slots:
                    lbl_na = QLabel("No slot data.")
                    lbl_na.setStyleSheet(
                        f"font-size:11px;color:{Theme.color('text_muted')};background:transparent;")
                    cl2.addWidget(lbl_na)
                else:
                    sep = QFrame(); sep.setFrameShape(QFrame.HLine)
                    sep.setStyleSheet(
                        f"background:{Theme.color('border')};max-height:1px;border:none;")
                    cl2.addWidget(sep)

                    for idx, slot in enumerate(slots, 1):
                        stype = slot.get("type", "work")
                        row_w = QWidget(); row_w.setStyleSheet("background:transparent;")
                        row_l = QHBoxLayout(row_w)
                        row_l.setContentsMargins(0, 1, 0, 1); row_l.setSpacing(6)

                        lbl_n = QLabel(f"{idx:>2}")
                        lbl_n.setFixedWidth(22)
                        lbl_n.setStyleSheet(
                            f"font-size:10px;color:{Theme.color('text_muted')};background:transparent;")
                        lbl_n.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                        row_l.addWidget(lbl_n)

                        if stype == "work":
                            pri    = slot.get("task_priority", 2)
                            color  = PRIORITY_COLORS.get(pri, Theme.color("accent"))
                            s_of_t = slot.get("slot_of_task", "")
                            title  = slot.get("task_title", "")[:28]
                            dur    = slot.get("duration", 0)

                            lbl_icon = QLabel("🔨")
                            lbl_icon.setStyleSheet("background:transparent;font-size:11px;")
                            row_l.addWidget(lbl_icon)

                            lbl_title = QLabel(title)
                            lbl_title.setStyleSheet(
                                f"font-size:11px;color:{Theme.color('text')};background:transparent;")
                            row_l.addWidget(lbl_title, 1)

                            if s_of_t:
                                lbl_sot = QLabel(s_of_t)
                                lbl_sot.setStyleSheet(
                                    f"font-size:10px;color:{Theme.color('text_muted')};background:transparent;")
                                row_l.addWidget(lbl_sot)

                            lbl_dur = QLabel(f"{dur} min")
                            lbl_dur.setStyleSheet(
                                f"font-size:10px;color:{color};background:transparent;font-weight:bold;")
                            lbl_dur.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                            row_l.addWidget(lbl_dur)

                        else:
                            is_long = stype == "long_break"
                            icon    = "🛋" if is_long else "☕"
                            label   = "Long Break" if is_long else "Short Break"
                            clr     = Theme.color("peach") if is_long else Theme.color("text_muted")
                            lbl_brk = QLabel(f"{icon} {label}  {slot.get('duration', 0)} min")
                            lbl_brk.setStyleSheet(
                                f"font-size:10px;color:{clr};background:transparent;")
                            row_l.addWidget(lbl_brk, 1)

                        cl2.addWidget(row_w)

            cl.addWidget(card)

        cl.addStretch()
        self._dayplan_scroll.setWidget(container)

    def _populate_ranking(self):
        COLORS = Theme.priority_colors()
        PRI_LABELS = {1: "Low", 2: "Medium", 3: "High", 4: "Urgent"}

        container = QWidget(); container.setStyleSheet("background:transparent;")
        cl = QVBoxLayout(container); cl.setSpacing(6)

        max_score = max((s.score for s in self._analysis_result.scored_tasks), default=1)

        for rank, st in enumerate(self._analysis_result.scored_tasks, 1):
            card      = QFrame(); card.setObjectName("day_card")
            pri_color = COLORS.get(st.task.get("priority", 2), "#89b4fa")
            card.setStyleSheet(
                f"QFrame#rank_card{{background:{Theme.color('bg_surface0')};"
                f"border-left:3px solid {pri_color};border-radius:10px;padding:12px;}}"
            )
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 8, 14, 8); row.setSpacing(12)

            lbl_rank = QLabel(f"#{rank}")
            lbl_rank.setStyleSheet(
                f"font-size:15px;font-weight:bold;color:{pri_color};background:transparent;")
            lbl_rank.setFixedWidth(32)
            row.addWidget(lbl_rank)

            info = QVBoxLayout(); info.setSpacing(2)
            category = st.task.get("category", "General")
            order_val = st.task.get("order")
            order_str = f" #{order_val}" if order_val else ""
            title_txt = ("⚠️ OVERDUE — " if st.is_overdue else "") + f"{st.task['title']} ({category}{order_str})"
            lbl_title = QLabel(title_txt)
            lbl_title.setStyleSheet(f"font-size:13px;font-weight:bold;color:{Theme.color('text')};background:transparent;")
            info.addWidget(lbl_title)

            blocker = self.db.get_blocking_task(st.task)
            if blocker:
                lbl_dep = QLabel(f"⛓ Waiting for: {blocker['title'][:30]}")
                lbl_dep.setStyleSheet(f"font-size:11px;color:{Theme.color('peach')};background:transparent;")
                info.addWidget(lbl_dep)

            h, m   = divmod(st.remaining_min, 60)
            dl_str = fmt_deadline_str(self.db, st.task.get("deadline", ""))
            meta   = f"⏱ {h}h {m}m left  ·  Priority: {PRI_LABELS.get(st.task.get('priority',2),'')}"
            if dl_str:
                meta += f"  ·  Deadline: {dl_str}"
            if not st.feasible:
                dh, dm2 = divmod(st.deficit_min, 60)
                meta += f"  ·  ❌ short {dh}h {dm2}m"
            lbl_meta = QLabel(meta)
            lbl_meta.setStyleSheet(f"font-size:11px;color:{Theme.color('text_muted')};background:transparent;")
            info.addWidget(lbl_meta)
            row.addLayout(info); row.addStretch()

            sc = QVBoxLayout(); sc.setSpacing(2)
            pb = QProgressBar()
            pb.setRange(0, max(int(max_score * 10), 1))
            pb.setValue(int(st.score * 10))
            pb.setTextVisible(False); pb.setFixedSize(60, 6)
            pb.setStyleSheet(
                f"QProgressBar{{background:{Theme.color('bg_surface0')};border-radius:3px;}}"
                f"QProgressBar::chunk{{background:{pri_color};border-radius:3px;}}"
            )
            lbl_sc = QLabel(f"{st.score:.1f}")
            lbl_sc.setStyleSheet(f"font-size:10px;color:{pri_color};background:transparent;")
            lbl_sc.setAlignment(Qt.AlignCenter)
            sc.addWidget(pb); sc.addWidget(lbl_sc)
            row.addLayout(sc)
            cl.addWidget(card)

        cl.addStretch()
        self._ranking_scroll.setWidget(container)

    @staticmethod
    def _make_placeholder(text: str) -> QWidget:
        w = QWidget(); w.setStyleSheet("background:transparent;")
        vl = QVBoxLayout(w)
        lbl = QLabel(text); lbl.setObjectName("sub"); lbl.setAlignment(Qt.AlignCenter)
        vl.addStretch(); vl.addWidget(lbl); vl.addStretch()
        return w

    def _open_setup(self):
        from ui.planner_setup_dialog import PlannerSetupDialog
        PlannerSetupDialog(self.db, parent=self).exec_()

    def _write_debug_log(self, profile):
        import os, traceback
        log_path = os.path.join(os.path.expanduser("~"), "workcoach_debug.txt")
        try:
            result      = self.scheduler.build_full_schedule()
            all_tasks   = self.db.get_schedulable_tasks()
            navigable   = self.scheduler.get_navigable_work_days(
                __import__("datetime").date.today(), window=30
            )

            lines = []
            sep   = "=" * 70

            lines += [sep, "WORKCOACH DEBUG LOG", sep, ""]
            lines += ["── ACTIVE CONSTRAINTS ──────────────────────────────────────────"]
            lines += [f"  selection_mode          : {profile.selection_mode}"]
            lines += [f"  limit_tasks_enabled     : {profile.limit_tasks_enabled}  (max {profile.max_tasks_per_day_cfg})"]
            lines += [f"  min_distinct_tasks      : {profile.min_distinct_tasks_enabled}  (min {profile.min_distinct_tasks})"]
            lines += [f"  limit_cats_enabled      : {profile.limit_cats_enabled}  (max {profile.max_categories_per_day})"]
            lines += [f"  min_distinct_cats       : {profile.min_distinct_cats_enabled}  (min {profile.min_distinct_cats})"]
            lines += [f"  capacity_min/day        : {profile.capacity_minutes_per_day}"]
            lines += [f"  work_slot_min           : {profile.work_slot_min}"]
            lines += [""]

            lines += ["── ALL SCHEDULABLE TASKS ───────────────────────────────────────"]
            for t in all_tasks:
                rem  = t.get("remaining_minutes") or t.get("estimated_minutes", 0)
                lines += [
                    f"  [{t['id'][:8]}]  {t['title'][:40]:<40}"
                    f"  cat={t.get('category','General'):<15}"
                    f"  pri={t.get('priority',2)}"
                    f"  rem={rem}min"
                    f"  order={t.get('order','')}"
                    f"  status={t.get('status','')}"
                ]
            lines += [""]

            lines += ["── DAY PLAN (Stats panel) ──────────────────────────────────────"]
            for dp in result.day_plans:
                task_names = []
                seen = set()
                for s in dp.slots:
                    if s["type"] == "work" and s.get("task_id") not in seen:
                        seen.add(s["task_id"])
                        task_names.append(s["task_title"][:25])
                lines += [
                    f"  {dp.date}  ({dp.date.strftime('%a')})  "
                    f"work={dp.work_min}min  tasks={len(dp.task_ids)}  "
                    f"| {', '.join(task_names)}"
                ]
            lines += [""]

            lines += ["── NEXT-DAY SLOTS (build_slots_for_date) ───────────────────────"]
            for d in navigable[:15]:
                try:
                    slots  = self.scheduler.build_slots_for_date(d)
                    works  = [s for s in slots if s["type"] == "work"]
                    unique = list(dict.fromkeys(s["task_title"][:25] for s in works))
                    lines += [
                        f"  {d}  ({d.strftime('%a')})  "
                        f"work_slots={len(works)}  tasks={len(unique)}"
                        f"  | {', '.join(unique)}"
                    ]
                except Exception as e:
                    lines += [f"  {d}  ERROR: {e}"]
            lines += [""]

            lines += [sep, "END OF LOG", sep]

            with open(log_path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))

        except Exception:
            with open(log_path, "w", encoding="utf-8") as f:
                f.write("DEBUG LOG ERROR:\n")
                f.write(traceback.format_exc())

    def _load_stats(self):
        profile = self.scheduler.get_profile()

        parts: list = []
        if profile.limit_tasks_enabled:
            parts.append(f"Max {profile.max_tasks_per_day_cfg} tasks/day")
        if profile.min_distinct_tasks_enabled:
            parts.append(f"Min {profile.min_distinct_tasks} tasks/day")
        if profile.limit_cats_enabled:
            parts.append(f"Max {profile.max_categories_per_day} categories/day")
        if profile.min_distinct_cats_enabled:
            parts.append(f"Min {profile.min_distinct_cats} categories/day")
        mode_label = {"score": "Score-first", "balanced": "Balanced", "free": "Free"}.get(
            profile.selection_mode, profile.selection_mode
        )
        parts.append(f"Mode: {mode_label}")

        workload_msg = self.scheduler.get_workload_message()
        self.lbl_workload.setText("⚙️ " + "  ·  ".join(parts) + "\n" + workload_msg)

        feasibility = self.scheduler.deadline_feasibility()
        if not feasibility:
            self.deadline_table.setRowCount(0)
            self._analysis_result = self.scheduler.build_full_schedule()
            self._populate_dayplan()
            self._populate_ranking()
            return

        self._analysis_result = self.scheduler.build_full_schedule()
        full_result  = self._analysis_result
        day_plans    = full_result.day_plans
        scored_tasks = full_result.scored_tasks

        task_last_day = {}
        for dp in day_plans:
            for slot in dp.slots:
                if slot.get("type") == "work" and slot.get("task_id"):
                    task_last_day[slot["task_id"]] = dp.date

        today = date.today()
        max_shortage = max((item.get("shortage_min", 0) for item in feasibility), default=1)

        self.deadline_table.setRowCount(len(feasibility))

        for row, item in enumerate(feasibility):
            task_id = item["task_id"]
            task_title = item["task_title"]
            deadline_str = fmt_deadline_str(self.db, item["deadline"])
            days = item.get("days_until_deadline")
            feasible = item["feasible"]
            shortage_min = item.get("shortage_min", 0)
            priority = item.get("priority", 2)

            priority_icon = {1:"🟢", 2:"🔵", 3:"🟠", 4:"🔴"}.get(priority, "⚪")
            title_text = f"{priority_icon} {task_title}"
            title_item = QTableWidgetItem(title_text)
            title_item.setToolTip(f"Priority: {priority}")
            self.deadline_table.setItem(row, 0, title_item)

            category = item.get("category", "General")
            cat_item = QTableWidgetItem(category)
            cat_item.setToolTip(f"Category: {category}")
            self.deadline_table.setItem(row, 1, cat_item)

            dl_item = QTableWidgetItem(deadline_str)
            dl_item.setTextAlignment(Qt.AlignCenter)
            if days is not None and days < 0:
                dl_item.setForeground(QColor(Theme.color("red")))
            self.deadline_table.setItem(row, 2, dl_item)

            if days is None:
                days_text = "—"
            elif days < 0:
                days_text = f"⚠️ {abs(days)} days overdue"
            elif days == 0:
                days_text = "⚠️ Today"
            else:
                days_text = f"{days} days"
            days_item = QTableWidgetItem(days_text)
            days_item.setTextAlignment(Qt.AlignCenter)
            if days is not None and days <= 1:
                days_item.setForeground(QColor(Theme.color("red")))
            elif days is not None and days <= 3:
                days_item.setForeground(QColor(Theme.color("peach")))
            else:
                days_item.setForeground(QColor(Theme.color("green")))
            self.deadline_table.setItem(row, 3, days_item)

            status_text = "✅ Feasible" if feasible else "❌ Infeasible"
            status_item = QTableWidgetItem(status_text)
            status_item.setTextAlignment(Qt.AlignCenter)
            status_item.setForeground(QColor(Theme.color("green" if feasible else "red")))
            self.deadline_table.setItem(row, 4, status_item)

            shortage_pct = int((shortage_min / max_shortage) * 100) if max_shortage > 0 else 0
            progress_bar = QProgressBar()
            progress_bar.setRange(0, 100)
            progress_bar.setValue(shortage_pct if not feasible else 0)
            progress_bar.setTextVisible(True)
            progress_bar.setFormat(f"{shortage_min//60}h {shortage_min%60}m" if shortage_min > 0 else "OK")
            if not feasible:
                progress_bar.setStyleSheet(f"QProgressBar::chunk{{background:{Theme.color('red')};}}")
            self.deadline_table.setCellWidget(row, 5, progress_bar)

            try:
                dl_date = datetime.fromisoformat(item["deadline"]).date()
                last_day = task_last_day.get(task_id)
                dl_date_str  = fmt_date(self.db, dl_date)
                last_day_str = fmt_date(self.db, last_day) if last_day else None
                if days is not None and days < 0:
                    symbol = "🔴"
                    warning_text = f"{symbol} OVERDUE (was {dl_date_str})"
                elif last_day is None:
                    symbol = "❌"
                    warning_text = f"{symbol} Not scheduled"
                elif not feasible and shortage_min > 0:
                    h = shortage_min // 60
                    m = shortage_min % 60
                    symbol = "⚠️"
                    if last_day:
                        warning_text = f"{symbol} Miss deadline by {h}h {m}m (ends {last_day_str})"
                    else:
                        warning_text = f"{symbol} Miss deadline by {h}h {m}m"
                elif last_day > dl_date:
                    symbol = "⚠️"
                    warning_text = f"{symbol} Finishes {last_day_str} (late by {(last_day - dl_date).days} days)"
                else:
                    symbol = "✅"
                    warning_text = f"{symbol} On track (ends {last_day_str})"
            except Exception:
                warning_text = "—"

            warning_item = QTableWidgetItem(warning_text)
            if "OVERDUE" in warning_text or "Miss deadline" in warning_text or "late" in warning_text:
                warning_item.setForeground(QColor(Theme.color("red")))
            elif "Not scheduled" in warning_text:
                warning_item.setForeground(QColor(Theme.color("peach")))
            else:
                warning_item.setForeground(QColor(Theme.color("green")))
            self.deadline_table.setItem(row, 6, warning_item)

        self._populate_dayplan()
        self._populate_ranking()