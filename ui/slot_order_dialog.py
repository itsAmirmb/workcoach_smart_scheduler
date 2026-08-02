"""
slot_order_dialog.py  v5
─────────────────────────
Changes v5:
  • Day navigation bar — browse any future work-day's slot sequence
  • Today uses live engine schedule (editable); future days show scheduler preview
  • Per-day overrides stored in _day_overrides dict — preserved while dialog is open
  • "Save Override" button persists custom order for a future day (stored on engine)
  • Only up/down buttons for reordering (drag & drop removed)
"""

from __future__ import annotations
import copy, random
from datetime import date, timedelta
from core.date_utils import fmt_day_header
from typing import Dict, List, Optional

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QMessageBox, QListWidget, QListWidgetItem,
    QAbstractItemView, QWidget, QComboBox, QDesktopWidget, QToolButton
)
from PyQt5.QtCore import Qt, QSize
from PyQt5.QtGui import QColor

from ui.planner_setup_dialog import PlannerSetupDialog
from core.theme import Theme
from ui.base_dialog import BaseDialog


def PRIORITY_COLORS() -> dict:
    return Theme.priority_colors()

PRIORITY_LABELS = {1: "Low", 2: "Medium", 3: "High", 4: "Urgent"}


def SHORT_BREAK_COLOR() -> str: return Theme.color("accent")
def LONG_BREAK_COLOR()  -> str: return Theme.color("green")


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
    counts: dict = {}
    for s in schedule:
        if s["type"] == "work" and s.get("task_id"):
            counts[s["task_id"]] = counts.get(s["task_id"], 0) + 1
    seen: dict = {}
    for s in schedule:
        if s["type"] == "work" and s.get("task_id"):
            tid = s["task_id"]
            seen[tid] = seen.get(tid, 0) + 1
            s["slot_of_task"] = f"{seen[tid]}/{counts[tid]}"
    return schedule


# ─────────────────────────────────────────────────────────────────────────────
# Row widget
# ─────────────────────────────────────────────────────────────────────────────

class SlotRowWidget(QWidget):
    """Single row in the slot list — colours set explicitly."""

    def __init__(self, slot: dict, idx: int, current_idx: int,
                 is_future_day: bool = False, parent=None):
        super().__init__(parent)
        self.slot = slot
        self._build(slot, idx, current_idx, is_future_day)

    def _build(self, slot: dict, idx: int, current_idx: int, is_future_day: bool):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        is_work    = slot["type"] == "work"
        is_done    = (not is_future_day) and (idx < current_idx)
        is_current = (not is_future_day) and (idx == current_idx)
        is_skipped = slot.get("skipped", False)
        slot_type  = slot["type"]

        # row number
        num = QLabel(f"{idx+1}")
        num.setFixedWidth(22)
        num.setAlignment(Qt.AlignCenter)
        num.setStyleSheet(f"color:{Theme.color('accent')};font-size:11px;background:transparent;")
        layout.addWidget(num)

        # icon
        icons = {"work": "🔥", "short_break": "☕", "long_break": "🌿"}
        icon  = QLabel(icons.get(slot_type, ""))
        icon.setFixedWidth(22)
        icon.setStyleSheet("background:transparent;")
        layout.addWidget(icon)

        # info column
        info = QVBoxLayout(); info.setSpacing(2)

        if is_work:
            pri   = slot.get("task_priority", 2)
            color = PRIORITY_COLORS().get(pri, Theme.color("accent"))

            prefix    = ("✅ " if is_done else "▶ " if is_current
                         else "🚫 " if is_skipped else "")
            title_txt = prefix + (slot.get("task_title") or "Task")
            t_lbl     = QLabel(title_txt)
            title_color = Theme.color("bg_surface1") if (is_done or is_skipped) else Theme.color("text")
            decoration  = "text-decoration:line-through;" if (is_done or is_skipped) else ""
            t_lbl.setStyleSheet(
                f"font-size:13px;font-weight:bold;color:{title_color};"
                f"background:transparent;{decoration}"
            )
            info.addWidget(t_lbl)

            part    = slot.get("slot_of_task", "")
            cat     = slot.get("task_category", "")
            cat_str = f"  ·  📁 {cat}" if cat else ""
            meta    = QLabel(
                f"{slot['duration']}m  ·  part {part}  ·  "
                f"{PRIORITY_LABELS.get(pri, '')}{cat_str}"
            )
            meta.setStyleSheet(f"font-size:11px;color:{color};background:transparent;")
            info.addWidget(meta)

        elif slot_type == "short_break":
            lbl = QLabel(f"Short Break  ·  {slot['duration']}m")
            lbl.setStyleSheet(
                f"font-size:12px;font-weight:bold;"
                f"color:{SHORT_BREAK_COLOR()};background:transparent;"
            )
            info.addWidget(lbl)

        else:  # long_break
            lbl = QLabel(f"Long Break  ·  {slot['duration']}m")
            lbl.setStyleSheet(
                f"font-size:12px;font-weight:bold;"
                f"color:{LONG_BREAK_COLOR()};background:transparent;"
            )
            info.addWidget(lbl)

        layout.addLayout(info)
        layout.addStretch()

    def sizeHint(self) -> QSize:
        return QSize(460, 54 if self.slot["type"] == "work" else 34)


