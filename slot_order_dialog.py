"""
slot_order_dialog.py
─────────────────────
Session slot order viewer — reorder, skip tasks for today
Dark background enforced on all child widgets.
"""

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QWidget, QFrame, QMessageBox,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor

SLOT_ICONS = {"work": "🔥", "short_break": "☕", "long_break": "🌿"}
PRIORITY_COLORS = {1: "#a6e3a1", 2: "#89b4fa", 3: "#fab387", 4: "#f38ba8"}
PRIORITY_LABELS = {1: "Low", 2: "Medium", 3: "High", 4: "Urgent"}

# ── Global dark stylesheet applied to every widget in dialog ────────────────
DARK = """
    QDialog, QWidget, QScrollArea, QFrame {
        background-color: #1e1e2e;
        color: #cdd6f4;
        font-family: 'Segoe UI';
    }
    QScrollArea { border: none; }
    QLabel      { background: transparent; color: #cdd6f4; }

    QFrame#slot_work     { background:#252535; border-radius:8px; border-left:3px solid #89b4fa; }
    QFrame#slot_break    { background:#1c1c2c; border-radius:8px; border-left:3px solid #45475a; }
    QFrame#slot_current  { background:#1e2e1e; border-radius:8px; border-left:3px solid #a6e3a1; }
    QFrame#slot_done     { background:#181822; border-radius:8px; border-left:3px solid #313244; }
    QFrame#slot_skipped  { background:#2e1e1e; border-radius:8px; border-left:3px solid #f38ba8; }

    QLabel#lbl_num        { color:#7f849c; font-size:11px; }
    QLabel#lbl_slot_title { font-size:13px; font-weight:bold; color:#cdd6f4; }
    QLabel#lbl_slot_sub   { font-size:11px; }
    QLabel#lbl_break_title{ font-size:12px; color:#585b70; }
    QLabel#title          { font-size:15px; font-weight:bold; color:#cdd6f4; }
    QLabel#hint           { font-size:11px; color:#7f849c; }
    QLabel#summary        { font-size:12px; color:#a6adc8;
                            background:#181825; border-radius:6px; padding:8px; }

    QPushButton#btn_primary {
        background:#89b4fa; color:#1e1e2e;
        border:none; border-radius:8px; padding:8px 20px; font-weight:bold;
    }
    QPushButton#btn_primary:hover  { background:#b4d0fa; }
    QPushButton#btn_secondary {
        background:#313244; color:#cdd6f4;
        border:none; border-radius:8px; padding:8px 16px;
    }
    QPushButton#btn_secondary:hover { background:#45475a; }
    QPushButton#btn_move {
        background:#45475a; color:#cdd6f4; border:none; border-radius:6px; font-size:12px;
    }
    QPushButton#btn_move:hover    { background:#585b70; }
    QPushButton#btn_move:disabled { color:#313244; background:#252535; }
    QPushButton#btn_skip {
        background:#f38ba822; color:#f38ba8;
        border:1px solid #f38ba844; border-radius:6px;
    }
    QPushButton#btn_skip:hover    { background:#f38ba844; }
    QPushButton#btn_restore {
        background:#a6e3a122; color:#a6e3a1;
        border:1px solid #a6e3a144; border-radius:6px;
    }
    QPushButton#btn_restore:hover { background:#a6e3a144; }
"""


