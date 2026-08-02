"""
theme.py
────────
Centralized theme system for WorkCoach.

Usage
─────
    from core.theme import Theme

    # One-time init (reads db.get_config()["theme"])
    Theme.apply(db)

    # Get a stylesheet for a specific component
    self.setStyleSheet(Theme.get("dialog"))
    self.setStyleSheet(Theme.get("panel"))
    self.setStyleSheet(Theme.get("widget"))
    self.setStyleSheet(Theme.get("msg"))

    # Get a raw color token
    Theme.color("bg_base")      # → "#1e1e2e"  or  "#ffffff"

    # Check current mode
    Theme.is_dark()             # → True / False

    # Change at runtime (e.g. from settings toggle)
    Theme.set_mode("light", db)

    # Convenience: stylesheet for dynamic inline style strings
    Theme.inline("color", "text_muted")   # → "color:#6c7086;"

Design notes
────────────
- Backend (db_manager) already has a "theme" key in DEFAULT_CONFIG → no backend change.
- All color tokens mirror the existing Catppuccin-Mocha dark palette; the light
  palette uses Catppuccin-Latte equivalents so the accent colors stay consistent.
- Calling Theme.apply(db) is idempotent — safe to call on every widget init.
"""

from __future__ import annotations
from typing import Literal
from PyQt5.QtGui import QColor

# ─────────────────────────────────────────────────────────────────────────────
# Palettes
# ─────────────────────────────────────────────────────────────────────────────

_DARK: dict[str, str] = {
    # Backgrounds
    "bg_base":      "#1e1e2e",   # main window / dialog bg
    "bg_mantle":    "#181825",   # sidebar, stat bars
    "bg_surface0":  "#313244",   # card, input, tab bg
    "bg_surface1":  "#45475a",   # hover bg, groove
    "bg_surface2":  "#585b70",   # active/pressed, scrollbar handle hover
    "bg_card_alt":  "#252535",   # alternate card bg (day_card, etc.)
    "bg_row_hover": "#252535",   # task row hover

    # Borders
    "border":       "#313244",
    "border_focus": "#45475a",
    "border_subtle":"#2a2a3e",

    # Text
    "text":         "#cdd6f4",   # primary text
    "text_sub":     "#a6adc8",   # secondary / subtitle
    "text_muted":   "#7f849c",   # meta / hints
    "text_faint":   "#6c7086",   # very faint / disabled

    # Accents
    "accent":       "#89b4fa",   # blue — primary accent
    "accent_text":  "#1e1e2e",   # text ON accent buttons

    # Semantic
    "green":        "#a6e3a1",
    "peach":        "#fab387",
    "red":          "#f38ba8",
    "lavender":     "#cba6f7",
    "teal":         "#94e2d5",
    "yellow":       "#f9e2af",
    "maroon":       "#eba0ac",

    # Priority accent bar left-border
    "accent_left":  "#89b4fa",
}

_LIGHT: dict[str, str] = {
    # Catppuccin-Latte equivalents
    "bg_base":      "#eff1f5",
    "bg_mantle":    "#e6e9ef",
    "bg_surface0":  "#ccd0da",
    "bg_surface1":  "#bcc0cc",
    "bg_surface2":  "#acb0be",
    "bg_card_alt":  "#dce0e8",
    "bg_row_hover": "#dce0e8",

    "border":       "#ccd0da",
    "border_focus": "#bcc0cc",
    "border_subtle":"#d0d4e0",

    "text":         "#4c4f69",
    "text_sub":     "#5c5f77",
    "text_muted":   "#6c6f85",
    "text_faint":   "#9ca0b0",

    "accent":       "#1e66f5",
    "accent_text":  "#eff1f5",

    "green":        "#40a02b",
    "peach":        "#fe640b",
    "red":          "#d20f39",
    "lavender":     "#7287fd",
    "teal":         "#179299",
    "yellow":       "#df8e1d",
    "maroon":       "#e64553",

    "accent_left":  "#1e66f5",
}


# ─────────────────────────────────────────────────────────────────────────────
# Theme singleton
# ─────────────────────────────────────────────────────────────────────────────