# ─────────────────────────────────────────────────────────────────────────────
# Day Navigation Bar widget
# ─────────────────────────────────────────────────────────────────────────────

class DayNavBar(QWidget):
    """Prev ◀  |  [date label]  |  ▶ Next   — minimal, theme-aware."""

    def __init__(self, current_date: date, work_days: List[date], db=None, parent=None):
        super().__init__(parent)
        self._work_days = work_days
        self._current   = current_date
        self._db        = db
        self._build()

    def _build(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.btn_prev = QToolButton()
        self.btn_prev.setText("◀")
        self.btn_prev.setToolTip("Previous work day")
        self.btn_prev.setFixedSize(32, 28)
        self.btn_prev.setCursor(Qt.PointingHandCursor)
        self.btn_prev.setStyleSheet(self._btn_style())

        self.lbl_date = QLabel()
        self.lbl_date.setAlignment(Qt.AlignCenter)
        self.lbl_date.setMinimumWidth(220)
        self._refresh_label()

        self.btn_next = QToolButton()
        self.btn_next.setText("▶")
        self.btn_next.setToolTip("Next work day")
        self.btn_next.setFixedSize(32, 28)
        self.btn_next.setCursor(Qt.PointingHandCursor)
        self.btn_next.setStyleSheet(self._btn_style())

        layout.addStretch()
        layout.addWidget(self.btn_prev)
        layout.addWidget(self.lbl_date)
        layout.addWidget(self.btn_next)
        layout.addStretch()

        self._update_nav_state()

    def _btn_style(self) -> str:
        return (
            f"QToolButton{{"
            f"background:{Theme.color('bg_surface0')};"
            f"color:{Theme.color('text')};"
            f"border:1px solid {Theme.color('border')};"
            f"border-radius:5px;font-size:13px;}}"
            f"QToolButton:hover{{background:{Theme.color('bg_card_alt')};}}"
            f"QToolButton:disabled{{color:{Theme.color('text_muted')};opacity:0.4;}}"
        )

    def _refresh_label(self):
        today = date.today()
        day_str = fmt_day_header(self._db, self._current)
        if self._current == today:
            label = f"📅  Today — {day_str}"
            color = Theme.color("accent")
        else:
            days_ahead = (self._current - today).days
            label = f"📅  {day_str}  (+{days_ahead}d)"
            color = Theme.color("text")
        self.lbl_date.setText(label)
        self.lbl_date.setStyleSheet(
            f"font-size:13px;font-weight:bold;color:{color};"
            f"background:transparent;"
        )

    def _update_nav_state(self):
        idx = self._work_days.index(self._current) if self._current in self._work_days else -1
        self.btn_prev.setEnabled(idx > 0)
        self.btn_next.setEnabled(0 <= idx < len(self._work_days) - 1)

    @property
    def current_date(self) -> date:
        return self._current

    def go_prev(self):
        idx = self._work_days.index(self._current)
        if idx > 0:
            self._current = self._work_days[idx - 1]
            self._refresh_label()
            self._update_nav_state()

    def go_next(self):
        idx = self._work_days.index(self._current)
        if idx < len(self._work_days) - 1:
            self._current = self._work_days[idx + 1]
            self._refresh_label()
            self._update_nav_state()


# ─────────────────────────────────────────────────────────────────────────────
# Main dialog
# ─────────────────────────────────────────────────────────────────────────────

class SlotOrderDialog(BaseDialog):
    """
    Slot Order dialog with multi-day navigation.

    • Today  → editable live schedule from the engine.
    • Future → editable preview from SmartScheduler.build_slots_for_date().
               Changes are stored in self._day_overrides[date] and can be
               applied to the engine via "Save Override".

    engine must expose:
        engine.current_index   int
        engine.state           str  ("idle"|"running"|"paused"|"finished")
        engine.schedule        list
        engine._pending_schedule  list | None
        engine.db              DatabaseManager
        engine.scheduler       SmartScheduler
    """

    def __init__(self, schedule: list, engine, parent=None):
        super().__init__(parent, title="Session Slot Order", icon="📋")
        self.engine    = engine
        self._original = [copy.deepcopy(s) for s in schedule]

        # today's schedule
        self._today_schedule = _recalc_slot_of_task([copy.deepcopy(s) for s in schedule])
        self._cur            = getattr(engine, "current_index", -1)

        # future-day overrides: date → list[slot]
        self._day_overrides: Dict[date, List[dict]] = {}

        # build navigable work days (today + next 14 work days)
        scheduler  = getattr(engine, "scheduler", None)
        today      = date.today()
        if scheduler is not None:
            self._work_days = scheduler.get_navigable_work_days(today, window=14)
        else:
            # fallback: Mon–Fri for 14 days
            self._work_days = [
                today + timedelta(days=i)
                for i in range(15)
                if (today + timedelta(days=i)).weekday() < 5
            ]
        # make sure today is included
        if today not in self._work_days:
            self._work_days = sorted([today] + self._work_days)

        self._active_date = today
        # cache: date → schedule list (lazy loaded)
        self._schedule_cache: Dict[date, List[dict]] = {today: self._today_schedule}

        self.setMinimumSize(600, 640)
        screen_geom = QDesktopWidget().availableGeometry()
        self.resize(600, min(screen_geom.height() - 100, 760))
        self.setStyleSheet(Theme.get("slot_order"))
        self._build_ui()
        self._load_day(today, animate=False)
        self._apply_anti_fatigue()

    # ══════════════════════════════════════════════════════════════════════════
    # Helpers — schedule for a given date
    # ══════════════════════════════════════════════════════════════════════════

    def _is_today(self) -> bool:
        return self._active_date == date.today()

    def _get_schedule_for(self, d: date) -> List[dict]:
        """
        Return (and cache) the slot list for date *d*.
        Uses overrides if the user already edited that day.
        """
        if d in self._day_overrides:
            return self._day_overrides[d]
        if d in self._schedule_cache:
            return self._schedule_cache[d]

        # build from scheduler
        scheduler = getattr(self.engine, "scheduler", None)
        if scheduler is not None:
            raw = scheduler.build_slots_for_date(d)
        else:
            raw = []

        slots = _recalc_slot_of_task([copy.deepcopy(s) for s in raw])
        self._schedule_cache[d] = slots
        return slots

    def _active_schedule(self) -> List[dict]:
        return self._get_schedule_for(self._active_date)

    def _set_active_schedule(self, slots: List[dict]):
        """Persist the edited schedule for the active date."""
        if self._is_today():
            self._today_schedule = slots
            self._schedule_cache[self._active_date] = slots
        else:
            self._day_overrides[self._active_date] = slots
            self._schedule_cache[self._active_date] = slots

    # ══════════════════════════════════════════════════════════════════════════
    # UI construction
    # ══════════════════════════════════════════════════════════════════════════

    def _build_ui(self):
        main = self.content_layout
        main.setContentsMargins(20, 16, 20, 20)
        main.setSpacing(10)

        # ── Title ─────────────────────────────────────────────────────────────
        lbl_title = QLabel("View and reorder session slots")
        lbl_title.setObjectName("title")
        lbl_title.setAlignment(Qt.AlignCenter)
        main.addWidget(lbl_title)

        # ── Day navigation bar ────────────────────────────────────────────────
        self.nav_bar = DayNavBar(self._active_date, self._work_days, db=self.engine.db)
        self.nav_bar.btn_prev.clicked.connect(self._nav_prev)
        self.nav_bar.btn_next.clicked.connect(self._nav_next)
        main.addWidget(self.nav_bar)

        # ── Mode badge (Today / Future preview) ───────────────────────────────
        self.lbl_mode = QLabel("")
        self.lbl_mode.setAlignment(Qt.AlignCenter)
        self.lbl_mode.setStyleSheet("font-size:11px;background:transparent;")
        main.addWidget(self.lbl_mode)

        # ── Legend + hint ─────────────────────────────────────────────────────
        lbl_hint = QLabel(
            "🔥 Work  ·  "
            f"<span style='color:{SHORT_BREAK_COLOR()}'>☕ Short break</span>  ·  "
            f"<span style='color:{LONG_BREAK_COLOR()}'>🌿 Long break</span>  ·  "
            "Use ▲▼ buttons to reorder"
        )
        lbl_hint.setObjectName("hint")
        lbl_hint.setAlignment(Qt.AlignCenter)
        lbl_hint.setTextFormat(Qt.RichText)
        main.addWidget(lbl_hint)

        # ── Preset picker + preferences button ────────────────────────────────
        row_pre = QHBoxLayout()
        lbl_pre = QLabel("Quick preset:")
        lbl_pre.setStyleSheet(
            f"color:{Theme.color('text_sub')};font-size:12px;background:transparent;"
        )
        row_pre.addWidget(lbl_pre)
        self.cmb = QComboBox()
        for label, _ in PRESETS:
            self.cmb.addItem(label)
        self.cmb.currentIndexChanged.connect(self._apply_preset)
        row_pre.addWidget(self.cmb, 1)

        self.btn_pref = QPushButton("⚙️")
        self.btn_pref.setObjectName("btn_secondary")
        self.btn_pref.setFixedWidth(100)
        self.btn_pref.clicked.connect(self._open_preferences)
        row_pre.addWidget(self.btn_pref)
        main.addLayout(row_pre)

        # ── Slot list ─────────────────────────────────────────────────────────
        self.lw = QListWidget()
        self.lw.setDragDropMode(QAbstractItemView.NoDragDrop)
        self.lw.setSelectionMode(QAbstractItemView.SingleSelection)
        self.lw.setSpacing(2)
        self.lw.setStyleSheet(f"""
            QListWidget{{
                background:{Theme.color('bg_mantle')};
                border:1px solid {Theme.color('border')};
                border-radius:8px;outline:none;
            }}
            QListWidget::item{{
                background:{Theme.color('bg_base')};
                border-radius:6px;margin:2px 4px;min-height:32px;
            }}
            QListWidget::item:selected{{
                background:{Theme.color('bg_card_alt')};
                border:1px solid {Theme.color('accent')};
            }}
            QListWidget::item:hover{{background:{Theme.color('bg_row_hover')};}}
        """)
        self.lw.currentRowChanged.connect(self._update_btns)
        main.addWidget(self.lw)

        # ── Action buttons ────────────────────────────────────────────────────
        act = QHBoxLayout(); act.setSpacing(6)
        self.btn_up = QPushButton("▲ Up")
        self.btn_up.setObjectName("btn_move")
        self.btn_up.clicked.connect(self._move_up)

        self.btn_dn = QPushButton("▼ Down")
        self.btn_dn.setObjectName("btn_move")
        self.btn_dn.clicked.connect(self._move_down)

        self.btn_sk = QPushButton("🚫 Skip")
        self.btn_sk.setObjectName("btn_skip")
        self.btn_sk.clicked.connect(self._toggle_skip)

        act.addWidget(self.btn_up)
        act.addWidget(self.btn_dn)
        act.addStretch()
        act.addWidget(self.btn_sk)
        main.addLayout(act)

        # ── Summary ───────────────────────────────────────────────────────────
        self.lbl_sum = QLabel("")
        self.lbl_sum.setObjectName("summary")
        self.lbl_sum.setAlignment(Qt.AlignCenter)
        self.lbl_sum.setStyleSheet("font-size:11px; background:transparent;")
        main.addWidget(self.lbl_sum)

        # ── Bottom buttons ────────────────────────────────────────────────────
        bot = QHBoxLayout()
        btn_cancel    = QPushButton("Cancel")
        btn_cancel.setObjectName("btn_secondary")
        btn_cancel.clicked.connect(self.reject)

        btn_reset = QPushButton("🔄 Reset")
        btn_reset.setObjectName("btn_secondary")
        btn_reset.clicked.connect(self._reset)

        btn_anti = QPushButton("😎 Anti-fatigue")
        btn_anti.setObjectName("btn_secondary")
        btn_anti.clicked.connect(self._apply_anti_fatigue)

        self.btn_save_override = QPushButton("💾 Save Override")
        self.btn_save_override.setObjectName("btn_secondary")
        self.btn_save_override.setToolTip(
            "Save the current order for this future day.\n"
            "The engine will use it when that day starts."
        )
        self.btn_save_override.clicked.connect(self._save_override)

        btn_apply = QPushButton("✅ Apply")
        btn_apply.setObjectName("btn_primary")
        btn_apply.clicked.connect(self._apply)

        bot.addWidget(btn_cancel)
        bot.addWidget(btn_reset)
        bot.addWidget(btn_anti)
        # bot.addWidget(self.btn_save_override)
        bot.addStretch()
        bot.addWidget(btn_apply)
        main.addLayout(bot)

        self._update_btns(-1)

    # ══════════════════════════════════════════════════════════════════════════
    # Day navigation
    # ══════════════════════════════════════════════════════════════════════════

    def _load_day(self, d: date, animate: bool = True):
        """Switch the UI to show *d*'s schedule."""
        self._active_date = d
        schedule = self._get_schedule_for(d)
        self._populate(schedule)
        # self._refresh_mode_badge()

    def _nav_prev(self):
        self.nav_bar.go_prev()
        self._load_day(self.nav_bar.current_date)

    def _nav_next(self):
        self.nav_bar.go_next()
        self._load_day(self.nav_bar.current_date)

    # def _refresh_mode_badge(self):
    #     if self._is_today():
    #         has_override = False  # today never has "override" — it's the live session
    #         text  = "🟢 Live session — changes apply immediately on ✅ Apply"
    #         color = Theme.color("green")
    #     else:
    #         has_override = self._active_date in self._day_overrides
    #         if has_override:
    #             text  = "✏️ Custom order saved for this day"
    #             color = Theme.color("accent")
    #         else:
    #             text  = "👁 Preview — use 💾 Save Override to persist changes"
    #             color = Theme.color("text_sub")

    #     self.lbl_mode.setText(text)
    #     self.lbl_mode.setStyleSheet(
    #         f"font-size:11px;color:{color};background:transparent;"
    #     )
    #     # Show Save Override only for future days
    #     self.btn_save_override.setVisible(not self._is_today())

    # ══════════════════════════════════════════════════════════════════════════
    # List rendering
    # ══════════════════════════════════════════════════════════════════════════

    def _populate(self, schedule: Optional[List[dict]] = None):
        if schedule is None:
            schedule = self._active_schedule()
        self.lw.clear()
        is_future = not self._is_today()
        cur = self._cur if not is_future else -1

        for idx, slot in enumerate(schedule):
            w    = SlotRowWidget(slot, idx, cur, is_future_day=is_future)
            item = QListWidgetItem()
            item.setSizeHint(w.sizeHint())
            # past slots + breaks are not selectable on today
            if (not is_future) and (idx < cur or slot["type"] != "work"):
                item.setFlags(Qt.ItemIsEnabled)
            elif is_future and slot["type"] != "work":
                item.setFlags(Qt.ItemIsEnabled)
            self.lw.addItem(item)
            self.lw.setItemWidget(item, w)

        self._update_summary()

    def _refresh_row(self, row: int):
        schedule = self._active_schedule()
        item = self.lw.item(row)
        if item:
            is_future = not self._is_today()
            cur = self._cur if not is_future else -1
            w = SlotRowWidget(schedule[row], row, cur, is_future_day=is_future)
            item.setSizeHint(w.sizeHint())
            self.lw.setItemWidget(item, w)

    def _apply_anti_fatigue(self):
        schedule = self._active_schedule()
        is_future = not self._is_today()
        cur = self._cur if not is_future else 0
        past = [s for s in schedule if s.get("slot_index", 0) < cur]
        fw   = [s for s in schedule
                if s["type"] == "work" and s.get("slot_index", 0) >= cur]
        fw = self._interleave(fw, 2)
        new_schedule = self._rebuild(past + fw)
        self._set_active_schedule(new_schedule)
        self._populate(new_schedule)

    def _open_preferences(self):
        dlg = PlannerSetupDialog(self.engine.db, parent=self)
        if dlg.exec_():
            if self.engine.state in ("idle", "finished"):
                new_schedule = self.engine.scheduler.build_schedule()
                if new_schedule:
                    s = _recalc_slot_of_task([copy.deepcopy(x) for x in new_schedule])
                    self._today_schedule = s
                    self._schedule_cache[date.today()] = s
                    if self._is_today():
                        self._populate(s)
                    QMessageBox.information(
                        self, "Refreshed",
                        "Slot order updated with new work preferences."
                    )
                else:
                    QMessageBox.warning(self, "No tasks", "No pending tasks to schedule.")
            else:
                QMessageBox.information(
                    self, "Session Active",
                    "Preferences saved. New schedule will apply next session.\n"
                    "Close and reopen this dialog to see changes."
                )

    # ══════════════════════════════════════════════════════════════════════════
    # ▲ ▼ reorder
    # ══════════════════════════════════════════════════════════════════════════

    def _effective_cur(self) -> int:
        return self._cur if self._is_today() else 0

    def _move_up(self):
        schedule = self._active_schedule()
        row = self.lw.currentRow()
        cur = self._effective_cur()
        if row <= max(cur, 0):
            return
        for prev in range(row - 1, -1, -1):
            if schedule[prev]["type"] == "work" and prev >= cur:
                self._do_swap(row, prev)
                self.lw.setCurrentRow(prev)
                return

    def _move_down(self):
        schedule = self._active_schedule()
        row = self.lw.currentRow()
        if row < 0:
            return
        for nxt in range(row + 1, len(schedule)):
            if schedule[nxt]["type"] == "work":
                self._do_swap(row, nxt)
                self.lw.setCurrentRow(nxt)
                return

    def _do_swap(self, i: int, j: int):
        schedule = self._active_schedule()
        schedule[i], schedule[j] = (
            copy.deepcopy(schedule[j]),
            copy.deepcopy(schedule[i]),
        )
        schedule[i]["slot_index"] = i
        schedule[j]["slot_index"] = j
        _recalc_slot_of_task(schedule)
        self._set_active_schedule(schedule)
        self._populate(schedule)

    # ══════════════════════════════════════════════════════════════════════════
    # Skip toggle
    # ══════════════════════════════════════════════════════════════════════════

    def _toggle_skip(self):
        schedule = self._active_schedule()
        row = self.lw.currentRow()
        if row < 0 or schedule[row]["type"] != "work":
            return
        schedule[row]["skipped"] = not schedule[row].get("skipped", False)
        skipped = schedule[row]["skipped"]
        self.btn_sk.setText("↩ Restore" if skipped else "🚫 Skip")
        self.btn_sk.setObjectName("btn_restore" if skipped else "btn_skip")
        self.btn_sk.style().unpolish(self.btn_sk)
        self.btn_sk.style().polish(self.btn_sk)
        self._set_active_schedule(schedule)
        self._refresh_row(row)
        self._update_summary()

    def _update_btns(self, row: int):
        schedule = self._active_schedule()
        slot     = schedule[row] if 0 <= row < len(schedule) else None
        is_work  = slot is not None and slot["type"] == "work"
        cur      = self._effective_cur()
        is_fut   = slot is not None and row >= cur
        self.btn_up.setEnabled(is_work and is_fut and row > max(cur, 0))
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
        if idx == 0:
            return
        _, key = PRESETS[idx]
        self.cmb.setCurrentIndex(0)
        if key == "default":
            self._reset()
            return

        schedule  = self._active_schedule()
        is_future = not self._is_today()
        cur       = self._cur if not is_future else 0
        past = [s for s in schedule if s.get("slot_index", 0) < cur]
        fw   = [s for s in schedule
                if s["type"] == "work" and s.get("slot_index", 0) >= cur]

        if   key == "consecutive":   fw = self._sort_consecutive(fw)
        elif key == "antifatigue":   fw = self._interleave(fw, 2)
        elif key == "dur_desc":      fw = sorted(fw, key=lambda s: s["duration"], reverse=True)
        elif key == "dur_asc":       fw = sorted(fw, key=lambda s: s["duration"])
        elif key == "deadline":      fw = sorted(fw, key=lambda s: s.get("deadline", "9999"))
        elif key == "priority_desc": fw = sorted(fw, key=lambda s: s.get("task_priority", 2), reverse=True)
        elif key == "priority_asc":  fw = sorted(fw, key=lambda s: s.get("task_priority", 2))
        elif key == "shuffle":       random.shuffle(fw)

        new_schedule = self._rebuild(past + fw)
        self._set_active_schedule(new_schedule)
        self._populate(new_schedule)

    @staticmethod
    def _sort_consecutive(work: list) -> list:
        seen, out = [], []
        for s in work:
            if s["task_id"] not in seen:
                seen.append(s["task_id"])
        for tid in seen:
            out += [s for s in work if s["task_id"] == tid]
        return out

    @staticmethod
    def _interleave(work: list, max_c: int = 2) -> list:
        rem, result, last, consec = work[:], [], None, 0
        while rem:
            chosen = None
            for s in rem:
                if chosen is None:
                    chosen = s
                if s["task_id"] == last and consec < max_c:
                    chosen = s; break
                if s["task_id"] != last and consec >= max_c:
                    chosen = s; break
            if chosen is None:
                chosen = rem[0]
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

        is_future  = not self._is_today()
        cur        = self._cur if not is_future else 0
        past_slots = [s for s in combined if s["type"] != "work" or s.get("slot_index", 0) < cur]
        work_slots = [s for s in combined if s["type"] == "work" and s.get("slot_index", 0) >= cur]

        result, wc = list(past_slots), 0
        for slot in work_slots:
            result.append(slot); wc += 1
            if wc < len(work_slots):
                btype = "long_break" if wc % long_after == 0 else "short_break"
                bdur  = long_brk    if wc % long_after == 0 else short_brk
                result.append({
                    "type": btype, "task_id": None, "task_title": None,
                    "duration": bdur, "slot_index": len(result), "slot_of_task": None
                })
        for i, s in enumerate(result):
            s["slot_index"] = i
        return _recalc_slot_of_task(result)

    # ══════════════════════════════════════════════════════════════════════════
    # Reset / Save Override / Apply / Summary
    # ══════════════════════════════════════════════════════════════════════════

    def _reset(self):
        mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Reset"); mb.setText("Reset to original order?")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if mb.exec_() != QMessageBox.Yes:
            return

        if self._is_today():
            s = _recalc_slot_of_task([copy.deepcopy(x) for x in self._original])
            self._today_schedule = s
            self._schedule_cache[date.today()] = s
            self._populate(s)
        else:
            # Clear override → re-fetch from scheduler
            self._day_overrides.pop(self._active_date, None)
            self._schedule_cache.pop(self._active_date, None)
            self._load_day(self._active_date)

    def _save_override(self):
        """Persist the edited future-day schedule onto the engine."""
        if self._is_today():
            return  # shouldn't be callable, but guard anyway

        schedule = self._active_schedule()
        # Store on engine so it can be retrieved when that day's session starts.
        # Convention: engine._day_overrides is a dict[str, list] keyed by ISO date.
        overrides = getattr(self.engine, "_day_overrides", {})
        overrides[self._active_date.isoformat()] = [copy.deepcopy(s) for s in schedule]
        self.engine._day_overrides = overrides
        self._day_overrides[self._active_date] = schedule  # local record
        # self._refresh_mode_badge()

        mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Saved")
        mb.setText(
            f"✅ Custom slot order saved for "
            f"{self._active_date.strftime('%A, %b %d')}.\n"
            "The engine will use it when that day's session starts."
        )
        mb.exec_()

    def _apply(self):
        """Apply changes to TODAY's engine schedule."""
        if not self._is_today():
            # On a future-day view, Apply saves the override and closes
            self._save_override()
            self.accept()
            return

        schedule = self._active_schedule()
        new, skip_brk = [], False
        for s in schedule:
            if s.get("skipped"):
                skip_brk = True; continue
            if skip_brk and s["type"] != "work":
                skip_brk = False; continue
            skip_brk = False; new.append(s)
        for i, s in enumerate(new):
            s["slot_index"] = i

        if self.engine.state in ("running", "paused"):
            self.engine.schedule = new
            if self.engine.current_index >= len(new):
                self.engine.current_index = len(new) - 1
        else:
            self.engine._pending_schedule = new

        sk = sum(1 for s in schedule if s.get("skipped") and s["type"] == "work")
        mb = QMessageBox(self); mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Applied")
        mb.setText("✅ Changes applied" + (f"\n🚫 {sk} slots skipped today" if sk else ""))
        mb.exec_()
        self.accept()

    def _update_summary(self):
        schedule = self._active_schedule()
        work  = [s for s in schedule if s["type"] == "work" and not s.get("skipped")]
        short = [s for s in schedule if s["type"] == "short_break"]
        lng   = [s for s in schedule if s["type"] == "long_break"]
        skip  = [s for s in schedule if s.get("skipped")]

        def fmt(m):
            h, mn = divmod(m, 60)
            return f"{h}h {mn}m" if h else f"{mn}m"

        wm = sum(s["duration"] for s in work)
        bm = (sum(s["duration"] for s in short) + sum(s["duration"] for s in lng))
        self.lbl_sum.setText(
            f"📊 {len(work)} work  ·  "
            f"<span style='color:{SHORT_BREAK_COLOR()}'>☕ {len(short)} short</span>  ·  "
            f"<span style='color:{LONG_BREAK_COLOR()}'>🌿 {len(lng)} long</span>  ·  "
            f"⏱ Work: {fmt(wm)}  ·  🕐 Total: {fmt(wm + bm)}"
            + (f"  ·  🚫 {len(skip)} skipped" if skip else "")
        )
        self.lbl_sum.setTextFormat(Qt.RichText)
