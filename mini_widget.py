from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QProgressBar, QMessageBox,
)
from PyQt5.QtCore import Qt, QTimer, QPoint, pyqtSignal, QObject, QRectF, QVariantAnimation, QEasingCurve, QPropertyAnimation
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen, QFont, QBrush
from db_manager import DatabaseManager
from timer_engine import TimerEngine


class MiniWidget(QWidget):
    def __init__(self, parent_widget: "DesktopWidget"):
        super().__init__()
        self._pw = parent_widget
        self._drag_pos = QPoint()
        self._ring_progress = 0
        self._ring_animation = None   # برای حلقه بیرونی
        self._progress_animation = None # برای نوار داخلی

        self._setup_window()
        self._setup_ui()
        self._sync()

    def _animate_ring(self, target_percent: int):
        """Smoothly animate outer ring to target percentage."""
        if self._ring_animation and self._ring_animation.state() == QVariantAnimation.Running:
            self._ring_animation.stop()
        self._ring_animation = QVariantAnimation()
        self._ring_animation.setDuration(300)               # 300 میلی‌ثانیه
        self._ring_animation.setStartValue(self._ring_progress)
        self._ring_animation.setEndValue(target_percent)
        self._ring_animation.setEasingCurve(QEasingCurve.OutCubic)
        self._ring_animation.valueChanged.connect(self._on_ring_value_changed)
        self._ring_animation.start()

    def _on_ring_value_changed(self, value):
        self._ring_progress = int(value)
        self.update()   # باعث بازکشیدن حلقه می‌شود

    def _animate_progress_bar(self, target_value: int):
        """Smoothly animate inner QProgressBar value."""
        if self._progress_animation and self._progress_animation.state() == QPropertyAnimation.Running:
            self._progress_animation.stop()
        self._progress_animation = QPropertyAnimation(self.slot_progress_bar, b"value")
        self._progress_animation.setDuration(250)
        self._progress_animation.setStartValue(self.slot_progress_bar.value())
        self._progress_animation.setEndValue(target_value)
        self._progress_animation.setEasingCurve(QEasingCurve.OutQuad)
        self._progress_animation.start()

    def _setup_window(self):
        cfg = self._pw.db.get_config()
        flags = Qt.FramelessWindowHint | Qt.Tool
        if cfg.get("widget_always_on_top", True):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setWindowOpacity(cfg.get("widget_opacity", 0.92))
        self.setFixedSize(92, 92)   # دایره با قطر ۹۲ پیکسل

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignCenter)

        # آیکون
        self.lbl_icon = QLabel("⚡")
        self.lbl_icon.setAlignment(Qt.AlignCenter)
        self.lbl_icon.setFixedSize(28, 28)
        self.lbl_icon.setStyleSheet("font-size: 20px; background: transparent;")
        layout.addWidget(self.lbl_icon, alignment=Qt.AlignCenter)

        # نمایشگر تایمر
        self.lbl_timer = QLabel("--:--")
        self.lbl_timer.setAlignment(Qt.AlignCenter)
        font = QFont("Segoe UI", 14, QFont.Bold)
        self.lbl_timer.setFont(font)
        self.lbl_timer.setStyleSheet("color: #cdd6f4; background: transparent;")
        layout.addWidget(self.lbl_timer, alignment=Qt.AlignCenter)

        # نوار پیشرفت اسلات جاری (افقی)
        self.slot_progress_bar = QProgressBar()
        self.slot_progress_bar.setRange(0, 100)
        self.slot_progress_bar.setValue(0)
        self.slot_progress_bar.setTextVisible(False)
        self.slot_progress_bar.setFixedSize(50, 4)
        self.slot_progress_bar.setStyleSheet("""
            QProgressBar {
                background: #313244;
                border-radius: 2px;
            }
            QProgressBar::chunk {
                background: #89b4fa;
                border-radius: 2px;
            }
        """)
        layout.addWidget(self.slot_progress_bar, alignment=Qt.AlignCenter)

        # دکمه‌ها: مکث و گسترش
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(6)
        btn_layout.setContentsMargins(0, 2, 0, 0)

        self.btn_pause = QPushButton("⏸")
        self.btn_pause.setFixedSize(24, 24)
        self.btn_pause.setObjectName("mini_ctrl")
        self.btn_pause.clicked.connect(self._pw._on_pause_resume)
        self.btn_pause.setVisible(False)
        btn_layout.addWidget(self.btn_pause)

        self.btn_expand = QPushButton("⊞")
        self.btn_expand.setFixedSize(24, 24)
        self.btn_expand.setObjectName("mini_expand")
        self.btn_expand.setToolTip("Expand")
        self.btn_expand.clicked.connect(self._expand)
        btn_layout.addWidget(self.btn_expand)

        layout.addLayout(btn_layout)

        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet("""
            QPushButton#mini_ctrl {
                background: #313244;
                color: #cdd6f4;
                border: none;
                border-radius: 12px;
                font-size: 12px;
            }
            QPushButton#mini_ctrl:hover { background: #45475a; }
            QPushButton#mini_expand {
                background: transparent;
                color: #6c7086;
                border: none;
                border-radius: 12px;
                font-size: 14px;
            }
            QPushButton#mini_expand:hover { color: #89b4fa; }
        """)

    # ── Sync ──────────────────────────────────────────────────────────────

    def _sync(self):
        engine = self._pw.engine
        state = engine.state
        slot = engine.current_slot

        # آیکون
        icons = {"work": "🔥", "short_break": "☕", "long_break": "🌿",
                 "waiting": "⏸", "idle": "⚡", "finished": "✅"}
        if state == "waiting":
            self.lbl_icon.setText("⏸")
        elif slot:
            self.lbl_icon.setText(icons.get(slot["type"], "⚡"))
        else:
            self.lbl_icon.setText(icons.get(state, "⚡"))

        # متن تایمر
        if state in ("idle", "finished"):
            self.lbl_timer.setText("--:--")
            self.lbl_timer.setStyleSheet("color: #6c7086;")
        elif state == "waiting":
            self.lbl_timer.setText("⏳")
            self.lbl_timer.setStyleSheet("color: #f9e2af;")
        else:
            rem = engine.remaining_seconds()
            m, s = divmod(rem, 60)
            self.lbl_timer.setText(f"{m:02d}:{s:02d}")
            deadline_str = slot.get("deadline", "") if slot else ""
            color = "#cdd6f4"
            if deadline_str and slot and slot["type"] == "work":
                try:
                    from datetime import datetime, date
                    if datetime.fromisoformat(deadline_str).date() == date.today():
                        color = "#f38ba8"
                except Exception:
                    pass
            self.lbl_timer.setStyleSheet(f"color: {color};")

        # نوار داخلی (پیشرفت اسلات فعلی)
        if slot and state in ("running", "paused"):
            total_sec = slot["duration"] * 60
            if total_sec > 0:
                slot_percent = int(engine.elapsed_sec / total_sec * 100)
            else:
                slot_percent = 0
            self._animate_progress_bar(slot_percent)
        else:
            self._animate_progress_bar(0)

        # حلقه بیرونی (پیشرفت کل جلسه)
        prog_data = engine.session_progress()
        new_ring = prog_data["percent"]
        if new_ring != self._ring_progress:
            self._animate_ring(new_ring)

        # وضعیت دکمه مکث
        if state == "paused":
            self.btn_pause.setText("▶")
        elif state == "running":
            self.btn_pause.setText("⏸")

    def _sync_state(self, state: str):
        is_running = state in ("running", "paused")
        self.btn_pause.setVisible(is_running)
        self.btn_pause.setText("▶" if state == "paused" else "⏸")

    def _expand(self):
        self.hide()
        self._pw.move(self.pos().x(), self.pos().y())
        self._pw.show()
        self._pw.raise_()

    # ── Paint ─────────────────────────────────────────────────────────────

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        rect = self.rect()
        cfg = self._pw.db.get_config()
        alpha = 210 if cfg.get("widget_transparent_bg", True) else 255
        bg_color = QColor(30, 30, 46, alpha)

        # 1. پس‌زمینه دایره‌ای
        p.setBrush(bg_color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(rect)

        # 2. حاشیه نازک دور دایره
        p.setPen(QPen(QColor(69, 71, 90, 180), 1))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(rect.adjusted(1, 1, -1, -1))

        # 3. حلقه بیرونی (پیشرفت کل جلسه) – دقیقاً دور لبه‌ها
        if self._ring_progress > 0:
            angle = int(360 * self._ring_progress / 100.0)
            start_angle = -90 * 16      # شروع از بالا (ساعت ۱۲)
            span_angle = -angle * 16    # جهت عقربه‌های ساعت
            pen = QPen(QColor(166, 227, 161, 220), 4)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            # حلقه با فاصله ۲ پیکسل از لبه داخلی
            ring_rect = rect.adjusted(4, 4, -4, -4)
            p.drawArc(ring_rect, start_angle, span_angle)

    # ── Drag and close ────────────────────────────────────────────────────

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if e.buttons() == Qt.LeftButton:
            self.move(e.globalPos() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        self._pw.db.update_config(mini_widget_position=[self.pos().x(), self.pos().y()])

    def closeEvent(self, e):
        e.ignore()
        self._expand()