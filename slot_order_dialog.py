"""
slot_order_dialog.py  v3
─────────────────────────
Fixes:
  • slot_of_task recalculated after every reorder
  • Each text element has its own explicit color (no inheritance bleed)
  • Short break = blue accent, Long break = green accent
"""

from __future__ import annotations
import copy, random
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QMessageBox, QListWidget, QListWidgetItem,
    QAbstractItemView, QWidget, QComboBox,QDesktopWidget
)
from PyQt5.QtCore import Qt, QSize, QRectF
from PyQt5.QtGui import QColor

PRIORITY_COLORS = {1: "#a6e3a1", 2: "#89b4fa", 3: "#fab387", 4: "#f38ba8"}
PRIORITY_LABELS = {1: "Low", 2: "Medium", 3: "High", 4: "Urgent"}

# Break accent colors
SHORT_BREAK_COLOR = "#89b4fa"   # blue
LONG_BREAK_COLOR  = "#a6e3a1"   # green

DARK = """
    QDialog,QWidget{background:#1e1e2e;color:#cdd6f4;font-family:'Segoe UI';}
    QLabel{background:transparent;}
    QComboBox{background:#313244;color:#cdd6f4;border:1px solid #45475a;border-radius:6px;padding:5px;}
    QComboBox::drop-down{border:none;}
    QComboBox QAbstractItemView{background:#313244;color:#cdd6f4;selection-background-color:#45475a;}
    QPushButton#btn_primary{background:#89b4fa;color:#1e1e2e;border:none;border-radius:8px;padding:8px 20px;font-weight:bold;}
    QPushButton#btn_primary:hover{background:#b4d0fa;}
    QPushButton#btn_secondary{background:#313244;color:#cdd6f4;border:none;border-radius:8px;padding:8px 16px;}
    QPushButton#btn_secondary:hover{background:#45475a;}
    QPushButton#btn_move{background:#45475a;color:#cdd6f4;border:none;border-radius:6px;font-size:12px;}
    QPushButton#btn_move:hover{background:#585b70;}
    QPushButton#btn_move:disabled{color:#313244;background:#252535;}
    QPushButton#btn_skip{background:#f38ba822;color:#f38ba8;border:1px solid #f38ba844;border-radius:6px;}
    QPushButton#btn_skip:hover{background:#f38ba844;}
    QPushButton#btn_restore{background:#a6e3a122;color:#a6e3a1;border:1px solid #a6e3a144;border-radius:6px;}
    QPushButton#btn_restore:hover{background:#a6e3a144;}
    QLabel#title{font-size:15px;font-weight:bold;color:#cdd6f4;}
    QLabel#hint{font-size:11px;color:#7f849c;}
    QLabel#summary{font-size:12px;color:#a6adc8;background:#181825;border-radius:6px;padding:8px;}
"""

PRESETS = [
    ("— Select preset —",           None),
    ("🔄 Default (smart scheduler)", "default"),
    ("📦 Same task consecutive",     "consecutive"),
    ("🧠 Anti-fatigue interleave",   "antifatigue"),
    ("⏱ Slot duration: high → low",  "dur_desc"),
    ("⏱ Slot duration: low → high",  "dur_asc"),
    ("📅 Deadline: earliest first",   "deadline"),
    ("⬆ Priority: urgent first",     "priority_desc"),
    ("⬇ Priority: low first",        "priority_asc"),
    ("🎲 Shuffle",                    "shuffle"),
]


def _recalc_slot_of_task(schedule: list) -> list:
    """
    After any reorder, recalculate slot_of_task (e.g. '2/3')
    for every work slot based on current order.
    """
    # Count total slots per task_id
    counts: dict = {}
    for s in schedule:
        if s["type"] == "work" and s.get("task_id"):
            counts[s["task_id"]] = counts.get(s["task_id"], 0) + 1

    seen: dict = {}
    for s in schedule:
        if s["type"] == "work" and s.get("task_id"):
            tid  = s["task_id"]
            seen[tid] = seen.get(tid, 0) + 1
            s["slot_of_task"] = f"{seen[tid]}/{counts[tid]}"

    return schedule


