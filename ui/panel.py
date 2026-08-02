"""
panel.py
────────
WorkCoach Management Panel

ManagementPanel = هسته اصلی (window، title bar، drag، _apply_style)
منطق هر تب در mixin های جداگانه:
  • panel_tasks_mixin.py   ← Tasks tab + bulk actions + category actions
  • panel_stats_mixin.py   ← Stats tab + day plan + ranking
  • panel_settings_mixin.py ← Settings tab + save + theme toggle
"""

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTabWidget,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QPixmap

from core.db_manager import DatabaseManager
from core.smart_scheduler import SmartScheduler
from core.theme import Theme

from ui.panel_tasks_mixin    import TasksMixin
from ui.panel_stats_mixin    import StatsMixin
from ui.panel_settings_mixin import SettingsMixin


# ══════════════════════════════════════════════════════════════════════════════
# Management Panel
# ══════════════════════════════════════════════════════════════════════════════

class ManagementPanel(TasksMixin, StatsMixin, SettingsMixin, QMainWindow):

    def __init__(self, db: DatabaseManager, scheduler: SmartScheduler = None, widget_ref=None):
        super().__init__()
        self.db         = db
        Theme.apply(db)
        self.scheduler  = scheduler or SmartScheduler(db)
        if self.db.get_config().get("debug_enabled", False):
            from debug.debug_scheduler import dump_scheduler_debug
            dump_scheduler_debug(self.db, self.scheduler)
        self.widget_ref = widget_ref
        self._group_widgets: list = []
        self._selected_ids: set = set()
        self._drag_pos = None

        self.setWindowTitle("WorkCoach — Management Panel")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setMinimumSize(900, 700)

        # ── Central widget با title bar سفارشی ──────────────────────────────
        central = QWidget()
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_title_bar())

        tabs = QTabWidget()
        tabs.addTab(self._build_tasks_tab(),    "📋 Tasks")
        tabs.addTab(self._build_stats_tab(),    "📊 Stats")
        tabs.addTab(self._build_logs_tab(),     "🗒️ Session Log")
        tabs.addTab(self._build_settings_tab(), "⚙️ Settings")
        root_layout.addWidget(tabs)

        self.setCentralWidget(central)
        self._apply_style()
        self.resize(920, 640)

    # ── Title Bar ─────────────────────────────────────────────────────────────

    def _build_title_bar(self) -> QWidget:
        """Title bar سفارشی با رنگ تم."""
        bar = QWidget()
        bar.setObjectName("custom_title_bar")
        bar.setFixedHeight(36)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(8)

        lbl_icon = QLabel()
        from main import app_icon
        pixmap = app_icon().pixmap(24, 24)
        lbl_icon.setPixmap(pixmap)
        lbl_icon.setStyleSheet("background:transparent;")
        lbl_title = QLabel("WorkCoach — Management Panel")
        lbl_title.setObjectName("title_bar_label")

        layout.addWidget(lbl_icon)
        layout.addWidget(lbl_title)
        layout.addStretch()

        btn_min   = QPushButton("─")
        btn_max   = QPushButton("□")
        btn_close = QPushButton("✕")

        for btn in (btn_min, btn_max, btn_close):
            btn.setFixedSize(32, 28)
            btn.setObjectName("title_btn")
            btn.setCursor(Qt.PointingHandCursor)

        btn_close.setObjectName("title_btn_close")

        btn_min.clicked.connect(self.showMinimized)
        btn_max.clicked.connect(self._toggle_maximize)
        btn_close.clicked.connect(self.close)

        layout.addWidget(btn_min)
        layout.addWidget(btn_max)
        layout.addWidget(btn_close)

        self._title_bar = bar
        return bar

    def _toggle_maximize(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    # ── Window drag ───────────────────────────────────────────────────────────

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if hasattr(self, '_title_bar') and self._title_bar.geometry().contains(event.pos()):
                self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() == Qt.LeftButton:
            self.move(event.globalPos() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    # ── Logs Tab ──────────────────────────────────────────────────────────────

    def _build_logs_tab(self) -> QWidget:
        from ui.session_log_dialog import build_session_log_widget
        self._logs_widget = build_session_log_widget(self.db.event_logger, db=self.db, parent=self)
        return self._logs_widget

    # ── Style ─────────────────────────────────────────────────────────────────

    def _apply_style(self):
        self.setStyleSheet(Theme.get("panel"))

        if hasattr(self, "_logs_widget") and self._logs_widget is not None:
            self._logs_widget.refresh_theme()

        p = Theme.color
        self.deadline_table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {p('bg_base')};
                alternate-background-color: {p('bg_card_alt')};
                color: {p('text')};
                gridline-color: {p('border')};
                selection-background-color: {p('bg_surface1')};
            }}
            QTableWidget::item {{ color: {p('text')}; padding: 5px; }}
            QTableWidget::item:selected {{ background-color: {p('bg_surface1')}; }}
            QHeaderView::section {{
                background-color: {p('bg_surface0')};
                color: {p('accent')};
                padding: 6px; border: none;
            }}
            QTableCornerButton::section {{
                background-color: {p('bg_surface0')}; border: none;
            }}
            QProgressBar {{
                background-color: {p('bg_surface0')};
                border-radius: 3px; text-align: center; color: {p('text')};
            }}
            QProgressBar::chunk {{
                background-color: {p('accent')}; border-radius: 3px;
            }}
        """)

        sort_btn_base = (
            f"QPushButton[objectName='sort_btn'] {{"
            f"  background:{Theme.color('bg_surface0')}; color:{Theme.color('text_sub')};"
            f"  border:1px solid {Theme.color('border')}; border-radius:5px;"
            f"  padding:2px 10px; font-size:12px;"
            f"}}"
            f"QPushButton[objectName='sort_btn']:hover {{"
            f"  background:{Theme.color('bg_surface1')}; color:{Theme.color('text')};"
            f"}}"
            f"QPushButton[objectName='sort_btn_active'] {{"
            f"  background:{Theme.color('accent')}; color:{Theme.color('bg_base')};"
            f"  border:1px solid {Theme.color('accent')}; border-radius:5px;"
            f"  padding:2px 10px; font-size:12px; font-weight:bold;"
            f"}}"
        )
        if hasattr(self, '_sort_btns'):
            for btn in self._sort_btns.values():
                btn.setStyleSheet(sort_btn_base)

        if hasattr(self, '_stats_toolbar_frame'):
            self._stats_toolbar_frame.setStyleSheet(
                f"QFrame{{background:{Theme.color('bg_card_alt')};"
                f"border-bottom:1px solid {Theme.color('border')};padding:0px;}}"
            )

        if hasattr(self, '_sort_bar'):
            self._sort_bar.setStyleSheet(
                f"QFrame#sort_bar{{background:{Theme.color('bg_card_alt')};"
                f"border-radius:8px;border:1px solid {Theme.color('border')};padding:0px;}}"
            )

        if hasattr(self, '_stats_tabs'):
            self._stats_tabs.setStyleSheet(f"""
                QTabWidget::pane {{ border: none; background: transparent; }}
                QTabBar::tab {{
                    background: {Theme.color('bg_card_alt')};
                    color: {Theme.color('text_sub')};
                    border: none;
                    border-right: 2px solid {Theme.color('border')};
                    padding: 14px 10px; font-size: 12px;
                    min-width: 36px; min-height: 70px;
                }}
                QTabBar::tab:selected {{
                    background: {Theme.color('bg_surface1')};
                    color: {Theme.color('accent')};
                    border-right: 2px solid {Theme.color('accent')};
                    font-weight: bold;
                }}
                QTabBar::tab:hover:!selected {{
                    background: {Theme.color('bg_surface0')};
                    color: {Theme.color('text')};
                }}
            """)