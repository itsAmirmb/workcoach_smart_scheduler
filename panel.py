"""
panel.py
────────
WorkCoach Management Panel — version with category groups and enhanced sound settings
"""

from datetime import datetime, date
from date_utils import fmt_date, fmt_datetime, fmt_deadline_str, fmt_day_header, is_jalali_enabled
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QDialog, QLineEdit, QSpinBox,
    QComboBox, QDateTimeEdit, QTextEdit, QFormLayout,
    QTabWidget, QCheckBox, QDoubleSpinBox, QMessageBox,
    QFrame, QGroupBox, QScrollArea, QProgressBar,
    QInputDialog, QListWidget, QListWidgetItem,
    QAbstractItemView, QFileDialog,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractScrollArea, QSplitter, QSizePolicy 
)
from PyQt5.QtCore import Qt, QDateTime, QTimer
from PyQt5.QtGui import QFont, QColor, QPixmap
from db_manager import DatabaseManager
from smart_scheduler import SmartScheduler
from theme import Theme

from import_export import export_data
from import_export import import_data

from pathlib import Path

from task_components import (
    PRIORITY_MAP, PRIORITY_COLORS, STATUS_MAP,
    GROUP_ACCENT_COLORS, DARK_MSG,
    TaskRowWidget, CategoryGroupWidget,
    CategoryManagerDialog, TaskDialog
)



# ══════════════════════════════════════════════════════════════════════════════
# Management Panel
# ══════════════════════════════════════════════════════════════════════════════

