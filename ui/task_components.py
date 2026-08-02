from datetime import datetime
from core.date_utils import fmt_datetime
from PyQt5.QtWidgets import (
     QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QDialog, QLineEdit, QSpinBox,
    QComboBox, QDateTimeEdit, QTextEdit, QFormLayout,
    QCheckBox, QMessageBox,
    QFrame, QProgressBar,
    QInputDialog, QListWidget, QListWidgetItem,
    QAbstractItemView, QTabWidget, QSizePolicy,
)
from PyQt5.QtCore import Qt, QDateTime
from core.db_manager import DatabaseManager
from core.theme import Theme
from ui.base_dialog import BaseDialog

PRIORITY_MAP    = {1:"🟢 Low", 2:"🔵 Medium", 3:"🟠 High", 4:"🔴 Urgent"}
def PRIORITY_COLORS() -> dict: return Theme.priority_colors()
STATUS_MAP = {"todo":("⏳","text_muted"), "in_progress":("🔄","accent"), "done":("✅","green")}

def GROUP_ACCENT_COLORS() -> list:
    p = Theme._p
    return [
        p["accent"], p["green"],   p["peach"],  p["red"],
        p["lavender"], p["teal"],  p["yellow"], p["maroon"],
    ]

def DARK_MSG() -> str: return Theme.get("msg")


def _parse_jalali_input(text: str) -> "str | None":
    """
    رشته‌ای مثل '1405/03/21  23:59' رو به ISO gregorian تبدیل می‌کنه.
    در صورت خطا None برمی‌گرداند.
    """
    import re, jdatetime as _jdt
    text = text.strip().replace("،", "/").replace("-", "/")
    m = re.match(r"(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})[\s,]+(\d{1,2}):(\d{2})", text)
    if not m:
        # اگر ساعت نداشت، پیش‌فرض ۲۳:۵۹
        m = re.match(r"(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})", text)
        if not m:
            return None
        y, mo, d, h, mi = int(m.group(1)), int(m.group(2)), int(m.group(3)), 23, 59
    else:
        y, mo, d, h, mi = (int(m.group(i)) for i in range(1, 6))
    try:
        gd = _jdt.date(y, mo, d).togregorian()
        return f"{gd.year:04d}-{gd.month:02d}-{gd.day:02d}T{h:02d}:{mi:02d}:00"
    except Exception:
        return None