class Theme:
    _mode: Literal["dark", "light"] = "dark"
    _p: dict[str, str] = _DARK        # active palette

    # ── Init / switch ─────────────────────────────────────────────────────────

    @classmethod
    def apply(cls, db) -> None:
        """Read theme from config and activate it. Call once at startup."""
        mode = db.get_config().get("theme", "dark")
        cls._activate(mode)

    @classmethod
    def set_mode(cls, mode: Literal["dark", "light"], db=None) -> None:
        """Switch theme at runtime and optionally persist to DB."""
        cls._activate(mode)
        if db is not None:
            db.update_config(theme=mode)

    @classmethod
    def _activate(cls, mode: str) -> None:
        cls._mode = "light" if mode == "light" else "dark"
        cls._p    = _LIGHT if cls._mode == "light" else _DARK

    # ── Query ─────────────────────────────────────────────────────────────────

    @classmethod
    def is_dark(cls) -> bool:
        return cls._mode == "dark"

    @classmethod
    def color(cls, token: str) -> str:
        """Return hex color for a palette token."""
        return cls._p.get(token, "#ff0000")   # red = missing token = bug
    
    @classmethod
    def qcolor(cls, token: str, alpha: int = 255) -> "QColor":
        from PyQt5.QtGui import QColor
        c = QColor(cls._p.get(token, "#ff0000"))
        if alpha != 255:
            c.setAlpha(alpha)
        return c

    @classmethod
    def inline(cls, prop: str, token: str) -> str:
        """Shorthand for inline style string, e.g. Theme.inline('color','text_muted')."""
        return f"{prop}:{cls._p.get(token, '#ff0000')};"

    # ── Priority colors (theme-aware) ─────────────────────────────────────────

    @classmethod
    def priority_colors(cls) -> dict[int, str]:
        """Same accent hues in both themes."""
        return {
            1: cls._p["green"],
            2: cls._p["accent"],
            3: cls._p["peach"],
            4: cls._p["red"],
        }

    # ─────────────────────────────────────────────────────────────────────────
    # Stylesheets
    # ─────────────────────────────────────────────────────────────────────────

    @classmethod
    def get(cls, component: str) -> str:
        """
        Return a ready-to-use QSS string for the given component.

        Components:
            "msg"       — QMessageBox / QInputDialog
            "dialog"    — Generic QDialog (session_review, pause_reason, etc.)
            "panel"     — ManagementPanel (QMainWindow)
            "widget"    — DesktopWidget outer shell
            "switcher"  — WorkspaceSwitcher dialog
            "setup"     — PlannerSetupDialog
            "slot_order"— SlotOrderDialog
            "log"       — SessionLogDialog
            "scrollbar" — Scrollbar-only snippet (append to any sheet)
        """
        builders = {
            "msg":        cls._sheet_msg,
            "dialog":     cls._sheet_dialog,
            "panel":      cls._sheet_panel,
            "widget":     cls._sheet_widget,
            "switcher":   cls._sheet_switcher,
            "setup":      cls._sheet_setup,
            "slot_order": cls._sheet_slot_order,
            "log":        cls._sheet_log,
            "scrollbar":  cls._sheet_scrollbar,
        }
        fn = builders.get(component)
        if fn is None:
            raise ValueError(f"Theme.get(): unknown component '{component}'")
        return fn()

    # ── msg ───────────────────────────────────────────────────────────────────

    @classmethod
    def _sheet_msg(cls) -> str:
        p = cls._p
        return f"""
    QMessageBox, QInputDialog, QDialog {{
        background:{p['bg_base']}; color:{p['text']}; font-family:'Segoe UI';
    }}
    QLabel      {{ background:transparent; color:{p['text']}; }}
    QLineEdit   {{
        background:{p['bg_surface0']}; color:{p['text']};
        border:1px solid {p['border_focus']}; border-radius:6px; padding:6px;
    }}
    QPushButton {{
        background:{p['bg_surface0']}; color:{p['text']}; border:none;
        border-radius:6px; padding:6px 16px;
    }}
    QPushButton:hover   {{ background:{p['bg_surface1']}; }}
    QPushButton:default {{
        background:{p['accent']}; color:{p['accent_text']}; font-weight:bold;
    }}
"""

    # ── dialog ────────────────────────────────────────────────────────────────

    @classmethod
    def _sheet_dialog(cls) -> str:
        p = cls._p
        return cls._sheet_titlebar() + f"""
    QDialog, QWidget    {{ background:{p['bg_base']}; color:{p['text']}; font-family:'Segoe UI'; }}
    QScrollArea         {{ background:transparent; border:none; }}
    QLabel              {{ background:transparent; color:{p['text']}; }}
    QLabel#subtitle     {{ color:{p['text_sub']}; font-size:13px; }}
    QLabel#task_info    {{ color:{p['text_muted']}; font-size:11px; }}
    QLabel#lbl_status   {{
        color:{p['green']}; font-size:12px;
        background:{p['bg_mantle']}; border-radius:6px; padding:6px;
    }}
    QLabel#pct_lbl      {{ color:{p['accent']}; }}
    QFrame#task_frame   {{
        background:{p['bg_surface0']}; border-radius:10px; padding:10px;
    }}
    QSlider::groove:horizontal {{
        height:6px; background:{p['bg_surface1']}; border-radius:3px;
    }}
    QSlider::handle:horizontal {{
        background:{p['accent']}; width:18px; height:18px; margin:-6px 0; border-radius:9px;
    }}
    QSlider::sub-page:horizontal          {{ background:{p['accent']}; border-radius:3px; }}
    QSlider:disabled::handle:horizontal   {{ background:{p['bg_surface1']}; }}
    QSlider:disabled::sub-page:horizontal {{ background:{p['bg_surface0']}; }}
    QPushButton#btn_primary {{
        background:{p['accent']}; color:{p['accent_text']}; border:none;
        border-radius:8px; padding:10px 24px; font-size:13px; font-weight:bold;
    }}
    QPushButton#btn_primary:hover  {{ background:{p['accent']}; opacity:0.85; }}
    QPushButton#btn_secondary {{
        background:{p['bg_surface1']}; color:{p['text']}; border:none;
        border-radius:8px; padding:10px 24px; font-size:13px;
    }}
    QPushButton#btn_secondary:hover {{ background:{p['bg_surface2']}; }}
    QPushButton#btn_edit {{
        background:{p['bg_surface0']}; color:{p['peach']};
        border:1px solid {p['border_focus']}; border-radius:8px;
        padding:10px 20px; font-size:13px;
    }}
    QPushButton#btn_edit:hover {{ background:{p['bg_surface1']}; }}
    QLabel#title    {{ color:{p['accent']}; }}
    QLabel#dur      {{ color:{p['peach']}; font-size:12px; font-weight:bold; }}
    QPushButton#reason_btn {{
        background:{p['bg_surface0']}; color:{p['text']};
        border:1px solid {p['border_focus']}; border-radius:10px;
        padding:14px 10px; font-size:13px; min-height:52px;
    }}
    QPushButton#reason_btn:hover {{
        background:{p['bg_surface1']}; border-color:{p['accent']}; color:{p['accent']};
    }}
    QPushButton#btn_skip {{
        background:transparent; color:{p['text_faint']};
        border:none; font-size:11px; padding:4px 10px;
    }}
    QPushButton#btn_skip:hover {{ color:{p['text_sub']}; }}
"""

    # ── panel ─────────────────────────────────────────────────────────────────

    @classmethod
    def _sheet_panel(cls) -> str:
        p = cls._p
        return cls._sheet_titlebar() + f"""
    QMainWindow, QWidget {{
        background:{p['bg_base']}; color:{p['text']};
        font-family:'Segoe UI'; font-size:13px;
    }}
    QTabWidget::pane   {{ border:1px solid {p['border']}; border-radius:6px; }}
    QTabBar::tab       {{
        background:{p['bg_surface0']}; color:{p['text_sub']};
        padding:8px 20px; border-radius:4px; margin-right:2px;
    }}
    QTabBar::tab:selected {{ background:{p['bg_surface1']}; color:{p['text']}; }}
    QLabel#overview_bar {{
        background:{p['bg_mantle']}; border-radius:8px;
        padding:8px 14px; color:{p['text_sub']}; font-size:12px;
    }}
    QFrame#task_row {{
        background:{p['bg_base']}; border-radius:8px;
        border:1px solid {p['border_subtle']};
    }}
    QFrame#task_row:hover {{
        background:{p['bg_row_hover']}; border-color:{p['border']};
    }}
    QPushButton#task_action_btn {{
        background:transparent; color:{p['text_muted']};
        border:none; border-radius:6px; font-size:14px;
    }}
    QPushButton#task_action_btn:hover {{
        background:{p['bg_surface0']}; color:{p['text']};
    }}
    QLabel#task_meta   {{ color:{p['text_muted']}; font-size:11px; background:transparent; }}
    QProgressBar#task_prog_bar {{ background:{p['bg_surface0']}; border-radius:3px; }}
    QProgressBar#task_prog_bar::chunk {{ background:{p['accent']}; border-radius:3px; }}
    QPushButton#group_btn {{
        background:transparent; color:{p['text_muted']};
        border:none; border-radius:6px; font-size:13px;
    }}
    QPushButton#group_btn:hover {{
        background:{p['bg_surface0']}; color:{p['text']};
    }}
    QPushButton#group_btn_danger {{
        background:transparent; color:{p['text_muted']};
        border:none; border-radius:6px; font-size:13px;
    }}
    QPushButton#group_btn_danger:hover {{ color:{p['red']}; }}
    QPushButton#btn_primary {{
        background:{p['accent']}; color:{p['accent_text']}; border:none;
        border-radius:8px; padding:7px 16px; font-weight:bold;
    }}
    QPushButton#btn_primary:hover  {{ background:{p['accent']}; }}
    QPushButton#btn_secondary {{
        background:{p['bg_surface0']}; color:{p['text']};
        border:none; border-radius:8px; padding:7px 14px;
    }}
    QPushButton#btn_secondary:hover {{ background:{p['bg_surface1']}; }}
    QGroupBox {{
        border:1px solid {p['border']}; border-radius:8px;
        margin-top:12px; padding:12px; color:{p['accent']}; font-weight:bold;
    }}
    QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QTextEdit, QDateTimeEdit {{
        background:{p['bg_surface0']}; color:{p['text']};
        border:1px solid {p['border_focus']}; border-radius:6px; padding:5px;
    }}
    QComboBox QAbstractItemView {{
        background:{p['bg_surface0']}; color:{p['text']};
        selection-background-color:{p['bg_surface1']};
    }}
    QLabel#lbl_stats {{
        background:{p['bg_mantle']}; border-radius:8px;
        padding:12px; color:{p['text']}; font-size:13px;
    }}
    QTableWidget {{
        background:{p['bg_base']}; color:{p['text']};
        gridline-color:{p['border']}; border:1px solid {p['border_focus']};
    }}
    QHeaderView::section {{
        background:{p['bg_surface0']}; color:{p['text']};
        border:1px solid {p['border']}; padding:4px;
    }}
    QTableWidget::item:selected {{
        background:{p['bg_surface1']}; color:{p['text']};
    }}
    QCheckBox#task_select_chk::indicator {{
        width:14px; height:14px; border-radius:4px;
        border:1px solid {p['border_focus']};
        background:{p['bg_surface0']};
    }}
    QCheckBox#task_select_chk::indicator:checked {{
        background:{p['accent']}; border-color:{p['accent']};
    }}
    QCheckBox#group_checkbox::indicator {{
        width:14px; height:14px; border-radius:4px;
        border:1px solid {p['border_focus']};
        background:{p['bg_surface0']};
    }}
    QCheckBox#group_checkbox::indicator:checked {{
        background:{p['accent']}; border-color:{p['accent']};
    }}
    QCheckBox {{ color:{p['text']}; }}
    QSplitter::handle {{ background:{p['bg_surface0']}; border-radius:3px; }}
    QSplitter::handle:hover {{ background:{p['bg_surface1']}; }}
    {cls._sheet_scrollbar()}
"""

    # ── widget ────────────────────────────────────────────────────────────────

    @classmethod
    def _sheet_widget(cls) -> str:
        p = cls._p
        return f"""
    QWidget {{ color:{p['text']}; font-family:'Segoe UI'; }}
    QMessageBox {{
        background:{p['bg_base']}; color:{p['text']}; font-family:'Segoe UI';
    }}
    QLabel      {{ background:transparent; color:{p['text']}; }}
    QPushButton {{
        background:{p['bg_surface0']}; color:{p['text']}; border:none;
        border-radius:6px; padding:6px 16px;
    }}
    QPushButton:hover   {{ background:{p['bg_surface1']}; }}
    QPushButton:default {{
        background:{p['accent']}; color:{p['accent_text']}; font-weight:bold;
    }}
"""

    # ── switcher ──────────────────────────────────────────────────────────────

    @classmethod
    def _sheet_switcher(cls) -> str:
        p = cls._p
        return cls._sheet_titlebar() + f"""
    QDialog, QWidget {{ background:{p['bg_base']}; color:{p['text']}; font-family:'Segoe UI'; }}
    QPushButton#btn_primary {{
        background:{p['accent']}; color:{p['accent_text']}; border:none;
        border-radius:8px; padding:8px 20px; font-size:13px; font-weight:bold;
    }}
    QPushButton#btn_secondary {{
        background:{p['bg_surface0']}; color:{p['text']}; border:none;
        border-radius:8px; padding:8px 16px; font-size:13px;
    }}
    QPushButton#btn_secondary:hover {{ background:{p['bg_surface1']}; }}
    QLabel {{ background:transparent; color:{p['text']}; }}
    {cls._sheet_scrollbar()}
"""

    # ── setup ─────────────────────────────────────────────────────────────────

    @classmethod
    def _sheet_setup(cls) -> str:
        p = cls._p
        return cls._sheet_titlebar() + f"""
    QDialog, QWidget, QScrollArea {{
        background:{p['bg_base']}; color:{p['text']}; font-family:'Segoe UI';
    }}
    QLabel                       {{ background:transparent; color:{p['text']}; }}
    QLabel#h2  {{ font-size:13px; font-weight:bold; color:{p['text']}; }}
    QLabel#sub {{ font-size:12px; color:{p['text_sub']}; }}
    QGroupBox  {{
        border:1px solid {p['border']}; border-radius:8px;
        margin-top:10px; padding:10px; color:{p['accent']}; font-weight:bold;
    }}
    QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QDateTimeEdit, QTextEdit {{
        background:{p['bg_surface0']}; color:{p['text']};
        border:1px solid {p['border_focus']}; border-radius:6px; padding:5px;
    }}
    QSlider::groove:horizontal {{ height:6px; background:{p['bg_surface1']}; border-radius:3px; }}
    QSlider::handle:horizontal {{
        background:{p['accent']}; width:14px; height:14px; margin:-4px 0; border-radius:7px;
    }}
    QSlider::sub-page:horizontal {{ background:{p['accent']}; border-radius:3px; }}
    QCheckBox {{ color:{p['text']}; }}
    QPushButton#btn_primary {{
        background:{p['accent']}; color:{p['accent_text']}; border:none;
        border-radius:8px; padding:8px 20px; font-size:13px; font-weight:bold;
    }}
    QPushButton#btn_secondary {{
        background:{p['bg_surface0']}; color:{p['text']}; border:none;
        border-radius:8px; padding:8px 16px; font-size:13px;
    }}
    QPushButton#btn_secondary:hover {{ background:{p['bg_surface1']}; }}
    QTabWidget::pane {{ border:1px solid {p['border']}; border-radius:6px; }}
    QTabBar::tab     {{
        background:{p['bg_surface0']}; color:{p['text_sub']};
        padding:8px 16px; border-radius:4px; margin-right:2px;
    }}
    QTabBar::tab:selected {{ background:{p['bg_surface1']}; color:{p['text']}; }}
    QFrame#info_card {{
        background:{p['bg_card_alt']}; border-radius:10px;
        border-left:3px solid {p['accent']};
    }}
    QProgressBar {{ background:{p['bg_surface0']}; border-radius:3px; }}
    QProgressBar::chunk {{ background:{p['accent']}; border-radius:3px; }}
    {cls._sheet_scrollbar()}
"""

    # ── slot_order ────────────────────────────────────────────────────────────

    @classmethod
    def _sheet_slot_order(cls) -> str:
        p = cls._p
        return cls._sheet_titlebar() + f"""
    QDialog, QWidget {{
        background:{p['bg_base']}; color:{p['text']}; font-family:'Segoe UI';
    }}
    QComboBox {{
        background:{p['bg_surface0']}; color:{p['text']};
        border:1px solid {p['border_focus']}; border-radius:6px; padding:5px;
    }}
    QComboBox QAbstractItemView {{
        background:{p['bg_surface0']}; color:{p['text']};
        selection-background-color:{p['bg_surface1']};
    }}
    QPushButton#btn_primary {{
        background:{p['accent']}; color:{p['accent_text']}; border:none;
        border-radius:8px; padding:8px 20px; font-weight:bold;
    }}
    QPushButton#btn_secondary {{
        background:{p['bg_surface0']}; color:{p['text']}; border:none;
        border-radius:8px; padding:8px 16px;
    }}
    QPushButton#btn_secondary:hover {{ background:{p['bg_surface1']}; }}
    QPushButton#btn_move {{
        background:{p['bg_surface1']}; color:{p['text']}; border:none;
        border-radius:6px; font-size:12px;
    }}
    QPushButton#btn_move:hover   {{ background:{p['bg_surface2']}; }}
    QPushButton#btn_move:disabled {{
        color:{p['bg_surface0']}; background:{p['bg_card_alt']};
    }}
    QLabel#title {{
        font-size:15px; font-weight:bold; color:{p['text']};
    }}
    QListWidget {{
        background:{p['bg_mantle']}; border:1px solid {p['border']};
        border-radius:8px; outline:none;
    }}
    QListWidget::item {{ color:{p['text']}; }}
    QListWidget::item:selected {{
        background:{p['bg_surface1']}; color:{p['text']};
    }}
    {cls._sheet_scrollbar()}
"""

    # ── log ───────────────────────────────────────────────────────────────────

    @classmethod
    def _sheet_log(cls) -> str:
        p = cls._p
        return cls._sheet_titlebar() + f"""
    QDialog, QWidget       {{ background:{p['bg_base']}; color:{p['text']}; font-family:'Segoe UI'; }}
    QTabBar::tab:selected  {{ background:{p['bg_surface1']}; color:{p['text']}; }}
    QTabBar::tab           {{
        background:{p['bg_surface0']}; color:{p['text_sub']};
        padding:8px 16px; border-radius:4px; margin-right:2px;
    }}
    QComboBox              {{
        background:{p['bg_surface0']}; color:{p['text']};
        border:1px solid {p['border_focus']}; border-radius:6px; padding:5px;
    }}
    QComboBox QAbstractItemView {{
        background:{p['bg_surface0']}; color:{p['text']};
        selection-background-color:{p['bg_surface1']};
    }}
    QPushButton#btn_primary {{
        background:{p['accent']}; color:{p['accent_text']}; border:none;
        border-radius:8px; padding:8px 20px; font-weight:bold;
    }}
    QPushButton#btn_secondary {{
        background:{p['bg_surface0']}; color:{p['text']}; border:none;
        border-radius:8px; padding:8px 16px;
    }}
    QPushButton#btn_secondary:hover {{ background:{p['bg_surface1']}; }}
    QTableWidget {{
        background:{p['bg_base']}; color:{p['text']};
        gridline-color:{p['border']}; border:1px solid {p['border_focus']};
        alternate-background-color:{p['bg_mantle']};
    }}
    QHeaderView::section {{
        background:{p['bg_surface0']}; color:{p['text']};
        border:1px solid {p['border']}; padding:4px;
    }}
    QTableWidget::item:selected {{
        background:{p['bg_surface1']}; color:{p['text']};
    }}
    QLabel {{ background:transparent; color:{p['text']}; }}
    {cls._sheet_scrollbar()}
"""

    # ── titlebar (shared — included in every sheet that uses BaseDialog) ──────

    @classmethod
    def _sheet_titlebar(cls) -> str:
        p = cls._p
        return f"""
    QWidget#custom_title_bar {{
        background:{p['bg_mantle']}; border-bottom:1px solid {p['border']};
    }}
    QLabel#title_bar_label {{
        color:{p['text']}; font-size:13px; font-weight:bold; background:transparent;
    }}
    QPushButton#title_btn {{
        background:transparent; color:{p['text_sub']};
        border:none; border-radius:4px; font-size:13px;
    }}
    QPushButton#title_btn:hover {{
        background:{p['bg_surface0']}; color:{p['text']};
    }}
    QPushButton#title_btn_close {{
        background:transparent; color:{p['text_sub']};
        border:none; border-radius:4px; font-size:13px;
    }}
    QPushButton#title_btn_close:hover {{
        background:{p['red']}; color:#ffffff;
    }}
"""

    # ── scrollbar ─────────────────────────────────────────────────────────────

    @classmethod
    def _sheet_scrollbar(cls) -> str:
        p = cls._p
        return f"""
    QScrollBar:vertical {{
        background:{p['bg_base']}; width:8px; margin:0;
    }}
    QScrollBar::handle:vertical {{
        background:{p['bg_surface1']}; border-radius:4px; min-height:30px;
    }}
    QScrollBar::handle:vertical:hover {{ background:{p['bg_surface2']}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
    QScrollBar:horizontal {{
        background:{p['bg_base']}; height:8px; margin:0;
    }}
    QScrollBar::handle:horizontal {{
        background:{p['bg_surface1']}; border-radius:4px; min-width:30px;
    }}
    QScrollBar::handle:horizontal:hover {{ background:{p['bg_surface2']}; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0; }}
"""