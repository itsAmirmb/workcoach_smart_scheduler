from datetime import datetime
from PyQt5.QtWidgets import (
     QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QDialog, QLineEdit, QSpinBox,
    QComboBox, QDateTimeEdit, QTextEdit, QFormLayout,
    QCheckBox, QMessageBox,
    QFrame, QProgressBar,
    QInputDialog, QListWidget, QListWidgetItem,
    QAbstractItemView,

)
from PyQt5.QtCore import Qt, QDateTime
from db_manager import DatabaseManager

PRIORITY_MAP    = {1:"🟢 Low", 2:"🔵 Medium", 3:"🟠 High", 4:"🔴 Urgent"}
PRIORITY_COLORS = {1:"#a6e3a1", 2:"#89b4fa", 3:"#fab387", 4:"#f38ba8"}
STATUS_MAP      = {"todo":("⏳","#7f849c"), "in_progress":("🔄","#89b4fa"), "done":("✅","#a6e3a1")}
GROUP_ACCENT_COLORS = [
    "#89b4fa","#a6e3a1","#fab387","#f38ba8",
    "#cba6f7","#94e2d5","#f9e2af","#eba0ac",
]

DARK_MSG = """
    QMessageBox { background:#1e1e2e; color:#cdd6f4; font-family:'Segoe UI'; }
    QLabel      { background:transparent; color:#cdd6f4; }
    QPushButton { background:#313244; color:#cdd6f4; border:none;
                  border-radius:6px; padding:6px 16px; }
    QPushButton:hover { background:#45475a; }
    QPushButton:default { background:#89b4fa; color:#1e1e2e; font-weight:bold; }
"""

# ══════════════════════════════════════════════════════════════════════════════
# Task Row Widget
# ══════════════════════════════════════════════════════════════════════════════

