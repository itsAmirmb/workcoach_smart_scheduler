"""
widget.py
─────────
Desktop widget — always on top, draggable
Thread-safe via _Bridge (pyqtSignal)
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QProgressBar, QMessageBox,
)
from PyQt5.QtCore import Qt, QTimer, QPoint, pyqtSignal, QObject, QRectF
from PyQt5.QtGui import QColor, QPainter, QPainterPath
from core.db_manager import DatabaseManager
from core.timer_engine import TimerEngine
from ui.mini_widget import MiniWidget
from core.reward_player import RewardPlayer
from core.theme import Theme

# def _play_system_sound(name: str):
#     """Module-level — safe to call from any thread."""
#     try:
#         import winsound
#         mapping = {
#             "default":     winsound.MB_OK,
#             "asterisk":    winsound.MB_ICONASTERISK,
#             "exclamation": winsound.MB_ICONEXCLAMATION,
#             "question":    winsound.MB_ICONQUESTION,
#             "critical":    winsound.MB_ICONHAND,
#         }
#         winsound.MessageBeep(mapping.get(name, winsound.MB_ICONEXCLAMATION))
#     except Exception:
#         pass


class _Bridge(QObject):
    session_ended  = pyqtSignal()
    state_changed  = pyqtSignal(str)
    slot_completed = pyqtSignal()
    break_ended    = pyqtSignal(str)


PRIORITY_LABELS = {1:"Low", 2:"Medium", 3:"High", 4:"Urgent"}

def PRIORITY_COLORS() -> dict: return Theme.priority_colors()

def DARK_MSG() -> str: return Theme.get("msg")



class DesktopWidget(QWidget):

    def __init__(self, db: DatabaseManager, engine: TimerEngine, panel_callback, ws_callback=None, wm=None):
        super().__init__()
        self.db             = db
        self.engine         = engine
        self.panel_callback = panel_callback
        self.ws_callback    = ws_callback
        self.wm             = wm
        self._drag_pos      = QPoint()

        # ── 1. SoundManager (must be first — methods use it) ─────────────────
        from core.sound_manager import SoundManager
        self._snd = SoundManager(db)

        self._reward = RewardPlayer()

        self._pending_reward: str | None = None


        # ── 2. Alarm fields ───────────────────────────────────────────────────
        self._alarm_timer  = QTimer()
        self._alarm_timer.timeout.connect(self._alarm_tick)
        self._alarm_secs   = 0
        self._alarm_active = False

        # ── 3. Thread-safe bridge ─────────────────────────────────────────────
        self._bridge = _Bridge()
        self._bridge.session_ended.connect(self._show_review)
        self._bridge.state_changed.connect(self._apply_state)
        self._bridge.slot_completed.connect(self._play_sound)
        self._bridge.break_ended.connect(self._on_break_ended)

        # ── 4. Engine callbacks ───────────────────────────────────────────────
        self.engine.on_tick          = lambda e, t, s: None
        self.engine.on_slot_complete = lambda c, n: self._bridge.slot_completed.emit()
        self.engine.on_session_end   = lambda:       self._bridge.session_ended.emit()
        self.engine.on_state_change  = lambda s:     self._bridge.state_changed.emit(s)
        self.engine.on_break_ended   = lambda bt:    self._bridge.break_ended.emit(bt)

        # ── 5. UI ─────────────────────────────────────────────────────────────
        self._setup_window()
        self._setup_ui()
        self._apply_style()
        self._load_position()

        # ── 6. Refresh timer ──────────────────────────────────────────────────
        self._ui_timer = QTimer()
        self._ui_timer.timeout.connect(self._refresh_ui)
        self._ui_timer.start(500)
        self._refresh_ui()
        self._mini = MiniWidget(self)
        # موقعیت ذخیره‌شده رو بار کن
        mini_pos = self.db.get_config().get("mini_widget_position", None)
        if mini_pos:
            self._mini.move(mini_pos[0], mini_pos[1])


    def _setup_window(self):
        cfg        = self.db.get_config()
        always_top = cfg.get("widget_always_on_top", True)

        flags = Qt.FramelessWindowHint | Qt.Tool
        if always_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)

        # Always keep TranslucentBackground — controls rounded corners
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        scale = cfg.get("ui_scale", 1.0)
        self.setWindowOpacity(cfg.get("widget_opacity", 0.92))
        self.setFixedWidth(int(300 * scale))

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self.lbl_app = QLabel("⚡ WorkCoach")
        self.lbl_app.setObjectName("lbl_app")
        header.addWidget(self.lbl_app)
        header.addStretch()

        self.btn_order = QPushButton("📋")
        self.btn_order.setFixedSize(28,28); self.btn_order.setObjectName("btn_icon")
        self.btn_order.setToolTip("Slot order"); self.btn_order.clicked.connect(self._open_slot_order)
        header.addWidget(self.btn_order)

        # Workspace bar
        if self.wm:
            from ui.workspace_switcher import WorkspaceBar
            self.ws_bar = WorkspaceBar(self.wm, parent=self)
            self.ws_bar.switch_requested.connect(lambda: self.ws_callback() if self.ws_callback else None)
            header.addWidget(self.ws_bar)
        else:
            self.ws_bar = None

        self.btn_panel = QPushButton("☰")
        self.btn_panel.setFixedSize(28,28); self.btn_panel.setObjectName("btn_icon")
        self.btn_panel.setToolTip("Management panel"); self.btn_panel.clicked.connect(self.panel_callback)
        header.addWidget(self.btn_panel)


        self.btn_mini = QPushButton("⊟")
        self.btn_mini.setFixedSize(28, 28)
        self.btn_mini.setObjectName("btn_icon")
        self.btn_mini.setToolTip("Mini mode")
        self.btn_mini.clicked.connect(self._go_mini)
        header.addWidget(self.btn_mini)


        self.btn_exit = QPushButton("✕")
        self.btn_exit.setFixedSize(28,28); self.btn_exit.setObjectName("btn_exit")
        self.btn_exit.setToolTip("Hide to tray"); self.btn_exit.clicked.connect(self.hide)
        header.addWidget(self.btn_exit)
        layout.addLayout(header)

        self.lbl_slot_type = QLabel("Ready?")
        self.lbl_slot_type.setObjectName("lbl_slot_type"); self.lbl_slot_type.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_slot_type)

        self.lbl_task = QLabel("Press Start to begin ↓")
        self.lbl_task.setObjectName("lbl_task"); self.lbl_task.setAlignment(Qt.AlignCenter)
        self.lbl_task.setWordWrap(True)
        layout.addWidget(self.lbl_task)

        self.lbl_priority = QLabel("")
        self.lbl_priority.setObjectName("lbl_priority"); self.lbl_priority.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_priority)

        self.lbl_timer = QLabel("--:--")
        self.lbl_timer.setObjectName("lbl_timer"); self.lbl_timer.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_timer)

        self.slot_progress = QProgressBar()
        self.slot_progress.setObjectName("slot_progress"); self.slot_progress.setRange(0,100)
        self.slot_progress.setValue(0); self.slot_progress.setTextVisible(False)
        self.slot_progress.setFixedHeight(6)
        layout.addWidget(self.slot_progress)

        row_info = QHBoxLayout()
        self.lbl_session_info = QLabel("0 / 0 slots"); self.lbl_session_info.setObjectName("lbl_small")
        row_info.addWidget(self.lbl_session_info); row_info.addStretch()
        self.lbl_next = QLabel(""); self.lbl_next.setObjectName("lbl_small")
        row_info.addWidget(self.lbl_next)
        layout.addLayout(row_info)

        self.session_progress = QProgressBar()
        self.session_progress.setObjectName("session_progress"); self.session_progress.setRange(0,100)
        self.session_progress.setValue(0); self.session_progress.setTextVisible(False)
        self.session_progress.setFixedHeight(4)
        layout.addWidget(self.session_progress)

        btn_row = QHBoxLayout(); btn_row.setSpacing(6)
        self.btn_start = QPushButton("▶ Start"); self.btn_start.setObjectName("btn_start")
        self.btn_start.clicked.connect(self._on_start)

        self.btn_pause = QPushButton("⏸"); self.btn_pause.setObjectName("btn_ctrl")
        self.btn_pause.setFixedWidth(40); self.btn_pause.clicked.connect(self._on_pause_resume)
        self.btn_pause.setVisible(False)

        self.btn_skip = QPushButton("⏭"); self.btn_skip.setObjectName("btn_ctrl")
        self.btn_skip.setFixedWidth(40)
        self.btn_skip.clicked.connect(self._on_skip)   
        self.btn_skip.setVisible(False)

        self.btn_stop = QPushButton("⏹"); self.btn_stop.setObjectName("btn_stop")
        self.btn_stop.setFixedWidth(40); self.btn_stop.setToolTip("Stop session")
        self.btn_stop.clicked.connect(self._on_stop); self.btn_stop.setVisible(False)

        self.btn_confirm = QPushButton("\u25b6 I'm Ready!")
        self.btn_confirm.setObjectName("btn_confirm")
        self.btn_confirm.clicked.connect(self._on_confirm)
        self.btn_confirm.setVisible(False)

        self.btn_reward = QPushButton("🎁")
        self.btn_reward.setObjectName("btn_reward")
        self.btn_reward.setFixedWidth(40)
        self.btn_reward.setToolTip("🎬 Watch your reward video!")
        self.btn_reward.setVisible(False)
        self.btn_reward.clicked.connect(self._on_reward_click)

        btn_row.addWidget(self.btn_start); btn_row.addWidget(self.btn_confirm)
        btn_row.addWidget(self.btn_reward)   # ← اضافه کن
        btn_row.addWidget(self.btn_pause)
        btn_row.addWidget(self.btn_skip); btn_row.addWidget(self.btn_stop)
        layout.addLayout(btn_row)

    def _refresh_ui(self):
        slot  = self.engine.current_slot
        state = self.engine.state


        if state == "idle" or slot is None:
            self.lbl_slot_type.setText("Ready?")
            self.lbl_task.setText("All done! 🎉" if state == "finished" else "Press Start to begin ↓")
            self.lbl_timer.setText("--:--"); self.lbl_priority.setText(""); self.slot_progress.setValue(0)
            return

        if state == "waiting":
            nxt = self.engine.current_slot
            nxt_name = (nxt["task_title"] if nxt and nxt.get("task_title") else "next slot")
            self.lbl_slot_type.setText("⏸ Break done — are you ready?")
            self.lbl_task.setText(f"Next up: {nxt_name}")
            self.lbl_priority.setText(""); self.lbl_timer.setText("⏳"); return

        if slot["type"] == "work":
            self.lbl_slot_type.setText(f"🔥 Work  ·  {slot.get('slot_of_task','')}")
            self.lbl_task.setText(slot["task_title"] or "")
            pri = slot.get("task_priority", 2); color = PRIORITY_COLORS().get(pri, Theme.color("accent"))
            self.lbl_priority.setText(f"● Priority: {PRIORITY_LABELS.get(pri,'')}")
            self.lbl_priority.setStyleSheet(f"color:{color}; font-size:11px;")
        elif slot["type"] == "short_break":
            self.lbl_slot_type.setText("☕ Short Break")
            self.lbl_task.setText("Close your eyes, take a breath"); self.lbl_priority.setText("")
        else:
            self.lbl_slot_type.setText("🌿 Long Break")
            self.lbl_task.setText("Stand up, walk around, drink water"); self.lbl_priority.setText("")
            slot = self.engine.current_slot
            if slot and self.engine.state == "running":
                cfg = self.db.get_config()
                folder = cfg.get("reward_folder", "")
                if cfg.get("reward_on_long_break", True) and folder:
                    if self._pending_reward is None:
                        chosen = self._reward.pick(folder)
                        if chosen:
                            self._pending_reward = chosen
                            self.btn_reward.setVisible(True)
                else:
                    self.btn_reward.setVisible(False)
                    self._pending_reward = None
        if not slot["type"] == "long_break":
            # اگر اسلت long break نیست و دکمه نمایان است، آن را مخفی کن
            self.btn_reward.setVisible(False)
            self._pending_reward = None

        rem  = self.engine.remaining_seconds(); m, s = divmod(rem, 60)
        self.lbl_timer.setText(f"{m:02d}:{s:02d}")

        deadline_str = slot.get("deadline","")
        if deadline_str and slot["type"] == "work":
            try:
                from datetime import datetime, date
                if datetime.fromisoformat(deadline_str).date() == date.today():
                    self.lbl_timer.setStyleSheet(f"font-size:42px;font-weight:bold;color:{Theme.color('red')};")
                else:
                    self.lbl_timer.setStyleSheet(f"font-size:42px;font-weight:bold;color:{Theme.color('text')};")
            except Exception:
                pass

        total_sec = slot["duration"] * 60
        if total_sec > 0:
            self.slot_progress.setValue(min(100, int(self.engine.elapsed_sec / total_sec * 100)))

        prog = self.engine.session_progress()
        self.session_progress.setValue(prog["percent"])
        self.lbl_session_info.setText(f"Slot {prog['done_slots']+1} of {prog['total_slots']}")

        nxt = self.engine.next_slot
        if nxt:
            label = nxt["task_title"] or ("Short break" if nxt["type"]=="short_break" else "Long break")
            self.lbl_next.setText(f"Next: {label[:18]}")
        else:
            self.lbl_next.setText("")

        if hasattr(self, "_mini") and self._mini.isVisible():
            self._mini._sync()

    def _on_reward_click(self):
        """کلیک روی 🎁 — فیلم رو پخش می‌کنه."""
        if self._pending_reward:
            self._reward.play_specific(self._pending_reward)
            
        self.btn_reward.setVisible(False)

    def _show_review(self):
        from ui.session_review import SessionReviewDialog
        dlg = SessionReviewDialog(
            db              = self.db,
            worked_task_ids = self.engine.get_worked_tasks(),
            parent          = self,
            logger          = self.db.event_logger,
            session_id      = self.engine.session_id or "",
        )
        dlg.exec_()
        self._refresh_ui()

    def _apply_state(self, state: str):
        is_idle    = state in ("idle", "finished")
        is_waiting = state == "waiting"
        is_running = state in ("running", "paused")

        self.btn_start.setVisible(is_idle)
        self.btn_confirm.setVisible(is_waiting)
        self.btn_pause.setVisible(is_running)
        self.btn_skip.setVisible(is_running or is_waiting)
        self.btn_stop.setVisible(is_running or is_waiting)
        self.btn_pause.setText("▶" if state == "paused" else "⏸")

        if is_idle or is_running:
            self._alarm_active = False
            self._alarm_timer.stop()
            self._alarm_secs = 0
            self.btn_confirm.setText("▶ I'm Ready!")

        if hasattr(self, "_mini"):
            self._mini._sync_state(state)

    def _play_sound(self):
        """Called when a slot completes — play sound for the next slot type."""
        cur = self.engine.current_slot
        self._snd.stop_all()

        if cur is None:
            self._snd.play("session_complete")
        elif cur["type"] == "short_break":
            self._snd.play("short_break")
        elif cur["type"] == "long_break":
            self._snd.play("long_break")
        elif cur["type"] == "work":
            self._snd.play("task_start")


    def _open_slot_order(self):
        from ui.slot_order_dialog import SlotOrderDialog
        schedule = self.engine.schedule if self.engine.state in ("running","paused") \
                   else self.engine.scheduler.build_schedule()
        if not schedule:
            from PyQt5.QtWidgets import QMessageBox
            mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG())
            mb.setWindowTitle("Empty"); mb.setText("No tasks to display."); mb.exec_(); return
        SlotOrderDialog(schedule, self.engine, parent=self).exec_()

    def _on_start(self):
        self._snd.play("session_start")
        self._reward.reset_session()   # playlist تکرار ریست می‌شه
        self.engine.start()

    def _on_pause_resume(self):
        if self.engine.state == "running":
            self.engine.pause()
            self._apply_state("paused")

        elif self.engine.state == "paused":
            from ui.pause_reason_dialog import PauseReasonDialog, should_ask_pause_reason

            # دریافت اطلاعات pause جاری (قبل از resume)
            dur_sec = self.engine.current_pause_duration_sec
            pause_start = self.engine.pause_started_at
            need_reason = (self.engine.session_id and pause_start and 
                        should_ask_pause_reason(dur_sec, self.db))

            selected_category = None
            selected_notes = ""

            if need_reason:
                slot = self.engine.current_slot
                slot_type = slot["type"] if slot else "work"
                dlg = PauseReasonDialog(
                    pause_duration_sec=dur_sec,
                    pause_started_at=pause_start,
                    slot_type=slot_type,
                    session_id=self.engine.session_id,
                    parent=self,
                )
                dlg.exec_()
                selected_category = dlg.selected_category
                selected_notes = dlg.selected_notes

            # حالا resume کن (تایمر شروع می‌شود، last_pause_* مقدار می‌گیرد)
            self.engine.resume()
            self._apply_state("running")

            # اگر دلیلی انتخاب شده بود، بعد از resume لاگ کن
            if selected_category:
                self.db.event_logger.log_pause_reason(
                    session_id=self.engine.session_id,
                    category=selected_category,
                    notes=selected_notes,
                    pause_duration_sec=self.engine.last_pause_duration_sec,
                    pause_started_at=self.engine.last_pause_started_at,
                    slot_type=slot_type,
                )
            

            
    def _on_stop(self):
        self._snd.stop_all()
        mb = QMessageBox(self); mb.setStyleSheet(DARK_MSG())
        mb.setWindowTitle("Stop Session")
        mb.setText("Stop the current session?\nYour progress so far will be saved.")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        mb.setDefaultButton(QMessageBox.No)
        if mb.exec_() == QMessageBox.Yes:
            self.engine.stop()
            self._apply_state("idle")
            self._refresh_ui()

    def _on_break_ended(self, break_type: str):
        self._alarm_secs   = 0
        self._alarm_active = True
        self._alarm_timer.start(1000)
        self._snd.start_alarm()
        self._apply_state("waiting")
        # reward دیگه اینجا نیست — به _apply_state منتقل شد

    def _on_confirm(self):
        self._alarm_active = False
        self._alarm_timer.stop()
        self._snd.stop_alarm()
        self._alarm_secs = 0
        self.btn_confirm.setText("\u25b6 I'm Ready!")
        self.btn_reward.setVisible(False)   # ← اضافه کن
        self._pending_reward = None          # ← اضافه کن
        self.engine.confirm_continue()
        self._snd.play("task_start")

    def _alarm_tick(self):
        if not self._alarm_active:
            self._alarm_timer.stop(); return
        self._alarm_secs += 1
        cfg  = self.db.get_config()
        wait = cfg.get("wait_before_alarm", 15)
        if self._alarm_secs < wait:
            self.btn_confirm.setText(f"\u25b6 I'm Ready!  ({wait - self._alarm_secs}s)")
        else:
            self.btn_confirm.setText("\U0001f514 I'm Ready!  (alarm!)")

    def _confirm_exit(self):
        mb = QMessageBox(self)
        mb.setStyleSheet(DARK_MSG())
        mb.setWindowTitle("Exit WorkCoach")
        mb.setText("Exit WorkCoach?")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        mb.setDefaultButton(QMessageBox.No)
        if mb.exec_() == QMessageBox.Yes:
            self.engine.stop()
            from PyQt5.QtWidgets import QApplication
            QApplication.instance().quit()

    def _go_mini(self):
        """Switch to mini mode."""
        # موقعیت mini رو کنار widget اصلی بذار
        cur_pos = self.pos()
        mini_pos = self.db.get_config().get(
            "mini_widget_position", [cur_pos.x(), cur_pos.y()])
        self._mini.move(mini_pos[0], mini_pos[1])
        self._mini._sync()
        self._mini._sync_state(self.engine.state)
        self.hide()
        self._mini.show()
        self._mini.raise_()

    def closeEvent(self, event):
        """Hide to tray instead of closing."""
        event.ignore()
        self.hide()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPos() - self.frameGeometry().topLeft()
    def mouseMoveEvent(self, e):
        if e.buttons() == Qt.LeftButton:
            self.move(e.globalPos() - self._drag_pos)
    def mouseReleaseEvent(self, e):
        pos = self.pos(); self.db.update_config(widget_position=[pos.x(), pos.y()])

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath(); path.addRoundedRect(QRectF(self.rect()), 16, 16)
        cfg = self.db.get_config()
        # transparent=True → semi-transparent (alpha 200), False → fully opaque (alpha 255)
        alpha = 200 if cfg.get("widget_transparent_bg", True) else 255
        p.fillPath(path, Theme.qcolor("bg_base", alpha))

    def _load_position(self):
        pos = self.db.get_config().get("widget_position", [50, 50])
        self.move(pos[0], pos[1])

    def _on_skip(self):
        slot = self.engine.current_slot
        if not slot:
            return

        slot_type_name = {
            "work":         "work slot",
            "short_break":  "short break",
            "long_break":   "long break"
        }.get(slot["type"], "slot")

        msg = QMessageBox(self)
        msg.setStyleSheet(DARK_MSG())          # same dark style as other dialogs
        msg.setWindowTitle("Skip Slot")
        msg.setText(f"Are you sure you want to skip this {slot_type_name}?\n"
                    f"You can't undo it and the timer will move to the next slot.")
        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg.setDefaultButton(QMessageBox.No)
        msg.setIcon(QMessageBox.Question)

        if msg.exec_() != QMessageBox.Yes:
            return

        self._snd.stop_all()
        self.engine.skip_slot()   
    

    def _apply_style(self):
        cfg   = self.db.get_config()
        scale = cfg.get("ui_scale", 1.0)
        s     = scale   # shorthand
    

        # Base sizes scaled
        f_small  = max(8,  int(10 * s))
        f_normal = max(10, int(12 * s))
        f_large  = max(12, int(14 * s))
        f_timer  = max(28, int(42 * s))
        f_app    = max(10, int(12 * s))
        btn_pad  = max(4,  int(8  * s))
        pb_h     = max(4,  int(6  * s))
        pb_h2    = max(3,  int(4  * s))
        br       = max(6,  int(8  * s))   # border radius
        h_sz     = max(20, int(28 * s))   # header button size

        self.setStyleSheet(Theme.get("widget") + f"""
            QWidget {{ font-size:{f_normal}px; }}
            QLabel#lbl_app      {{ font-size:{f_app}px; color:{Theme.color('accent')}; font-weight:bold; }}
            QLabel#lbl_slot_type{{ font-size:{f_small}px; color:{Theme.color('text_sub')}; }}
            QLabel#lbl_task     {{ font-size:{f_large}px; font-weight:bold; color:{Theme.color('text')}; }}
            QLabel#lbl_timer    {{ font-size:{f_timer}px; font-weight:bold; color:{Theme.color('text')}; }}
            QLabel#lbl_small    {{ font-size:{f_small - 1}px; color:{Theme.color('text_muted')}; }}
            QPushButton#btn_start{{background:{Theme.color('green')};color:{Theme.color('accent_text')};border:none;
                border-radius:{br}px;padding:{btn_pad}px;font-size:{f_normal}px;font-weight:bold;}}
            QPushButton#btn_start:hover{{background:{Theme.color('green')};opacity:0.85;}}
            QPushButton#btn_confirm{{background:{Theme.color('green')};color:{Theme.color('accent_text')};border:none;
                border-radius:{br}px;padding:{btn_pad}px;font-size:{f_small}px;font-weight:bold;}}
            QPushButton#btn_reward{{
                background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
                    stop:0 {Theme.color('yellow')}, stop:1 {Theme.color('peach')});
                color:{Theme.color('accent_text')}; border:none; border-radius:8px;
                font-size:{f_large}px; font-weight:bold;
            }}
            QPushButton#btn_reward:hover{{
                background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
                    stop:0 {Theme.color('peach')}, stop:1 {Theme.color('red')});
            }}
            QPushButton#btn_ctrl{{background:{Theme.color('bg_surface0')};color:{Theme.color('text')};border:none;
                border-radius:{br}px;padding:{btn_pad}px;font-size:{f_large}px;}}
            QPushButton#btn_ctrl:hover{{background:{Theme.color('bg_surface1')};}}
            QPushButton#btn_icon{{background:transparent;color:{Theme.color('text_sub')};border:none;font-size:{f_large}px;padding:0px;}}
            QPushButton#btn_icon:hover{{color:{Theme.color('text')};}}
            QPushButton#btn_exit{{background:transparent;color:{Theme.color('text_muted')};border:none;font-size:{f_normal}px;padding:0px;}}
            QPushButton#btn_exit:hover{{color:{Theme.color('red')};}}
            QPushButton#btn_stop{{background:{Theme.color('red')}22;color:{Theme.color('red')};
                border:1px solid {Theme.color('red')}44;border-radius:{br}px;
                padding:{btn_pad}px;font-size:{f_large}px;}}
            QPushButton#btn_stop:hover{{background:{Theme.color('red')}44;}}
            QProgressBar#slot_progress{{background:{Theme.color('bg_surface0')};border-radius:{pb_h//2}px;}}
            QProgressBar#slot_progress::chunk{{background:{Theme.color('accent')};border-radius:{pb_h//2}px;}}
            QProgressBar#session_progress{{background:{Theme.color('bg_surface0')};border-radius:{pb_h2//2}px;}}
            QProgressBar#session_progress::chunk{{background:{Theme.color('green')};border-radius:{pb_h2//2}px;}}
        """)
        # Also fix header button sizes
        for btn_name in ("btn_order", "btn_panel", "btn_exit", "btn_mini"):
            btn = getattr(self, btn_name, None)
            if btn: btn.setFixedSize(int(28*s), int(28*s))

        for btn_name in ("btn_pause", "btn_skip", "btn_stop", "btn_reward"):
            btn = getattr(self, btn_name, None)
            if btn: btn.setFixedWidth(int(40*s))
        self.slot_progress.setFixedHeight(pb_h)
        self.session_progress.setFixedHeight(pb_h2)

        if hasattr(self, '_mini') and self._mini:
            self._mini._apply_scale()
            self._mini._update_expand_position()
            self._mini.update()   # بازکشی مجدد