# ══════════════════════════════════════════════════════════════════════════════
# Task Row Widget
# ══════════════════════════════════════════════════════════════════════════════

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


        task    = self.task
        tid     = task["id"]
        now     = datetime.now()
        is_done = task.get("status") == "done"

        info_col = QVBoxLayout(); info_col.setSpacing(4)

        # Row 1: status icon + order badge + title + dependency badge + priority
        row1 = QHBoxLayout(); row1.setSpacing(8)
        status_icon, _ = STATUS_MAP.get(task.get("status","todo"), ("⏳","text_muted"))
        lbl_s = QLabel(status_icon); lbl_s.setFixedWidth(20); row1.addWidget(lbl_s)

        # ── Order badge — inline editable ────────────────────────────────────
        # کلیک روی عدد → edit mode  |  Enter یا focus-out → ذخیره و reorder
        order_val = task.get("order", 1)
        self._order_edit = QLineEdit(str(order_val))
        self._order_edit.setFixedWidth(32)
        self._order_edit.setAlignment(Qt.AlignCenter)
        self._order_edit.setToolTip(
            "Order in category — type a number and press Enter to reorder.\n"
            "Lower = earlier (prerequisite). Same number = swap positions."
        )
        self._order_edit.setStyleSheet(
            f"QLineEdit {{"
            f"  font-size:11px; font-weight:bold;"
            f"  color:{Theme.color('accent')};"
            f"  background:{Theme.color('bg_surface0')};"
            f"  border:1px solid {Theme.color('border')};"
            f"  border-radius:4px; padding:1px 4px;"
            f"}}"
            f"QLineEdit:focus {{"
            f"  border:1px solid {Theme.color('accent')};"
            f"  background:{Theme.color('bg_surface1')};"
            f"}}"
        )
        self._order_edit.returnPressed.connect(self._commit_order)
        self._order_edit.installEventFilter(self)
        row1.addWidget(self._order_edit)

        lbl_title = QLabel(task["title"])
        if is_done:
            lbl_title.setStyleSheet(f"font-size:13px;font-weight:bold;color:{Theme.color('text')};text-decoration:line-through;")
        else:
            lbl_title.setStyleSheet(f"font-size:13px;font-weight:bold;color:{Theme.color('text')};")
        row1.addWidget(lbl_title)

        # ── Dependency badge: اگه پیش‌نیاز داره نشون بده ────────────────────
        blocker = self.panel.db.get_blocking_task(task)
        if blocker and not is_done:
            lbl_dep = QLabel(f"⛓ after: {blocker['title'][:22]}")
            lbl_dep.setStyleSheet(
                f"font-size:10px;color:{Theme.color('peach')};"
                f"background:{Theme.color('bg_surface0')};border-radius:4px;padding:1px 5px;"
            )
            lbl_dep.setToolTip(f"Depends on: {blocker['title']}")
            row1.addWidget(lbl_dep)

        row1.addStretch()

        pri   = task.get("priority",2); color = PRIORITY_COLORS().get(pri, Theme.color("accent"))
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
                lbl_dl  = QLabel(f"📅 {fmt_datetime(self.panel.db, dl)}")
                lbl_dl.setStyleSheet(
                    f"color:{Theme.color('red') if is_late else Theme.color('text_muted')};"
                    f"font-size:11px;"
                )
                lbl_dl.setCursor(Qt.PointingHandCursor)
                lbl_dl.setToolTip("Click to edit deadline")
                lbl_dl.mousePressEvent = lambda e, t=task, ti=tid: self._edit_deadline_popup(t, ti)
                row2.addWidget(lbl_dl)
            except Exception:
                pass
        else:
            lbl_add_dl = QLabel("📅 + deadline")
            lbl_add_dl.setStyleSheet(
                f"color:{Theme.color('text_muted')};font-size:11px;"
            )
            lbl_add_dl.setCursor(Qt.PointingHandCursor)
            lbl_add_dl.setToolTip("Click to set deadline")
            lbl_add_dl.mousePressEvent = lambda e, t=task, ti=tid: self._edit_deadline_popup(t, ti)
            row2.addWidget(lbl_add_dl)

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

        btn_progress = _btn("📊", "Edit Progress")
        btn_progress.clicked.connect(lambda: self._edit_progress_popup(task, tid))
        btn_col.addWidget(btn_progress)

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

    def eventFilter(self, obj, event):
        from PyQt5.QtCore import QEvent
        if obj is self._order_edit and event.type() == QEvent.FocusOut:
            self._commit_order()
        return super().eventFilter(obj, event)

    def _commit_order(self):
        """عدد وارد‌شده رو validate و ذخیره می‌کنه، بعد کل کتگوری reorder می‌شه."""
        text = self._order_edit.text().strip()
        try:
            new_order = max(1, int(text))
        except ValueError:
            # عدد نبود — برگردون به مقدار قبلی
            self._order_edit.setText(str(self.task.get("order", 1)))
            return

        current_order = self.task.get("order", 1)
        if new_order == current_order:
            return

        db  = self.panel.db
        cat = self.task.get("category", "General")

        # همه تسک‌های این کتگوری به ترتیب order فعلی
        cat_tasks = sorted(
            [t for t in db.get_all_tasks() if t.get("category", "General") == cat],
            key=lambda t: t.get("order", 9999)
        )
        ids = [t["id"] for t in cat_tasks]

        # خودم رو از لیست بردار و در جای جدید بذار
        my_id = self.task["id"]
        if my_id in ids:
            ids.remove(my_id)

        # clamp: نمی‌تونه از تعداد تسک‌ها بیشتر بشه
        insert_pos = min(new_order - 1, len(ids))
        ids.insert(insert_pos, my_id)

        db.reorder_tasks_in_category(cat, ids)
        self.panel._load_tasks()

    def _edit_deadline_popup(self, task: dict, task_id: str):
        from core.date_utils import is_jalali_enabled
        from PyQt5.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel
        db = self.panel.db

        dlg = QDialog(self)
        dlg.setWindowTitle("Edit Deadline")
        dlg.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        dlg.setStyleSheet(Theme.get("dialog"))
        dlg.setFixedWidth(340)

        vbox = QVBoxLayout(dlg)
        vbox.setContentsMargins(16, 14, 16, 14)
        vbox.setSpacing(10)

        title_lbl = QLabel(f"📅 Deadline — {task.get('title','')[:30]}")
        title_lbl.setStyleSheet(f"font-size:13px;font-weight:bold;color:{Theme.color('text')};background:transparent;")
        vbox.addWidget(title_lbl)

        use_jalali = is_jalali_enabled(db)

        if use_jalali:
            import jdatetime as _jdt
            dl_str = task.get("deadline", "")
            try:
                greg = datetime.fromisoformat(dl_str[:16])
                jd = _jdt.date.fromgregorian(year=greg.year, month=greg.month, day=greg.day)
                _initial = f"{jd.year}/{jd.month:02d}/{jd.day:02d}  {greg.hour:02d}:{greg.minute:02d}"
            except Exception:
                jnow = _jdt.date.today()
                _initial = f"{jnow.year}/{jnow.month:02d}/{jnow.day:02d}  23:59"

            jalali_input = QLineEdit()
            jalali_input.setInputMask("9999/99/99  99:99")
            jalali_input.setText(_initial)
            vbox.addWidget(jalali_input)

            def _get_iso():
                return _parse_jalali_input(jalali_input.text())
        else:
            dt_edit = QDateTimeEdit()
            dt_edit.setDisplayFormat("yyyy/MM/dd  HH:mm")
            dt_edit.setCalendarPopup(True)
            dl_str = task.get("deadline", "")
            if dl_str:
                try:
                    dt_edit.setDateTime(QDateTime.fromString(dl_str[:16], "yyyy-MM-ddTHH:mm"))
                except Exception:
                    dt_edit.setDateTime(QDateTime.currentDateTime())
            else:
                dt_edit.setDateTime(QDateTime.currentDateTime())
            vbox.addWidget(dt_edit)

            def _get_iso():
                return dt_edit.dateTime().toString("yyyy-MM-ddTHH:mm:ss")

        # دکمه‌ها
        btn_row = QHBoxLayout()
        btn_save   = QPushButton("💾 Save")
        btn_cancel = QPushButton("Cancel")

        btn_save.setObjectName("btn_primary")
        for b in ( btn_cancel, btn_save):
            b.setFixedHeight(30)
        
        btn_row.addStretch()
        btn_row.addWidget(btn_save)
        btn_row.addWidget(btn_cancel)
        
        vbox.addLayout(btn_row)

        def _save():
            iso = _get_iso()
            if iso:
                db.update_task(task_id, deadline=iso)
            dlg.accept()
            self.panel._load_tasks()

        def _clear():
            db.update_task(task_id, deadline="")
            dlg.accept()
            self.panel._load_tasks()

        btn_save.clicked.connect(_save)
        btn_cancel.clicked.connect(dlg.reject)

        dlg.exec_()

    def _move_order(self, direction: int):
        """direction: -1 = move up (earlier), +1 = move down (later)"""
        db  = self.panel.db
        cat = self.task.get("category", "General")
        # همه تسک‌های همین کتگوری به ترتیب order
        cat_tasks = sorted(
            [t for t in db.get_all_tasks() if t.get("category", "General") == cat],
            key=lambda t: t.get("order", 9999)
        )
        ids = [t["id"] for t in cat_tasks]
        my_idx = next((i for i, t in enumerate(cat_tasks) if t["id"] == self.task["id"]), None)
        if my_idx is None:
            return
        swap_idx = my_idx + direction
        if swap_idx < 0 or swap_idx >= len(ids):
            return
        ids[my_idx], ids[swap_idx] = ids[swap_idx], ids[my_idx]
        db.reorder_tasks_in_category(cat, ids)
        self.panel._load_tasks()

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

    def _edit_progress_popup(self, task: dict, task_id: str):
        from ui.session_review import SessionReviewDialog
        dlg = SessionReviewDialog(
            self.panel.db,
            worked_task_ids=[task_id],
            parent=self,
            title=f"📊 {task.get('title', '')[:40]}",
            subtitle="Edit progress for this task",
        )
        dlg.exec_()
        self.panel._load_tasks()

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
        bg = Theme.color("bg_surface0") if checked else "transparent"
        self.setStyleSheet(f"TaskRowWidget{{background:{bg};border-radius:8px;}}")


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
        self.header = QFrame(self); self.header.setObjectName("group_header")
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.setStyleSheet(
            f"QFrame#group_header{{background:{Theme.color('bg_card_alt')};border-radius:10px;"
            f"border-left:4px solid {self.accent_color};}}"
            f"QFrame#group_header:hover{{background:{Theme.color('bg_surface0')};}}"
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
                width:14px; height:14px; border-radius:4px;
                border:1px solid {self.accent_color};
                background:{Theme.color('bg_surface0')};
            }}
            QCheckBox::indicator:checked {{
                background:{self.accent_color}; border-color:{self.accent_color};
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
            lbl.setStyleSheet(f"font-size:11px;color:{Theme.color('text_sub')};background:transparent;")
            h.addWidget(lbl)

        pb = QProgressBar(); pb.setRange(0,100); pb.setValue(stats["group_progress"])
        pb.setTextVisible(False); pb.setFixedSize(60,6)
        pb.setStyleSheet(
            f"QProgressBar{{background:{Theme.color('bg_surface0')};border-radius:3px;}}"
            f"QProgressBar::chunk{{background:{self.accent_color};border-radius:3px;}}"
        )
        h.addWidget(pb)

        lbl_pct = QLabel(f"{stats['group_progress']}%")
        lbl_pct.setStyleSheet(f"font-size:11px;color:{Theme.color('text_muted')};background:transparent;")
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

        # در فایل task_components.py متد _build از کلاس CategoryGroupWidget
        
        main.addWidget(self.header)

        # Content
        self.content = QWidget(self) # 👈 تغییر ۱: پاس دادن self به عنوان والد
        self.content.setStyleSheet("background:transparent;")
        cl = QVBoxLayout(self.content); cl.setContentsMargins(8,4,0,0); cl.setSpacing(3)
        for task in self.tasks:
            row = TaskRowWidget(task, self.panel, group=self)
            self._task_rows.append(row)
            cl.addWidget(row)

        btn_add = QPushButton(f"  ➕  Add task to '{self.category}'")
        btn_add.setObjectName("btn_inline_add"); btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.clicked.connect(lambda: self.panel._open_add_dialog(preset_category=self.category))
        cl.addWidget(btn_add)

        main.addWidget(self.content) # 👈 تغییر ۲: اول ویجت را به Layout اضافه کنید
        self.content.setVisible(self._expanded) # 👈 تغییر ۳: سپس وضعیت نمایش را تنظیم کنید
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
        # فقط تسک‌های همین گروه رو add/remove می‌کنیم — گروه‌های دیگه دست نمی‌زنیم
        for row in self._task_rows:
            if selected:
                self.panel._selected_ids.add(row.task["id"])
            else:
                self.panel._selected_ids.discard(row.task["id"])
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

class CategoryManagerDialog(BaseDialog):

    def __init__(self, db: DatabaseManager, parent=None):
        super().__init__(parent, title="Manage Categories", icon="📦")
        self.db = db
        self.setMinimumSize(520, 480)
        self._build(); self._apply_style(); self._load()

    def _build(self):
        from PyQt5.QtWidgets import QTabWidget
        main = self.content_layout
        main.setContentsMargins(16, 16, 16, 16); main.setSpacing(10)

        self.tabs = QTabWidget()
        main.addWidget(self.tabs)

        # ── Tab 1: Manage (add / rename / delete) ────────────────────────────
        tab_manage = QWidget()
        vbox = QVBoxLayout(tab_manage)
        vbox.setContentsMargins(12, 12, 12, 12); vbox.setSpacing(10)

        title = QLabel("Defined Categories")
        title.setStyleSheet(f"font-size:14px;font-weight:bold;color:{Theme.color('text')};")
        vbox.addWidget(title)

        self.list_widget = QListWidget(); self.list_widget.setObjectName("cat_list")
        self.list_widget.setSelectionMode(QAbstractItemView.SingleSelection)
        vbox.addWidget(self.list_widget)

        btn_row = QHBoxLayout()
        btn_new    = QPushButton("➕ New");    btn_new.setObjectName("btn_primary");    btn_new.clicked.connect(self._new_category)
        btn_rename = QPushButton("✏️ Rename"); btn_rename.setObjectName("btn_secondary"); btn_rename.clicked.connect(self._rename_selected)
        btn_del    = QPushButton("🗑️ Delete"); btn_del.setObjectName("btn_danger");      btn_del.clicked.connect(self._delete_selected)
        for b in (btn_new, btn_rename, btn_del): btn_row.addWidget(b)
        btn_row.addStretch()
        vbox.addLayout(btn_row)
        self.tabs.addTab(tab_manage, "📦 Manage")

        # ── Tab 2: Order (drag-and-drop) ──────────────────────────────────────
        tab_order = QWidget()
        vbox2 = QVBoxLayout(tab_order)
        vbox2.setContentsMargins(12, 12, 12, 12); vbox2.setSpacing(10)

        info = QLabel("Drag rows to set the display order of category groups.\n"
                      "Use ↑ ↓ buttons or drag-and-drop. Click Save Order to apply.")
        info.setObjectName("info"); info.setWordWrap(True)
        vbox2.addWidget(info)

        self.order_list = QListWidget()
        self.order_list.setObjectName("cat_list")
        self.order_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.order_list.setDefaultDropAction(Qt.MoveAction)
        self.order_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.order_list.setSpacing(2)
        vbox2.addWidget(self.order_list)

        btn_row2 = QHBoxLayout()
        btn_up2   = QPushButton("↑ Move Up");   btn_up2.setObjectName("btn_secondary");   btn_up2.clicked.connect(self._order_move_up)
        btn_down2 = QPushButton("↓ Move Down"); btn_down2.setObjectName("btn_secondary"); btn_down2.clicked.connect(self._order_move_down)
        btn_reset = QPushButton("↺ Reset");     btn_reset.setObjectName("btn_secondary"); btn_reset.clicked.connect(self._order_reset)
        btn_save2 = QPushButton("💾 Save Order"); btn_save2.setObjectName("btn_primary");  btn_save2.clicked.connect(self._order_save)
        for b in (btn_up2, btn_down2, btn_reset): btn_row2.addWidget(b)
        btn_row2.addStretch()
        btn_row2.addWidget(btn_save2)
        vbox2.addLayout(btn_row2)
        self.tabs.addTab(tab_order, "↕️ Order")

        # ── Close button (shared) ─────────────────────────────────────────────
        btn_close_row = QHBoxLayout()
        btn_close_row.addStretch()
        btn_close = QPushButton("Close"); btn_close.setObjectName("btn_secondary"); btn_close.clicked.connect(self.accept)
        btn_close_row.addWidget(btn_close)
        main.addLayout(btn_close_row)

    def _load(self):
        # ── Manage tab ────────────────────────────────────────────────────────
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

        # ── Order tab ─────────────────────────────────────────────────────────
        self._load_order_list()

    def _load_order_list(self):
        """Order tab رو از category_order config پر می‌کنه."""
        self.order_list.clear()
        all_cats   = self.db.get_categories()
        saved_order = self.db.get_category_order()

        # کتگوری‌هایی که توی saved_order هستن (و هنوز وجود دارن)
        ordered = [c for c in saved_order if c in all_cats]
        # کتگوری‌های جدیدی که هنوز در saved_order نیستن → alphabetical آخر
        remaining = sorted(c for c in all_cats if c not in ordered)
        full_list = ordered + remaining

        for cat in full_list:
            tasks_in = [t for t in self.db.get_all_tasks() if t.get("category","General") == cat]
            done     = sum(1 for t in tasks_in if t.get("status")=="done")
            pending  = len(tasks_in) - done
            suffix   = f"{pending} pending · {done} done" if tasks_in else "empty"
            item = QListWidgetItem(f"  ☰  {cat}   —   {suffix}")
            item.setData(Qt.UserRole, cat)
            item.setToolTip("Drag to reorder")
            self.order_list.addItem(item)

    def _order_move_up(self):
        row = self.order_list.currentRow()
        if row <= 0: return
        item = self.order_list.takeItem(row)
        self.order_list.insertItem(row - 1, item)
        self.order_list.setCurrentRow(row - 1)

    def _order_move_down(self):
        row = self.order_list.currentRow()
        if row < 0 or row >= self.order_list.count() - 1: return
        item = self.order_list.takeItem(row)
        self.order_list.insertItem(row + 1, item)
        self.order_list.setCurrentRow(row + 1)

    def _order_reset(self):
        self.db.set_category_order([])
        self._load_order_list()

    def _order_save(self):
        new_order = [
            self.order_list.item(i).data(Qt.UserRole)
            for i in range(self.order_list.count())
        ]
        self.db.set_category_order(new_order)
        mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG())
        mb.setWindowTitle("Saved"); mb.setText("Category order saved ✅"); mb.exec_()

    def _selected_cat(self):
        item = self.list_widget.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _new_category(self):
        dlg = QInputDialog(self); dlg.setStyleSheet(DARK_MSG())
        dlg.setWindowTitle("New Category"); dlg.setLabelText("Category name:")
        dlg.setTextValue("")
        if not dlg.exec_(): return
        name = dlg.textValue().strip()
        if not name: return
        if name in self.db.get_categories():
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG())
            mb.setWindowTitle("Duplicate"); mb.setText(f"Category '{name}' already exists"); mb.exec_(); return
        self.db.add_category(name)
        self._load()
        for i in range(self.list_widget.count()):
            if self.list_widget.item(i).data(Qt.UserRole) == name:
                self.list_widget.setCurrentRow(i); break

    def _rename_selected(self):
        cat = self._selected_cat()
        if not cat:
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG())
            mb.setWindowTitle("Select"); mb.setText("Please select a category first"); mb.exec_(); return
        dlg = QInputDialog(self); dlg.setStyleSheet(DARK_MSG())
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
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG())
            mb.setWindowTitle("Select"); mb.setText("Please select a category first"); mb.exec_(); return

        tasks_in_cat = [t for t in self.db.get_all_tasks() if t.get("category")==cat]
        choices      = ["❌ Delete all tasks in this group", "📦 Move tasks to 'General'"]

        dlg = QInputDialog(self); dlg.setStyleSheet(DARK_MSG())
        dlg.setWindowTitle("Delete Category")
        dlg.setLabelText(f"Category '{cat}' has {len(tasks_in_cat)} tasks.\nWhat should happen?")
        dlg.setComboBoxItems(choices); dlg.setComboBoxEditable(False)
        if not dlg.exec_(): return
        choice = dlg.textValue()

        if choice == choices[0]:
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG())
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
        self.setStyleSheet(Theme.get("dialog"))


