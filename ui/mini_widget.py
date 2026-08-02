from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QProgressBar, QMessageBox, QApplication
)
from PyQt5.QtCore import Qt, QTimer, QPoint, pyqtSignal, QObject, QRectF, QVariantAnimation, QEasingCurve, QPropertyAnimation
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen, QFont, QBrush
from core.db_manager import DatabaseManager
from core.timer_engine import TimerEngine
from core.date_utils import fmt_datetime

from PyQt5.QtCore import QEvent, QPoint
from PyQt5.QtWidgets import QToolTip
from core.theme import Theme

DRAG_THRESHOLD = 5              # آستانه حرکت (پیکسل)


class ExpandButton(QWidget):
    """دکمه شناور Expand که بیرون از ویجت اصلی ظاهر می‌شود"""
    def __init__(self, parent_mini: 'MiniWidget'):
        super().__init__()
        self._press_pos = None          # موقعیت کلیک اولیه
        self._pending_action = None     # نوع اکشن معلق ('idle' یا 'waiting')
        self._drag_started = False      # نشان‌دهنده شروع درگ

        self._mini = parent_mini
        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.Tool |
            Qt.WindowStaysOnTopHint |
            Qt.NoDropShadowWindowHint
        )

        
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(24, 24)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.btn = QPushButton("⊞", self)
        self.btn.setObjectName("mini_expand_slide")
        self.btn.setFixedSize(24, 24)
        self.btn.clicked.connect(self._mini._expand)
        self.btn.setStyleSheet(f"""
            QPushButton#mini_expand_slide {{
                background: {Theme.color('bg_base')};
                color: {Theme.color('accent')};
                border: 1px solid {Theme.color('border_focus')};
                border-radius: 12px; font-size: 14px;
            }}
            QPushButton#mini_expand_slide:hover {{
                background: {Theme.color('bg_surface0')};
                color: {Theme.color('text')};
            }}
        """)
        self.hide()

    def enterEvent(self, event):
        self._mini._hover_btn = True
        self._mini._hover_timer.stop()
        # اگر انیمیشن مخفی شدن در حال اجراست، آن را متوقف کن
        if self._mini._hide_anim and self._mini._hide_anim.state() == QPropertyAnimation.Running:
            self._mini._hide_anim.stop()
        self._mini._show_expand_button()

    def leaveEvent(self, event):
        self._mini._hover_btn = False
        if not self._mini._hover_mini:
            self._mini._hover_timer.start(300)