class TaskRowWidget(QFrame):

    def __init__(self, task: dict, panel: "ManagementPanel", group: "CategoryGroupWidget" = None):
        super().__init__()
        self.task  = task
        self.panel = panel
        self.group = group  # ذخیره گروه والد
        self.setObjectName("task_row")
        self._build()

    def _build(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 12, 10)
        layout.setSpacing(0)


        # ── Checkbox انتخاب ───────────────────────────────────────────────────
        self.chk_select = QCheckBox()
        self.chk_select.setFixedWidth(24)
        self.chk_select.setObjectName("task_select_chk")
        self.chk_select.setChecked(self.task["id"] in self.panel._selected_ids)
        self.chk_select.toggled.connect(self._on_select)
        layout.addWidget(self.chk_select)
        # ───────────────────────────────────────────────────────────────────────
        # ── دکمه Exclude (ستاره یا قفل) ──────────────────────────────────────
        self.btn_exclude = QPushButton("🔒" if self.task.get("excluded") else "📌")
        self.btn_exclude.setFixedSize(24, 24)
        self.btn_exclude.setObjectName("task_exclude_btn")
        self.btn_exclude.setToolTip("Exclude from schedule (click to toggle)")
        self.btn_exclude.clicked.connect(self._toggle_exclude)
        layout.addWidget(self.btn_exclude)
        # ───────────────────────────────────────────────────────────────────────


        task    = self.task
        tid     = task["id"]
        now     = datetime.now()
        is_done = task.get("status") == "done"

        info_col = QVBoxLayout(); info_col.setSpacing(4)

        # Row 1: status icon + title + priority
        row1 = QHBoxLayout(); row1.setSpacing(8)
        status_icon, _ = STATUS_MAP.get(task.get("status","todo"), ("⏳","#7f849c"))
        lbl_s = QLabel(status_icon); lbl_s.setFixedWidth(20); row1.addWidget(lbl_s)

        lbl_title = QLabel(task["title"])
        if is_done:
            lbl_title.setStyleSheet("font-size:13px;font-weight:bold;color:#45475a;text-decoration:line-through;")
        else:
            lbl_title.setStyleSheet("font-size:13px;font-weight:bold;color:#cdd6f4;")
        row1.addWidget(lbl_title); row1.addStretch()

        pri   = task.get("priority",2); color = PRIORITY_COLORS.get(pri,"#89b4fa")
        lbl_p = QLabel(PRIORITY_MAP.get(pri,"")); lbl_p.setStyleSheet(f"color:{color};font-size:11px;")
        row1.addWidget(lbl_p)
        info_col.addLayout(row1)

        # Row 2: meta info
        row2 = QHBoxLayout(); row2.setSpacing(14); row2.addSpacing(28)
        est  = task.get("estimated_minutes",0)
        prog = task.get("progress_percent",0)
        act  = task.get("actual_minutes",0)

        lbl_est = QLabel(f"⏱ {est}m" + (f"  ·  actual:{act}m" if act else ""))
        lbl_est.setObjectName("task_meta"); row2.addWidget(lbl_est)

        pb = QProgressBar(); pb.setRange(0,100); pb.setValue(prog)
        pb.setTextVisible(False); pb.setFixedSize(80,6); pb.setObjectName("task_prog_bar")
        row2.addWidget(pb)

        lbl_prog = QLabel(f"{prog}%"); lbl_prog.setObjectName("task_meta"); row2.addWidget(lbl_prog)

        dl_str = task.get("deadline","")
        if dl_str:
            try:
                dl      = datetime.fromisoformat(dl_str)
                is_late = dl < now and not is_done
                lbl_dl  = QLabel(f"📅 {dl.strftime('%y/%m/%d %H:%M')}")
                lbl_dl.setStyleSheet(f"color:{'#f38ba8' if is_late else '#7f849c'};font-size:11px;")
                row2.addWidget(lbl_dl)
            except Exception:
                pass

        notes = task.get("notes","").strip()
        if notes:
            lbl_n = QLabel(f"📝 {notes[:36]}{'…' if len(notes)>36 else ''}")
            lbl_n.setObjectName("task_meta"); row2.addWidget(lbl_n)

        row2.addStretch()
        info_col.addLayout(row2)
        layout.addLayout(info_col)

        # Action buttons
        btn_col = QHBoxLayout(); btn_col.setSpacing(4)
        def _btn(icon,tip):
            b = QPushButton(icon); b.setFixedSize(30,28)
            b.setToolTip(tip); b.setObjectName("task_action_btn"); return b

        btn_edit = _btn("✏️","Edit"); btn_edit.clicked.connect(lambda: self.panel._open_edit_dialog(tid))

                # در متد _build، بعد از btn_edit:
        btn_dup = _btn("📋", "Duplicate Task"); btn_dup.clicked.connect(lambda: self.panel._duplicate_task(tid))
        btn_col.addWidget(btn_dup)

        if is_done:
            btn_rv = _btn("↩️","Revert to In Progress")
            btn_rv.clicked.connect(lambda: self.panel._revert_task(tid))
            btn_col.addWidget(btn_edit); btn_col.addWidget(btn_rv)
        else:
            btn_done = _btn("✅","Mark Done")
            btn_done.clicked.connect(lambda: self.panel._mark_done(tid))
            btn_col.addWidget(btn_edit); btn_col.addWidget(btn_done)

        btn_del = _btn("🗑️","Delete"); btn_del.clicked.connect(lambda: self.panel._delete_task(tid))
        btn_col.addWidget(btn_del)
        layout.addLayout(btn_col)

    def _toggle_exclude(self):
        new_val = not self.task.get("excluded", False)
        self.panel.db.update_task(self.task["id"], excluded=new_val)
        # به‌روزرسانی UI
        self.btn_exclude.setText("🔒" if new_val else "📌")
        self.task["excluded"] = new_val
        # اگر بخواهیم لیست بلافاصله refresh شود می‌توانیم:
        # self.panel._load_tasks()
        # اما بهتر است سیگنال بدهیم. برای سادگی همان refresh کل.
        self.panel._load_tasks()   # یا فقط به‌روزرسانی همین ردیف

    def _on_select(self, checked: bool):
        tid = self.task["id"]
        if checked:
            self.panel._selected_ids.add(tid)
        else:
            self.panel._selected_ids.discard(tid)
        self.panel._update_bulk_bar()
        # به‌روزرسانی وضعیت چک‌باکس گروه
        if self.group:
            self.group.update_group_checkbox()
        # highlight ردیف
        self.setStyleSheet("TaskRowWidget{background:#2a2a45;border-radius:8px;}" if checked else "")