# ══════════════════════════════════════════════════════════════════════════════
# Task Dialog
# ══════════════════════════════════════════════════════════════════════════════

import re as _re

def _parse_batch_entries(raw: str) -> list:
    """
    متن batch رو parse می‌کنه و لیستی از (title, minutes|None) برمی‌گردونه.

    قوانین:
      - آیتم‌ها با  ,  از هم جدا می‌شن
      - اگه آخر هر آیتم  [N]  باشه → N دقیقه برای اون تسک
      - فضاهای اضافه trim می‌شن
      - آیتم‌های خالی نادیده گرفته می‌شن

    مثال ورودی:
        "درس 1 آب, درس 2 آتش [45], درس 3 هلو [90], درس 4 خاک"

    خروجی:
        [("درس 1 آب", None), ("درس 2 آتش", 45), ("درس 3 هلو", 90), ("درس 4 خاک", None)]
    """
    _DURATION_RE = _re.compile(r'\[(\d+)\]\s*$')
    results = []
    # هم comma هم newline (Enter) به عنوان جداکننده قبول می‌شن
    raw = raw.replace("\r\n", ",").replace("\r", ",").replace("\n", ",")
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        m = _DURATION_RE.search(part)
        if m:
            minutes = int(m.group(1))
            title   = _DURATION_RE.sub("", part).strip()
        else:
            minutes = None
            title   = part
        if title:
            results.append((title, minutes))
    return results


