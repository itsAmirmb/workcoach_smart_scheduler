"""
base_dialog.py
──────────────
Base classes for frameless windows/dialogs in WorkCoach.

Usage
─────
    # به جای QDialog:
    from ui.base_dialog import BaseDialog
    class MyDialog(BaseDialog):
        def __init__(self, parent=None):
            super().__init__(parent, title="My Dialog", icon="🎯")
            # بقیه init...

    # به جای QMainWindow:
    from ui.base_dialog import BaseMainWindow
    class MyWindow(BaseMainWindow):
        def __init__(self, parent=None):
            super().__init__(parent, title="My Window", icon="🧠")

Design
──────
- Title bar کاملاً از تم می‌گیره (Theme._sheet_panel)
- Drag برای جابجایی پنجره
- دکمه‌های close/minimize/maximize با ObjectName برای QSS
- BaseDialog فقط close دارد (minimize/maximize اختیاریه)
- BaseMainWindow هر سه دکمه را دارد
"""

from __future__ import annotations
from PyQt5.QtWidgets import (
    QDialog, QMainWindow, QWidget,
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
)
from PyQt5.QtCore import Qt
from core.theme import Theme


# ─────────────────────────────────────────────────────────────────────────────
# Shared title bar builder
# ─────────────────────────────────────────────────────────────────────────────

def _build_title_bar(
    host: QWidget,
    title: str,
    icon: str,
    show_minimize: bool,
    show_maximize: bool,
) -> QWidget:
    """
    Title bar widget را می‌سازد و به host وصل می‌کند.
    host باید _drag_pos داشته باشد.
    """
    bar = QWidget()
    bar.setObjectName("custom_title_bar")
    bar.setFixedHeight(36)

    layout = QHBoxLayout(bar)
    layout.setContentsMargins(12, 0, 8, 0)
    layout.setSpacing(8)

    lbl_icon = QLabel(icon)
    lbl_icon.setStyleSheet("font-size:15px; background:transparent;")
    lbl_title = QLabel(title)
    lbl_title.setObjectName("title_bar_label")

    layout.addWidget(lbl_icon)
    layout.addWidget(lbl_title)
    layout.addStretch()

    if show_minimize:
        btn_min = QPushButton("─")
        btn_min.setFixedSize(32, 28)
        btn_min.setObjectName("title_btn")
        btn_min.setCursor(Qt.PointingHandCursor)
        btn_min.clicked.connect(host.showMinimized)
        layout.addWidget(btn_min)

    if show_maximize:
        btn_max = QPushButton("□")
        btn_max.setFixedSize(32, 28)
        btn_max.setObjectName("title_btn")
        btn_max.setCursor(Qt.PointingHandCursor)
        btn_max.clicked.connect(lambda: (
            host.showNormal() if host.isMaximized() else host.showMaximized()
        ))
        layout.addWidget(btn_max)

    btn_close = QPushButton("✕")
    btn_close.setFixedSize(32, 28)
    btn_close.setObjectName("title_btn_close")
    btn_close.setCursor(Qt.PointingHandCursor)
    btn_close.clicked.connect(host.close)
    layout.addWidget(btn_close)

    host._title_bar_widget = bar   # نگه‌داری رفرنس برای drag detection
    return bar


# ─────────────────────────────────────────────────────────────────────────────
# Drag mixin — shared between BaseDialog and BaseMainWindow
# ─────────────────────────────────────────────────────────────────────────────

class _DragMixin:
    """Drag-to-move برای پنجره‌های frameless."""

    def _init_drag(self):
        self._drag_pos = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            tb = getattr(self, "_title_bar_widget", None)
            if tb and tb.geometry().contains(event.pos()):
                self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() == Qt.LeftButton:
            self.move(event.globalPos() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)


# ─────────────────────────────────────────────────────────────────────────────
# BaseDialog  (جایگزین QDialog)
# ─────────────────────────────────────────────────────────────────────────────

class BaseDialog(_DragMixin, QDialog):
    """
    QDialog بدون title bar سیستم‌عامل.

    پارامترها
    ──────────
    title        : متن عنوان در title bar
    icon         : ایموجی یا کاراکتر آیکون
    show_minimize: نمایش دکمه minimize (پیش‌فرض False — دیالوگ‌ها معمولاً نیاز ندارن)
    """

    def __init__(
        self,
        parent=None,
        title: str  = "",
        icon: str   = "🧠",
        show_minimize: bool = False,
    ):
        QDialog.__init__(self, parent)
        self._init_drag()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        from main import app_icon; self.setWindowIcon(app_icon())

        # ── Root layout ───────────────────────────────────────────────────────
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(0, 0, 0, 0)
        self._root_layout.setSpacing(0)

        # Title bar
        self._root_layout.addWidget(
            _build_title_bar(self, title, icon, show_minimize, show_maximize=False)
        )

        # Content area — subclass adds widgets here via self.content_layout
        self._content_widget = QWidget()
        self._content_layout = QVBoxLayout(self._content_widget)
        self._content_layout.setContentsMargins(0, 0, 0, 0)
        self._content_layout.setSpacing(0)
        self._root_layout.addWidget(self._content_widget)

    @property
    def content_layout(self) -> QVBoxLayout:
        """Layout محتوای اصلی دیالوگ."""
        return self._content_layout

    def set_title(self, text: str):
        """تغییر عنوان title bar در زمان اجرا."""
        lbl = self._title_bar_widget.findChild(QLabel, "title_bar_label")
        if lbl:
            lbl.setText(text)


# ─────────────────────────────────────────────────────────────────────────────
# BaseMainWindow  (جایگزین QMainWindow — مثل panel.py)
# ─────────────────────────────────────────────────────────────────────────────

class BaseMainWindow(_DragMixin, QMainWindow):
    """
    QMainWindow بدون title bar سیستم‌عامل.
    دکمه‌های minimize / maximize / close را دارد.
    """

    def __init__(
        self,
        parent=None,
        title: str = "",
        icon: str  = "🧠",
    ):
        QMainWindow.__init__(self, parent)
        self._init_drag()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        from main import app_icon; self.setWindowIcon(app_icon())

        # ── Central widget wrapper ─────────────────────────────────────────────
        self._central = QWidget()
        self._central_layout = QVBoxLayout(self._central)
        self._central_layout.setContentsMargins(0, 0, 0, 0)
        self._central_layout.setSpacing(0)

        self._central_layout.addWidget(
            _build_title_bar(self, title, icon, show_minimize=True, show_maximize=True)
        )

        QMainWindow.setCentralWidget(self, self._central)

    def set_title(self, text: str):
        lbl = self._title_bar_widget.findChild(QLabel, "title_bar_label")
        if lbl:
            lbl.setText(text)

    def setCentralWidget(self, widget: QWidget):
        """
        اورراید setCentralWidget — ویجت را زیر title bar اضافه می‌کند.
        subclass ها همچنان می‌توانند setCentralWidget صدا بزنند.
        """
        # حذف ویجت قبلی محتوا (اگه بود)
        if self._central_layout.count() > 1:
            old = self._central_layout.takeAt(1)
            if old and old.widget():
                old.widget().setParent(None)
        self._central_layout.addWidget(widget)