class SlotOrderDialog(QDialog):

    def __init__(self, schedule: list, engine, parent=None):
        super().__init__(parent)
        self.engine   = engine
        self.schedule = [s.copy() for s in schedule]
        self.setWindowTitle("📋 Session Slot Order")
        self.setMinimumSize(520, 580)
        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        self.setStyleSheet(DARK)
        self._build_ui()
        self._render_slots()

    def _build_ui(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(20, 20, 20, 20)
        main.setSpacing(12)

        title = QLabel("View and reorder your session slots")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignCenter)
        main.addWidget(title)

        hint = QLabel("🔥 Work  ·  ☕ Short break  ·  🌿 Long break\n"
                      "▲ ▼ to reorder work slots  ·  🚫 to skip a task today")
        hint.setObjectName("hint")
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        main.addWidget(hint)

        self.scroll    = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.container = QWidget()
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setSpacing(6)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.scroll.setWidget(self.container)
        main.addWidget(self.scroll)

        self.lbl_summary = QLabel("")
        self.lbl_summary.setObjectName("summary")
        self.lbl_summary.setAlignment(Qt.AlignCenter)
        main.addWidget(self.lbl_summary)

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("Cancel");       btn_cancel.setObjectName("btn_secondary"); btn_cancel.clicked.connect(self.reject)
        btn_reset  = QPushButton("🔄 Reset");      btn_reset.setObjectName("btn_secondary");  btn_reset.clicked.connect(self._reset)
        btn_apply  = QPushButton("✅ Apply");      btn_apply.setObjectName("btn_primary");    btn_apply.clicked.connect(self._apply_changes)
        btn_row.addWidget(btn_cancel); btn_row.addWidget(btn_reset)
        btn_row.addStretch(); btn_row.addWidget(btn_apply)
        main.addLayout(btn_row)

    def _render_slots(self):
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        work_indices  = [i for i, s in enumerate(self.schedule) if s["type"] == "work"]
        current_idx   = getattr(self.engine, "current_index", -1)

        for i, slot in enumerate(self.schedule):
            self.list_layout.addWidget(self._make_row(slot, i, work_indices, current_idx))

        self.list_layout.addStretch()
        self._update_summary()

    def _make_row(self, slot, idx, work_indices, current_idx) -> QFrame:
        is_work    = slot["type"] == "work"
        is_done    = idx < current_idx
        is_current = idx == current_idx
        is_skipped = slot.get("skipped", False)

        obj = ("slot_current" if is_current else
               "slot_done"    if is_done    else
               "slot_skipped" if is_skipped else
               "slot_work"    if is_work    else "slot_break")

        frame = QFrame()
        frame.setObjectName(obj)
        row = QHBoxLayout(frame)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(8)

        num = QLabel(f"{idx+1}")
        num.setFixedWidth(24); num.setObjectName("lbl_num"); num.setAlignment(Qt.AlignCenter)
        row.addWidget(num)

        row.addWidget(QLabel(SLOT_ICONS.get(slot["type"], "")))

        info = QVBoxLayout(); info.setSpacing(2)
        if is_work:
            ttxt = slot.get("task_title") or "Task"
            if is_skipped: ttxt = f"🚫 {ttxt}"
            elif is_done:  ttxt = f"✅ {ttxt}"
            elif is_current: ttxt = f"▶ {ttxt}"
            t_lbl = QLabel(ttxt); t_lbl.setObjectName("lbl_slot_title")
            pri      = slot.get("task_priority", 2)
            color    = PRIORITY_COLORS.get(pri, "#89b4fa")
            part     = slot.get("slot_of_task", "")
            category = slot.get("task_category", "")
            cat_str  = f"  ·  📁 {category}" if category else ""
            s_lbl = QLabel(f"{slot['duration']}m  ·  part {part}  ·  {PRIORITY_LABELS.get(pri,'')}{cat_str}")
            s_lbl.setObjectName("lbl_slot_sub")
            s_lbl.setStyleSheet(f"color:{color};")
            info.addWidget(t_lbl); info.addWidget(s_lbl)
        else:
            label = "Short break" if slot["type"] == "short_break" else "Long break"
            b_lbl = QLabel(f"{label}  ·  {slot['duration']}m"); b_lbl.setObjectName("lbl_break_title")
            info.addWidget(b_lbl)

        row.addLayout(info); row.addStretch()

        if is_work and not is_done and not is_current:
            pos = work_indices.index(idx) if idx in work_indices else -1

            btn_up = QPushButton("▲"); btn_up.setFixedSize(28,28); btn_up.setObjectName("btn_move")
            btn_up.setEnabled(pos > 0); btn_up.clicked.connect(lambda _, i=idx: self._move_up(i))

            btn_dn = QPushButton("▼"); btn_dn.setFixedSize(28,28); btn_dn.setObjectName("btn_move")
            btn_dn.setEnabled(pos < len(work_indices)-1); btn_dn.clicked.connect(lambda _, i=idx: self._move_down(i))

            row.addWidget(btn_up); row.addWidget(btn_dn)

            if not is_skipped:
                btn_sk = QPushButton("🚫"); btn_sk.setFixedSize(28,28); btn_sk.setObjectName("btn_skip")
                btn_sk.setToolTip("Skip today"); btn_sk.clicked.connect(lambda _, i=idx: self._toggle_skip(i))
                row.addWidget(btn_sk)
            else:
                btn_rs = QPushButton("↩"); btn_rs.setFixedSize(28,28); btn_rs.setObjectName("btn_restore")
                btn_rs.setToolTip("Restore"); btn_rs.clicked.connect(lambda _, i=idx: self._toggle_skip(i))
                row.addWidget(btn_rs)

        return frame

    def _move_up(self, slot_idx):
        work = [i for i, s in enumerate(self.schedule) if s["type"] == "work"]
        pos  = work.index(slot_idx)
        if pos > 0:
            self._swap(slot_idx, work[pos-1]); self._render_slots()

    def _move_down(self, slot_idx):
        work = [i for i, s in enumerate(self.schedule) if s["type"] == "work"]
        pos  = work.index(slot_idx)
        if pos < len(work)-1:
            self._swap(slot_idx, work[pos+1]); self._render_slots()

    def _swap(self, i, j):
        keys = ["task_id","task_title","task_priority","deadline","slot_of_task"]
        for k in keys:
            self.schedule[i][k], self.schedule[j][k] = self.schedule[j].get(k), self.schedule[i].get(k)

    def _toggle_skip(self, idx):
        self.schedule[idx]["skipped"] = not self.schedule[idx].get("skipped", False)
        self._render_slots()

    def _reset(self):
        reply = QMessageBox(self)
        reply.setWindowTitle("Reset"); reply.setText("Reset to original order?")
        reply.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        reply.setStyleSheet(DARK)
        if reply.exec_() == QMessageBox.Yes:
            self.schedule = [s.copy() for s in self.engine.scheduler.build_schedule()]
            self._render_slots()

    def _apply_changes(self):
        new_schedule = []
        skip_break   = False
        for slot in self.schedule:
            if slot.get("skipped"):
                skip_break = True; continue
            if skip_break and slot["type"] in ("short_break","long_break"):
                skip_break = False; continue
            skip_break = False
            new_schedule.append(slot)
        for i, s in enumerate(new_schedule):
            s["slot_index"] = i
        if self.engine.state in ("running","paused"):
            self.engine.schedule = new_schedule
            if self.engine.current_index >= len(new_schedule):
                self.engine.current_index = len(new_schedule)-1
        else:
            self.engine._pending_schedule = new_schedule
        skipped = sum(1 for s in self.schedule if s.get("skipped") and s["type"]=="work")
        msg = QMessageBox(self)
        msg.setWindowTitle("Applied"); msg.setStyleSheet(DARK)
        msg.setText(f"✅ Changes applied" + (f"\n🚫 {skipped} slots skipped today" if skipped else ""))
        msg.exec_()
        self.accept()

    def _update_summary(self):
        work   = [s for s in self.schedule if s["type"]=="work"   and not s.get("skipped")]
        breaks = [s for s in self.schedule if s["type"] in ("short_break","long_break") and not s.get("skipped")]
        skip   = [s for s in self.schedule if s.get("skipped")]

        wm = sum(s["duration"] for s in work)
        bm = sum(s["duration"] for s in breaks)
        tm = wm + bm

        def fmt(m):
            h, mn = divmod(m, 60); return f"{h}h {mn}m" if h else f"{mn}m"

        parts = [f"📊 {len(work)} work slots", f"⏱ Work: {fmt(wm)}",
                 f"☕ Breaks: {fmt(bm)}", f"🕐 Total: {fmt(tm)}"]
        if skip:
            parts.append(f"🚫 {len(skip)} skipped")
        self.lbl_summary.setText("   ·   ".join(parts))