# ══════════════════════════════════════════════════════════════════════════════
# Category Group Widget
# ══════════════════════════════════════════════════════════════════════════════

class CategoryGroupWidget(QWidget):

    def __init__(self, category:str, tasks:list, panel:"ManagementPanel",
                 accent_color:str="#89b4fa", expanded:bool=True):
        super().__init__()
        self.category     = category
        self.tasks        = tasks
        self.panel        = panel
        self.accent_color = accent_color
        self._task_rows = []  # لیست برای نگهداری TaskRowWidgetها
        self._expanded    = expanded
        self._updating = False          # ← اضافه شود

        self._build()

    def _build(self):
        main = QVBoxLayout(self); main.setContentsMargins(0,0,0,6); main.setSpacing(0)

        # Header
        self.header = QFrame(); self.header.setObjectName("group_header")
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.setStyleSheet(
            f"QFrame#group_header{{background:#252535;border-radius:10px;"
            f"border-left:4px solid {self.accent_color};}}"
            f"QFrame#group_header:hover{{background:#2a2a40;}}"
        )
        h = QHBoxLayout(self.header); h.setContentsMargins(14,10,10,10); h.setSpacing(10)

        self.lbl_arrow = QLabel("▼" if self._expanded else "▶")
        self.lbl_arrow.setStyleSheet(f"color:{self.accent_color};font-size:12px;background:transparent;")
        self.lbl_arrow.setFixedWidth(16); h.addWidget(self.lbl_arrow)

        #########################################
            # در متد _build کلاس CategoryGroupWidget، بعد از lbl_arrow و قبل از lbl_name:

        self.chk_group = QCheckBox()
        self.chk_group.setObjectName("group_checkbox")
        self.chk_group.setFixedSize(18, 18)
        self.chk_group.setStyleSheet(f"""
            QCheckBox::indicator {{
                width: 16px; height: 16px; border-radius: 4px;
                border: 1px solid {self.accent_color};
                background: #1e1e2e;
            }}
            QCheckBox::indicator:checked {{
                background: {self.accent_color};
            }}
        """)
        self.chk_group.stateChanged.connect(self._on_group_select)
        h.addWidget(self.chk_group)

        #########################################


        lbl_name = QLabel(self.category)
        lbl_name.setStyleSheet(f"font-size:14px;font-weight:bold;color:{self.accent_color};background:transparent;")
        h.addWidget(lbl_name); h.addStretch()

        stats = self._calc_stats()
        for text in [f"📌 {stats['done']}/{stats['total']}",
                     f"⏱ {stats['total_minutes']//60}h{stats['total_minutes']%60}m"]:
            lbl = QLabel(text)
            lbl.setStyleSheet("font-size:11px;color:#a6adc8;background:transparent;")
            h.addWidget(lbl)

        pb = QProgressBar(); pb.setRange(0,100); pb.setValue(stats["group_progress"])
        pb.setTextVisible(False); pb.setFixedSize(60,6)
        pb.setStyleSheet(
            f"QProgressBar{{background:#313244;border-radius:3px;}}"
            f"QProgressBar::chunk{{background:{self.accent_color};border-radius:3px;}}"
        )
        h.addWidget(pb)

        lbl_pct = QLabel(f"{stats['group_progress']}%")
        lbl_pct.setStyleSheet("font-size:11px;color:#7f849c;background:transparent;"); lbl_pct.setFixedWidth(32)
        h.addWidget(lbl_pct)

        # Group action buttons
        for icon, tip, slot in [
            ("➕", f"Add task to '{self.category}'", lambda: self.panel._open_add_dialog(preset_category=self.category)),
            ("✏️", "Rename group",   lambda: self.panel._rename_category(self.category)),
            ("🗑️", "Delete group",   lambda: self.panel._delete_category(self.category)),
        ]:
            btn = QPushButton(icon); btn.setFixedSize(28,28)
            btn.setObjectName("group_btn_danger" if icon=="🗑️" else "group_btn")
            btn.setToolTip(tip); btn.clicked.connect(slot); h.addWidget(btn)

        main.addWidget(self.header)

        # Content
        self.content = QWidget()
        self.content.setStyleSheet("background:transparent;")
        cl = QVBoxLayout(self.content); cl.setContentsMargins(8,4,0,0); cl.setSpacing(3)
        for task in self.tasks:
            row = TaskRowWidget(task, self.panel, group=self)  # ارجاع به گروه
            self._task_rows.append(row)
            cl.addWidget(row)

        btn_add = QPushButton(f"  ➕  Add task to '{self.category}'")
        btn_add.setObjectName("btn_inline_add"); btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.clicked.connect(lambda: self.panel._open_add_dialog(preset_category=self.category))
        cl.addWidget(btn_add)

        self.content.setVisible(self._expanded)
        main.addWidget(self.content)
        self.header.mousePressEvent = lambda e: self._toggle()

    def _toggle(self):
        self._expanded = not self._expanded
        self.lbl_arrow.setText("▼" if self._expanded else "▶")
        self.content.setVisible(self._expanded)


    def _on_group_select(self, state):
        if self._updating:
            return
        self._updating = True
        
        selected = (state == Qt.Checked)
        
        # تغییر وضعیت همه‌ی تسک‌ها بدون ارسال سیگنال
        for row in self._task_rows:
            row.chk_select.blockSignals(True)
            row.chk_select.setChecked(selected)
            row.chk_select.blockSignals(False)
        
        # به‌روزرسانی مجموعه انتخاب‌ها در پنل
        self.panel._selected_ids.clear()
        if selected:
            for row in self._task_rows:
                self.panel._selected_ids.add(row.task["id"])
        self.panel._update_bulk_bar()
        
        self._updating = False

    def update_group_checkbox(self):
        if self._updating:
            return
        if not self._task_rows:
            return
        
        all_checked = all(row.chk_select.isChecked() for row in self._task_rows)
        current = self.chk_group.isChecked()
        
        if all_checked != current:
            self._updating = True
            self.chk_group.blockSignals(True)
            self.chk_group.setChecked(all_checked)
            self.chk_group.blockSignals(False)
            self._updating = False

    def set_group_selected(self, selected: bool):
        if self._updating:
            return
        self._updating = True
        
        for row in self._task_rows:
            row.chk_select.blockSignals(True)
            row.chk_select.setChecked(selected)
            row.chk_select.blockSignals(False)
        
        # هماهنگ‌سازی چک‌باکس گروه بدون ارسال سیگنال
        self.chk_group.blockSignals(True)
        self.chk_group.setChecked(selected)
        self.chk_group.blockSignals(False)
        
        self._updating = False

    def expand(self):   self._expanded=True;  self.lbl_arrow.setText("▼"); self.content.setVisible(True)
    def collapse(self): self._expanded=False; self.lbl_arrow.setText("▶"); self.content.setVisible(False)

    def _calc_stats(self) -> dict:
        total   = len(self.tasks)
        done    = sum(1 for t in self.tasks if t.get("status")=="done")
        est_min = sum(t.get("estimated_minutes",0) for t in self.tasks if t.get("status")!="done")
        avg_pg  = int(sum(t.get("progress_percent",0) for t in self.tasks) / max(total,1))
        return {"total":total,"done":done,"total_minutes":est_min,"group_progress":avg_pg}


