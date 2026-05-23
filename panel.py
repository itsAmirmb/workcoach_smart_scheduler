"""
panel.py
────────
WorkCoach Management Panel — version with category groups and enhanced sound settings
"""

from datetime import datetime, date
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
from PyQt5.QtGui import QFont, QColor
from db_manager import DatabaseManager
from smart_scheduler import SmartScheduler
from pathlib import Path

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

    def __init__(self, task: dict, panel: "ManagementPanel"):
        super().__init__()
        self.task  = task
        self.panel = panel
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
        # highlight ردیف
        self.setStyleSheet(
            "TaskRowWidget{background:#2a2a45;border-radius:8px;}" if checked else ""
        )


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
        self._expanded    = expanded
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
            cl.addWidget(TaskRowWidget(task, self.panel))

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
# Management Panel
# ══════════════════════════════════════════════════════════════════════════════

class ManagementPanel(QMainWindow):

    def __init__(self, db: DatabaseManager, scheduler: SmartScheduler = None, widget_ref=None):
        super().__init__()
        self.db         = db
        self.scheduler  = scheduler or SmartScheduler(db)
        self.widget_ref = widget_ref
        self._group_widgets: list = []
        self._selected_ids: set = set()   # id تسک‌های انتخاب‌شده

        self.setWindowTitle("WorkCoach — Management Panel")
        self.setMinimumSize(920, 640)
        self.setWindowFlags(Qt.Window | Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint)

        tabs = QTabWidget()
        tabs.addTab(self._build_tasks_tab(),    "📋 Tasks")
        tabs.addTab(self._build_stats_tab(),    "📊 Stats")
        tabs.addTab(self._build_settings_tab(), "⚙️ Settings")
        self.setCentralWidget(tabs)
        self._apply_style()
        # اندازه اولیه دلخواه (مثلاً 1100×750)
        self.resize(920, 640)

        # حداقل اندازه دلخواه (اختیاری، از کوچک شدن بیش از حد جلوگیری می‌کند)
        self.setMinimumSize(900, 600)

        # حداکثر اندازه بدون محدودیت (کاربر می‌تواند هر قدر بزرگ کند)
        # self.setMaximumSize(1020, 700)

        
        # در انتهای __init__
        # self.show()  # یا self.adjustSize()
        # self.setFixedSize(self.sizeHint())

    # ── Tasks Tab ─────────────────────────────────────────────────────────────

    def _build_tasks_tab(self) -> QWidget:
        w = QWidget(); outer = QVBoxLayout(w)
        outer.setContentsMargins(16,16,16,16); outer.setSpacing(10)

        toolbar = QHBoxLayout(); toolbar.setSpacing(8)

        # ── نوار عملیات گروهی ────────────────────────────────────────────────
        self.bulk_bar = self._build_bulk_bar()
        outer.addWidget(self.bulk_bar)
        self.bulk_bar.setVisible(False)   # اول مخفیه

        self.lbl_overview = QLabel(""); self.lbl_overview.setObjectName("overview_bar")
        outer.addWidget(self.lbl_overview)
        # ── نوار عملیات گروهی ────────────────────────────────────────────────end


        def tb(label, primary=False):
            b = QPushButton(label); b.setObjectName("btn_primary" if primary else "btn_secondary"); return b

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
        btn_refresh.clicked.connect(self._load_tasks)
        btn_progress.clicked.connect(self._open_progress_edit)
        btn_expand.clicked.connect(lambda: [g.expand() for g in self._group_widgets])
        btn_collapse.clicked.connect(lambda: [g.collapse() for g in self._group_widgets])

        for b in (btn_add, btn_cat_mgr, btn_refresh, btn_progress, btn_expand, btn_collapse, btn_logs):
            toolbar.addWidget(b)
        toolbar.addStretch()
        outer.addLayout(toolbar)

        self.lbl_overview = QLabel(""); self.lbl_overview.setObjectName("overview_bar")
        outer.addWidget(self.lbl_overview)

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        self._groups_container = QWidget()
        self._groups_container.setStyleSheet("background:transparent;")
        self._groups_layout    = QVBoxLayout(self._groups_container)
        self._groups_layout.setSpacing(8); self._groups_layout.setContentsMargins(0,0,4,0)
        self._groups_layout.addStretch()
        scroll.setWidget(self._groups_container); outer.addWidget(scroll)

        self._load_tasks()
        return w
    

    def _build_bulk_bar(self) -> QWidget:
        bar = QFrame(); bar.setObjectName("bulk_bar")
        bar.setStyleSheet(
            "QFrame#bulk_bar{background:#2a2a45;border-radius:10px;"
            "border:1px solid #45475a;padding:4px;}"
        )
        row = QHBoxLayout(bar); row.setContentsMargins(12,6,12,6); row.setSpacing(8)

        self.lbl_bulk_count = QLabel("0 selected")
        self.lbl_bulk_count.setStyleSheet("color:#cdd6f4;font-size:13px;font-weight:bold;")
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
        dlg.setStyleSheet(DARK_MSG)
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
        dlg.setStyleSheet(DARK_MSG)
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
        mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
        mb.setWindowTitle("Mark Done")
        mb.setText(f"Mark {len(self._selected_ids)} tasks as done?")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if mb.exec_() != QMessageBox.Yes: return
        for tid in self._selected_ids:
            self.db.mark_done(tid)
        self._clear_selection()

    def _bulk_unmark(self):
        from PyQt5.QtWidgets import QMessageBox
        mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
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
        mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
        mb.setWindowTitle("Delete Tasks")
        mb.setText(f"Delete {len(self._selected_ids)} tasks? This cannot be undone.")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if mb.exec_() != QMessageBox.Yes: return
        for tid in list(self._selected_ids):
            self.db.delete_task(tid)
        self._clear_selection()

    def _load_tasks(self):
        self._group_widgets.clear()
        while self._groups_layout.count() > 1:
            item = self._groups_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()

        tasks  = self.db.get_all_tasks()
        groups: dict = {c: [] for c in self.db.get_categories()}
        for t in tasks:
            cat = t.get("category") or "General"
            groups.setdefault(cat, []).append(t)

        def gsort(item):
            cat, ts = item
            if not ts:                     # کتگوری خالی
                return (1, 0, 0, cat)      # مقدار اول = 1 تا در انتها بیاید
            
            excluded_count = sum(1 for t in ts if t.get("excluded", False))
            has_pending = any(t.get("status") != "done" for t in ts)
            # has_pending = 0 اگر pending دارد، وگرنه 1
            pending_val = 0 if has_pending else 1
            return (0, excluded_count, pending_val, cat)   # 0 اول برای غیرخالی

        for idx, (cat, cat_tasks) in enumerate(sorted(groups.items(), key=gsort)):
            color        = GROUP_ACCENT_COLORS[idx % len(GROUP_ACCENT_COLORS)]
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
                    -t.get("priority", 2),            # اولویت بالاتر = عدد کوچکتر
                    -t.get("progress_percent", 0)     # پیشرفت بیشتر = عدد کوچکتر
                )
            sorted_tasks = sorted(cat_tasks, key=task_sort_key)




        ####################################
            grp = CategoryGroupWidget(cat, sorted_tasks, self, accent_color=color)
            self._group_widgets.append(grp)
            self._groups_layout.insertWidget(self._groups_layout.count()-1, grp)

        total   = len(tasks)
        pending = sum(1 for t in tasks if t.get("status")!="done")
        mins    = sum(t.get("estimated_minutes",0) for t in tasks if t.get("status")!="done")
        h, m    = divmod(mins, 60)

        excluded = sum(1 for t in tasks if t.get("excluded", False))
        self.lbl_overview.setText(
            f"📦 {len(groups)} groups  ·  📌 {pending} pending  ·  "
            f"✅ {total-pending} done  ·  ⏱ {h}h {m}m remaining  ·  "
            f"🚫 {excluded} excluded"
        )

    # ── Task actions ──────────────────────────────────────────────────────────

    def _open_add_dialog(self, preset_category:str=""):
        dlg = TaskDialog(self.db, preset_category=preset_category, parent=self)
        if dlg.exec_() == QDialog.Accepted: self._load_tasks()

    def _open_edit_dialog(self, task_id:str):
        dlg = TaskDialog(self.db, task_id=task_id, parent=self)
        if dlg.exec_() == QDialog.Accepted: self._load_tasks()

    def _delete_task(self, task_id:str):
        task = self.db.get_task_by_id(task_id)
        if not task: return
        mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
        mb.setWindowTitle("Delete Task"); mb.setStandardButtons(QMessageBox.Yes|QMessageBox.No)
        mb.setText(f"Delete task '{task['title']}'?")
        if mb.exec_() == QMessageBox.Yes:
            self.db.delete_task(task_id); self._load_tasks()

    def _mark_done(self, task_id:str):
        self.db.mark_done(task_id); self._load_tasks()

    def _revert_task(self, task_id:str):
        task = self.db.get_task_by_id(task_id)
        if not task: return
        dlg = QInputDialog(self); dlg.setStyleSheet(DARK_MSG)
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
        dlg = QInputDialog(self); dlg.setStyleSheet(DARK_MSG)
        dlg.setWindowTitle("Rename Category"); dlg.setLabelText(f"New name for '{old_name}':")
        dlg.setTextValue(old_name)
        if dlg.exec_():
            new_name = dlg.textValue().strip()
            if new_name and new_name != old_name:
                self.db.rename_category(old_name, new_name); self._load_tasks()

    def _delete_category(self, cat_name:str):
        tasks_in_cat = [t for t in self.db.get_all_tasks() if t.get("category")==cat_name]
        choices      = ["❌ Delete all tasks", "📦 Move to 'General'"]
        dlg = QInputDialog(self); dlg.setStyleSheet(DARK_MSG)
        dlg.setWindowTitle("Delete Category")
        dlg.setLabelText(f"Category '{cat_name}' — {len(tasks_in_cat)} tasks\nWhat should happen?")
        dlg.setComboBoxItems(choices); dlg.setComboBoxEditable(False)
        if not dlg.exec_(): return
        choice = dlg.textValue()
        if choice == choices[0]:
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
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
        layout = QVBoxLayout(w)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # ── Toolbar ───────────────────────────────────────────────────────────
        btn_row_top = QHBoxLayout()
        btn_r = QPushButton("🔄 Recalculate")
        btn_r.setObjectName("btn_secondary")
        btn_r.clicked.connect(self._load_stats)
        btn_setup = QPushButton("⚙️ Work Preferences")
        btn_setup.setObjectName("btn_secondary")
        btn_setup.clicked.connect(self._open_setup)
        btn_row_top.addWidget(btn_r)
        btn_row_top.addWidget(btn_setup)
        btn_row_top.addStretch()
        layout.addLayout(btn_row_top)

        # ── Workload label ────────────────────────────────────────────────────
        self.lbl_workload = QLabel()
        self.lbl_workload.setWordWrap(True)
        self.lbl_workload.setObjectName("lbl_stats")
        layout.addWidget(self.lbl_workload)

        # ── ایجاد اسپلیتر عمودی بین جدول و بخش پایین ──────────────────────────
        vertical_splitter = QSplitter(Qt.Vertical)
        vertical_splitter.setHandleWidth(6)
        vertical_splitter.setStyleSheet("""
            QSplitter::handle {
                background: #313244;
                border-radius: 3px;
            }
            QSplitter::handle:hover {
                background: #45475a;
            }
        """)

        # 1. جدول ددلاین (قسمت بالای اسپلیتر عمودی)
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
        vertical_splitter.addWidget(self.deadline_table)

        # 2. اسپلیتر افقی (Day Plan + Ranking) به عنوان بخش پایینی
        horizontal_splitter = QSplitter(Qt.Horizontal)
        horizontal_splitter.setHandleWidth(6)
        horizontal_splitter.setStyleSheet("""
            QSplitter::handle { background:#313244; border-radius:3px; }
            QSplitter::handle:hover { background:#45475a; }
        """)

        # چپ: Day Plan
        left = QWidget()
        left.setStyleSheet("background:transparent;")
        left_vl = QVBoxLayout(left)
        left_vl.setContentsMargins(0, 0, 4, 0)
        left_vl.setSpacing(6)
        lbl_dp = QLabel("📅 Day Plan")
        lbl_dp.setStyleSheet("color:#89b4fa; font-size:13px; font-weight:bold; background:transparent;")
        left_vl.addWidget(lbl_dp)
        self._dayplan_scroll = QScrollArea()
        self._dayplan_scroll.setWidgetResizable(True)
        self._dayplan_scroll.setFrameShape(QFrame.NoFrame)
        self._dayplan_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # غیرفعال اسکرول افقی
        self._dayplan_scroll.setWidget(self._make_placeholder("Click 🔄 Recalculate to load."))
        left_vl.addWidget(self._dayplan_scroll)

        # راست: Ranking
        right = QWidget()
        right.setStyleSheet("background:transparent;")
        right_vl = QVBoxLayout(right)
        right_vl.setContentsMargins(4, 0, 0, 0)
        right_vl.setSpacing(6)
        lbl_rk = QLabel("🏆 Ranking")
        lbl_rk.setStyleSheet("color:#89b4fa; font-size:13px; font-weight:bold; background:transparent;")
        right_vl.addWidget(lbl_rk)
        self._ranking_scroll = QScrollArea()
        self._ranking_scroll.setWidgetResizable(True)
        self._ranking_scroll.setFrameShape(QFrame.NoFrame)
        self._ranking_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._ranking_scroll.setWidget(self._make_placeholder("Click 🔄 Recalculate to load."))
        right_vl.addWidget(self._ranking_scroll)

        horizontal_splitter.addWidget(left)
        horizontal_splitter.addWidget(right)
        # تنظیم نسبت عرض: راست 20% بزرگتر از چپ
        horizontal_splitter.setStretchFactor(0, 10)
        horizontal_splitter.setStretchFactor(1, 7)

        vertical_splitter.addWidget(horizontal_splitter)

        # تنظیم ارتفاع اولیه برای دو بخش اسپلیتر عمودی (مثلاً جدول 40% و بخش پایین 60%)
        vertical_splitter.setStretchFactor(0, 2)   # جدول
        vertical_splitter.setStretchFactor(1, 3)   # بخش پایین (Day Plan + Ranking)

        layout.addWidget(vertical_splitter)
        self._load_stats()
        return w
    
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

    def _load_stats(self):
        
        self.lbl_workload.setText(self.scheduler.get_workload_message())

        feasibility = self.scheduler.deadline_feasibility()
        if not feasibility:
            self.deadline_table.setRowCount(0)
            return

        # دریافت اطلاعات برنامه روزانه
        full_result = self.scheduler.build_full_schedule()
        day_plans = full_result.day_plans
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
            deadline_str = item["deadline"][:16].replace("T", " ")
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
                dl_item.setForeground(QColor("#f38ba8"))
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
                days_item.setForeground(QColor("#f38ba8"))
            elif days is not None and days <= 3:
                days_item.setForeground(QColor("#fab387"))
            else:
                days_item.setForeground(QColor("#a6e3a1"))
            self.deadline_table.setItem(row, 3, days_item)

            # ستون 3: امکان‌پذیری (Feasible)
            status_text = "✅ Feasible" if feasible else "❌ Infeasible"
            status_item = QTableWidgetItem(status_text)
            status_item.setTextAlignment(Qt.AlignCenter)     # وسط‌چین
            status_item.setForeground(QColor("#a6e3a1") if feasible else QColor("#f38ba8"))
            self.deadline_table.setItem(row, 4, status_item)

            # ستون 4: کمبود زمان (نوار پیشرفت)
            shortage_pct = int((shortage_min / max_shortage) * 100) if max_shortage > 0 else 0
            progress_bar = QProgressBar()
            progress_bar.setRange(0, 100)
            progress_bar.setValue(shortage_pct if not feasible else 0)
            progress_bar.setTextVisible(True)
            progress_bar.setFormat(f"{shortage_min//60}h {shortage_min%60}m" if shortage_min > 0 else "OK")
            if not feasible:
                progress_bar.setStyleSheet("QProgressBar::chunk { background:#f38ba8; }")
            self.deadline_table.setCellWidget(row, 5, progress_bar)

            # ستون 5: هشدار برنامه (نماد + تاریخ پایان برنامه)
            # ستون 5: هشدار برنامه (نماد + توضیح)
            try:
                dl_date = datetime.fromisoformat(item["deadline"]).date()
                last_day = task_last_day.get(task_id)
                if days is not None and days < 0:
                    symbol = "🔴"
                    warning_text = f"{symbol} OVERDUE (was {dl_date})"
                elif last_day is None:
                    symbol = "❌"
                    warning_text = f"{symbol} Not scheduled"
                elif not feasible and shortage_min > 0:
                    # تسک غیرممکن است (کمبود زمان دارد)
                    h = shortage_min // 60
                    m = shortage_min % 60
                    symbol = "⚠️"
                    if last_day:
                        warning_text = f"{symbol} Miss deadline by {h}h {m}m (ends {last_day})"
                    else:
                        warning_text = f"{symbol} Miss deadline by {h}h {m}m"
                elif last_day > dl_date:
                    symbol = "⚠️"
                    warning_text = f"{symbol} Finishes {last_day} (late by {(last_day - dl_date).days} days)"
                else:
                    symbol = "✅"
                    warning_text = f"{symbol} On track (ends {last_day})"
            except Exception:
                warning_text = "—"
            warning_item = QTableWidgetItem(warning_text)
            if "OVERDUE" in warning_text or "Miss deadline" in warning_text or "late" in warning_text:
                warning_item.setForeground(QColor("#f38ba8"))
            elif "Not scheduled" in warning_text:
                warning_item.setForeground(QColor("#fab387"))
            else:
                warning_item.setForeground(QColor("#a6e3a1"))
            self.deadline_table.setItem(row, 6, warning_item)

        # self.deadline_table.resizeColumnsToContents()
        self._analysis_result = self.scheduler.build_full_schedule()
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

        # ── Appearance ────────────────────────────────────────────────────────
        grp_ui = QGroupBox("🎨 Appearance"); form3 = QFormLayout(grp_ui)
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
            lbl.setStyleSheet("color:#a6adc8;font-size:12px;background:transparent;")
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
        self.edit_reward_folder.setStyleSheet("color:#cdd6f4;background:#313244;border-radius:6px;padding:4px 8px;")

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

        btn_s = QPushButton("💾 Save Settings")
        btn_s.setObjectName("btn_primary")
        btn_s.clicked.connect(self._save_settings)
        layout.addWidget(btn_s, alignment=Qt.AlignLeft)
        layout.addStretch()

        w.setLayout(outer)
        return w
    
    #...................................................

    

    def _populate_dayplan(self):
        container = QWidget(); container.setStyleSheet("background:transparent;")
        cl = QVBoxLayout(container); cl.setSpacing(10)

        if not self._analysis_result.day_plans:
            lbl = QLabel("No work days to plan."); lbl.setObjectName("sub")
            cl.addWidget(lbl)
        else:
            max_min = max((dp.work_min for dp in self._analysis_result.day_plans), default=1)
            for dp in self._analysis_result.day_plans:
                card = QFrame(); card.setObjectName("day_card")
                cl2  = QVBoxLayout(card)
                cl2.setContentsMargins(14, 10, 14, 10); cl2.setSpacing(6)

                is_today = dp.date == date.today()
                lbl_date = QLabel(
                    f"📅 {dp.date.strftime('%A, %b %d')}" + (" — TODAY" if is_today else ""))
                lbl_date.setStyleSheet(
                    "font-size:13px;font-weight:bold;color:#89b4fa;background:transparent;")
                cl2.addWidget(lbl_date)

                pb = QProgressBar()
                pb.setRange(0, max(max_min, 1)); pb.setValue(dp.work_min)
                pb.setTextVisible(False); pb.setFixedHeight(6)
                cl2.addWidget(pb)

                h, m = divmod(dp.work_min, 60)
                lbl_s = QLabel(f"⏱ {h}h {m}m work  ·  📌 {len(dp.task_ids)} task(s)")
                lbl_s.setStyleSheet("font-size:11px;color:#a6adc8;background:transparent;")
                cl2.addWidget(lbl_s)

                names = []
                for s in dp.slots:
                    if s["type"] == "work" and s.get("task_title") \
                            and s["task_title"] not in names:
                        names.append(s["task_title"])
                if names:
                    lbl_t = QLabel("  →  " + "  |  ".join(t[:24] for t in names))
                    lbl_t.setStyleSheet(
                        "font-size:11px;color:#7f849c;background:transparent;")
                    cl2.addWidget(lbl_t)

                cl.addWidget(card)

        cl.addStretch()
        self._dayplan_scroll.setWidget(container)

    def _populate_ranking(self):
        COLORS     = {1: "#a6e3a1", 2: "#89b4fa", 3: "#fab387", 4: "#f38ba8"}
        PRI_LABELS = {1: "Low", 2: "Medium", 3: "High", 4: "Urgent"}

        container = QWidget(); container.setStyleSheet("background:transparent;")
        cl = QVBoxLayout(container); cl.setSpacing(6)

        max_score = max((s.score for s in self._analysis_result.scored_tasks), default=1)

        for rank, st in enumerate(self._analysis_result.scored_tasks, 1):
            card      = QFrame(); card.setObjectName("day_card")
            pri_color = COLORS.get(st.task.get("priority", 2), "#89b4fa")
            card.setStyleSheet(
                f"QFrame#day_card{{background:#252535;border-radius:10px;"
                f"border-left:3px solid {pri_color};}}")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 8, 14, 8); row.setSpacing(12)

            lbl_rank = QLabel(f"#{rank}")
            lbl_rank.setStyleSheet(
                f"font-size:15px;font-weight:bold;color:{pri_color};background:transparent;")
            lbl_rank.setFixedWidth(32)
            row.addWidget(lbl_rank)

            info = QVBoxLayout(); info.setSpacing(2)
            category = st.task.get("category", "General")
            title_txt = ("⚠️ OVERDUE — " if st.is_overdue else "") + f"{st.task['title']} ({category})"
            lbl_title = QLabel(title_txt)
            lbl_title.setStyleSheet(
                "font-size:13px;font-weight:bold;color:#cdd6f4;background:transparent;")
            info.addWidget(lbl_title)

            h, m   = divmod(st.remaining_min, 60)
            dl_str = st.task.get("deadline", "")[:16].replace("T", " ")
            meta   = f"⏱ {h}h {m}m left  ·  Priority: {PRI_LABELS.get(st.task.get('priority',2),'')}"
            if dl_str:
                meta += f"  ·  Deadline: {dl_str}"
            if not st.feasible:
                dh, dm2 = divmod(st.deficit_min, 60)
                meta += f"  ·  ❌ short {dh}h {dm2}m"
            lbl_meta = QLabel(meta)
            lbl_meta.setStyleSheet("font-size:11px;color:#7f849c;background:transparent;")
            info.addWidget(lbl_meta)
            row.addLayout(info); row.addStretch()

            sc = QVBoxLayout(); sc.setSpacing(2)
            pb = QProgressBar()
            pb.setRange(0, max(int(max_score * 10), 1))
            pb.setValue(int(st.score * 10))
            pb.setTextVisible(False); pb.setFixedSize(60, 6)
            pb.setStyleSheet(
                f"QProgressBar{{background:#313244;border-radius:3px;}}"
                f"QProgressBar::chunk{{background:{pri_color};border-radius:3px;}}")
            lbl_sc = QLabel(f"{st.score:.1f}")
            lbl_sc.setStyleSheet(f"font-size:10px;color:{pri_color};background:transparent;")
            lbl_sc.setAlignment(Qt.AlignCenter)
            sc.addWidget(pb); sc.addWidget(lbl_sc)
            row.addLayout(sc)
            cl.addWidget(card)

        cl.addStretch()
        self._ranking_scroll.setWidget(container)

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
            reward_on_long_break = self.chk_reward.isChecked(),
            reward_folder        = self.edit_reward_folder.text().strip(),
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
        mb.setStyleSheet(DARK_MSG)
        mb.setWindowTitle("Saved")
        mb.setText("Settings saved ✅")
        mb.exec_()

    def _apply_style(self):
        self.setStyleSheet("""
            QMainWindow,QWidget{background:#1e1e2e;color:#cdd6f4;font-family:'Segoe UI';font-size:13px;}
            QTabWidget::pane{border:1px solid #313244;border-radius:6px;}
            QTabBar::tab{background:#313244;color:#a6adc8;padding:8px 20px;border-radius:4px;margin-right:2px;}
            QTabBar::tab:selected{background:#45475a;color:#cdd6f4;}
            QLabel#overview_bar{background:#181825;border-radius:8px;padding:8px 14px;color:#a6adc8;font-size:12px;}
            QFrame#task_row{background:#1e1e2e;border-radius:8px;border:1px solid #2a2a3e;}
            QFrame#task_row:hover{background:#252535;border-color:#313244;}
            QPushButton#task_action_btn{background:transparent;color:#7f849c;border:none;border-radius:6px;font-size:14px;}
            QPushButton#task_action_btn:hover{background:#313244;color:#cdd6f4;}
            QLabel#task_meta{color:#7f849c;font-size:11px;background:transparent;}
            QProgressBar#task_prog_bar{background:#313244;border-radius:3px;}
            QProgressBar#task_prog_bar::chunk{background:#89b4fa;border-radius:3px;}
            QPushButton#group_btn{background:transparent;color:#7f849c;border:none;border-radius:6px;font-size:13px;}
            QPushButton#group_btn:hover{background:#313244;color:#cdd6f4;}
            QPushButton#group_btn_danger{background:transparent;color:#7f849c;border:none;border-radius:6px;font-size:13px;}
            QPushButton#group_btn_danger:hover{background:#f38ba822;color:#f38ba8;}
            QPushButton#btn_inline_add{background:#1a2a1a;color:#a6e3a1;border:1px dashed #2a4a2a;
                border-radius:8px;padding:7px;font-size:12px;text-align:left;margin-top:4px;}
            QPushButton#btn_inline_add:hover{background:#213021;border-color:#a6e3a1;}
            QPushButton#btn_primary{background:#89b4fa;color:#1e1e2e;border:none;border-radius:8px;padding:7px 16px;font-weight:bold;}
            QPushButton#btn_primary:hover{background:#b4d0fa;}
            QPushButton#btn_secondary{background:#313244;color:#cdd6f4;border:none;border-radius:8px;padding:7px 14px;}
            QPushButton#btn_secondary:hover{background:#45475a;}
            QGroupBox{border:1px solid #313244;border-radius:8px;margin-top:12px;padding:12px;color:#89b4fa;font-weight:bold;}
            QGroupBox::title{subcontrol-origin:margin;left:10px;}
            QSpinBox,QDoubleSpinBox,QLineEdit,QComboBox,QTextEdit,QDateTimeEdit{
                background:#313244;color:#cdd6f4;border:1px solid #45475a;border-radius:6px;padding:5px;}
            QLabel#lbl_stats{background:#181825;border-radius:8px;padding:12px;color:#cdd6f4;font-size:13px;}
            QCheckBox#task_select_chk{spacing:0px;}
            QCheckBox#task_select_chk::indicator{width:16px;height:16px;border-radius:4px;
                border:1px solid #45475a;background:#1e1e2e;}
            QCheckBox#task_select_chk::indicator:checked{background:#89b4fa;border-color:#89b4fa;}
            QCheckBox{color:#cdd6f4;}
            QScrollArea{background:transparent;border:none;}
            QScrollBar:vertical{background:#181825;width:8px;border-radius:4px;}
            QScrollBar::handle:vertical{background:#45475a;border-radius:4px;min-height:30px;}
            QScrollBar::handle:vertical:hover{background:#585b70;}
            QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
        """)
        self.deadline_table.setStyleSheet("""
            QTableWidget {
                background-color: #1e1e2e;
                alternate-background-color: #252535;
                color: #cdd6f4;
                gridline-color: #313244;
                selection-background-color: #45475a;
            }
            QTableWidget::item {
                color: #cdd6f4;
                padding: 5px;
            }
            QTableWidget::item:selected {
                background-color: #45475a;
            }
            QHeaderView::section {
                background-color: #313244;
                color: #89b4fa;
                padding: 6px;
                border: none;
            }
            /* اصلاح گوشه سمت چپ بالای جدول */
            QTableCornerButton::section {
                background-color: #313244;
                border: none;
            }
            QProgressBar {
                background-color: #313244;
                border-radius: 3px;
                text-align: center;
                color: #cdd6f4;
            }
            QProgressBar::chunk {
                background-color: #89b4fa;
                border-radius: 3px;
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


    def _save(self):
        title = self.inp_title.text().strip()
        if not title:
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG)
            mb.setWindowTitle("Error"); mb.setText("Title cannot be empty"); mb.exec_(); return
        deadline = self.inp_deadline.dateTime().toString("yyyy-MM-ddTHH:mm:ss")
        priority = self.inp_priority.currentData()
        category = self.inp_category.currentText().strip() or "General"
        excluded = self.chk_exclude.isChecked()
        if self.task_id:
            self.db.update_task(self.task_id, title=title, estimated_minutes=self.inp_est.value(),
                priority=priority, deadline=deadline, category=category,
                notes=self.inp_notes.toPlainText().strip(), excluded=excluded)
        else:
            self.db.add_task(title=title, estimated_minutes=self.inp_est.value(),
                priority=priority, deadline=deadline, category=category,
                notes=self.inp_notes.toPlainText().strip(), excluded=excluded)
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