class ManagementPanel(QMainWindow):

    def __init__(self, db: DatabaseManager, scheduler: SmartScheduler = None, widget_ref=None):
        super().__init__()
        self.db         = db
        Theme.apply(db)
        self.scheduler  = scheduler or SmartScheduler(db)
        if self.db.get_config().get("debug_enabled", False):
            from debug_scheduler import dump_scheduler_debug
            dump_scheduler_debug(self.db, self.scheduler)
        self.widget_ref = widget_ref
        self._group_widgets: list = []
        self._selected_ids: set = set()   # id تسک‌های انتخاب‌شده
        self._drag_pos = None             # برای drag کردن پنجره

        # پنجره بدون title bar سیستم‌عامل
        self.setWindowTitle("WorkCoach — Management Panel")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setMinimumSize(900, 700)

        # ── Central widget با title bar سفارشی ──────────────────────────────
        central = QWidget()
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Title bar
        root_layout.addWidget(self._build_title_bar())

        # محتوای اصلی (tabs)
        tabs = QTabWidget()
        tabs.addTab(self._build_tasks_tab(),    "📋 Tasks")
        tabs.addTab(self._build_stats_tab(),    "📊 Stats")
        tabs.addTab(self._build_settings_tab(), "⚙️ Settings")
        root_layout.addWidget(tabs)

        self.setCentralWidget(central)
        self._apply_style()
        self.resize(920, 640)

    def _build_title_bar(self) -> QWidget:
        """Title bar سفارشی با رنگ تم."""
        bar = QWidget()
        bar.setObjectName("custom_title_bar")
        bar.setFixedHeight(36)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(8)

        lbl_icon = QLabel()
        from main import app_icon
        pixmap = app_icon().pixmap(24, 24)
        lbl_icon.setPixmap(pixmap)
        lbl_icon.setStyleSheet("background:transparent;")
        lbl_title = QLabel("WorkCoach — Management Panel")
        lbl_title.setObjectName("title_bar_label")

        layout.addWidget(lbl_icon)
        layout.addWidget(lbl_title)
        layout.addStretch()

        # دکمه‌های کنترل
        btn_min   = QPushButton("─")
        btn_max   = QPushButton("□")
        btn_close = QPushButton("✕")

        for btn in (btn_min, btn_max, btn_close):
            btn.setFixedSize(32, 28)
            btn.setObjectName("title_btn")
            btn.setCursor(Qt.PointingHandCursor)

        btn_close.setObjectName("title_btn_close")

        btn_min.clicked.connect(self.showMinimized)
        btn_max.clicked.connect(self._toggle_maximize)
        btn_close.clicked.connect(self.close)

        layout.addWidget(btn_min)
        layout.addWidget(btn_max)
        layout.addWidget(btn_close)

        self._title_bar = bar
        return bar

    def _toggle_maximize(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    # ── Drag برای جابجایی پنجره ───────────────────────────────────────────────
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            # فقط وقتی روی title bar کلیک شده
            if hasattr(self, '_title_bar') and self._title_bar.geometry().contains(event.pos()):
                self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() == Qt.LeftButton:
            self.move(event.globalPos() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    # ── Tasks Tab ─────────────────────────────────────────────────────────────

    def _build_tasks_tab(self) -> QWidget:
        w = QWidget(); outer = QVBoxLayout(w)
        outer.setContentsMargins(16,16,16,16); outer.setSpacing(10)

        toolbar = QHBoxLayout(); toolbar.setSpacing(8)

        # ── نوار عملیات گروهی ────────────────────────────────────────────────
        self.bulk_bar = self._build_bulk_bar()
        outer.addWidget(self.bulk_bar)
        self.bulk_bar.setVisible(False)   # اول مخفیه
        # ── نوار عملیات گروهی ────────────────────────────────────────────────end


        def tb(label, primary=False):
            b = QPushButton(label); b.setObjectName("btn_primary" if primary else "btn_secondary"); return b
        
        self.btn_select_all = QPushButton("☑ Select All")
        self.btn_select_all.setObjectName("btn_secondary")
        self.btn_select_all.setCheckable(True)
        self.btn_select_all.clicked.connect(self._toggle_select_all)
        toolbar.addWidget(self.btn_select_all)

        btn_add      = tb("➕ New Task", True)
        btn_cat_mgr  = tb("📦 Manage Categories")
        btn_refresh  = tb("🔄")
        btn_progress = tb("✏️ Edit Progress")
        btn_expand   = tb("⊞ Expand All")
        btn_collapse = tb("⊟ Collapse All")

        #log start
        btn_logs = QPushButton("📊 Session Logs")
        btn_logs.setObjectName("btn_secondary")
        btn_logs.clicked.connect(self._open_logs)
        #log end

        btn_add.clicked.connect(lambda: self._open_add_dialog())
        btn_cat_mgr.clicked.connect(self._open_category_manager)
        btn_refresh.clicked.connect(self._refresh)
        btn_progress.clicked.connect(self._open_progress_edit)
        btn_expand.clicked.connect(lambda: [g.expand() for g in self._group_widgets])
        btn_collapse.clicked.connect(lambda: [g.collapse() for g in self._group_widgets])

        for b in (btn_add, btn_cat_mgr, btn_refresh, btn_progress, btn_expand, btn_collapse, btn_logs):
            toolbar.addWidget(b)
        toolbar.addStretch()
        outer.addLayout(toolbar)

        self.lbl_overview = QLabel(""); self.lbl_overview.setObjectName("overview_bar")
        

        # ── Sort bar ─────────────────────────────────────────────────────────
        outer.addWidget(self._build_sort_bar())
        outer.addWidget(self.lbl_overview)

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        self._task_scroll = scroll   # برای restore موقعیت اسکرول در _load_tasks
        self._groups_container = QWidget()
        self._groups_container.setStyleSheet("background:transparent;")
        self._groups_layout    = QVBoxLayout(self._groups_container)
        self._groups_layout.setSpacing(8); self._groups_layout.setContentsMargins(0,0,4,0)
        self._groups_layout.addStretch()
        scroll.setWidget(self._groups_container); outer.addWidget(scroll)

        self._load_tasks()
        return w
    
    
    def _build_sort_bar(self) -> QWidget:
        """نوار انتخاب ترتیب کتگوری‌ها."""
        bar = QFrame(); bar.setObjectName("sort_bar")
        bar.setStyleSheet(
            f"QFrame#sort_bar{{background:{Theme.color('bg_card_alt')};"
            f"border-radius:8px;border:1px solid {Theme.color('border')};padding:0px;}}"
        )
        row = QHBoxLayout(bar); row.setContentsMargins(10, 5, 10, 5); row.setSpacing(6)

        lbl = QLabel("Sort groups:")
        lbl.setStyleSheet(f"color:{Theme.color('text_sub')};font-size:12px;background:transparent;")
        row.addWidget(lbl)

        SORT_MODES = [
            ("custom",      "⚙ Custom",       "Use the manual order set in Manage Categories → Order tab"),
            ("excluded",    "📌 By Activity",  "Active categories first (fewest excluded tasks → most excluded)"),
            ("most_tasks",  "↓ Most Tasks",    "Categories with the most pending tasks first"),
            ("fewest_tasks","↑ Fewest Tasks",  "Categories with the fewest pending tasks first"),
            ("alpha",       "A→Z",             "Alphabetical order"),
        ]

        current_mode = self.db.get_config().get("category_sort_mode", "custom")
        self._sort_btns: dict = {}

        for mode, label, tip in SORT_MODES:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(mode == current_mode)
            btn.setToolTip(tip)
            btn.setObjectName("sort_btn_active" if mode == current_mode else "sort_btn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _, m=mode: self._set_sort_mode(m))
            self._sort_btns[mode] = btn
            row.addWidget(btn)
            
        self._sort_bar = bar
        row.addStretch()


        return bar

    def _set_sort_mode(self, mode: str):
        """حالت sort رو عوض می‌کنه، config رو ذخیره می‌کنه و task list رو refresh می‌کنه."""
        self.db.update_config(category_sort_mode=mode)
        # آپدیت ظاهر دکمه‌ها
        for m, btn in self._sort_btns.items():
            btn.setChecked(m == mode)
            btn.setObjectName("sort_btn_active" if m == mode else "sort_btn")
            btn.setStyle(btn.style())   # force style refresh
        self._load_tasks()

    def _build_bulk_bar(self) -> QWidget:
        bar = QFrame(); bar.setObjectName("bulk_bar")
        bar.setStyleSheet( 
            f"QFrame#bulk_bar{{background:{Theme.color('bg_card_alt')};border-radius:10px;"
            f"border:1px solid {Theme.color('border_focus')};padding:4px;}}"
              )
        
        row = QHBoxLayout(bar); row.setContentsMargins(12,6,12,6); row.setSpacing(8)

        self.lbl_bulk_count = QLabel("0 selected")
        self.lbl_bulk_count.setStyleSheet(f"color:{Theme.color('text')};font-size:13px;font-weight:bold;")
        row.addWidget(self.lbl_bulk_count)

        row.addSpacing(12)

        def _bulk_btn(label, tip, slot, danger=False):
            b = QPushButton(label)
            b.setObjectName("btn_secondary" if not danger else "btn_danger")
            b.setToolTip(tip)
            b.clicked.connect(slot)
            row.addWidget(b)
            return b
        _bulk_btn("🔒",      "Exclude: Exclude selected from schedule", self._bulk_exclude)
        _bulk_btn("📌",      "Include: Include selected in schedule",   self._bulk_include)
        _bulk_btn("📅",      "Set Deadline: Set deadline N days from today (0=today, negative=past)",  self._bulk_set_deadline)
        _bulk_btn("⬆",        "Increase Deadline: Add N days to each task's existing deadline",              self._bulk_increase_deadline)
        _bulk_btn("🏷️",      "Set Priority: Change priority for selected",                             self._bulk_set_priority)
        _bulk_btn("📦",     "Move Category: Move to another category",                                 self._bulk_move_category)
        _bulk_btn("✅",          "Mark Done: Mark selected as done",                                    self._bulk_mark_done)
        _bulk_btn("↩️",            "Unmark: Reset progress to 0 and status to todo",                  self._bulk_unmark)
        _bulk_btn("🗑️",   "Delete Selected: Delete selected tasks",                                    self._bulk_delete, danger=True)




        row.addStretch()

        btn_clear = QPushButton("✕ Clear")
        btn_clear.setObjectName("btn_secondary")
        btn_clear.clicked.connect(self._clear_selection)
        row.addWidget(btn_clear)

        return bar
    
    def _toggle_select_all(self, checked: bool):
        """انتخاب/عدم انتخاب همه تسک‌ها در همه گروه‌ها"""
        self._selected_ids.clear()
        if checked:
            for group in self._group_widgets:
                group.set_group_selected(True)
                for row in group._task_rows:
                    self._selected_ids.add(row.task["id"])
        else:
            for group in self._group_widgets:
                group.set_group_selected(False)
        self._update_bulk_bar()
        # وضعیت دکمه Select All را هماهنگ می‌کنیم (اگر همه تسک‌ها انتخاب شدند، دکمه باقی بماند)
        self.btn_select_all.setChecked(checked)

    def _update_bulk_bar(self):
        count = len(self._selected_ids)
        self.bulk_bar.setVisible(count > 0)   # ← hide وقتی خالیه
        self.lbl_bulk_count.setText(f"{count} task{'s' if count!=1 else ''} selected")

    def _bulk_exclude(self):
        for tid in self._selected_ids:
            self.db.update_task(tid, excluded=True)
        self._clear_selection()

    def _bulk_include(self):
        for tid in self._selected_ids:
            self.db.update_task(tid, excluded=False)
        self._clear_selection()

    def _clear_selection(self):
        self._selected_ids.clear()
        self.bulk_bar.setVisible(False)   # ← مستقیم hide کن
        self._load_tasks()


    def _bulk_set_deadline(self):
        from PyQt5.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QSpinBox, QLabel, QDialogButtonBox
        dlg = QDialog(self); dlg.setWindowTitle("Set Deadline")
        dlg.setStyleSheet(Theme.get("msg"))
        vbox = QVBoxLayout(dlg)
        vbox.addWidget(QLabel(f"Set deadline for {len(self._selected_ids)} tasks:"))
        row = QHBoxLayout()
        row.addWidget(QLabel("In"))
        spin = QSpinBox()
        spin.setRange(-365, 365)   # ← منفی و صفر هم مجازه
        spin.setValue(7)
        spin.setSuffix(" days from today  (0 = today, negative = past)")
        row.addWidget(spin); row.addStretch()
        vbox.addLayout(row)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject)
        vbox.addWidget(btns)
        if dlg.exec_() != QDialog.Accepted:
            return
        from datetime import date, timedelta
        deadline = (date.today() + timedelta(days=spin.value())).isoformat() + "T23:59"
        for tid in self._selected_ids:
            self.db.update_task(tid, deadline=deadline)
        self._clear_selection()


    def _bulk_increase_deadline(self):
        from PyQt5.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QSpinBox, QLabel, QDialogButtonBox
        dlg = QDialog(self); dlg.setWindowTitle("Increase Deadline")
        dlg.setStyleSheet(Theme.get("msg"))
        vbox = QVBoxLayout(dlg)
        vbox.addWidget(QLabel(f"Add N days to deadline of {len(self._selected_ids)} tasks:"))
        vbox.addWidget(QLabel("Tasks without a deadline will be skipped.", ))
        row = QHBoxLayout()
        row.addWidget(QLabel("Add"))
        spin = QSpinBox()
        spin.setRange(-365, 365)   # منفی = جلو کشیدن ددلاین
        spin.setValue(7)
        spin.setSuffix(" days")
        row.addWidget(spin); row.addStretch()
        vbox.addLayout(row)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject)
        vbox.addWidget(btns)
        if dlg.exec_() != QDialog.Accepted:
            return
        from datetime import datetime, timedelta
        for tid in self._selected_ids:
            task = self.db.get_task_by_id(tid)
            if not task or not task.get("deadline"):
                continue   # بدون deadline رد می‌شه
            try:
                dl  = datetime.fromisoformat(task["deadline"])
                new = (dl + timedelta(days=spin.value())).isoformat()[:16]  # YYYY-MM-DDTHH:MM
                self.db.update_task(tid, deadline=new)
            except Exception:
                continue
        self._clear_selection()


    def _bulk_set_priority(self):
        from PyQt5.QtWidgets import QInputDialog
        levels = ["1 — Low", "2 — Normal", "3 — High", "4 — Critical"]
        choice, ok = QInputDialog.getItem(self, "Set Priority", "Priority:", levels, 1, False)
        if not ok: return
        pri = int(choice[0])
        for tid in self._selected_ids:
            self.db.update_task(tid, priority=pri)
        self._clear_selection()

    def _bulk_move_category(self):
        from PyQt5.QtWidgets import QInputDialog
        cats = self.db.get_categories()
        choice, ok = QInputDialog.getItem(self, "Move Category", "Target category:", cats, 0, False)
        if not ok: return
        for tid in self._selected_ids:
            self.db.update_task(tid, category=choice)
        self._clear_selection()

    def _bulk_mark_done(self):
        from PyQt5.QtWidgets import QMessageBox
        mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Mark Done")
        mb.setText(f"Mark {len(self._selected_ids)} tasks as done?")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if mb.exec_() != QMessageBox.Yes: return
        for tid in self._selected_ids:
            self.db.mark_done(tid)
        self._clear_selection()

    def _bulk_unmark(self):
        from PyQt5.QtWidgets import QMessageBox
        mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Unmark Tasks")
        mb.setText(f"Reset {len(self._selected_ids)} tasks to todo with 0% progress?")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if mb.exec_() != QMessageBox.Yes:
            return
        for tid in self._selected_ids:
            self.db.update_task(tid, status="todo", progress_percent=0, actual_minutes=0)
        self._clear_selection()

    def _bulk_delete(self):
        from PyQt5.QtWidgets import QMessageBox
        mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Delete Tasks")
        mb.setText(f"Delete {len(self._selected_ids)} tasks? This cannot be undone.")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if mb.exec_() != QMessageBox.Yes: return
        for tid in list(self._selected_ids):
            self.db.delete_task(tid)
        self._clear_selection()

    def _refresh(self):
        self.db._migrate_orders()
        self._load_tasks()

    def _load_tasks(self):
        self.setUpdatesEnabled(False)

        # ── ۱. ذخیره وضعیت collapse/expand هر کتگوری ────────────────────────
        collapsed_cats: set[str] = set()
        for gw in self._group_widgets:
            if not gw._expanded:
                collapsed_cats.add(gw.category)

        # ── ۲. ذخیره anchor اسکرول: اولین کتگوری که در viewport دیده می‌شه ──
        scroll_area = getattr(self, "_task_scroll", None)
        scroll_val  = scroll_area.verticalScrollBar().value() if scroll_area else 0
        # نام کتگوری که header آن در ناحیه قابل مشاهده است (anchor بصری)
        _anchor_cat: str | None = None
        _anchor_offset: int = 0   # فاصله بالای gw از بالای viewport
        if scroll_area and self._group_widgets:
            vp_top = scroll_val
            container = self._groups_container
            for gw in self._group_widgets:
                from PyQt5.QtCore import QPoint
                gw_y = gw.mapTo(container, QPoint(0, 0)).y()
                if gw_y >= vp_top:
                    _anchor_cat    = gw.category
                    _anchor_offset = gw_y - vp_top
                    break

        try:
            self._group_widgets.clear()
            while self._groups_layout.count() > 1:
                item = self._groups_layout.takeAt(0)
                if item.widget(): item.widget().deleteLater()

            tasks  = self.db.get_all_tasks()
            groups: dict = {c: [] for c in self.db.get_categories()}
            for t in tasks:
                cat = t.get("category") or "General"
                groups.setdefault(cat, []).append(t)
            # بازنشانی انتخاب‌ها (چون تسک‌ها دوباره ساخته شدند)
            self._selected_ids.clear()
            self._update_bulk_bar()
            self.btn_select_all.setChecked(False)

            sort_mode  = self.db.get_config().get("category_sort_mode", "custom")
            user_order = self.db.get_category_order()

            def gsort(item):
                cat, ts = item
                empty_flag = 1 if not ts else 0          # کتگوری خالی همیشه آخر
                pending = [t for t in ts if t.get("status") != "done"]
                excluded_cnt = sum(1 for t in ts if t.get("excluded", False))

                if sort_mode == "custom":
                    if user_order:
                        try:    manual_idx = user_order.index(cat)
                        except ValueError: manual_idx = len(user_order)
                    else:
                        manual_idx = 0
                    return (empty_flag, manual_idx, cat)

                elif sort_mode == "excluded":
                    # فعال‌ترین کتگوری اول: کمترین excluded، بیشترین pending
                    return (empty_flag, excluded_cnt, -len(pending), cat)

                elif sort_mode == "most_tasks":
                    return (empty_flag, -len(pending), cat)

                elif sort_mode == "fewest_tasks":
                    return (empty_flag, len(pending), cat)

                else:  # alpha
                    return (empty_flag, cat.lower())

            for idx, (cat, cat_tasks) in enumerate(sorted(groups.items(), key=gsort)):
                color        = GROUP_ACCENT_COLORS()[idx % len(GROUP_ACCENT_COLORS())]
            ###################################
                def task_sort_key(t):
                    # اولویت اصلی: فعال (excluded=False) جلوتر از غیرفعال (excluded=True)
                    excluded_order = 0 if not t.get("excluded", False) else 1

                    # وضعیت: in_progress (0), todo (1), done (2)
                    status_order = {"in_progress": 0, "todo": 1, "done": 2}
                    status_val = status_order.get(t.get("status", "todo"), 1)

                    return (
                        excluded_order,
                        status_val,
                        t.get("order", 9999),       # ترتیب order در کتگوری (اصلی‌ترین معیار)
                        -t.get("priority", 2),       # اولویت بالاتر = عدد کوچکتر
                        -t.get("progress_percent", 0)
                    )
                sorted_tasks = sorted(cat_tasks, key=task_sort_key)




            ####################################
                # ── ۳. وضعیت expand/collapse رو مستقیم به constructor پاس می‌دیم
                # تا ویجت از همان ابتدا در حالت درست ساخته شود و layout jump نداشته باشیم
                is_expanded = cat not in collapsed_cats
                grp = CategoryGroupWidget(cat, sorted_tasks, self, accent_color=color, expanded=is_expanded)

                self._group_widgets.append(grp)
                self._groups_layout.insertWidget(self._groups_layout.count()-1, grp)

            total_tasks = len(tasks)
            done_count = sum(1 for t in tasks if t.get("status") == "done")
            excluded_count = sum(1 for t in tasks if t.get("excluded", False))

            # تسک‌های فعال (نه done و نه excluded)
            active_pending = [t for t in tasks if t.get("status") != "done" and not t.get("excluded", False)]
            pending_count = len(active_pending)
            remaining_minutes = sum(t.get("estimated_minutes", 0) for t in active_pending)
            rem_h, rem_m = divmod(remaining_minutes, 60)

            # مجموع زمان تخمینی همه تسک‌ها (بدون فیلتر)
            total_minutes_all = sum(t.get("estimated_minutes", 0) for t in tasks)
            total_h, total_m = divmod(total_minutes_all, 60)

            # ساخت متن overview
            self.lbl_overview.setText(
                f"📦 {len(groups)} groups  ·  📌 {pending_count} pending ·  🚫 {excluded_count} excluded  ·  ✅ {done_count} done  ·  "
                f"⏱ {rem_h}h {rem_m}m remaining  ·  🕒 {total_h}h {total_m}m total"
            )
        finally:
            # فعال‌سازی مجدد رندر رابط کاربری در بلوک finally
            self.setUpdatesEnabled(True)

            # ── ۴. بازگرداندن موقعیت اسکرول (anchor-based) ──────────────────
            # اگر یه کتگوری anchor داریم، scroll می‌کنیم تا همان کتگوری در همان offset دیده شه
            # این روش وقتی category order عوض می‌شه هم درست کار می‌کنه
            if scroll_area:
                def _do_restore(sa=scroll_area, anchor=_anchor_cat, offset=_anchor_offset, fallback=scroll_val):
                    # پیدا کردن گروه anchor در ویجت‌های جدید
                    if anchor:
                        container = self._groups_container
                        for gw in self._group_widgets:
                            if gw.category == anchor:
                                from PyQt5.QtCore import QPoint
                                gw_y = gw.mapTo(container, QPoint(0, 0)).y()
                                sa.verticalScrollBar().setValue(max(0, gw_y - offset))
                                return
                    # fallback: pixel قبلی (برای حالتی که کتگوری حذف شده)
                    if fallback > 0:
                        sa.verticalScrollBar().setValue(fallback)
                QTimer.singleShot(0, lambda: QTimer.singleShot(0, _do_restore))
    # ── Task actions ──────────────────────────────────────────────────────────

    def _open_add_dialog(self, preset_category:str=""):
        dlg = TaskDialog(self.db, preset_category=preset_category, parent=self)
        if dlg.exec_() == QDialog.Accepted: self._load_tasks()

    def _open_edit_dialog(self, task_id:str):
        dlg = TaskDialog(self.db, task_id=task_id, parent=self)
        if dlg.exec_() == QDialog.Accepted: self._load_tasks()

    def _duplicate_task(self, task_id: str):
        task = self.db.get_task_by_id(task_id)
        if not task:
            return
        self.db.add_task(
            title=task["title"],
            estimated_minutes=task.get("estimated_minutes", 30),
            priority=task.get("priority", 2),
            deadline=task.get("deadline", ""),
            category=task.get("category", "General"),
            notes=task.get("notes", ""),
            excluded=task.get("excluded", False),
        )
        self._load_tasks()
        
    def _delete_task(self, task_id:str):
        task = self.db.get_task_by_id(task_id)
        if not task: return
        mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Delete Task"); mb.setStandardButtons(QMessageBox.Yes|QMessageBox.No)
        mb.setText(f"Delete task '{task['title']}'?")
        if mb.exec_() == QMessageBox.Yes:
            self.db.delete_task(task_id); self._load_tasks()

    def _mark_done(self, task_id:str):
        self.db.mark_done(task_id); self._load_tasks()

    def _revert_task(self, task_id:str):
        task = self.db.get_task_by_id(task_id)
        if not task: return
        dlg = QInputDialog(self); dlg.setStyleSheet(Theme.get("msg"))
        dlg.setWindowTitle("Revert Task")
        dlg.setLabelText(f"Task: '{task['title']}'\nSet current progress % (0–99):")
        dlg.setIntRange(0,99); dlg.setIntValue(task.get("progress_percent",80))
        if dlg.exec_():
            self.db.update_task(task_id, status="in_progress",
                                progress_percent=dlg.intValue(), completed_at=None)
            self._load_tasks()

    def _open_progress_edit(self):
        from session_review import SessionReviewDialog
        dlg = SessionReviewDialog(self.db, worked_task_ids=None, parent=self,
            title="✏️ Edit Task Progress", subtitle="Adjust progress for any task")
        dlg.exec_(); self._load_tasks()

    def _open_logs(self):
        from session_log_dialog import SessionLogDialog
        dlg = SessionLogDialog(self.db.event_logger, db=self.db, parent=self)
        dlg.setWindowModality(Qt.NonModal)
        dlg.show()

    # ── Category actions ──────────────────────────────────────────────────────

    def _open_category_manager(self):
        dlg = CategoryManagerDialog(self.db, parent=self)
        dlg.exec_(); self._load_tasks()

    def _rename_category(self, old_name:str):
        dlg = QInputDialog(self); dlg.setStyleSheet(Theme.get("msg"))
        dlg.setWindowTitle("Rename Category"); dlg.setLabelText(f"New name for '{old_name}':")
        dlg.setTextValue(old_name)
        if dlg.exec_():
            new_name = dlg.textValue().strip()
            if new_name and new_name != old_name:
                self.db.rename_category(old_name, new_name); self._load_tasks()

    def _delete_category(self, cat_name:str):
        tasks_in_cat = [t for t in self.db.get_all_tasks() if t.get("category")==cat_name]
        choices      = ["❌ Delete all tasks", "📦 Move to 'General'"]
        dlg = QInputDialog(self); dlg.setStyleSheet(Theme.get("msg"))
        dlg.setWindowTitle("Delete Category")
        dlg.setLabelText(f"Category '{cat_name}' — {len(tasks_in_cat)} tasks\nWhat should happen?")
        dlg.setComboBoxItems(choices); dlg.setComboBoxEditable(False)
        if not dlg.exec_(): return
        choice = dlg.textValue()
        if choice == choices[0]:
            mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
            mb.setWindowTitle("Confirm Delete"); mb.setStandardButtons(QMessageBox.Yes|QMessageBox.No)
            mb.setText(f"Delete all {len(tasks_in_cat)} tasks?")
            if mb.exec_() == QMessageBox.Yes:
                for t in tasks_in_cat: self.db.delete_task(t["id"])
                self.db.remove_category(cat_name)
        else:
            for t in tasks_in_cat: self.db.update_task(t["id"], category="General")
            self.db.remove_category(cat_name)
        self._load_tasks()

    # ── Stats Tab ─────────────────────────────────────────────────────────────

    def _build_stats_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Toolbar (بالای همه تب‌ها، مشترک) ────────────────────────────────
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

        # ── Tab 1: Overview (لیبل‌ها + جدول) ────────────────────────────────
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

        # ── Controls ──────────────────────────────────────────────────────────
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

        # ── در حالت Advanced، کارت‌های روز رو از build_slots_for_date می‌سازیم ──
        # ساختار: list of dict با کلیدهای date, slots, work_min, task_ids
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

        # ── خلاصه آماری ─────────────────────────────────────────────────────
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
                # ── Overview: اسامی یونیک تسک‌ها ────────────────────────────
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
                # ── Detailed: همه اسلات‌ها ───────────────────────────────────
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

            # dependency badge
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
        from planner_setup_dialog import PlannerSetupDialog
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

            # ── Profile / Constraints ─────────────────────────────────────────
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

            # ── All schedulable tasks ─────────────────────────────────────────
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

            # ── Day Plan (Stats panel) ────────────────────────────────────────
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

            # ── Next-day slots (SlotOrderDialog) ─────────────────────────────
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

        # ── Constraint summary ────────────────────────────────────────────────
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
            # still populate day plan / ranking with empty result
            self._analysis_result = self.scheduler.build_full_schedule()
            self._populate_dayplan()
            self._populate_ranking()
            return

        # دریافت اطلاعات برنامه روزانه — یک بار فراخوانی، همه‌جا استفاده
        self._analysis_result = self.scheduler.build_full_schedule()
        full_result  = self._analysis_result
        day_plans    = full_result.day_plans
        scored_tasks = full_result.scored_tasks

        # آخرین روز برنامه ریزی شده برای هر task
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

            # ستون 1: Task (تنها عنوان تسک، بدون دسته‌بندی)
            priority_icon = {1:"🟢", 2:"🔵", 3:"🟠", 4:"🔴"}.get(priority, "⚪")
            title_text = f"{priority_icon} {task_title}"
            title_item = QTableWidgetItem(title_text)
            title_item.setToolTip(f"Priority: {priority}")
            self.deadline_table.setItem(row, 0, title_item)

            # ستون 0: Category
            category = item.get("category", "General")
            cat_item = QTableWidgetItem(category)
            cat_item.setToolTip(f"Category: {category}")
            self.deadline_table.setItem(row, 1, cat_item)


            # ستون 1: ددلاین
            dl_item = QTableWidgetItem(deadline_str)
            dl_item.setTextAlignment(Qt.AlignCenter)     # وسط‌چین
            if days is not None and days < 0:
                dl_item.setForeground(QColor(Theme.color("red")))
            self.deadline_table.setItem(row, 2, dl_item)

            # ستون 2: روزهای باقی‌مانده
            if days is None:
                days_text = "—"
            elif days < 0:
                days_text = f"⚠️ {abs(days)} days overdue"
            elif days == 0:
                days_text = "⚠️ Today"
            else:
                days_text = f"{days} days"
            days_item = QTableWidgetItem(days_text)
            days_item.setTextAlignment(Qt.AlignCenter)     # وسط‌چین

            if days is not None and days <= 1:
                days_item.setForeground(QColor(Theme.color("red")))
            elif days is not None and days <= 3:
                days_item.setForeground(QColor(Theme.color("peach")))
            else:
                days_item.setForeground(QColor(Theme.color("green")))
            self.deadline_table.setItem(row, 3, days_item)

            # ستون 3: امکان‌پذیری (Feasible)
            status_text = "✅ Feasible" if feasible else "❌ Infeasible"
            status_item = QTableWidgetItem(status_text)
            status_item.setTextAlignment(Qt.AlignCenter)     # وسط‌چین
            status_item.setForeground(QColor(Theme.color("green" if feasible else "red")))
            self.deadline_table.setItem(row, 4, status_item)

            # ستون 4: کمبود زمان (نوار پیشرفت)
            shortage_pct = int((shortage_min / max_shortage) * 100) if max_shortage > 0 else 0
            progress_bar = QProgressBar()
            progress_bar.setRange(0, 100)
            progress_bar.setValue(shortage_pct if not feasible else 0)
            progress_bar.setTextVisible(True)
            progress_bar.setFormat(f"{shortage_min//60}h {shortage_min%60}m" if shortage_min > 0 else "OK")
            if not feasible:
                progress_bar.setStyleSheet(f"QProgressBar::chunk{{background:{Theme.color('red')};}}")
            self.deadline_table.setCellWidget(row, 5, progress_bar)

            # ستون 5: هشدار برنامه (نماد + تاریخ پایان برنامه)
            # ستون 5: هشدار برنامه (نماد + توضیح)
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

        # self.deadline_table.resizeColumnsToContents()
        self._populate_dayplan()
        self._populate_ranking()

    # ── Settings Tab (enhanced with full sound customization) ─────────────────

    def _build_settings_tab(self) -> QWidget:
        from sound_manager import SoundManager, SYSTEM_SOUND_LABELS, DEFAULT_SOUNDS, get_builtin_sound, BUILTIN_WAV_NAMES

        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        inner  = QWidget(); inner.setStyleSheet("background:transparent;")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(16,16,16,16); layout.setSpacing(16)
        scroll.setWidget(inner); outer.addWidget(scroll)

        cfg = self.db.get_config()
        snd = SoundManager(self.db)


        # ── Import / Export ──────────────────────────────────────────
        grp_io = QGroupBox("📁 Backup & Transfer")
        io_layout = QHBoxLayout(grp_io)
        btn_export = QPushButton("💾 Export Data")
        btn_export.setObjectName("btn_secondary")
        btn_export.clicked.connect(lambda: self._export_data())
        btn_import = QPushButton("📂 Import Data")
        btn_import.setObjectName("btn_secondary")
        btn_import.clicked.connect(lambda: self._import_data())
        io_layout.addWidget(btn_export)
        io_layout.addWidget(btn_import)
        io_layout.addStretch()
        layout.addWidget(grp_io)


        # ── Appearance ───────────────────────────────────────────────────────────
        grp_appearance = QGroupBox("🎨 Appearance")
        app_layout = QHBoxLayout(grp_appearance)
        self.btn_theme_toggle = QPushButton(
            "☀️ Switch to Light" if Theme.is_dark() else "🌙 Switch to Dark"
        )
        self.btn_theme_toggle.setObjectName("btn_secondary")
        self.btn_theme_toggle.clicked.connect(self._toggle_theme)
        app_layout.addWidget(self.btn_theme_toggle)
        app_layout.addStretch()
        layout.addWidget(grp_appearance)

        # ── Calendar Type ─────────────────────────────────────────────────────
        grp_cal = QGroupBox("📆 Calendar / تقویم")
        cal_form = QFormLayout(grp_cal)
        self.cmb_calendar = QComboBox()
        self.cmb_calendar.addItem("🌍 Gregorian  (میلادی)", "gregorian")
        self.cmb_calendar.addItem("☀️ Jalali / Shamsi  (شمسی ۱۴۰۵)", "jalali")
        _cal_type = cfg.get("calendar_type", "gregorian")
        self.cmb_calendar.setCurrentIndex(0 if _cal_type == "gregorian" else 1)
        cal_info = QLabel("Affects all date displays: deadlines, day headers, planner cards.")
        cal_info.setObjectName("info"); cal_info.setWordWrap(True)
        cal_form.addRow("Date format:", self.cmb_calendar)
        cal_form.addRow("", cal_info)
        layout.addWidget(grp_cal)

        # ── Size  ────────────────────────────────────────────────────────
        grp_ui = QGroupBox("💻 Widget Size"); form3 = QFormLayout(grp_ui)
        self.spin_opacity = QDoubleSpinBox(); self.spin_opacity.setRange(0.3,1.0); self.spin_opacity.setSingleStep(0.05)
        self.spin_opacity.setValue(cfg.get("widget_opacity",0.92))
        self.spin_scale = QDoubleSpinBox(); self.spin_scale.setRange(0.7,2.5); self.spin_scale.setSingleStep(0.1)
        self.spin_scale.setDecimals(1); self.spin_scale.setSuffix("x")
        self.spin_scale.setValue(cfg.get("ui_scale",1.0))
        self.spin_scale.setToolTip("0.8=small  1.0=normal  1.5=large  2.0=xlarge")
        self.chk_transp = QCheckBox("Transparent background"); self.chk_transp.setChecked(cfg.get("widget_transparent_bg",True))
        self.chk_aot    = QCheckBox("Always on top");          self.chk_aot.setChecked(cfg.get("widget_always_on_top",True))
        form3.addRow("Opacity:", self.spin_opacity)
        form3.addRow("UI Scale:", self.spin_scale)
        form3.addRow("Background:", self.chk_transp)
        form3.addRow("Window:", self.chk_aot)
        layout.addWidget(grp_ui)

        # ── Timing ───────────────────────────────────────────────────────────
        grp_t = QGroupBox("⏱️ Timing"); form = QFormLayout(grp_t)
        self.spin_work  = QSpinBox(); self.spin_work.setRange(5,120);  self.spin_work.setSuffix(" min")
        self.spin_short = QSpinBox(); self.spin_short.setRange(1,30);  self.spin_short.setSuffix(" min")
        self.spin_long  = QSpinBox(); self.spin_long.setRange(5,60);   self.spin_long.setSuffix(" min")
        self.spin_after      = QSpinBox(); self.spin_after.setRange(1,10)
        self.spin_max_consec = QSpinBox(); self.spin_max_consec.setRange(1,6)
        self.spin_work.setValue(cfg.get("work_slot_minutes",25))
        self.spin_short.setValue(cfg.get("short_break_minutes",5))
        self.spin_long.setValue(cfg.get("long_break_minutes",20))
        self.spin_after.setValue(cfg.get("slots_before_long_break",4))
        self.spin_max_consec.setValue(cfg.get("max_consecutive_slots",2))
        form.addRow("Work slot duration:", self.spin_work)
        form.addRow("Short break:", self.spin_short)
        form.addRow("Long break:", self.spin_long)
        form.addRow("Slots before long break:", self.spin_after)
        form.addRow("Max consecutive slots:", self.spin_max_consec)
        layout.addWidget(grp_t)

        # ── Work Hours ────────────────────────────────────────────────────────
        grp_h = QGroupBox("📅 Work Hours"); form2 = QFormLayout(grp_h)
        self.spin_hours = QDoubleSpinBox(); self.spin_hours.setRange(1,16)
        self.spin_hours.setSuffix(" h"); self.spin_hours.setSingleStep(0.5); self.spin_hours.setDecimals(1)
        self.spin_hours.setValue(float(cfg.get("work_hours_per_day", 8)))
        form2.addRow("Work hours per day:", self.spin_hours)
        layout.addWidget(grp_h)

        

        # ── Sound Events (enhanced) ───────────────────────────────────────────
        grp_snd = QGroupBox("🔔 Sound Events")
        snd_layout = QVBoxLayout(grp_snd)
        self.chk_sound = QCheckBox("Enable all sounds")
        self.chk_sound.setChecked(cfg.get("sound_enabled", True))
        snd_layout.addWidget(self.chk_sound)

        SOUND_EVENTS = [
            ("session_start",    "▶ Session starts"),
            ("short_break",      "☕ Short break starts"),
            ("long_break",       "🌿 Long break starts"),
            ("confirm_screen",   "⏸ Confirm screen appears"),
            ("task_start",       "🔥 Next task starts"),
            ("session_complete", "🎉 All tasks complete"),
        ]

        BUILTIN_SOUNDS = list(SYSTEM_SOUND_LABELS.items())

        # اضافه کردن built-in wav ها به ابتدای لیست
        from sound_manager import get_sounds_dir, BUILTIN_WAV_NAMES
        for ev_key, fname in BUILTIN_WAV_NAMES.items():
            wav_path = get_sounds_dir() / fname
            if wav_path.exists():
                BUILTIN_WAV_SOUNDS_MAP = True  # flag
                break

        self._sound_combos = {}

        for event_key, event_label in SOUND_EVENTS:
            row = QHBoxLayout()
            row.setSpacing(6)

            lbl = QLabel(event_label)
            lbl.setFixedWidth(200)
            lbl.setStyleSheet(f"color:{Theme.color('text_sub')};font-size:12px;background:transparent;")
            row.addWidget(lbl)

            cmb = QComboBox()

            # ── Built-in wav (اول لیست) ──────────────────────────────────────────
            builtin_fname = BUILTIN_WAV_NAMES.get(event_key, "")
            builtin_path  = get_sounds_dir() / builtin_fname
            if builtin_path.exists():
                cmb.addItem(f"🎵 {builtin_fname}  [built-in]", f"file:{builtin_path}")

            # ── System sounds ─────────────────────────────────────────────────────
            for val, name in BUILTIN_SOUNDS:
                cmb.addItem(name, val)

            # ── Browse ────────────────────────────────────────────────────────────
            cmb.addItem("📂 Custom file...", "__browse__")

            # ── انتخاب مقدار فعلی ────────────────────────────────────────────────
            cur = cfg.get(f"sound_{event_key}", DEFAULT_SOUNDS.get(event_key, "mute"))

            # اگه مقدار DB هنوز system sound قدیمیه ولی wav built-in وجود داره
            # → wav built-in رو انتخاب کن (اولین بار بعد از نصب صداها)
            if not cur.startswith("file:") and builtin_path.exists():
                cur = f"file:{builtin_path}"

            idx2 = cmb.findData(cur)
            if idx2 >= 0:
                cmb.setCurrentIndex(idx2)
            elif cur.startswith("file:"):
                short = Path(cur[5:]).name
                cmb.insertItem(cmb.count() - 1, f"🎵 {short}", cur)
                cmb.setCurrentIndex(cmb.count() - 2)

            # ── Browse handler ────────────────────────────────────────────────────
            def _on_change(index, c=cmb, ek=event_key):
                if c.itemData(index) != "__browse__":
                    return
                path, _ = QFileDialog.getOpenFileName(
                    self, "Select Sound File", "", "WAV files (*.wav)"
                )
                if not path:
                    c.setCurrentIndex(0)
                    return
                try:
                    file_val, display = snd.import_custom_sound(path, ek)
                    # بررسی تکراری نبودن در combobox
                    existing_idx = c.findData(file_val)
                    if existing_idx >= 0:
                        c.setCurrentIndex(existing_idx)
                    else:
                        c.insertItem(c.count() - 1, f"🎵 {display}", file_val)
                        c.setCurrentIndex(c.count() - 2)
                except RuntimeError as e:
                    from PyQt5.QtWidgets import QMessageBox
                    QMessageBox.warning(self, "Invalid File", str(e))
                    c.setCurrentIndex(0)

            cmb.currentIndexChanged.connect(_on_change)
            self._sound_combos[event_key] = cmb
            row.addWidget(cmb, 1)

            btn_test = QPushButton("▶ Test")
            btn_test.setObjectName("btn_secondary")
            btn_test.setFixedWidth(70)
            btn_test.clicked.connect(lambda _, c=cmb: snd.test_sound(c.currentData() or "mute"))
            row.addWidget(btn_test)

            snd_layout.addLayout(row)

        layout.addWidget(grp_snd)   

        # ── Alarm Settings (confirm screen) ───────────────────────────────────
        grp_alarm = QGroupBox("🚨 Confirm Screen Alarm")
        alarm_form = QFormLayout(grp_alarm)
        self.chk_alarm = QCheckBox("Enable looping alarm")
        self.chk_alarm.setChecked(cfg.get("alarm_enabled", True))
        self.spin_wait = QSpinBox()
        self.spin_wait.setRange(0, 120)
        self.spin_wait.setSuffix(" sec")
        self.spin_wait.setValue(cfg.get("wait_before_alarm", 15))
        self.spin_delay = QSpinBox()
        self.spin_delay.setRange(1, 30)
        self.spin_delay.setSuffix(" sec")
        self.spin_delay.setValue(cfg.get("alarm_loop_delay", 2))

        self.chk_alarm.toggled.connect(self.spin_wait.setEnabled)
        self.chk_alarm.toggled.connect(self.spin_delay.setEnabled)
        self.spin_wait.setEnabled(cfg.get("alarm_enabled", True))
        self.spin_delay.setEnabled(cfg.get("alarm_enabled", True))

        btn_test_alarm = QPushButton("▶ Test Alarm")
        btn_test_alarm.setObjectName("btn_secondary")
        btn_test_alarm.clicked.connect(lambda: snd.test_sound(
            self._sound_combos.get("confirm_screen", QComboBox()).currentData() or "mute"
        ))

        alarm_form.addRow("Looping alarm:", self.chk_alarm)
        alarm_form.addRow("Wait before alarm:", self.spin_wait)
        alarm_form.addRow("Delay between plays:", self.spin_delay)
        alarm_form.addRow("", btn_test_alarm)
        layout.addWidget(grp_alarm)

        # ── Reward Video ──────────────────────────────────────────────────────
        grp_reward = QGroupBox("🎬 Long Break Reward")
        form_r     = QFormLayout(grp_reward)

        self.chk_reward = QCheckBox("Play a random video on long break")
        self.chk_reward.setChecked(cfg.get("reward_on_long_break", True))
        form_r.addRow("Enable:", self.chk_reward)

        reward_row = QHBoxLayout()
        self.edit_reward_folder = QLineEdit()
        self.edit_reward_folder.setPlaceholderText("No folder selected — feature disabled")
        self.edit_reward_folder.setReadOnly(True)
        self.edit_reward_folder.setText(cfg.get("reward_folder", ""))
        self.edit_reward_folder.setStyleSheet(f"color:{Theme.color('text')};background:{Theme.color('bg_surface0')};border-radius:6px;padding:4px 8px;")
        
        btn_browse_reward = QPushButton("📂 Browse")
        btn_browse_reward.setObjectName("btn_secondary")
        btn_browse_reward.setFixedWidth(90)

        btn_clear_reward = QPushButton("✕")
        btn_clear_reward.setObjectName("btn_secondary")
        btn_clear_reward.setFixedWidth(32)
        btn_clear_reward.setToolTip("Clear folder — disables reward")

        def _browse_reward():
            from PyQt5.QtWidgets import QFileDialog
            folder = QFileDialog.getExistingDirectory(self, "Select Video Folder")
            if folder:
                self.edit_reward_folder.setText(folder)

        def _clear_reward():
            self.edit_reward_folder.setText("")

        btn_browse_reward.clicked.connect(_browse_reward)
        btn_clear_reward.clicked.connect(_clear_reward)

        reward_row.addWidget(self.edit_reward_folder)
        reward_row.addWidget(btn_browse_reward)
        reward_row.addWidget(btn_clear_reward)
        form_r.addRow("Video folder:", reward_row)

        info_r = QLabel("Supported: mp4 · mkv · avi · mov · wmv · webm\n"
                        "Each video plays once per session before repeating.")
        info_r.setObjectName("info"); info_r.setWordWrap(True)
        form_r.addRow("", info_r)

        layout.addWidget(grp_reward)

        # ── Learning ──────────────────────────────────────────────────────────
        grp_misc = QGroupBox("🧠 Learning"); form5 = QFormLayout(grp_misc)
        self.chk_learning = QCheckBox("Learn from my actual work times")
        self.chk_learning.setChecked(cfg.get("learning_enabled", True))
        form5.addRow("Smart estimation:", self.chk_learning)
        layout.addWidget(grp_misc)

        # ── Developer / Debug ─────────────────────────────────────────────────
        grp_debug = QGroupBox("🛠️ Developer"); form_dbg = QFormLayout(grp_debug)
        self.chk_debug = QCheckBox("Write scheduler debug file on panel open")
        self.chk_debug.setChecked(cfg.get("debug_enabled", False))
        info_dbg = QLabel("When enabled, a debug_scheduler_*.txt file is saved next to the data folder each time the panel opens.")
        info_dbg.setObjectName("info"); info_dbg.setWordWrap(True)
        form_dbg.addRow("Debug logging:", self.chk_debug)
        form_dbg.addRow("", info_dbg)
        layout.addWidget(grp_debug)

        btn_s = QPushButton("💾 Save Settings")
        btn_s.setObjectName("btn_primary")
        btn_s.clicked.connect(self._save_settings)
        layout.addWidget(btn_s, alignment=Qt.AlignLeft)
        layout.addStretch()

        w.setLayout(outer)
        return w
    

    def _toggle_theme(self):
        new_mode = "light" if Theme.is_dark() else "dark"
        Theme.set_mode(new_mode, self.db)
        self.btn_theme_toggle.setText(
            "☀️ Switch to Light" if Theme.is_dark() else "🌙 Switch to Dark"
        )
        self._apply_style()
        self._load_tasks()     # ← رنگ کتگوری‌ها rebuild میشه
        self._load_stats()     # ← جدول deadline هم refresh میشه
        
        if self.widget_ref:
            self.widget_ref._apply_style()
            self.widget_ref.update()
            mini = getattr(self.widget_ref, '_mini', None)
            if mini:
                mini._apply_style()   # ← رنگ‌های تم (tooltip، progressbar، ...)
                mini._apply_scale()   # ← اندازه‌ها (که expand_btn را هم آپدیت می‌کند)
                mini._sync()          # ← رنگ lbl_timer بر اساس state جاری
                mini.update()
             # ── tray menu را هم با تم جدید sync کن ──────────────────
            app = getattr(self.widget_ref, '_app_ref', None)
            if app and hasattr(app, '_refresh_tray_menu'):
                app._refresh_tray_menu()

    #...................................................
    def _export_data(self):
        export_data(self.db, self)

    def _import_data(self):
        if import_data(self.db, self):
            self._load_tasks()          # Refresh tasks tab
            self._load_stats()          # Refresh stats tab
            # Also refresh widget if needed
            if self.widget_ref:
                self.widget_ref._apply_style()
        


    #...................................................

    def _save_settings(self):
        # Collect sound event values
        sound_updates = {}
        for event_key, cmb in getattr(self, "_sound_combos", {}).items():
            val = cmb.currentData()
            if val and val != "__browse__":
                sound_updates[f"sound_{event_key}"] = val

        self.db.update_config(
            work_slot_minutes=self.spin_work.value(),
            short_break_minutes=self.spin_short.value(),
            long_break_minutes=self.spin_long.value(),
            slots_before_long_break=self.spin_after.value(),
            max_consecutive_slots=self.spin_max_consec.value(),
            work_hours_per_day=float(self.spin_hours.value()),
            sound_enabled=self.chk_sound.isChecked(),
            widget_opacity=self.spin_opacity.value(),
            ui_scale=self.spin_scale.value(),
            widget_transparent_bg=self.chk_transp.isChecked(),
            widget_always_on_top=self.chk_aot.isChecked(),
            alarm_enabled=self.chk_alarm.isChecked(),
            wait_before_alarm=self.spin_wait.value(),
            alarm_loop_delay=self.spin_delay.value(),
            learning_enabled=self.chk_learning.isChecked(),
            debug_enabled=self.chk_debug.isChecked(),
            reward_on_long_break = self.chk_reward.isChecked(),
            reward_folder        = self.edit_reward_folder.text().strip(),
            calendar_type        = self.cmb_calendar.currentData(),
            **sound_updates,
        )

        # Apply visual settings immediately to widget
        if self.widget_ref:
            try:
                cfg = self.db.get_config()
                self.widget_ref.setWindowOpacity(cfg.get("widget_opacity", 0.92))
                scale = cfg.get("ui_scale", 1.0)
                self.widget_ref.setFixedWidth(int(300 * scale))
                self.widget_ref._apply_style()
                self.widget_ref.update()
            except Exception:
                pass

        mb = QMessageBox(self)
        mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Saved")
        mb.setText("Settings saved ✅")
        mb.exec_()

        # تاریخ‌ها ممکنه عوض شده باشن (میلادی ↔ شمسی)، باید refresh بشه
        self._load_tasks()
        self._load_stats()

    def _apply_style(self):
        self.setStyleSheet(Theme.get("panel"))
        p = Theme.color
        self.deadline_table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {p('bg_base')};
                alternate-background-color: {p('bg_card_alt')};
                color: {p('text')};
                gridline-color: {p('border')};
                selection-background-color: {p('bg_surface1')};
            }}
            QTableWidget::item {{ color: {p('text')}; padding: 5px; }}
            QTableWidget::item:selected {{ background-color: {p('bg_surface1')}; }}
            QHeaderView::section {{
                background-color: {p('bg_surface0')};
                color: {p('accent')};
                padding: 6px; border: none;
            }}
            QTableCornerButton::section {{
                background-color: {p('bg_surface0')}; border: none;
            }}
            QProgressBar {{
                background-color: {p('bg_surface0')};
                border-radius: 3px; text-align: center; color: {p('text')};
            }}
            QProgressBar::chunk {{
                background-color: {p('accent')}; border-radius: 3px;
            }}
        """)

        # ── Sort bar buttons ──────────────────────────────────────────────────
        sort_btn_base = (
            f"QPushButton[objectName='sort_btn'] {{"
            f"  background:{Theme.color('bg_surface0')}; color:{Theme.color('text_sub')};"
            f"  border:1px solid {Theme.color('border')}; border-radius:5px;"
            f"  padding:2px 10px; font-size:12px;"
            f"}}"
            f"QPushButton[objectName='sort_btn']:hover {{"
            f"  background:{Theme.color('bg_surface1')}; color:{Theme.color('text')};"
            f"}}"
            f"QPushButton[objectName='sort_btn_active'] {{"
            f"  background:{Theme.color('accent')}; color:{Theme.color('bg_base')};"
            f"  border:1px solid {Theme.color('accent')}; border-radius:5px;"
            f"  padding:2px 10px; font-size:12px; font-weight:bold;"
            f"}}"
        )
        if hasattr(self, '_sort_btns'):
            for btn in self._sort_btns.values():
                btn.setStyleSheet(sort_btn_base)

        if hasattr(self, '_stats_toolbar_frame'):
            self._stats_toolbar_frame.setStyleSheet(
                f"QFrame{{background:{Theme.color('bg_card_alt')};"
                f"border-bottom:1px solid {Theme.color('border')};padding:0px;}}"
            )
        # ── Sort bar frame ────────────────────────────────────────────────────
        if hasattr(self, '_sort_bar'):
            self._sort_bar.setStyleSheet(
                f"QFrame#sort_bar{{background:{Theme.color('bg_card_alt')};"
                f"border-radius:8px;border:1px solid {Theme.color('border')};padding:0px;}}"
            )

        # ── Stats vertical tabs ───────────────────────────────────────────────
        if hasattr(self, '_stats_tabs'):
            self._stats_tabs.setStyleSheet(f"""
                QTabWidget::pane {{ border: none; background: transparent; }}
                QTabBar::tab {{
                    background: {Theme.color('bg_card_alt')};
                    color: {Theme.color('text_sub')};
                    border: none;
                    border-right: 2px solid {Theme.color('border')};
                    padding: 14px 10px; font-size: 12px;
                    min-width: 36px; min-height: 70px;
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