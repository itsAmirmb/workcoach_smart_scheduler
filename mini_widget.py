from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QProgressBar, QMessageBox,
)
from PyQt5.QtCore import Qt, QTimer, QPoint, pyqtSignal, QObject, QRectF
from PyQt5.QtGui import QColor, QPainter, QPainterPath
from db_manager import DatabaseManager
from timer_engine import TimerEngine


class MiniWidget(QWidget):
    """
    Pill-shaped mini timer widget.
    Owned and driven by DesktopWidget — shares engine/db references.

    Layout (left → right):
      [slot icon]  [MM:SS]  [⏸/▶]  [⊞ expand]
    """

    def __init__(self, parent_widget: "DesktopWidget"):
        super().__init__()
        self._pw = parent_widget   # DesktopWidget — برای دسترسی به engine/db
        self._drag_pos = QPoint()

        self._setup_window()
        self._setup_ui()
        self._sync()

    # ── Window flags ──────────────────────────────────────────────────────────

    def _setup_window(self):
        cfg = self._pw.db.get_config()
        flags = Qt.FramelessWindowHint | Qt.Tool
        if cfg.get("widget_always_on_top", True):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setWindowOpacity(cfg.get("widget_opacity", 0.92))
        self.setFixedHeight(52)
        self.setMinimumWidth(200)

    # ── UI ────────────────────────────────────────────────────────────────────

    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 10, 0)
        layout.setSpacing(10)

        # Slot type icon
        self.lbl_icon = QLabel("⚡")
        self.lbl_icon.setFixedWidth(22)
        self.lbl_icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_icon)

        # Timer
        self.lbl_timer = QLabel("--:--")
        self.lbl_timer.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_timer)

        # Session progress bar — thin pill under timer
        self.prog = QProgressBar()
        self.prog.setRange(0, 100)
        self.prog.setValue(0)
        self.prog.setTextVisible(False)
        self.prog.setFixedSize(48, 4)
        layout.addWidget(self.prog)

        layout.addStretch()

        # Pause / Resume
        self.btn_pause = QPushButton("⏸")
        self.btn_pause.setFixedSize(30, 30)
        self.btn_pause.setObjectName("mini_ctrl")
        self.btn_pause.clicked.connect(self._pw._on_pause_resume)
        self.btn_pause.setVisible(False)
        layout.addWidget(self.btn_pause)

        # Expand → back to full widget
        self.btn_expand = QPushButton("⊞")
        self.btn_expand.setFixedSize(30, 30)
        self.btn_expand.setObjectName("mini_expand")
        self.btn_expand.setToolTip("Expand widget")
        self.btn_expand.clicked.connect(self._expand)
        layout.addWidget(self.btn_expand)

        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet("""
            QWidget {
                color: #cdd6f4;
                font-family: 'Segoe UI';
            }
            QLabel {
                background: transparent;
                font-size: 13px;
                color: #cdd6f4;
            }
            QPushButton#mini_ctrl {
                background: #313244;
                color: #cdd6f4;
                border: none;
                border-radius: 15px;
                font-size: 14px;
            }
            QPushButton#mini_ctrl:hover { background: #45475a; }
            QPushButton#mini_expand {
                background: transparent;
                color: #6c7086;
                border: none;
                border-radius: 15px;
                font-size: 16px;
            }
            QPushButton#mini_expand:hover { color: #89b4fa; }
            QProgressBar {
                background: #313244;
                border-radius: 2px;
            }
            QProgressBar::chunk {
                background: #a6e3a1;
                border-radius: 2px;
            }
        """)

    # ── Sync با engine ────────────────────────────────────────────────────────

    def _sync(self):
        """هر 500ms توسط DesktopWidget._refresh_ui صدا زده میشه."""
        engine = self._pw.engine
        state  = engine.state
        slot   = engine.current_slot

        # Icon
        icons = {"work": "🔥", "short_break": "☕", "long_break": "🌿",
                 "waiting": "⏸", "idle": "⚡", "finished": "✅"}
        if state == "waiting":
            self.lbl_icon.setText("⏸")
        elif slot:
            self.lbl_icon.setText(icons.get(slot["type"], "⚡"))
        else:
            self.lbl_icon.setText(icons.get(state, "⚡"))

        # Timer
        if state in ("idle", "finished"):
            self.lbl_timer.setText("--:--")
            self.lbl_timer.setStyleSheet(
                "font-size:16px; font-weight:bold; color:#6c7086; background:transparent;")
        elif state == "waiting":
            self.lbl_timer.setText("⏳")
            self.lbl_timer.setStyleSheet(
                "font-size:16px; font-weight:bold; color:#f9e2af; background:transparent;")
        else:
            rem  = engine.remaining_seconds()
            m, s = divmod(rem, 60)
            self.lbl_timer.setText(f"{m:02d}:{s:02d}")
            # deadline today → red
            deadline_str = slot.get("deadline", "") if slot else ""
            color = "#cdd6f4"
            if deadline_str and slot and slot["type"] == "work":
                try:
                    from datetime import datetime, date
                    if datetime.fromisoformat(deadline_str).date() == date.today():
                        color = "#f38ba8"
                except Exception:
                    pass
            self.lbl_timer.setStyleSheet(
                f"font-size:16px; font-weight:bold; color:{color}; background:transparent;")

        # Progress bar
        if slot and state in ("running", "paused"):
            total = slot["duration"] * 60
            self.prog.setValue(min(100, int(engine.elapsed_sec / max(total, 1) * 100)))
        else:
            prog_data = engine.session_progress()
            self.prog.setValue(prog_data["percent"])

        # Resize width to content
        self._fit_width()

    def _sync_state(self, state: str):
        """توسط DesktopWidget._apply_state صدا زده میشه."""
        is_running = state in ("running", "paused")
        self.btn_pause.setVisible(is_running)
        self.btn_pause.setText("▶" if state == "paused" else "⏸")

    def _fit_width(self):
        """عرض رو بر اساس محتوا تنظیم کن."""
        w = 14 + 22 + 10 + self.lbl_timer.sizeHint().width() + 10 + 48 + 10
        if self.btn_pause.isVisible():
            w += 30 + 10
        w += 30 + 10 + 10   # expand button + margins
        self.setFixedWidth(max(200, w))

    # ── Expand ────────────────────────────────────────────────────────────────

    def _expand(self):
        """برگشت به DesktopWidget."""
        self.hide()
        # DesktopWidget رو کنار mini نشون بده
        mini_pos = self.pos()
        self._pw.move(mini_pos.x(), mini_pos.y())
        self._pw.show()
        self._pw.raise_()

    # ── Paint — pill shape ────────────────────────────────────────────────────

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 26, 26)   # pill کامل
        cfg   = self._pw.db.get_config()
        alpha = 210 if cfg.get("widget_transparent_bg", True) else 255
        p.fillPath(path, QColor(30, 30, 46, alpha))
        # Border ظریف
        from PyQt5.QtGui import QPen
        p.setPen(QPen(QColor(69, 71, 90, 180), 1))
        p.drawPath(path)

    # ── Drag ──────────────────────────────────────────────────────────────────

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if e.buttons() == Qt.LeftButton:
            self.move(e.globalPos() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        pos = self.pos()
        self._pw.db.update_config(mini_widget_position=[pos.x(), pos.y()])

    def closeEvent(self, e):
        e.ignore()
        self._expand()