class SlotRowWidget(QWidget):
    """Row widget — all colors set explicitly, no style inheritance."""

    def __init__(self, slot: dict, idx: int, current_idx: int, parent=None):
        super().__init__(parent)
        self.slot = slot
        self._build(slot, idx, current_idx)
        

    def _build(self, slot: dict, idx: int, current_idx: int):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        is_work    = slot["type"] == "work"
        is_done    = idx < current_idx
        is_current = idx == current_idx
        is_skipped = slot.get("skipped", False)
        slot_type  = slot["type"]

        # ── row number ────────────────────────────────────────────────────────
        num = QLabel(f"{idx+1}")
        num.setFixedWidth(22)
        num.setAlignment(Qt.AlignCenter)
        num.setStyleSheet("color:#89b4fa;font-size:11px;background:transparent;")
        layout.addWidget(num)

        # ── icon ──────────────────────────────────────────────────────────────
        icons = {"work":"🔥","short_break":"☕","long_break":"🌿"}
        icon  = QLabel(icons.get(slot_type,""))
        icon.setFixedWidth(22)
        icon.setStyleSheet("background:transparent;")
        layout.addWidget(icon)

        # ── info column ───────────────────────────────────────────────────────
        info = QVBoxLayout(); info.setSpacing(2)

        if is_work:
            pri   = slot.get("task_priority", 2)
            color = PRIORITY_COLORS.get(pri, "#89b4fa")

            # Title
            prefix    = ("✅ " if is_done else "▶ " if is_current else "🚫 " if is_skipped else "")
            title_txt = prefix + (slot.get("task_title") or "Task")
            t_lbl     = QLabel(title_txt)
            title_color = "#45475a" if (is_done or is_skipped) else "#cdd6f4"
            decoration  = "text-decoration:line-through;" if (is_done or is_skipped) else ""
            t_lbl.setStyleSheet(
                f"font-size:13px;font-weight:bold;color:{title_color};"
                f"background:transparent;{decoration}"
            )
            info.addWidget(t_lbl)

            # Meta: duration · part · priority · category
            part    = slot.get("slot_of_task", "")
            cat     = slot.get("task_category", "")
            cat_str = f"  ·  📁 {cat}" if cat else ""
            meta    = QLabel(
                f"{slot['duration']}m  ·  part {part}  ·  "
                f"{PRIORITY_LABELS.get(pri,'')}{cat_str}"
            )
            meta.setStyleSheet(
                f"font-size:11px;color:{color};background:transparent;"
            )
            info.addWidget(meta)

        elif slot_type == "short_break":
            lbl = QLabel(f"Short Break  ·  {slot['duration']}m")
            lbl.setStyleSheet(
                f"font-size:12px;font-weight:bold;"
                f"color:{SHORT_BREAK_COLOR};background:transparent;"
            )
            info.addWidget(lbl)

        else:  # long_break
            lbl = QLabel(f"Long Break  ·  {slot['duration']}m")
            lbl.setStyleSheet(
                f"font-size:12px;font-weight:bold;"
                f"color:{LONG_BREAK_COLOR};background:transparent;"
            )
            info.addWidget(lbl)

        layout.addLayout(info)
        layout.addStretch()

        # Drag handle (only for future work slots)
        if is_work and not is_done and not is_current:
            drag = QLabel("⠿")
            drag.setStyleSheet(f"color:#45475a;font-size:18px;background:transparent;")
            drag.setToolTip("Drag to reorder")
            layout.addWidget(drag)

    def sizeHint(self) -> QSize:
        return QSize(460, 54 if self.slot["type"] == "work" else 34)