class TaskDialog(BaseDialog):

    def __init__(self, db:DatabaseManager, task_id:str=None, preset_category:str="", parent=None):
        self._is_edit = bool(db.get_task_by_id(task_id) if task_id else None)
        super().__init__(parent,
                         title="Edit Task" if self._is_edit else "New Task",
                         icon="✏️" if self._is_edit else "➕")
        self.db   = db; self.task_id = task_id
        self.task = db.get_task_by_id(task_id) if task_id else None
        self.setFixedWidth(460)       
        self.setMinimumHeight(580)

        self._build_ui(); self._apply_style()
        if self.task: self._populate()
        elif preset_category: self.inp_category.setCurrentText(preset_category)

    def _build_ui(self):
        from PyQt5.QtWidgets import QFormLayout, QWidget, QScrollArea
        from PyQt5.QtCore import QPropertyAnimation, QEasingCurve

        # ── ساختار کلی ────────────────────────────────────────────────────────
        # content_layout (vbox از BaseDialog)
        #   ├── scroll_area  ← فرم اصلی اینجاست، اسکرول میشه
        #   └── btn_bar      ← دکمه‌های Save/Cancel همیشه ثابت پایین

        # ── ScrollArea ────────────────────────────────────────────────────────
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")

        wrapper = QWidget()
        wrapper.setStyleSheet("background:transparent;")
        layout = QFormLayout(wrapper)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 16, 20, 12)

        self._scroll.setWidget(wrapper)
        self.content_layout.addWidget(self._scroll, stretch=1)

        # ── دکمه‌های ثابت پایین (خارج از scroll) ─────────────────────────────
        _sep_line = QFrame(); _sep_line.setFrameShape(QFrame.HLine)
        _sep_line.setStyleSheet(f"color:{Theme.color('border')};")
        self.content_layout.addWidget(_sep_line, stretch=0)

        btn_bar = QWidget()
        _bb = QHBoxLayout(btn_bar)
        _bb.setContentsMargins(20, 10, 20, 14)
        _bb.setSpacing(8)
        btn_save   = QPushButton("💾 Save");  btn_save.setObjectName("btn_primary")
        btn_save.setDefault(True);            btn_save.clicked.connect(self._save)
        btn_cancel = QPushButton("Cancel");   btn_cancel.setObjectName("btn_secondary"); btn_cancel.clicked.connect(self.reject)
        _bb.addWidget(btn_save)
        _bb.addWidget(btn_cancel)
        self.content_layout.addWidget(btn_bar, stretch=0)

        # ── ویجت‌های فرم ──────────────────────────────────────────────────────
        self.inp_est = QSpinBox()
        self.inp_est.setRange(1, 600); self.inp_est.setSuffix(" min"); self.inp_est.setValue(30)

        self.inp_priority = QComboBox()
        for k, v in {1: "🟢 Low", 2: "🔵 Medium", 3: "🟠 High", 4: "🔴 Urgent"}.items():
            self.inp_priority.addItem(v, k)
        self.inp_priority.setCurrentIndex(1)

        from core.date_utils import is_jalali_enabled
        self._use_jalali = is_jalali_enabled(self.db)

        self.inp_deadline = QDateTimeEdit(QDateTime.currentDateTime())
        self.inp_deadline.setDisplayFormat("yyyy/MM/dd  HH:mm")
        self.inp_deadline.setCalendarPopup(True)

        import jdatetime as _jdt
        _jnow = _jdt.date.today()
        _default_jalali = f"{_jnow.year}/{_jnow.month:02d}/{_jnow.day:02d}  23:59"

        self._jalali_row = QLineEdit()
        self._jalali_row.setInputMask("9999/99/99  99:99")
        self._jalali_row.setText(_default_jalali)
        self._jalali_row.setToolTip("تاریخ شمسی — فقط اعداد را وارد کنید؛ / و : ثاثت هستند")
        self._jalali_row.setFixedWidth(160)

        self.inp_deadline.setVisible(not self._use_jalali)
        self._jalali_row.setVisible(self._use_jalali)

        self.inp_category = QComboBox(); self.inp_category.setEditable(True)
        self.inp_category.setPlaceholderText("Select or type group name...")
        existing = sorted(
            {t.get("category", "General") or "General" for t in self.db.get_all_tasks()} |
            set(self.db.get_categories())
        )
        for c in existing: self.inp_category.addItem(c)

        self.inp_notes = QTextEdit()
        self.inp_notes.setPlaceholderText("Notes (optional)")
        self.inp_notes.setFixedHeight(72)

        self.spin_order = QSpinBox()
        self.spin_order.setRange(1, 999); self.spin_order.setValue(1)
        self.spin_order.setToolTip("Order within category — lower = earlier prerequisite.")

        self.chk_exclude = QCheckBox("Exclude from schedule (won't appear in daily plan)")
        self.chk_exclude.setChecked(True)

        # ── Adaptive Stack (title / batch textarea) ───────────────────────────
        from PyQt5.QtWidgets import QStackedWidget as _QSW
        class _AdaptiveStack(_QSW):
            def sizeHint(self):
                w = self.currentWidget()
                return w.sizeHint() if w else super().sizeHint()
            def minimumSizeHint(self):
                w = self.currentWidget()
                return w.minimumSizeHint() if w else super().minimumSizeHint()

        self.inp_title = QLineEdit()
        self.inp_title.setPlaceholderText("Task title")
        self.inp_title.setFixedHeight(32)

        self.inp_batch_text = QTextEdit()
        self.inp_batch_text.setPlaceholderText("درس 1 آب [30]\nدرس 2 آتش [45]\nدرس 3 هلو")
        self.inp_batch_text.setMinimumHeight(90)
        self.inp_batch_text.setMaximumHeight(150)

        self._title_stack = _AdaptiveStack()
        self._title_stack.addWidget(self.inp_title)
        self._title_stack.addWidget(self.inp_batch_text)
        self._title_stack.setCurrentIndex(0)
        self._title_stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        # ── More Options panel (collapsed با maxHeight=0) ─────────────────────
        self._more_options_visible = False

        self._more_panel = QWidget()
        self._more_panel.setMaximumHeight(0)
        self._more_panel.setStyleSheet(
            f"QWidget     {{ background:{Theme.color('bg_surface0')}; border-radius:6px; }}"
            f"QCheckBox   {{ background:transparent; border:none; color:{Theme.color('text')}; }}"
            f"QLabel      {{ background:transparent; border:none; color:{Theme.color('text_muted')}; font-size:12px; }}"
            f"QSpinBox    {{ background:{Theme.color('bg_surface1')}; color:{Theme.color('text')};"
            f"               border:1px solid {Theme.color('border')}; border-radius:4px; padding:2px 4px; }}"
        )
        _mp = QVBoxLayout(self._more_panel)
        _mp.setContentsMargins(10, 8, 10, 8)
        _mp.setSpacing(8)

        _sep = QFrame(); _sep.setFrameShape(QFrame.HLine)
        _sep.setStyleSheet(f"background:{Theme.color('border')};max-height:1px;border:none;")
        _mp.addWidget(_sep)

        self.chk_batch_text = QCheckBox("📋 Batch mode")
        self.chk_batch_text.setToolTip(
            "Batch mode: enter multiple task names.\n"
            "Separate with comma or newline.\n"
            "Append [N] for custom duration (minutes).\n\n"
            "Example:\n  درس 1 آب [30]\n  درس 2 آتش [45]\n  درس 3 هلو"
        )
        _mp.addWidget(self.chk_batch_text)

        _copies_row = QHBoxLayout(); _copies_row.setSpacing(8)
        _copies_lbl = QLabel("Number of copies:")
        self.spin_copies = QSpinBox()
        self.spin_copies.setRange(1, 20); self.spin_copies.setValue(1); self.spin_copies.setFixedWidth(70)
        self.spin_copies.setToolTip("Number of copies to create. Titles will be numbered.")
        _copies_row.addWidget(_copies_lbl); _copies_row.addWidget(self.spin_copies); _copies_row.addStretch()
        _mp.addLayout(_copies_row)

        # اندازه واقعی panel
        self._more_panel.adjustSize()
        self._more_panel_full_h = max(self._more_panel.sizeHint().height(), 80)

        # ── انیمیشن ───────────────────────────────────────────────────────────
        self._anim = QPropertyAnimation(self._more_panel, b"maximumHeight")
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.InOutQuad)

        # ── More Options toggle button ────────────────────────────────────────
        self._btn_more = QPushButton("▸  More options")
        self._btn_more.setObjectName("btn_more_options")
        self._btn_more.setCursor(Qt.PointingHandCursor)
        self._btn_more.setFixedHeight(22)
        self._btn_more.setStyleSheet(
            f"QPushButton#btn_more_options {{"
            f"  background:transparent; border:none;"
            f"  color:{Theme.color('text_muted')}; font-size:11px; text-align:left; padding:0 2px;"
            f"}}"
            f"QPushButton#btn_more_options:hover {{ color:{Theme.color('accent')}; }}"
        )

        # wrapper برای more_panel — hide کامل فضا رو آزاد میکنه
        self._more_wrap = QWidget()
        self._more_wrap.setStyleSheet("background:transparent;")
        _mw = QVBoxLayout(self._more_wrap)
        _mw.setContentsMargins(0, 0, 0, 0)
        _mw.setSpacing(0)
        _mw.addWidget(self._more_panel)
        self._more_wrap.setVisible(False)

        def _toggle_more():
            self._more_options_visible = not self._more_options_visible
            self._btn_more.setText("▾  More options" if self._more_options_visible else "▸  More options")
            if not self._more_options_visible and self.chk_batch_text.isChecked():
                self.chk_batch_text.setChecked(False)
            self._more_wrap.setVisible(self._more_options_visible)
            if self._more_options_visible:
                self._anim.stop()
                self._anim.setStartValue(0)
                self._anim.setEndValue(self._more_panel_full_h)
                self._anim.start()
            else:
                self._more_panel.setMaximumHeight(0)

        self._btn_more.clicked.connect(_toggle_more)

        def _toggle_batch_text(checked: bool):
            self._title_stack.setCurrentIndex(1 if checked else 0)
            self._title_stack.updateGeometry()
            self.inp_est.setEnabled(not checked)
            self.spin_copies.setEnabled(not checked)

        self.chk_batch_text.toggled.connect(_toggle_batch_text)

        # ── container برای btn_more + more_wrap بدون spacing اضافه ────────────
        _more_container = QWidget()
        _more_container.setStyleSheet("background:transparent;")
        _mc = QVBoxLayout(_more_container)
        _mc.setContentsMargins(0, 0, 0, 0)
        _mc.setSpacing(0)
        _mc.addWidget(self._btn_more)
        _mc.addWidget(self._more_wrap)

        # ── چیدمان فرم ───────────────────────────────────────────────────────
        layout.addRow("Title *:",       self._title_stack)
        layout.addRow("",               _more_container)
        layout.addRow("Estimated *:",   self.inp_est)
        layout.addRow("Priority:",      self.inp_priority)
        layout.addRow("Deadline:",      self.inp_deadline)
        layout.addRow("",               self._jalali_row)
        layout.addRow("Category:",      self.inp_category)
        layout.addRow("Order in cat:",  self.spin_order)
        layout.addRow("Notes:",         self.inp_notes)
        layout.addRow("",               self.chk_exclude)
    def _populate(self):
        t = self.task
        self.inp_title.setText(t.get("title",""))
        self.inp_est.setValue(t.get("estimated_minutes",30))
        idx = self.inp_priority.findData(t.get("priority",2)); self.inp_priority.setCurrentIndex(idx)
        try:
            dl_str = t.get("deadline","")
            if dl_str:
                dt = QDateTime.fromString(dl_str[:16],"yyyy-MM-ddTHH:mm")
                self.inp_deadline.setDateTime(dt)
                if self._use_jalali:
                    from datetime import datetime as _dt
                    import jdatetime as _jdt
                    greg = _dt.fromisoformat(dl_str[:16])
                    jd = _jdt.date.fromgregorian(year=greg.year, month=greg.month, day=greg.day)
                    self._jalali_row.setText(
                        f"{jd.year}/{jd.month:02d}/{jd.day:02d}  {greg.hour:02d}:{greg.minute:02d}"
                    )
        except Exception: pass
        cat = t.get("category","General")
        ci  = self.inp_category.findText(cat)
        if ci >= 0: self.inp_category.setCurrentIndex(ci)
        else: self.inp_category.setCurrentText(cat)
        self.inp_notes.setPlainText(t.get("notes",""))
        self.chk_exclude.setChecked(t.get("excluded", False))
        if t.get("order"):
            self.spin_order.setValue(t["order"])

        # در حالت edit، more options (batch + copies) کاملاً مخفی میشه
        self._btn_more.setVisible(False)
        self._more_wrap.setVisible(False)



    def _push_excluded_to_end(self, category: str):
        """تسک‌های excluded رو به آخر کتگوری میبره تا order اکتیو‌ها کوچکتر باشه."""
        all_tasks = self.db.get_all_tasks()
        cat_tasks = sorted(
            [t for t in all_tasks if t.get("category", "General") == category],
            key=lambda t: t.get("order", 9999)
        )
        active   = [t["id"] for t in cat_tasks if not t.get("excluded")]
        excluded = [t["id"] for t in cat_tasks if t.get("excluded")]
        self.db.reorder_tasks_in_category(category, active + excluded)

    def _save(self):
        title = self.inp_title.text().strip()

        # ── اعتبارسنجی: حالت normal بدون batch ───────────────────────────────
        if not self.chk_batch_text.isChecked() and not title:
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG())
            mb.setWindowTitle("Error"); mb.setText("Title cannot be empty"); mb.exec_()
            return

        if self._use_jalali:
            try:
                import jdatetime as _jdt
                deadline = _parse_jalali_input(self._jalali_row.text())
                if deadline is None:
                    raise ValueError("bad format")
            except Exception:
                deadline = self.inp_deadline.dateTime().toString("yyyy-MM-ddTHH:mm:ss")
        else:
            deadline = self.inp_deadline.dateTime().toString("yyyy-MM-ddTHH:mm:ss")

        priority = self.inp_priority.currentData()
        category = self.inp_category.currentText().strip() or "General"
        notes    = self.inp_notes.toPlainText().strip()
        excluded = self.chk_exclude.isChecked()
        order    = self.spin_order.value()
        default_est = self.inp_est.value()

        if self.task_id:  # ── حالت ویرایش (batch اینجا غیرفعاله) ────────────
            self.db.update_task(self.task_id, title=title,
                                estimated_minutes=default_est,
                                priority=priority, deadline=deadline,
                                category=category, notes=notes,
                                excluded=excluded, order=order)

        elif self.chk_batch_text.isChecked():  # ── حالت Batch Text ───────────
            raw = self.inp_batch_text.toPlainText().strip()
            if not raw:
                mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG())
                mb.setWindowTitle("Error")
                mb.setText("Please enter at least one task name.")
                mb.exec_()
                return

            entries = _parse_batch_entries(raw)
            if not entries:
                mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG())
                mb.setWindowTitle("Error")
                mb.setText("No valid task names found.\nMake sure names are separated by commas.")
                mb.exec_()
                return

            for i, (entry_title, entry_minutes) in enumerate(entries):
                self.db.add_task(
                    title              = entry_title,
                    estimated_minutes  = entry_minutes if entry_minutes else default_est,
                    priority           = priority,
                    deadline           = deadline,
                    category           = category,
                    notes              = notes,
                    excluded           = excluded,
                    order              = order + i,
                )
            self.db._migrate_orders()
            self._push_excluded_to_end(category)

        else:  # ── حالت Normal با copies ─────────────────────────────────────
            copies = self.spin_copies.value()
            for i in range(1, copies + 1):
                new_title = title if copies == 1 else f"{title} ({i})"
                self.db.add_task(
                    title              = new_title,
                    estimated_minutes  = default_est,
                    priority           = priority,
                    deadline           = deadline,
                    category           = category,
                    notes              = notes,
                    excluded           = excluded,
                    order              = order + (i - 1),
                )
            self.db._migrate_orders()
            self._push_excluded_to_end(category)

        self.accept()

    def _apply_style(self):
        self.setStyleSheet(Theme.get("dialog"))