"""
panel_tasks_mixin.py
────────────────────
Mixin برای ManagementPanel — همه چیز مربوط به Tasks tab:
  • _build_tasks_tab
  • _build_sort_bar / _set_sort_mode
  • _build_bulk_bar و تمام _bulk_* actions
  • _load_tasks
  • Task actions: _open_add_dialog, _open_edit_dialog, _duplicate_task,
                  _delete_task, _mark_done, _revert_task
  • Category actions: _open_category_manager, _rename_category,
                      _delete_category
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QDialog, QInputDialog,
    QFrame, QScrollArea, QMessageBox, QSpinBox,
    QDialogButtonBox
)
from PyQt5.QtCore import Qt, QTimer, QPoint

from core.theme import Theme
from ui.task_components import (
    GROUP_ACCENT_COLORS,
    CategoryGroupWidget,
    CategoryManagerDialog, TaskDialog,
)


class TasksMixin:
    """
    هیچ __init__ ای نداره.
    همه attribute هایی که استفاده می‌کنه (db، scheduler، _selected_ids، ...)
    توسط ManagementPanel.__init__ مقداردهی می‌شن.
    """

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
        btn_expand   = tb("⊞ Expand All")
        btn_collapse = tb("⊟ Collapse All")

        btn_add.clicked.connect(lambda: self._open_add_dialog())
        btn_cat_mgr.clicked.connect(self._open_category_manager)
        btn_refresh.clicked.connect(self._refresh)
        btn_expand.clicked.connect(lambda: [g.expand() for g in self._group_widgets])
        btn_collapse.clicked.connect(lambda: [g.collapse() for g in self._group_widgets])

        for b in (btn_add, btn_cat_mgr, btn_refresh, btn_expand, btn_collapse):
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

        _bulk_btn("🔒",  "Exclude: Exclude selected from schedule",                              self._bulk_exclude)
        _bulk_btn("📌",  "Include: Include selected in schedule",                                self._bulk_include)
        _bulk_btn("📅",  "Set Deadline: Set deadline N days from today (0=today, negative=past)", self._bulk_set_deadline)
        _bulk_btn("⬆",   "Increase Deadline: Add N days to each task's existing deadline",       self._bulk_increase_deadline)
        _bulk_btn("🏷️",  "Set Priority: Change priority for selected",                           self._bulk_set_priority)
        _bulk_btn("📦",  "Move Category: Move to another category",                              self._bulk_move_category)
        _bulk_btn("✅",   "Mark Done: Mark selected as done",                                     self._bulk_mark_done)
        _bulk_btn("↩️",   "Unmark: Reset progress to 0 and status to todo",                      self._bulk_unmark)
        _bulk_btn("🗑️",  "Delete Selected: Delete selected tasks",                               self._bulk_delete, danger=True)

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
        self.btn_select_all.setChecked(checked)

    def _update_bulk_bar(self):
        count = len(self._selected_ids)
        self.bulk_bar.setVisible(count > 0)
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
        self.bulk_bar.setVisible(False)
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
        spin.setRange(-365, 365)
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
        vbox.addWidget(QLabel("Tasks without a deadline will be skipped."))
        row = QHBoxLayout()
        row.addWidget(QLabel("Add"))
        spin = QSpinBox()
        spin.setRange(-365, 365)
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
                continue
            try:
                dl  = datetime.fromisoformat(task["deadline"])
                new = (dl + timedelta(days=spin.value())).isoformat()[:16]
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
        mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Mark Done")
        mb.setText(f"Mark {len(self._selected_ids)} tasks as done?")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if mb.exec_() != QMessageBox.Yes: return
        for tid in self._selected_ids:
            self.db.mark_done(tid)
        self._clear_selection()

    def _bulk_unmark(self):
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
        collapsed_cats: set = set()
        for gw in self._group_widgets:
            if not gw._expanded:
                collapsed_cats.add(gw.category)

        # ── ۲. ذخیره anchor اسکرول ──────────────────────────────────────────
        scroll_area = getattr(self, "_task_scroll", None)
        scroll_val  = scroll_area.verticalScrollBar().value() if scroll_area else 0
        _anchor_cat: str | None = None
        _anchor_offset: int = 0
        if scroll_area and self._group_widgets:
            vp_top = scroll_val
            container = self._groups_container
            for gw in self._group_widgets:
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

            # بازنشانی انتخاب‌ها
            self._selected_ids.clear()
            self._update_bulk_bar()
            self.btn_select_all.setChecked(False)

            sort_mode  = self.db.get_config().get("category_sort_mode", "custom")
            user_order = self.db.get_category_order()

            def gsort(item):
                cat, ts = item
                empty_flag = 1 if not ts else 0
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
                    return (empty_flag, excluded_cnt, -len(pending), cat)
                elif sort_mode == "most_tasks":
                    return (empty_flag, -len(pending), cat)
                elif sort_mode == "fewest_tasks":
                    return (empty_flag, len(pending), cat)
                else:  # alpha
                    return (empty_flag, cat.lower())

            for idx, (cat, cat_tasks) in enumerate(sorted(groups.items(), key=gsort)):
                color = GROUP_ACCENT_COLORS()[idx % len(GROUP_ACCENT_COLORS())]

                def task_sort_key(t):
                    excluded_order = 0 if not t.get("excluded", False) else 1
                    status_order = {"in_progress": 0, "todo": 1, "done": 2}
                    status_val = status_order.get(t.get("status", "todo"), 1)
                    return (
                        excluded_order,
                        status_val,
                        t.get("order", 9999),
                        -t.get("priority", 2),
                        -t.get("progress_percent", 0)
                    )

                sorted_tasks = sorted(cat_tasks, key=task_sort_key)

                is_expanded = cat not in collapsed_cats
                grp = CategoryGroupWidget(cat, sorted_tasks, self, accent_color=color, expanded=is_expanded)

                self._group_widgets.append(grp)
                self._groups_layout.insertWidget(self._groups_layout.count()-1, grp)

            total_tasks = len(tasks)
            done_count = sum(1 for t in tasks if t.get("status") == "done")
            excluded_count = sum(1 for t in tasks if t.get("excluded", False))

            active_pending = [t for t in tasks if t.get("status") != "done" and not t.get("excluded", False)]
            pending_count = len(active_pending)
            remaining_minutes = sum(t.get("estimated_minutes", 0) for t in active_pending)
            rem_h, rem_m = divmod(remaining_minutes, 60)

            total_minutes_all = sum(t.get("estimated_minutes", 0) for t in tasks)
            total_h, total_m = divmod(total_minutes_all, 60)

            self.lbl_overview.setText(
                f"📦 {len(groups)} groups  ·  📌 {pending_count} pending ·  🚫 {excluded_count} excluded  ·  ✅ {done_count} done  ·  "
                f"⏱ {rem_h}h {rem_m}m remaining  ·  🕒 {total_h}h {total_m}m total"
            )
        finally:
            self.setUpdatesEnabled(True)

            # ── ۴. بازگرداندن موقعیت اسکرول ─────────────────────────────────
            if scroll_area:
                def _do_restore(sa=scroll_area, anchor=_anchor_cat, offset=_anchor_offset, fallback=scroll_val):
                    if anchor:
                        container = self._groups_container
                        for gw in self._group_widgets:
                            if gw.category == anchor:
                                gw_y = gw.mapTo(container, QPoint(0, 0)).y()
                                sa.verticalScrollBar().setValue(max(0, gw_y - offset))
                                return
                    if fallback > 0:
                        sa.verticalScrollBar().setValue(fallback)
                QTimer.singleShot(0, lambda: QTimer.singleShot(0, _do_restore))

    # ── Task actions ──────────────────────────────────────────────────────────

    def _open_add_dialog(self, preset_category: str = ""):
        dlg = TaskDialog(self.db, preset_category=preset_category, parent=self)
        if dlg.exec_() == QDialog.Accepted: self._load_tasks()

    def _open_edit_dialog(self, task_id: str):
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

    def _delete_task(self, task_id: str):
        task = self.db.get_task_by_id(task_id)
        if not task: return
        mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Delete Task"); mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        mb.setText(f"Delete task '{task['title']}'?")
        if mb.exec_() == QMessageBox.Yes:
            self.db.delete_task(task_id); self._load_tasks()

    def _mark_done(self, task_id: str):
        self.db.mark_done(task_id); self._load_tasks()

    def _revert_task(self, task_id: str):
        task = self.db.get_task_by_id(task_id)
        if not task: return
        dlg = QInputDialog(self); dlg.setStyleSheet(Theme.get("msg"))
        dlg.setWindowTitle("Revert Task")
        dlg.setLabelText(f"Task: '{task['title']}'\nSet current progress % (0–99):")
        dlg.setIntRange(0, 99); dlg.setIntValue(task.get("progress_percent", 80))
        if dlg.exec_():
            self.db.update_task(task_id, status="in_progress",
                                progress_percent=dlg.intValue(), completed_at=None)
            self._load_tasks()

    # ── Category actions ──────────────────────────────────────────────────────

    def _open_category_manager(self):
        dlg = CategoryManagerDialog(self.db, parent=self)
        dlg.exec_(); self._load_tasks()

    def _rename_category(self, old_name: str):
        dlg = QInputDialog(self); dlg.setStyleSheet(Theme.get("msg"))
        dlg.setWindowTitle("Rename Category"); dlg.setLabelText(f"New name for '{old_name}':")
        dlg.setTextValue(old_name)
        if dlg.exec_():
            new_name = dlg.textValue().strip()
            if new_name and new_name != old_name:
                self.db.rename_category(old_name, new_name); self._load_tasks()

    def _delete_category(self, cat_name: str):
        tasks_in_cat = [t for t in self.db.get_all_tasks() if t.get("category") == cat_name]
        choices      = ["❌ Delete all tasks", "📦 Move to 'General'"]
        dlg = QInputDialog(self); dlg.setStyleSheet(Theme.get("msg"))
        dlg.setWindowTitle("Delete Category")
        dlg.setLabelText(f"Category '{cat_name}' — {len(tasks_in_cat)} tasks\nWhat should happen?")
        dlg.setComboBoxItems(choices); dlg.setComboBoxEditable(False)
        if not dlg.exec_(): return
        choice = dlg.textValue()
        if choice == choices[0]:
            mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
            mb.setWindowTitle("Confirm Delete"); mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            mb.setText(f"Delete all {len(tasks_in_cat)} tasks?")
            if mb.exec_() == QMessageBox.Yes:
                for t in tasks_in_cat: self.db.delete_task(t["id"])
                self.db.remove_category(cat_name)
        else:
            for t in tasks_in_cat: self.db.update_task(t["id"], category="General")
            self.db.remove_category(cat_name)
        self._load_tasks()