class SlotOrderDialog(QDialog):

    def __init__(self, schedule: list, engine, parent=None):
        super().__init__(parent)
        self.engine       = engine
        self._original    = [copy.deepcopy(s) for s in schedule]
        self.schedule     = _recalc_slot_of_task([copy.deepcopy(s) for s in schedule])
        self._cur         = getattr(engine, "current_index", -1)

        self.setWindowTitle("📋 Session Slot Order")
        self.setMinimumSize(580, 600)
        self.resize(580, 720)

        screen_geom = QDesktopWidget().availableGeometry()
        max_height = screen_geom.height() - 100   # 40 پیکسل فاصله از لبه‌ها (اختیاری)

        # تنظیم اندازه اولیه: عرض همان حداقل (یا هر مقدار دلخواه)، ارتفاع حداکثر
        self.resize(580, max_height)

        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        self.setStyleSheet(DARK)
        self._build_ui()
        self._populate()
        self._apply_anti_fatigue()   # <-- اضافه شود


    # ══════════════════════════════════════════════════════════════════════════
    # UI
    # ══════════════════════════════════════════════════════════════════════════

    def _build_ui(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(20, 20, 20, 20)
        main.setSpacing(12)

        lbl_title = QLabel("View and reorder session slots")
        lbl_title.setObjectName("title"); lbl_title.setAlignment(Qt.AlignCenter)
        main.addWidget(lbl_title)
        
        lbl_hint = QLabel(
            "🔥 Work  ·  "
            f"<span style='color:{SHORT_BREAK_COLOR}'>☕ Short break</span>  ·  "
            f"<span style='color:{LONG_BREAK_COLOR}'>🌿 Long break</span>  ·  "
            "Drag rows or use ▲▼"
        )
        lbl_hint.setObjectName("hint"); lbl_hint.setAlignment(Qt.AlignCenter)
        lbl_hint.setTextFormat(Qt.RichText)
        main.addWidget(lbl_hint)

        # Preset picker
        row_pre = QHBoxLayout()
        lbl_pre = QLabel("Quick preset:")
        lbl_pre.setStyleSheet("color:#a6adc8;font-size:12px;background:transparent;")
        row_pre.addWidget(lbl_pre)
        self.cmb = QComboBox()
        for label, _ in PRESETS:
            self.cmb.addItem(label)
        self.cmb.currentIndexChanged.connect(self._apply_preset)
        row_pre.addWidget(self.cmb, 1)
        main.addLayout(row_pre)

        # List
        self.lw = QListWidget()
        self.lw.setDragDropMode(QAbstractItemView.InternalMove)
        self.lw.setDefaultDropAction(Qt.MoveAction)
        self.lw.setSelectionMode(QAbstractItemView.SingleSelection)
        self.lw.setSpacing(2)
        self.lw.setStyleSheet("""
            QListWidget{background:#181825;border:1px solid #313244;border-radius:8px;outline:none;}
            QListWidget::item{background:#1e1e2e;border-radius:6px;margin:2px 4px;}
            QListWidget::item:selected{background:#252540;border:1px solid #89b4fa;}
            QListWidget::item:hover{background:#252535;}
        """)
        self.lw.model().rowsMoved.connect(self._on_drag)
        self.lw.currentRowChanged.connect(self._update_btns)

        main.addWidget(self.lw)

        # Action buttons
        act = QHBoxLayout(); act.setSpacing(6)
        self.btn_up   = QPushButton("▲ Up");        self.btn_up.setObjectName("btn_move");    self.btn_up.clicked.connect(self._move_up)
        self.btn_dn   = QPushButton("▼ Down");      self.btn_dn.setObjectName("btn_move");    self.btn_dn.clicked.connect(self._move_down)
        self.btn_sk   = QPushButton("🚫 Skip");     self.btn_sk.setObjectName("btn_skip");    self.btn_sk.clicked.connect(self._toggle_skip)
        act.addWidget(self.btn_up); act.addWidget(self.btn_dn)
        act.addStretch(); act.addWidget(self.btn_sk)
        main.addLayout(act)

        # Summary
        self.lbl_sum = QLabel(""); self.lbl_sum.setObjectName("summary"); self.lbl_sum.setAlignment(Qt.AlignCenter)
        main.addWidget(self.lbl_sum)

        # Bottom
        bot = QHBoxLayout()
        btn_cancel = QPushButton("Cancel");   btn_cancel.setObjectName("btn_secondary"); btn_cancel.clicked.connect(self.reject)
        btn_reset  = QPushButton("🔄 Reset"); btn_reset.setObjectName("btn_secondary");  btn_reset.clicked.connect(self._reset)
        btn_anti   = QPushButton("😎 Anti-fatigue"); btn_anti.setObjectName("btn_secondary");  btn_anti.clicked.connect(self._apply_anti_fatigue)
        btn_apply  = QPushButton("✅ Apply"); btn_apply.setObjectName("btn_primary");    btn_apply.clicked.connect(self._apply)
        bot.addWidget(btn_cancel); bot.addWidget(btn_reset); bot.addWidget(btn_anti); bot.addStretch(); bot.addWidget(btn_apply)
        main.addLayout(bot)

        self._update_btns(-1)

    # ══════════════════════════════════════════════════════════════════════════
    # List rendering
    # ══════════════════════════════════════════════════════════════════════════

    def _populate(self):
        self.lw.clear()
        for idx, slot in enumerate(self.schedule):
            w    = SlotRowWidget(slot, idx, self._cur)
            item = QListWidgetItem()
            item.setSizeHint(w.sizeHint())
            # Past slots and breaks: not draggable/selectable
            if idx < self._cur or slot["type"] != "work":
                item.setFlags(Qt.ItemIsEnabled)
            self.lw.addItem(item)
            self.lw.setItemWidget(item, w)
        self._update_summary()

    def _refresh_row(self, row: int):
        item = self.lw.item(row)
        if item:
            w = SlotRowWidget(self.schedule[row], row, self._cur)
            item.setSizeHint(w.sizeHint())
            self.lw.setItemWidget(item, w)

    def _apply_anti_fatigue(self):
        """Apply anti-fatigue interleaving to future work slots."""
        past = [s for s in self.schedule if s.get("slot_index", 0) < self._cur]
        fw   = [s for s in self.schedule
                if s["type"] == "work" and s.get("slot_index", 0) >= self._cur]
        fw = self._interleave(fw, 2)   # max_consecutive = 2
        self.schedule = self._rebuild(past + fw)
        self._populate()

    # ══════════════════════════════════════════════════════════════════════════
    # Drag handler
    # ══════════════════════════════════════════════════════════════════════════

    def _on_drag(self, parent, start, end, dest_parent, dest_row):
        """Reorder schedule based on drag & drop, preserving scroll position."""
        # ذخیره موقعیت اسکرول
        scroll_value = self.lw.verticalScrollBar().value()

        # اگر مقصد در محدوده گذشته یا انتهای غیرمنطقی است، دوباره جمع کن
        if dest_row < self._cur or dest_row >= self.lw.count() + 1:
            # در این موارد، تغییر را نادیده بگیر و لیست را بازسازی کن (بدون تغییر)
            self._populate()
            self.lw.verticalScrollBar().setValue(scroll_value)
            return

        # استخراج ترتیب جدید از وضعیت فعلی لیست
        new_schedule = []
        for i in range(self.lw.count()):
            w = self.lw.itemWidget(self.lw.item(i))
            if w:
                new_schedule.append(w.slot)

        # بروزرسانی schedule
        self.schedule = new_schedule

        # بازنویسی slot_index و slot_of_task
        for idx, s in enumerate(self.schedule):
            s["slot_index"] = idx
        self.schedule = _recalc_slot_of_task(self.schedule)

        # بازسازی نمایش
        self._populate()

        # بازیابی اسکرول
        self.lw.verticalScrollBar().setValue(scroll_value)

    # ══════════════════════════════════════════════════════════════════════════
    # ▲ ▼
    # ══════════════════════════════════════════════════════════════════════════

    def _move_up(self):
        row = self.lw.currentRow()
        if row <= max(self._cur, 0): return
        for prev in range(row - 1, -1, -1):
            if self.schedule[prev]["type"] == "work" and prev >= self._cur:
                self._do_swap(row, prev)
                self.lw.setCurrentRow(prev)
                return

    def _move_down(self):
        row = self.lw.currentRow()
        if row < 0: return
        for nxt in range(row + 1, len(self.schedule)):
            if self.schedule[nxt]["type"] == "work":
                self._do_swap(row, nxt)
                self.lw.setCurrentRow(nxt)
                return

    def _do_swap(self, i: int, j: int):
        """Full deepcopy swap — all fields including duration."""
        self.schedule[i], self.schedule[j] = (
            copy.deepcopy(self.schedule[j]),
            copy.deepcopy(self.schedule[i]),
        )
        self.schedule[i]["slot_index"] = i
        self.schedule[j]["slot_index"] = j
        _recalc_slot_of_task(self.schedule)
        self._populate()

    # ══════════════════════════════════════════════════════════════════════════
    # Skip toggle
    # ══════════════════════════════════════════════════════════════════════════

    def _toggle_skip(self):
        row = self.lw.currentRow()
        if row < 0 or self.schedule[row]["type"] != "work": return
        self.schedule[row]["skipped"] = not self.schedule[row].get("skipped", False)
        skipped = self.schedule[row]["skipped"]
        self.btn_sk.setText("↩ Restore" if skipped else "🚫 Skip")
        self.btn_sk.setObjectName("btn_restore" if skipped else "btn_skip")
        self.btn_sk.style().unpolish(self.btn_sk)
        self.btn_sk.style().polish(self.btn_sk)
        self._refresh_row(row)
        self._update_summary()

    def _update_btns(self, row: int):
        slot     = self.schedule[row] if 0 <= row < len(self.schedule) else None
        is_work  = slot is not None and slot["type"] == "work"
        is_fut   = slot is not None and row >= self._cur
        self.btn_up.setEnabled(is_work and is_fut and row > max(self._cur, 0))
        self.btn_dn.setEnabled(is_work and is_fut)
        self.btn_sk.setEnabled(is_work and is_fut)
        if is_work and is_fut:
            skipped = slot.get("skipped", False)
            self.btn_sk.setText("↩ Restore" if skipped else "🚫 Skip")
            self.btn_sk.setObjectName("btn_restore" if skipped else "btn_skip")

    # ══════════════════════════════════════════════════════════════════════════
    # Presets
    # ══════════════════════════════════════════════════════════════════════════

    def _apply_preset(self, idx: int):
        if idx == 0: return
        _, key = PRESETS[idx]
        self.cmb.setCurrentIndex(0)
        if key == "default":
            self._reset(); return

        past = [s for s in self.schedule if s.get("slot_index", 0) < self._cur]
        fw   = [s for s in self.schedule
                if s["type"] == "work" and s.get("slot_index", 0) >= self._cur]

        if   key == "consecutive":   fw = self._sort_consecutive(fw)
        elif key == "antifatigue":   fw = self._interleave(fw, 2)
        elif key == "dur_desc":      fw = sorted(fw, key=lambda s: s["duration"], reverse=True)
        elif key == "dur_asc":       fw = sorted(fw, key=lambda s: s["duration"])
        elif key == "deadline":      fw = sorted(fw, key=lambda s: s.get("deadline","9999"))
        elif key == "priority_desc": fw = sorted(fw, key=lambda s: s.get("task_priority",2), reverse=True)
        elif key == "priority_asc":  fw = sorted(fw, key=lambda s: s.get("task_priority",2))
        elif key == "shuffle":       random.shuffle(fw)

        self.schedule = self._rebuild(past + fw)
        self._populate()

    @staticmethod
    def _sort_consecutive(work: list) -> list:
        seen, out = [], []
        for s in work:
            if s["task_id"] not in seen: seen.append(s["task_id"])
        for tid in seen:
            out += [s for s in work if s["task_id"] == tid]
        return out

    @staticmethod
    def _interleave(work: list, max_c: int = 2) -> list:
        rem, result, last, consec = work[:], [], None, 0
        while rem:
            chosen = None
            for s in rem:
                if chosen is None: chosen = s
                if s["task_id"] == last and consec < max_c: chosen = s; break
                if s["task_id"] != last and consec >= max_c: chosen = s; break
            if chosen is None: chosen = rem[0]
            result.append(chosen); rem.remove(chosen)
            consec = (consec + 1) if chosen["task_id"] == last else 1
            last   = chosen["task_id"]
        return result

    # ══════════════════════════════════════════════════════════════════════════
    # Rebuild schedule (recalculate breaks + slot_of_task)
    # ══════════════════════════════════════════════════════════════════════════

    def _rebuild(self, combined: list) -> list:
        cfg        = self.engine.db.get_config()
        short_brk  = cfg.get("short_break_minutes", 5)
        long_brk   = cfg.get("long_break_minutes", 20)
        long_after = cfg.get("slots_before_long_break", 4)

        past_slots = [s for s in combined if s["type"] != "work" or s.get("slot_index", 0) < self._cur]
        work_slots = [s for s in combined if s["type"] == "work" and s.get("slot_index", 0) >= self._cur]

        result, wc = list(past_slots), 0
        for slot in work_slots:
            result.append(slot); wc += 1
            if wc < len(work_slots):
                btype = "long_break" if wc % long_after == 0 else "short_break"
                bdur  = long_brk    if wc % long_after == 0 else short_brk
                result.append({"type":btype,"task_id":None,"task_title":None,
                                "duration":bdur,"slot_index":len(result),"slot_of_task":None})
        for i, s in enumerate(result): s["slot_index"] = i
        return _recalc_slot_of_task(result)

    # ══════════════════════════════════════════════════════════════════════════
    # Reset / Apply / Summary
    # ══════════════════════════════════════════════════════════════════════════

    def _reset(self):
        mb = QMessageBox(self); mb.setStyleSheet(DARK)
        mb.setWindowTitle("Reset"); mb.setText("Reset to original order?")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if mb.exec_() == QMessageBox.Yes:
            self.schedule = _recalc_slot_of_task([copy.deepcopy(s) for s in self._original])
            self._populate()

    def _apply(self):
        new, skip_brk = [], False
        for s in self.schedule:
            if s.get("skipped"):              skip_brk = True;  continue
            if skip_brk and s["type"] != "work": skip_brk = False; continue
            skip_brk = False; new.append(s)
        for i, s in enumerate(new): s["slot_index"] = i

        if self.engine.state in ("running","paused"):
            self.engine.schedule = new
            if self.engine.current_index >= len(new):
                self.engine.current_index = len(new) - 1
        else:
            self.engine._pending_schedule = new

        sk = sum(1 for s in self.schedule if s.get("skipped") and s["type"]=="work")
        mb = QMessageBox(self); mb.setStyleSheet(DARK)
        mb.setWindowTitle("Applied")
        mb.setText("✅ Changes applied" + (f"\n🚫 {sk} slots skipped today" if sk else ""))
        mb.exec_(); self.accept()

    def _update_summary(self):
        work   = [s for s in self.schedule if s["type"]=="work" and not s.get("skipped")]
        short  = [s for s in self.schedule if s["type"]=="short_break"]
        lng    = [s for s in self.schedule if s["type"]=="long_break"]
        skip   = [s for s in self.schedule if s.get("skipped")]

        def fmt(m): h,mn=divmod(m,60); return f"{h}h {mn}m" if h else f"{mn}m"

        wm = sum(s["duration"] for s in work)
        bm = sum(s["duration"] for s in short) + sum(s["duration"] for s in lng)
        self.lbl_sum.setText(
            f"📊 {len(work)} work  ·  "
            f"<span style='color:{SHORT_BREAK_COLOR}'>☕ {len(short)} short</span>  ·  "
            f"<span style='color:{LONG_BREAK_COLOR}'>🌿 {len(lng)} long</span>  ·  "
            f"⏱ Work: {fmt(wm)}  ·  🕐 Total: {fmt(wm+bm)}"
            + (f"  ·  🚫 {len(skip)} skipped" if skip else "")
        )
        self.lbl_sum.setTextFormat(Qt.RichText)