class MiniWidget(QWidget):
    def __init__(self, parent_widget: "DesktopWidget"):
        super().__init__()
        

        self._pw = parent_widget
        self._drag_pos = QPoint()
        self._ring_progress = 0
        self._ring_animation = None
        self._progress_animation = None
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._hide_expand_button)
        self._hover_mini = False
        self._hover_btn = False
        self._expand_anim = None
        self._hide_anim = None
        

        # اضافه شده برای hover ویجت
        self._widget_hovered = False
        self._hover_pen_width = 0.0          # ضخامت حلقه هاور (برای انیمیشن)
        self._hover_animation = None

        self._setup_window()
        self._setup_ui()




        # ----- Tooltip سفارشی -----
        self._custom_tooltip = QLabel("", self)
        self._custom_tooltip.setWindowFlags(Qt.ToolTip  | Qt.FramelessWindowHint)
        self._custom_tooltip.setStyleSheet(f"""
            QLabel {{
                background-color: {Theme.color('bg_base')};
                color: {Theme.color('text')};
                border: 1px solid {Theme.color('border_focus')};
                border-radius: 6px; font-family: 'Segoe UI';
                font-size: 8pt; padding: 5px 8px;
            }}
        """)
        self._custom_tooltip.hide()
        # نصب event filter روی lbl_icon برای ردیابی ورود/خروج موس
        self.lbl_icon.installEventFilter(self)
        self.expand_btn = ExpandButton(self)

        self._sync()
        self._apply_scale()   # ← اضافه شود






    def eventFilter(self, obj, event):
        if obj == self.lbl_icon:
            if event.type() == QEvent.Enter:
                # نمایش تولتیپ نزدیک آیکون
                text = self._get_tooltip_text()
                if text:
                    # محاسبه موقعیت: سمت راست آیکون (با کمی فاصله)
                    icon_global = self.lbl_icon.mapToGlobal(QPoint(self.lbl_icon.width(), 0))
                    self._custom_tooltip.setText(text)
                    self._custom_tooltip.adjustSize()
                    tooltip_x = icon_global.x() + 5
                    tooltip_y = icon_global.y() + (self.lbl_icon.height() - self._custom_tooltip.height()) // 2
                    self._custom_tooltip.move(tooltip_x, tooltip_y)
                    self._custom_tooltip.show()
            elif event.type() == QEvent.Leave:
                self._custom_tooltip.hide()
        return super().eventFilter(obj, event)

    # ──────────────── انیمیشن حلقه (بدون تغییر) ────────────────
    def _animate_ring(self, target_percent: int):
        if self._ring_animation and self._ring_animation.state() == QVariantAnimation.Running:
            self._ring_animation.stop()
        self._ring_animation = QVariantAnimation(self)
        self._ring_animation.setDuration(300)
        self._ring_animation.setStartValue(self._ring_progress)
        self._ring_animation.setEndValue(target_percent)
        self._ring_animation.setEasingCurve(QEasingCurve.OutCubic)
        self._ring_animation.valueChanged.connect(self._on_ring_value_changed)
        self._ring_animation.start()

    def _on_ring_value_changed(self, value):
        self._ring_progress = int(value)
        self.update()

    # # ──────────────── انیمیشن نوار پیشرفت (بدون تغییر) ────────────────
    # def _animate_progress_bar(self, target_value: int):
    #     if self._progress_animation and self._progress_animation.state() == QPropertyAnimation.Running:
    #         self._progress_animation.stop()
    #     self._progress_animation = QPropertyAnimation(self.slot_progress_bar, b"value", self)
    #     self._progress_animation.setDuration(250)
    #     self._progress_animation.setStartValue(self.slot_progress_bar.value())
    #     self._progress_animation.setEndValue(target_value)
    #     self._progress_animation.setEasingCurve(QEasingCurve.OutQuad)
    #     self._progress_animation.start()

    # ──────────────── تنظیم پنجره ────────────────
    def _setup_window(self):
        cfg = self._pw.db.get_config()
        flags = Qt.FramelessWindowHint | Qt.Tool
        if cfg.get("widget_always_on_top", True):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setWindowOpacity(cfg.get("widget_opacity", 0.92))
        self.setFixedSize(120, 120)
        self.setMouseTracking(True)

    # ──────────────── رابط کاربری ────────────────
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignCenter)

        self.lbl_icon = QLabel("⚡")
        self.lbl_icon.setAlignment(Qt.AlignCenter)
        self.lbl_icon.setFixedSize(32, 32)
        self.lbl_icon.setStyleSheet("font-size: 24px; background: transparent;")
        layout.addWidget(self.lbl_icon, alignment=Qt.AlignCenter)

        self.lbl_timer = QLabel("--:--")
        self.lbl_timer.setAlignment(Qt.AlignCenter)
        font = QFont("Segoe UI", 14, QFont.Bold)
        self.lbl_timer.setFont(font)
        self.lbl_timer.setStyleSheet(f"color: {Theme.color('text')}; background: transparent;")
        layout.addWidget(self.lbl_timer, alignment=Qt.AlignCenter)

        self.slot_progress_bar = QProgressBar()
        self.slot_progress_bar.setRange(0, 100)
        self.slot_progress_bar.setValue(0)
        self.slot_progress_bar.setTextVisible(False)
        self.slot_progress_bar.setFixedSize(50, 4)
        self.slot_progress_bar.setStyleSheet(f"""
            QProgressBar {{ background: {Theme.color('bg_surface0')}; border-radius: 2px; }}
            QProgressBar::chunk {{ background: {Theme.color('accent')}; border-radius: 2px; }}
        """)
        layout.addWidget(self.slot_progress_bar, alignment=Qt.AlignCenter)

        # دکمه Pause (که نقش Stop/Start مجدد را در این ویجت دارد)
        pause_layout = QHBoxLayout()
        pause_layout.addStretch()
        self.btn_pause = QPushButton("⏸")
        self.btn_pause.setFixedSize(28, 28)
        self.btn_pause.setObjectName("mini_ctrl")
        self.btn_pause.clicked.connect(self._pw._on_pause_resume)
        self.btn_pause.setVisible(False)
        pause_layout.addWidget(self.btn_pause)
        pause_layout.addStretch()
        layout.addLayout(pause_layout)

        self._apply_style()

    def _apply_style(self):
        # ── پس‌زمینه و دکمه pause ──
        self.setStyleSheet(f"""
            QPushButton#mini_ctrl {{
                background: {Theme.color('bg_surface0')};
                color: {Theme.color('text')};
                border: none; border-radius: 14px; font-size: 14px;
            }}
        """)

        # ── نوار پیشرفت ──
        self.slot_progress_bar.setStyleSheet(f"""
            QProgressBar {{ background: {Theme.color('bg_surface0')}; border-radius: 2px; }}
            QProgressBar::chunk {{ background: {Theme.color('accent')}; border-radius: 2px; }}
        """)

        # ── تولتیپ سفارشی (بعد از _setup_ui ساخته می‌شود) ──
        if hasattr(self, '_custom_tooltip'):
            self._custom_tooltip.setStyleSheet(f"""
                QLabel {{
                    background-color: {Theme.color('bg_base')};
                    color: {Theme.color('text')};
                    border: 1px solid {Theme.color('border_focus')};
                    border-radius: 6px; font-family: 'Segoe UI';
                    font-size: 8pt; padding: 5px 8px;
                }}
            """)

        # ── رنگ تایمر (فقط اگر _sync بلافاصله صدا نمیشه) ──
        self.lbl_timer.setStyleSheet(f"color: {Theme.color('text')}; background: transparent;")

        # ── دکمه expand ──
        if hasattr(self, 'expand_btn'):
            self.expand_btn.btn.setStyleSheet(f"""
                QPushButton#mini_expand_slide {{
                    background: {Theme.color('bg_base')};
                    color: {Theme.color('accent')};
                    border: 1px solid {Theme.color('border_focus')};
                    border-radius: 12px; font-size: 14px;
                }}
                QPushButton#mini_expand_slide:hover {{
                    background: {Theme.color('bg_surface0')};
                    color: {Theme.color('text')};
                }}
            """)

        # ── بازکشی کامل ──
        self.update()
    def _apply_scale(self):
        cfg = self._pw.db.get_config()
        scale = cfg.get("ui_scale", 1.0)
        base_size = int(120 * scale)
        self.setFixedSize(base_size, base_size)
        
        # مقیاس فونت‌ها
        font_timer = self.lbl_timer.font()
        font_timer.setPointSize(int(14 * scale))
        self.lbl_timer.setFont(font_timer)
        
        icon_size = int(32 * scale)
        self.lbl_icon.setFixedSize(icon_size, icon_size)
        # Added color: {Theme.color('text')};"   check later
        self.lbl_icon.setStyleSheet(f"font-size: {int(24 * scale)}px; background: transparent; color: {Theme.color('text')};")
        
        # نوار پیشرفت
        pb_width = int(50 * scale)
        pb_height = int(4 * scale)
        self.slot_progress_bar.setFixedSize(pb_width, pb_height)
        
        # دکمه pause
        btn_size = int(28 * scale)
        self.btn_pause.setFixedSize(btn_size, btn_size)
        self.btn_pause.setStyleSheet(f"font-size: {int(14 * scale)}px;")
        
        # دکمه expand (اگر ساخته شده باشد) - اندازه و موقعیت
        # در متد _apply_scale، قسمت expand_btn را عوض کنید
        if hasattr(self, 'expand_btn'):
            exp_size = int(24 * scale)
            self.expand_btn.setFixedSize(exp_size, exp_size)
            self.expand_btn.btn.setFixedSize(exp_size, exp_size)
            self.expand_btn.btn.setStyleSheet(f"""
                QPushButton#mini_expand_slide {{
                    background: {Theme.color('bg_base')};
                    color: {Theme.color('accent')};
                    border: 1px solid {Theme.color('border_focus')};
                    border-radius: {exp_size // 2}px;
                    font-size: {int(14 * scale)}px;
                }}
                QPushButton#mini_expand_slide:hover {{
                    background: {Theme.color('bg_surface0')};
                    color: {Theme.color('text')};
                }}
            """)
            self._update_expand_position()

    # ──────────────── رویدادهای موس ────────────────
     # ──────────────── رویدادهای موس برای هاور ویجت ────────────────
    def enterEvent(self, event):
        # هاور روی خود ویجت
        if not self._widget_hovered:
            self._widget_hovered = True
            self._start_hover_animation(True)   # بزرگ‌تر شدن حلقه

        # رفتار قبلی برای نمایش دکمه Expand
        self._hover_mini = True
        self._hover_timer.stop()
        if self._hide_anim and self._hide_anim.state() == QPropertyAnimation.Running:
            self._hide_anim.stop()
        self._show_expand_button()

    def leaveEvent(self, event):
        # خروج ماوس از ویجت
        if self._widget_hovered:
            self._widget_hovered = False
            self._start_hover_animation(False)  # جمع شدن حلقه

        self._hover_mini = False
        if not self._hover_btn:
            self._hover_timer.start(300)

     # انیمیشن حلقه هاور روی خود ویجت
    def _start_hover_animation(self, hover_in: bool):
        if self._hover_animation and self._hover_animation.state() == QVariantAnimation.Running:
            self._hover_animation.stop()
        self._hover_animation = QVariantAnimation(self)
        self._hover_animation.setDuration(180)
        self._hover_animation.setEasingCurve(QEasingCurve.OutCubic)
        start = self._hover_pen_width
        end = 4.0 if hover_in else 0.0
        self._hover_animation.setStartValue(start)
        self._hover_animation.setEndValue(end)
        self._hover_animation.valueChanged.connect(self._on_hover_width_changed)
        self._hover_animation.start()

    def _on_hover_width_changed(self, value):
        self._hover_pen_width = value
        self.update()   # باعث بازکشی و رسم حلقه با ضخامت جدید می‌شود


    # ──────────────── موقعیت دکمه expand ────────────────
    def _update_expand_position(self):
        if self.expand_btn.isVisible():
            if self._hide_anim and self._hide_anim.state() == QPropertyAnimation.Running:
                return
            cfg = self._pw.db.get_config()
            scale = cfg.get("ui_scale", 1.0)
            offset = int(4 * scale)
            target_x = self.pos().x() + self.width() + offset
            target_y = self.pos().y() + (self.height() - self.expand_btn.height()) // 2
            self.expand_btn.move(target_x, target_y)

    def moveEvent(self, event):
        super().moveEvent(event)
        self._update_expand_position()

    def showEvent(self, event):
        super().showEvent(event)
        self._update_expand_position()

    # ──────────────── نمایش / مخفی کردن دکمه با انیمیشن ────────────────
    def _show_expand_button(self):
        # متوقف کردن انیمیشن قبلی نمایش و مخفی‌سازی
        if self._expand_anim and self._expand_anim.state() == QPropertyAnimation.Running:
            self._expand_anim.stop()
        if self._hide_anim and self._hide_anim.state() == QPropertyAnimation.Running:
            self._hide_anim.stop()

        if not self.expand_btn.isVisible():
            start_x = self.pos().x() + self.width() + self.expand_btn.width()  # کاملاً بیرون
            start_y = self.pos().y() + (self.height() - self.expand_btn.height()) // 2
            self.expand_btn.move(start_x, start_y)
            self.expand_btn.show()

        end_x = self.pos().x() + self.width() + 4
        end_y = self.pos().y() + (self.height() - self.expand_btn.height()) // 2

        self._expand_anim = QPropertyAnimation(self.expand_btn, b"pos")
        self._expand_anim.setDuration(150)
        self._expand_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._expand_anim.setEndValue(QPoint(end_x, end_y))
        self._expand_anim.start()

    def _hide_expand_button(self):
        if not self.expand_btn.isVisible():
            return
        # متوقف کردن انیمیشن قبلی
        if self._hide_anim and self._hide_anim.state() == QPropertyAnimation.Running:
            self._hide_anim.stop()
        if self._expand_anim and self._expand_anim.state() == QPropertyAnimation.Running:
            self._expand_anim.stop()

        start_pos = self.expand_btn.pos()
        end_x = self.pos().x() + self.width() + self.expand_btn.width()  # خارج از دید
        self._hide_anim = QPropertyAnimation(self.expand_btn, b"pos")
        self._hide_anim.setDuration(120)
        self._hide_anim.setEasingCurve(QEasingCurve.InCubic)
        self._hide_anim.setEndValue(QPoint(end_x, start_pos.y()))
        # فقط یکبار اتصال سیگنال finished
        self._hide_anim.finished.connect(self._on_hide_finished)
        self._hide_anim.start()

    def _on_hide_finished(self):
        self.expand_btn.hide()
        #断开连接以避免多次调用
        if self._hide_anim:
            self._hide_anim.finished.disconnect(self._on_hide_finished)

    # ──────────────── درگ و کلیک ────────────────
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press_pos = e.globalPos()
            engine = self._pw.engine
            state = engine.state
            if state in ("idle", "waiting"):
                self._pending_action = state
            else:
                self._pending_action = None
            self._drag_started = False

    def mouseMoveEvent(self, e):
        if e.buttons() == Qt.LeftButton and self._press_pos is not None:
            if not self._drag_started:
                # محاسبه فاصله از نقطه شروع کلیک
                delta = (e.globalPos() - self._press_pos).manhattanLength()
                if delta > DRAG_THRESHOLD:
                    # شروع درگ: لغو هر اکشن معلق
                    self._pending_action = None
                    self._drag_started = True
                    # محاسبه offset برای درگ (فاصله کلیک تا گوشه ویجت)
                    self._drag_pos = self._press_pos - self.frameGeometry().topLeft()
            if self._drag_started:
                # حرکت ویجت
                self.move(e.globalPos() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            if self._drag_started:
                # درگ به پایان رسید: ذخیره موقعیت جدید
                self._pw.db.update_config(mini_widget_position=[self.pos().x(), self.pos().y()])
                self._drag_started = False
                self._drag_pos = None
            elif self._pending_action is not None:
                # کلیک ساده بدون درگ: اجرای اکشن مربوطه
                if self._pending_action == "idle":
                    self._pw._on_start()
                elif self._pending_action == "waiting":
                    self._pw._on_confirm()
                self._pending_action = None
            self._press_pos = None

    # ──────────────── همگام‌سازی داده‌ها ────────────────
    def _sync(self):
        engine = self._pw.engine
        state = engine.state
        slot = engine.current_slot

        if state == "idle":
            self.lbl_icon.setText("🚀")
            self.lbl_timer.setText("Start")
            self.lbl_timer.setStyleSheet(f"color: {Theme.color('green')};")
            self.slot_progress_bar.setValue(0)
            self.btn_pause.setVisible(False)
            self.update()
            return

        if state == "waiting":
            self.lbl_icon.setText("✓")
            self.lbl_timer.setText("Ready")
            self.lbl_timer.setStyleSheet(f"color: {Theme.color('peach')};")
            self.slot_progress_bar.setValue(0)
            self.btn_pause.setVisible(False)
            self.update()
            return

        # به‌روزرسانی تولتیپ در صورت نمایش
        if self._custom_tooltip.isVisible():
            new_text = self._get_tooltip_text()
            self._custom_tooltip.setText(new_text)
            self._custom_tooltip.adjustSize()
            icon_global = self.lbl_icon.mapToGlobal(QPoint(self.lbl_icon.width(), 0))
            self._custom_tooltip.move(icon_global.x() + 5,
                                    icon_global.y() + (self.lbl_icon.height() - self._custom_tooltip.height()) // 2)

        icons = {"work": "🔥", "short_break": "☕", "long_break": "🌿"}
        if slot:
            self.lbl_icon.setText(icons.get(slot["type"], "⚡"))
        else:
            self.lbl_icon.setText("⚡")

        rem = engine.remaining_seconds()
        m, s = divmod(rem, 60)
        self.lbl_timer.setText(f"{m:02d}:{s:02d}")

        deadline_str = slot.get("deadline", "") if slot else ""
        color = Theme.color("text")
        if deadline_str and slot and slot["type"] == "work":
            try:
                from datetime import datetime, date
                if datetime.fromisoformat(deadline_str).date() == date.today():
                    color = Theme.color("red")
            except Exception:
                pass
        self.lbl_timer.setStyleSheet(f"color: {color};")

        # ──── جایگزینی مستقیم نوار پیشرفت (بدون انیمیشن) ────
        if slot and state in ("running", "paused"):
            total_sec = slot["duration"] * 60
            if total_sec > 0:
                slot_percent = int(engine.elapsed_sec / total_sec * 100)
            else:
                slot_percent = 0
            self.slot_progress_bar.setValue(slot_percent)
            self.update()   # forces repaint

        else:
            self.slot_progress_bar.setValue(0)

        # حلقه پیشرفت جلسه (با انیمیشن باقی می‌ماند)
        prog_data = engine.session_progress()
        new_ring = prog_data["percent"]
        if new_ring != self._ring_progress:
            self._animate_ring(new_ring)

        is_running = state in ("running", "paused")
        self.btn_pause.setVisible(is_running)
        self.btn_pause.setText("▶" if state == "paused" else "⏸")




    def _get_tooltip_text(self) -> str:
        engine = self._pw.engine
        state = engine.state
        slot = engine.current_slot

        if state == "idle":
            return "Ready to start session\nClick to begin"
        if state == "waiting":
            return "Break finished!\nClick to confirm and continue"
        if slot is None:
            return "No active slot"

        lines = []

        if slot["type"] == "work":
            title = slot.get("task_title", "Untitled")
            lines.append(f"📌 {title}")
            if slot.get("task_category"):
                lines.append(f"📂 {slot['task_category']}")
            priority = slot.get("task_priority")
            if priority:
                pri_map = {1: "Low", 2: "Medium", 3: "High", 4: "Urgent"}
                lines.append(f"⚡ {pri_map.get(priority, '')}")
            deadline = slot.get("deadline")
            if deadline:
                try:
                    from datetime import datetime
                    dt = datetime.fromisoformat(deadline)
                    lines.append(f"⏰ {fmt_datetime(self._pw.db, dt)}")
                except:
                    lines.append(f"⏰ {deadline}")

            # زمان اسلت جاری
            current_duration = slot.get("duration", 0)
            lines.append(f"⏱️ Slot: {current_duration} min")

            task_id = slot.get("task_id")
           

            # ---- مجموع زمان این تسک در جلسه فعلی (از schedule) ----
            if task_id and engine.schedule:
                indices = [i for i, s in enumerate(engine.schedule) if s.get("task_id") == task_id]
                total_slots = len(indices)
                total_minutes = sum(engine.schedule[i].get("duration", 0) for i in indices)
                lines.append(f"📊 Total in session: {total_minutes} min")

                # ---- کل زمان تسک از دیتابیس (برآورد اولیه) ----
                task_info = self._pw.db.get_task_by_id(task_id)
                if task_info:
                    estimated = task_info.get("estimated_minutes", 0)
                    lines.append(f"📊 Total task (db): {estimated} min")

                # اطلاعات تکرار
                if total_slots > 0:
                    current_idx = engine.current_index
                    if current_idx in indices:
                        repeat_num = indices.index(current_idx) + 1
                        lines.append(f"🔄 Repetition {repeat_num} of {total_slots}")
                    else:
                        lines.append(f"🔄 Repeats {total_slots} times")
             

            # شماره اسلات کلی جلسه
            prog = engine.session_progress()
            done = prog.get("done_slots", 0)
            total = prog.get("total_slots", 0)
            lines.append(f"📋 Slot {done + 1} of {total}")

        else:  # break
            break_name = slot["type"].replace("_", " ").title()
            lines.append(f"☕ {break_name}")
            if slot["type"] == "long_break" and self._pw._pending_reward:
                lines.append("🎁 Reward available")
            prog = engine.session_progress()
            done = prog.get("done_slots", 0)
            total = prog.get("total_slots", 0)
            lines.append(f"📋 Slot {done + 1} of {total}")

        return "\n".join(lines)

    def _sync_state(self, state: str):
        self._sync()

    def _expand(self):
        self.expand_btn.hide()
        self.hide()
        self._pw.move(self.pos().x(), self.pos().y())
        self._pw.show()
        self._pw.raise_()

    # ──────────────── paintEvent با اضافه شدن حلقه هاور ────────────────
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()
        cfg = self._pw.db.get_config()
        alpha = 210 if cfg.get("widget_transparent_bg", True) else 255
        bg_color = Theme.qcolor("bg_base", alpha)

        # پس‌زمینه دایره‌ای
        p.setBrush(bg_color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(rect)

        # حاشیه ثابت (مشکی روشن)
        p.setPen(QPen(Theme.qcolor("border", 180), 1))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(rect.adjusted(1, 1, -1, -1))

        # حلقه اصلی (پیشرفت جلسه یا وضعیت idle/waiting)
        engine = self._pw.engine
        state = engine.state

        if state == "idle":
            pen = QPen(Theme.qcolor("green", 220), 4)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            ring_rect = rect.adjusted(4, 4, -4, -4)
            p.drawEllipse(ring_rect)
        elif state == "waiting":
            pen = QPen(Theme.qcolor("peach", 220), 4)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            ring_rect = rect.adjusted(4, 4, -4, -4)
            p.drawEllipse(ring_rect)
        else:
            if self._ring_progress > 0:
                angle = int(360 * self._ring_progress / 100.0)
                start_angle = -90 * 16
                span_angle = -angle * 16
                pen = QPen(Theme.qcolor("green", 220), 4)
                pen.setCapStyle(Qt.RoundCap)
                p.setPen(pen)
                ring_rect = rect.adjusted(4, 4, -4, -4)
                p.drawArc(ring_rect, start_angle, span_angle)

        # اضافه شده: حلقه هاور (در صورت hover بودن و ضخامت > 0)
        if self._hover_pen_width > 0.0:
            pen = QPen(Theme.qcolor("accent", 180), self._hover_pen_width)  # رنگ آبی ملایم
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            # حلقه را کمی بیرون‌تر از حلقه اصلی رسم می‌کنیم
            margin = int(2 + self._hover_pen_width / 2)
            hover_rect = rect.adjusted(margin, margin, -margin, -margin)
            p.drawEllipse(hover_rect)

    def closeEvent(self, e):
        e.ignore()
        self._expand()