"""
slot_order_dialog.py
─────────────────────
Session slot order editor.

Features:
  • Drag & drop reordering (QListWidget internal move)
  • ▲ ▼ buttons as secondary option
  • 🚫 Skip task today / ↩ Restore
  • Preset ordering scenarios
  • Bug fix: duration swaps correctly with all other fields
"""

from __future__ import annotations
import copy
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QMessageBox, QListWidget,
    QListWidgetItem, QAbstractItemView, QWidget,
    QComboBox, QSizePolicy,
)
from PyQt5.QtCore import Qt, QSize, QRectF
from PyQt5.QtGui import QColor, QPainter, QPainterPath

SLOT_ICONS      = {"work": "🔥", "short_break": "☕", "long_break": "🌿"}
PRIORITY_COLORS = {1: "#a6e3a1", 2: "#89b4fa", 3: "#fab387", 4: "#f38ba8"}
PRIORITY_LABELS = {1: "Low", 2: "Medium", 3: "High", 4: "Urgent"}

DARK = """
    QDialog, QWidget { background:#1e1e2e; color:#cdd6f4; font-family:'Segoe UI'; }
    QScrollArea, QListWidget { background:#181825; border:none; }
    QLabel { background:transparent; color:#cdd6f4; }
    QLabel#title { font-size:15px; font-weight:bold; color:#cdd6f4; }
    QLabel#hint  { font-size:11px; color:#7f849c; }
    QLabel#summary { font-size:12px; color:#a6adc8;
                     background:#181825; border-radius:6px; padding:8px; }
    QComboBox {
        background:#313244; color:#cdd6f4;
        border:1px solid #45475a; border-radius:6px; padding:5px;
    }
    QComboBox::drop-down { border:none; }
    QComboBox QAbstractItemView {
        background:#313244; color:#cdd6f4;
        selection-background-color:#45475a;
    }
    QPushButton#btn_primary {
        background:#89b4fa; color:#1e1e2e; border:none;
        border-radius:8px; padding:8px 20px; font-weight:bold;
    }
    QPushButton#btn_primary:hover  { background:#b4d0fa; }
    QPushButton#btn_secondary {
        background:#313244; color:#cdd6f4; border:none;
        border-radius:8px; padding:8px 16px;
    }
    QPushButton#btn_secondary:hover { background:#45475a; }
    QPushButton#btn_move {
        background:#45475a; color:#cdd6f4; border:none;
        border-radius:6px; font-size:12px;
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

# ── Preset definitions ────────────────────────────────────────────────────────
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
    ("🎲 Shuffle (random variety)",   "shuffle"),
]


class SlotRowWidget(QWidget):
    """Rendered inside each QListWidgetItem."""

    def __init__(self, slot: dict, idx: int, current_idx: int, parent=None):
        super().__init__(parent)
        self.slot = slot
        self._build(slot, idx, current_idx)

    def _build(self, slot: dict, idx: int, current_idx: int):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(8)

        is_work    = slot["type"] == "work"
        is_done    = idx < current_idx
        is_current = idx == current_idx
        is_skipped = slot.get("skipped", False)

        # Row number
        num = QLabel(f"{idx+1}")
        num.setFixedWidth(22)
        num.setStyleSheet("color:#7f849c; font-size:11px; background:transparent;")
        num.setAlignment(Qt.AlignCenter)
        layout.addWidget(num)

        # Icon
        icon = QLabel(SLOT_ICONS.get(slot["type"], ""))
        icon.setFixedWidth(22)
        icon.setStyleSheet("background:transparent;")
        layout.addWidget(icon)

        # Info column
        info = QVBoxLayout(); info.setSpacing(1)

        if is_work:
            title_txt = slot.get("task_title") or "Task"
            prefix    = ("✅ " if is_done else "▶ " if is_current else "🚫 " if is_skipped else "")
            t_lbl     = QLabel(prefix + title_txt)
            color     = "#45475a" if is_done else PRIORITY_COLORS.get(slot.get("task_priority", 2), "#89b4fa")
            t_lbl.setStyleSheet(
                f"font-size:13px; font-weight:bold; color:{color}; background:transparent;"
                + ("text-decoration:line-through;" if is_done or is_skipped else "")
            )
            info.addWidget(t_lbl)

            pri      = slot.get("task_priority", 2)
            p_color  = PRIORITY_COLORS.get(pri, "#89b4fa")
            cat      = slot.get("task_category", "")
            part     = slot.get("slot_of_task", "")
            cat_str  = f"  ·  📁 {cat}" if cat else ""
            sub = QLabel(
                f"{slot['duration']}m  ·  part {part}  ·  "
                f"{PRIORITY_LABELS.get(pri, '')}{cat_str}"
            )
            sub.setStyleSheet(f"font-size:11px; color:{p_color}; background:transparent;")
            info.addWidget(sub)
        else:
            label = "Short break" if slot["type"] == "short_break" else "Long break"
            b_lbl = QLabel(f"{label}  ·  {slot['duration']}m")
            b_lbl.setStyleSheet("font-size:12px; color:#585b70; background:transparent;")
            info.addWidget(b_lbl)

        layout.addLayout(info)
        layout.addStretch()

        # Drag handle
        drag = QLabel("⠿")
        drag.setStyleSheet("color:#45475a; font-size:18px; background:transparent;")
        drag.setToolTip("Drag to reorder")
        layout.addWidget(drag)

    def sizeHint(self) -> QSize:
        return QSize(460, 62 if self.slot["type"] == "work" else 46)


class SlotOrderDialog(QDialog):
    """
    Visual slot order editor with drag-and-drop and preset scenarios.
    Only work slots are reorderable — break slots auto-follow.
    """

    def __init__(self, schedule: list, engine, parent=None):
        super().__init__(parent)
        self.engine        = engine
        self._original     = [copy.deepcopy(s) for s in schedule]
        self.schedule      = [copy.deepcopy(s) for s in schedule]
        self._current_idx  = getattr(engine, "current_index", -1)

        self.setWindowTitle("📋 Session Slot Order")
        self.setMinimumSize(560, 640)
        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        self.setStyleSheet(DARK)
        self._build_ui()
        self._populate_list()
        self._update_summary()

    # ══════════════════════════════════════════════════════════════════════════
    # UI
    # ══════════════════════════════════════════════════════════════════════════

    def _build_ui(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(20, 20, 20, 20)
        main.setSpacing(12)

        # Title + hint
        title = QLabel("View and reorder session slots")
        title.setObjectName("title"); title.setAlignment(Qt.AlignCenter)
        main.addWidget(title)

        hint = QLabel("Drag rows to reorder  ·  ▲▼ buttons  ·  🚫 skip a task today")
        hint.setObjectName("hint"); hint.setAlignment(Qt.AlignCenter)
        main.addWidget(hint)

        # Preset picker
        preset_row = QHBoxLayout()
        lbl_pre = QLabel("Quick preset:")
        lbl_pre.setStyleSheet("color:#a6adc8; font-size:12px; background:transparent;")
        preset_row.addWidget(lbl_pre)

        self.cmb_preset = QComboBox()
        for label, _ in PRESETS:
            self.cmb_preset.addItem(label)
        self.cmb_preset.currentIndexChanged.connect(self._apply_preset)
        preset_row.addWidget(self.cmb_preset, 1)
        main.addLayout(preset_row)

        # ── List widget (drag & drop enabled) ────────────────────────────────
        self.list_widget = QListWidget()
        self.list_widget.setDragDropMode(QAbstractItemView.InternalMove)
        self.list_widget.setDefaultDropAction(Qt.MoveAction)
        self.list_widget.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list_widget.setSpacing(2)
        self.list_widget.setStyleSheet("""
            QListWidget {
                background:#181825; border:1px solid #313244;
                border-radius:8px; outline:none;
            }
            QListWidget::item {
                background:#1e1e2e; border-radius:6px; margin:2px 4px;
            }
            QListWidget::item:selected {
                background:#252540; border:1px solid #89b4fa;
            }
            QListWidget::item:hover { background:#252535; }
        """)
        self.list_widget.model().rowsMoved.connect(self._on_rows_moved)
        main.addWidget(self.list_widget)

        # ── Per-item action buttons ───────────────────────────────────────────
        action_row = QHBoxLayout(); action_row.setSpacing(6)

        self.btn_up   = QPushButton("▲ Move Up")
        self.btn_dn   = QPushButton("▼ Move Down")
        self.btn_skip_tog = QPushButton("🚫 Skip Today")
        self.btn_up.setObjectName("btn_move")
        self.btn_dn.setObjectName("btn_move")
        self.btn_skip_tog.setObjectName("btn_skip")

        self.btn_up.clicked.connect(self._move_up)
        self.btn_dn.clicked.connect(self._move_down)
        self.btn_skip_tog.clicked.connect(self._toggle_skip)
        self.list_widget.currentRowChanged.connect(self._update_action_btns)

        action_row.addWidget(self.btn_up)
        action_row.addWidget(self.btn_dn)
        action_row.addStretch()
        action_row.addWidget(self.btn_skip_tog)
        main.addLayout(action_row)

        # ── Summary bar ───────────────────────────────────────────────────────
        self.lbl_summary = QLabel("")
        self.lbl_summary.setObjectName("summary")
        self.lbl_summary.setAlignment(Qt.AlignCenter)
        main.addWidget(self.lbl_summary)

        # ── Bottom buttons ────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("Cancel");        btn_cancel.setObjectName("btn_secondary"); btn_cancel.clicked.connect(self.reject)
        btn_reset  = QPushButton("🔄 Reset");      btn_reset.setObjectName("btn_secondary");  btn_reset.clicked.connect(self._reset)
        btn_apply  = QPushButton("✅ Apply");      btn_apply.setObjectName("btn_primary");    btn_apply.clicked.connect(self._apply_changes)
        btn_row.addWidget(btn_cancel); btn_row.addWidget(btn_reset)
        btn_row.addStretch(); btn_row.addWidget(btn_apply)
        main.addLayout(btn_row)

        self._update_action_btns(-1)

    # ══════════════════════════════════════════════════════════════════════════
    # List population
    # ══════════════════════════════════════════════════════════════════════════

    def _populate_list(self):
        self.list_widget.clear()
        for idx, slot in enumerate(self.schedule):
            widget = SlotRowWidget(slot, idx, self._current_idx)
            item   = QListWidgetItem()
            item.setSizeHint(widget.sizeHint())
            item.setData(Qt.UserRole, idx)   # original index stored
            # Non-work slots and past slots are not draggable/selectable
            is_editable = (slot["type"] == "work"
                           and idx >= self._current_idx
                           and not slot.get("skipped", False) is None)  # always True
            is_past = idx < self._current_idx
            if is_past or slot["type"] != "work":
                item.setFlags(Qt.ItemIsEnabled)   # no drag, no select
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, widget)

        self._update_summary()

    def _refresh_row(self, list_row: int):
        """Redraw a single row's widget after a change."""
        slot   = self.schedule[list_row]
        widget = SlotRowWidget(slot, list_row, self._current_idx)
        item   = self.list_widget.item(list_row)
        if item:
            item.setSizeHint(widget.sizeHint())
            self.list_widget.setItemWidget(item, widget)

    # ══════════════════════════════════════════════════════════════════════════
    # Drag & drop handler
    # ══════════════════════════════════════════════════════════════════════════

    def _on_rows_moved(self, parent, start, end, dest_parent, dest_row):
        """
        Called after QListWidget internal move.
        We only allow moving WORK slots that aren't past.
        Sync self.schedule and rebuild breaks around the moved slot.
        """
        # Reconstruct schedule from current list widget order
        new_schedule = []
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            w    = self.list_widget.itemWidget(item)
            if w:
                new_schedule.append(copy.deepcopy(w.slot))

        # Verify the drag was valid (only future work slots moved)
        if dest_row <= self._current_idx:
            # Revert
            self._populate_list()
            return

        # Rebuild breaks: extract work slots in new order, reinsert breaks
        self.schedule = self._rebuild_with_breaks(new_schedule)
        self._populate_list()
        self._update_summary()

    def _rebuild_with_breaks(self, raw: list) -> list:
        """
        After any reorder, reconstruct break positions.
        Rules:
        - Past slots and their breaks stay as-is
        - Future: extract work slots in order, reinsert breaks (short/long pattern)
        """
        cfg         = self.engine.db.get_config()
        short_brk   = cfg.get("short_break_minutes", 5)
        long_brk    = cfg.get("long_break_minutes",  20)
        long_after  = cfg.get("slots_before_long_break", 4)

        # Keep past slots intact
        past   = [s for s in raw if s.get("_orig_idx", 9999) < self._current_idx]
        # Hmm — _orig_idx not stored. Use positional approach instead.

        # Simpler: separate work vs break, keep past, rebuild future
        past_slots  = self.schedule[:self._current_idx] if self._current_idx > 0 else []
        future_work = [s for s in raw if s["type"] == "work"
                       and not any(p is s for p in past_slots)]

        result     = list(past_slots)
        work_count = 0

        for slot in future_work:
            result.append(slot)
            work_count += 1
            remaining_future = len(future_work) - work_count
            if remaining_future > 0:
                if work_count % long_after == 0:
                    result.append({"type":"long_break",  "task_id":None, "task_title":None,
                                   "duration":long_brk,  "slot_index":len(result), "slot_of_task":None})
                else:
                    result.append({"type":"short_break", "task_id":None, "task_title":None,
                                   "duration":short_brk, "slot_index":len(result), "slot_of_task":None})

        # Re-index
        for i, s in enumerate(result):
            s["slot_index"] = i

        return result

    # ══════════════════════════════════════════════════════════════════════════
    # ▲ ▼ buttons
    # ══════════════════════════════════════════════════════════════════════════

    def _move_up(self):
        row = self.list_widget.currentRow()
        if row <= max(self._current_idx, 0):
            return
        # Find previous work slot
        for prev in range(row - 1, -1, -1):
            if self.schedule[prev]["type"] == "work" and prev >= self._current_idx:
                self._swap_work_slots(row, prev)
                self.list_widget.setCurrentRow(prev)
                return

    def _move_down(self):
        row = self.list_widget.currentRow()
        if row < 0:
            return
        for nxt in range(row + 1, len(self.schedule)):
            if self.schedule[nxt]["type"] == "work":
                self._swap_work_slots(row, nxt)
                self.list_widget.setCurrentRow(nxt)
                return

    def _swap_work_slots(self, i: int, j: int):
        """Swap ALL fields of two work slots (including duration)."""
        # Complete deep swap — no keys excluded
        self.schedule[i], self.schedule[j] = (
            copy.deepcopy(self.schedule[j]),
            copy.deepcopy(self.schedule[i]),
        )
        # Restore slot_index to correct positions
        self.schedule[i]["slot_index"] = i
        self.schedule[j]["slot_index"] = j
        self._populate_list()
        self._update_summary()

    # ══════════════════════════════════════════════════════════════════════════
    # Skip toggle
    # ══════════════════════════════════════════════════════════════════════════

    def _toggle_skip(self):
        row = self.list_widget.currentRow()
        if row < 0 or self.schedule[row]["type"] != "work":
            return
        self.schedule[row]["skipped"] = not self.schedule[row].get("skipped", False)
        is_skipped = self.schedule[row]["skipped"]
        self.btn_skip_tog.setText("↩ Restore" if is_skipped else "🚫 Skip Today")
        self.btn_skip_tog.setObjectName("btn_restore" if is_skipped else "btn_skip")
        self.btn_skip_tog.setStyleSheet("")   # force Qt to re-apply objectName style
        self._refresh_row(row)
        self._update_summary()

    def _update_action_btns(self, row: int):
        slot      = self.schedule[row] if 0 <= row < len(self.schedule) else None
        is_work   = slot is not None and slot["type"] == "work"
        is_future = slot is not None and row >= self._current_idx

        self.btn_up.setEnabled(is_work and is_future and row > self._current_idx)
        self.btn_dn.setEnabled(is_work and is_future)
        self.btn_skip_tog.setEnabled(is_work and is_future)

        if is_work:
            is_skipped = slot.get("skipped", False)
            self.btn_skip_tog.setText("↩ Restore" if is_skipped else "🚫 Skip Today")
            self.btn_skip_tog.setObjectName("btn_restore" if is_skipped else "btn_skip")

    # ══════════════════════════════════════════════════════════════════════════
    # Preset scenarios
    # ══════════════════════════════════════════════════════════════════════════

    def _apply_preset(self, idx: int):
        if idx == 0:
            return   # placeholder
        _, key = PRESETS[idx]
        self.cmb_preset.setCurrentIndex(0)   # reset dropdown

        past_slots   = [s for s in self.schedule if s.get("slot_index", 0) < self._current_idx]
        future_work  = [s for s in self.schedule
                        if s["type"] == "work" and s.get("slot_index", 0) >= self._current_idx]

        if key == "default":
            self._reset(); return

        elif key == "consecutive":
            # Group same task together
            seen, ordered = [], []
            for s in future_work:
                if s["task_id"] not in seen:
                    seen.append(s["task_id"])
            for tid in seen:
                ordered += [s for s in future_work if s["task_id"] == tid]
            future_work = ordered

        elif key == "antifatigue":
            # Strategic interleave: max 2 consecutive per task
            future_work = self._interleave(future_work, max_consec=2)

        elif key == "dur_desc":
            future_work = sorted(future_work, key=lambda s: s["duration"], reverse=True)

        elif key == "dur_asc":
            future_work = sorted(future_work, key=lambda s: s["duration"])

        elif key == "deadline":
            future_work = sorted(future_work, key=lambda s: s.get("deadline","9999"))

        elif key == "priority_desc":
            future_work = sorted(future_work, key=lambda s: s.get("task_priority", 2), reverse=True)

        elif key == "priority_asc":
            future_work = sorted(future_work, key=lambda s: s.get("task_priority", 2))

        elif key == "shuffle":
            import random
            future_work = future_work[:]
            random.shuffle(future_work)

        self.schedule = self._rebuild_with_breaks(past_slots + future_work)
        self._populate_list()
        self._update_summary()

    @staticmethod
    def _interleave(work_slots: list, max_consec: int = 2) -> list:
        """Anti-fatigue: no more than max_consec same task in a row."""
        remaining = work_slots[:]
        result    = []
        last_id   = None
        consec    = 0

        while remaining:
            # Find eligible slot
            chosen = None
            for s in remaining:
                if s["task_id"] != last_id or consec < max_consec:
                    # Prefer same task if under limit, else switch
                    if chosen is None:
                        chosen = s
                    if s["task_id"] == last_id and consec < max_consec:
                        chosen = s; break
                    elif s["task_id"] != last_id and consec >= max_consec:
                        chosen = s; break

            if chosen is None:
                chosen = remaining[0]

            result.append(chosen)
            remaining.remove(chosen)
            consec = (consec + 1) if chosen["task_id"] == last_id else 1
            last_id = chosen["task_id"]

        return result

    # ══════════════════════════════════════════════════════════════════════════
    # Reset
    # ══════════════════════════════════════════════════════════════════════════

    def _reset(self):
        mb = QMessageBox(self); mb.setStyleSheet(DARK)
        mb.setWindowTitle("Reset"); mb.setText("Reset to original scheduler order?")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if mb.exec_() == QMessageBox.Yes:
            self.schedule = [copy.deepcopy(s) for s in self._original]
            self._populate_list()
            self._update_summary()

    # ══════════════════════════════════════════════════════════════════════════
    # Apply
    # ══════════════════════════════════════════════════════════════════════════

    def _apply_changes(self):
        # Remove skipped work slots and their following break
        new_schedule  = []
        skip_break    = False
        for slot in self.schedule:
            if slot.get("skipped"):
                skip_break = True; continue
            if skip_break and slot["type"] in ("short_break", "long_break"):
                skip_break = False; continue
            skip_break = False
            new_schedule.append(slot)

        for i, s in enumerate(new_schedule):
            s["slot_index"] = i

        if self.engine.state in ("running", "paused"):
            self.engine.schedule = new_schedule
            if self.engine.current_index >= len(new_schedule):
                self.engine.current_index = len(new_schedule) - 1
        else:
            self.engine._pending_schedule = new_schedule

        skipped = sum(1 for s in self.schedule if s.get("skipped") and s["type"] == "work")
        mb = QMessageBox(self); mb.setStyleSheet(DARK)
        mb.setWindowTitle("Applied")
        mb.setText("✅ Changes applied" + (f"\n🚫 {skipped} slots skipped today" if skipped else ""))
        mb.exec_()
        self.accept()

    # ══════════════════════════════════════════════════════════════════════════
    # Summary bar
    # ══════════════════════════════════════════════════════════════════════════

    def _update_summary(self):
        work   = [s for s in self.schedule if s["type"] == "work"   and not s.get("skipped")]
        breaks = [s for s in self.schedule if s["type"] in ("short_break","long_break")]
        skip   = [s for s in self.schedule if s.get("skipped")]

        wm = sum(s["duration"] for s in work)
        bm = sum(s["duration"] for s in breaks)
        tm = wm + bm

        def fmt(m):
            h, mn = divmod(m, 60); return f"{h}h {mn}m" if h else f"{mn}m"

        parts = [f"📊 {len(work)} work slots",
                 f"⏱ Work: {fmt(wm)}",
                 f"☕ Breaks: {fmt(bm)}",
                 f"🕐 Total: {fmt(tm)}"]
        if skip:
            parts.append(f"🚫 {len(skip)} skipped")
        self.lbl_summary.setText("   ·   ".join(parts))