# ══════════════════════════════════════════════════════════════════════════════
# Category Manager Dialog
# ══════════════════════════════════════════════════════════════════════════════

class CategoryManagerDialog(QDialog):

    def __init__(self, db: DatabaseManager, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("📦 Manage Categories")
        self.setMinimumSize(500, 420)
        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        self._build(); self._apply_style(); self._load()

    def _build(self):
        main = QVBoxLayout(self); main.setContentsMargins(20,20,20,20); main.setSpacing(12)

        title = QLabel("Defined Categories"); title.setStyleSheet("font-size:15px;font-weight:bold;color:#cdd6f4;")
        main.addWidget(title)

        self.list_widget = QListWidget(); self.list_widget.setObjectName("cat_list")
        self.list_widget.setSelectionMode(QAbstractItemView.SingleSelection)
        main.addWidget(self.list_widget)

        btn_row = QHBoxLayout()
        btn_new    = QPushButton("➕ New Category"); btn_new.setObjectName("btn_primary");    btn_new.clicked.connect(self._new_category)
        btn_rename = QPushButton("✏️ Rename");       btn_rename.setObjectName("btn_secondary"); btn_rename.clicked.connect(self._rename_selected)
        btn_del    = QPushButton("🗑️ Delete");       btn_del.setObjectName("btn_danger");      btn_del.clicked.connect(self._delete_selected)
        btn_close  = QPushButton("Close");           btn_close.setObjectName("btn_secondary"); btn_close.clicked.connect(self.accept)

        for b in (btn_new, btn_rename, btn_del): btn_row.addWidget(b)
        btn_row.addStretch(); btn_row.addWidget(btn_close)
        main.addLayout(btn_row)

    def _load(self):
        self.list_widget.clear()
        tasks = self.db.get_all_tasks()
        all_cats = self.db.get_categories()
        cats: dict = {c: [] for c in all_cats}
        for t in tasks:
            cat = t.get("category") or "General"
            cats.setdefault(cat, []).append(t)

        for cat in sorted(cats.keys()):
            ts      = cats[cat]
            done    = sum(1 for t in ts if t.get("status")=="done")
            pending = len(ts)-done
            suffix  = f"{pending} pending  ·  {done} done" if ts else "empty"
            item = QListWidgetItem(f"  {cat}   —   {suffix}")
            item.setData(Qt.UserRole, cat)
            self.list_widget.addItem(item)

    def _selected_cat(self):
        item = self.list_widget.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _new_category(self):
        dlg = QInputDialog(self); dlg.setStyleSheet(DARK_MSG)
        dlg.setWindowTitle("New Category"); dlg.setLabelText("Category name:")
        dlg.setTextValue("")
        if not dlg.exec_(): return
        name = dlg.textValue().strip()
        if not name: return
        if name in self.db.get_categories():
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
            mb.setWindowTitle("Duplicate"); mb.setText(f"Category '{name}' already exists"); mb.exec_(); return
        self.db.add_category(name)
        self._load()
        for i in range(self.list_widget.count()):
            if self.list_widget.item(i).data(Qt.UserRole) == name:
                self.list_widget.setCurrentRow(i); break

    def _rename_selected(self):
        cat = self._selected_cat()
        if not cat:
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
            mb.setWindowTitle("Select"); mb.setText("Please select a category first"); mb.exec_(); return
        dlg = QInputDialog(self); dlg.setStyleSheet(DARK_MSG)
        dlg.setWindowTitle("Rename Category"); dlg.setLabelText(f"New name for '{cat}':")
        dlg.setTextValue(cat)
        if not dlg.exec_(): return
        new_name = dlg.textValue().strip()
        if new_name and new_name != cat:
            self.db.rename_category(cat, new_name)
            self._load()

    def _delete_selected(self):
        cat = self._selected_cat()
        if not cat:
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
            mb.setWindowTitle("Select"); mb.setText("Please select a category first"); mb.exec_(); return

        tasks_in_cat = [t for t in self.db.get_all_tasks() if t.get("category")==cat]
        choices      = ["❌ Delete all tasks in this group", "📦 Move tasks to 'General'"]

        dlg = QInputDialog(self); dlg.setStyleSheet(DARK_MSG)
        dlg.setWindowTitle("Delete Category")
        dlg.setLabelText(f"Category '{cat}' has {len(tasks_in_cat)} tasks.\nWhat should happen?")
        dlg.setComboBoxItems(choices); dlg.setComboBoxEditable(False)
        if not dlg.exec_(): return
        choice = dlg.textValue()

        if choice == choices[0]:
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
            mb.setWindowTitle("Confirm"); mb.setStandardButtons(QMessageBox.Yes|QMessageBox.No)
            mb.setText(f"Delete all {len(tasks_in_cat)} tasks?")
            if mb.exec_() == QMessageBox.Yes:
                for t in tasks_in_cat: self.db.delete_task(t["id"])
                self.db.remove_category(cat)
        else:
            for t in tasks_in_cat: self.db.update_task(t["id"], category="General")
            self.db.remove_category(cat)
        self._load()

    def _apply_style(self):
        self.setStyleSheet("""
            QDialog,QWidget{background:#1e1e2e;color:#cdd6f4;font-family:'Segoe UI';}
            QLabel{background:transparent;color:#cdd6f4;}
            QListWidget#cat_list{background:#181825;border:1px solid #313244;
                border-radius:8px;color:#cdd6f4;font-size:13px;padding:4px;}
            QListWidget#cat_list::item{padding:10px 8px;border-radius:6px;}
            QListWidget#cat_list::item:selected{background:#313244;color:#89b4fa;}
            QListWidget#cat_list::item:hover{background:#252535;}
            QPushButton#btn_primary{background:#89b4fa;color:#1e1e2e;border:none;
                border-radius:8px;padding:8px 16px;font-weight:bold;}
            QPushButton#btn_primary:hover{background:#b4d0fa;}
            QPushButton#btn_secondary{background:#313244;color:#cdd6f4;border:none;
                border-radius:8px;padding:8px 14px;}
            QPushButton#btn_secondary:hover{background:#45475a;}
            QPushButton#btn_danger{background:#f38ba822;color:#f38ba8;
                border:1px solid #f38ba844;border-radius:8px;padding:8px 14px;}
            QPushButton#btn_danger:hover{background:#f38ba844;}
                           QPushButton#task_exclude_btn {
                background: transparent;
                color: #f38ba8;
                border: none;
                font-size: 14px;
            }
            QPushButton#task_exclude_btn:hover {
                background: #313244;
                border-radius: 6px;
            }
                           
        """)


# ══════════════════════════════════════════════════════════════════════════════
# Task Dialog
# ══════════════════════════════════════════════════════════════════════════════

class TaskDialog(QDialog):

    def __init__(self, db:DatabaseManager, task_id:str=None, preset_category:str="", parent=None):
        super().__init__(parent)
        self.db   = db; self.task_id = task_id
        self.task = db.get_task_by_id(task_id) if task_id else None
        self.setWindowTitle("Edit Task" if self.task else "New Task")
        self.setMinimumWidth(420)
        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        self._build_ui(); self._apply_style()
        if self.task: self._populate()
        elif preset_category: self.inp_category.setCurrentText(preset_category)

    def _build_ui(self):
        layout = QFormLayout(self); layout.setSpacing(12); layout.setContentsMargins(20,20,20,20)

        self.inp_title    = QLineEdit(); self.inp_title.setPlaceholderText("Task title")
        self.inp_est      = QSpinBox();  self.inp_est.setRange(1,600); self.inp_est.setSuffix(" min"); self.inp_est.setValue(30)
        self.inp_priority = QComboBox()
        for k,v in {1:"🟢 Low",2:"🔵 Medium",3:"🟠 High",4:"🔴 Urgent"}.items():
            self.inp_priority.addItem(v, k)
        self.inp_priority.setCurrentIndex(1)

        self.inp_deadline = QDateTimeEdit(QDateTime.currentDateTime())
        self.inp_deadline.setDisplayFormat("yyyy/MM/dd  HH:mm"); self.inp_deadline.setCalendarPopup(True)

        self.inp_category = QComboBox(); self.inp_category.setEditable(True)
        self.inp_category.setPlaceholderText("Select or type group name...")
        existing = sorted({t.get("category","General") or "General" for t in self.db.get_all_tasks()} |
                          set(self.db.get_categories()))
        for c in existing: self.inp_category.addItem(c)

        self.inp_notes = QTextEdit(); self.inp_notes.setPlaceholderText("Notes (optional)"); self.inp_notes.setMaximumHeight(80)

        # بعد از layout.addRow("", self.chk_exclude) اضافه شود:
        self.spin_copies = QSpinBox()
        self.spin_copies.setRange(1, 20)
        self.spin_copies.setValue(1)
        self.spin_copies.setToolTip("Number of copies to create (including this one). Titles will be numbered.")
        layout.addRow("Number of copies:", self.spin_copies)

        self.chk_exclude = QCheckBox("Exclude from schedule (won't appear in daily plan)")
        self.chk_exclude.setChecked(True)

        layout.addRow("Title *:",      self.inp_title)
        layout.addRow("Estimated *:",  self.inp_est)
        layout.addRow("Priority:",     self.inp_priority)
        layout.addRow("Deadline:",     self.inp_deadline)
        layout.addRow("Category:",     self.inp_category)
        layout.addRow("Notes:",        self.inp_notes)
        layout.addRow("", self.chk_exclude)   # یا layout.addRow(self.chk_exclude)


        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("Cancel"); btn_cancel.clicked.connect(self.reject)
        btn_save   = QPushButton("💾 Save"); btn_save.setObjectName("btn_primary"); btn_save.clicked.connect(self._save)
        btn_row.addWidget(btn_cancel); btn_row.addWidget(btn_save)
        layout.addRow(btn_row)

    def _populate(self):
        t = self.task
        self.inp_title.setText(t.get("title",""))
        self.inp_est.setValue(t.get("estimated_minutes",30))
        idx = self.inp_priority.findData(t.get("priority",2)); self.inp_priority.setCurrentIndex(idx)
        try:
            dt = QDateTime.fromString(t["deadline"][:16],"yyyy-MM-ddTHH:mm")
            self.inp_deadline.setDateTime(dt)
        except Exception: pass
        cat = t.get("category","General")
        ci  = self.inp_category.findText(cat)
        if ci >= 0: self.inp_category.setCurrentIndex(ci)
        else: self.inp_category.setCurrentText(cat)
        self.inp_notes.setPlainText(t.get("notes",""))
        self.chk_exclude.setChecked(t.get("excluded", False))

        self.spin_copies.setEnabled(False)
        self.spin_copies.setToolTip("Cannot change number of copies when editing an existing task")



    def _save(self):
        title = self.inp_title.text().strip()
        if not title:
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
            mb.setWindowTitle("Error"); mb.setText("Title cannot be empty"); mb.exec_()
            return

        deadline = self.inp_deadline.dateTime().toString("yyyy-MM-ddTHH:mm:ss")
        priority = self.inp_priority.currentData()
        category = self.inp_category.currentText().strip() or "General"
        notes = self.inp_notes.toPlainText().strip()
        excluded = self.chk_exclude.isChecked()
        copies = self.spin_copies.value()

        if self.task_id:  # حالت ویرایش
            self.db.update_task(self.task_id, title=title, estimated_minutes=self.inp_est.value(),
                                priority=priority, deadline=deadline, category=category,
                                notes=notes, excluded=excluded)
        else:  # حالت جدید
            for i in range(1, copies + 1):
                if copies == 1:
                    new_title = title
                else:
                    new_title = f"{title} ({i})"
                self.db.add_task(
                    title=new_title,
                    estimated_minutes=self.inp_est.value(),
                    priority=priority,
                    deadline=deadline,
                    category=category,
                    notes=notes,
                    excluded=excluded,
                )
        self.accept()

    def _apply_style(self):
        self.setStyleSheet("""
            QDialog,QWidget{background:#1e1e2e;color:#cdd6f4;font-family:'Segoe UI';}
            QLabel{background:transparent;color:#cdd6f4;}
            QLineEdit,QSpinBox,QComboBox,QTextEdit,QDateTimeEdit{
                background:#313244;color:#cdd6f4;border:1px solid #45475a;border-radius:6px;padding:5px;}
            QPushButton{background:#313244;color:#cdd6f4;border:none;border-radius:8px;padding:8px 18px;}
            QPushButton#btn_primary{background:#89b4fa;color:#1e1e2e;font-weight:bold;}
            QPushButton#btn_primary:hover{background:#b4d0fa;}
        """)


        