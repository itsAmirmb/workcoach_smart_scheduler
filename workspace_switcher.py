"""
workspace_switcher.py
──────────────────────
Visual workspace switcher — like Windows Virtual Desktop.

Shows all workspaces as cards in an overlay.
Click to switch. Drag to reorder (future).
"""

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QWidget, QFrame, QScrollArea,
    QInputDialog, QMessageBox, QLineEdit, QFormLayout,
    QComboBox,
)
from PyQt5.QtCore import Qt, pyqtSignal, QRectF
from PyQt5.QtGui import QFont, QColor, QPainter, QPainterPath

from workspace_manager import WorkspaceManager

DARK = """
    QDialog, QWidget { background:#1e1e2e; color:#cdd6f4; font-family:'Segoe UI'; }
    QScrollArea       { background:transparent; border:none; }
    QLabel            { background:transparent; color:#cdd6f4; }
    QPushButton#btn_primary {
        background:#89b4fa; color:#1e1e2e; border:none;
        border-radius:8px; padding:9px 22px; font-weight:bold;
    }
    QPushButton#btn_primary:hover { background:#b4d0fa; }
    QPushButton#btn_secondary {
        background:#313244; color:#cdd6f4; border:none;
        border-radius:8px; padding:9px 18px;
    }
    QPushButton#btn_secondary:hover { background:#45475a; }
    QPushButton#btn_danger {
        background:#f38ba822; color:#f38ba8;
        border:1px solid #f38ba844; border-radius:8px; padding:9px 16px;
    }
    QPushButton#btn_danger:hover { background:#f38ba844; }
    QLineEdit, QComboBox {
        background:#313244; color:#cdd6f4;
        border:1px solid #45475a; border-radius:6px; padding:6px;
    }
"""

WORKSPACE_COLORS = [
    "#89b4fa", "#a6e3a1", "#fab387", "#f38ba8",
    "#cba6f7", "#94e2d5", "#f9e2af", "#eba0ac",
]
WORKSPACE_ICONS  = ["🏠","📚","💼","🎯","🔬","🎨","🏋️","✈️","🎮","💡"]


class WorkspaceCard(QFrame):
    """Single workspace card — shows stats + actions."""

    clicked   = pyqtSignal(str)   # ws_id
    deleted   = pyqtSignal(str)
    edited    = pyqtSignal(str)

    def __init__(self, ws_info: dict, stats: dict, is_active: bool, parent=None):
        super().__init__(parent)
        self.ws_id     = ws_info["id"]
        self.ws_info   = ws_info
        self.stats     = stats
        self.is_active = is_active
        self.setObjectName("ws_card")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(200)
        self.setMaximumWidth(240)
        self._build()
        self._style()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        # Icon + name
        top = QHBoxLayout()
        color = self.ws_info.get("color", "#89b4fa")
        icon  = self.ws_info.get("icon", "📁")

        lbl_icon = QLabel(icon)
        lbl_icon.setStyleSheet(f"font-size:24px; background:transparent;")
        top.addWidget(lbl_icon)

        name_col = QVBoxLayout(); name_col.setSpacing(1)
        lbl_name = QLabel(self.ws_info.get("name", self.ws_id))
        lbl_name.setStyleSheet(f"font-size:14px;font-weight:bold;color:{color};background:transparent;")
        name_col.addWidget(lbl_name)

        if self.is_active:
            lbl_active = QLabel("● Active")
            lbl_active.setStyleSheet(f"font-size:10px;color:{color};background:transparent;")
            name_col.addWidget(lbl_active)

        top.addLayout(name_col)
        top.addStretch()
        layout.addLayout(top)

        # Description
        desc = self.ws_info.get("description", "")
        if desc:
            lbl_desc = QLabel(desc[:40])
            lbl_desc.setStyleSheet("font-size:11px;color:#7f849c;background:transparent;")
            lbl_desc.setWordWrap(True)
            layout.addWidget(lbl_desc)

        # Stats
        s = self.stats
        h, m = divmod(s.get("rem_min", 0), 60)
        time_str = f"{h}h {m}m" if h else f"{m}m" if m else "—"

        stats_text = (
            f"📌 {s.get('pending',0)} pending  ·  ✅ {s.get('done',0)} done\n"
            f"⏱ {time_str} remaining"
        )
        if s.get("last_session"):
            stats_text += f"\n🕐 Last: {s['last_session']}"

        lbl_stats = QLabel(stats_text)
        lbl_stats.setStyleSheet("font-size:11px;color:#a6adc8;background:transparent;")
        lbl_stats.setWordWrap(True)
        layout.addWidget(lbl_stats)

        # Action buttons
        btn_row = QHBoxLayout(); btn_row.setSpacing(4)

        if not self.is_active:
            btn_sw = QPushButton("Switch →")
            btn_sw.setObjectName("btn_primary")
            btn_sw.clicked.connect(lambda: self.clicked.emit(self.ws_id))
            btn_row.addWidget(btn_sw)

        btn_edit = QPushButton("✏️")
        btn_edit.setFixedSize(30, 28)
        btn_edit.setObjectName("btn_secondary")
        btn_edit.setToolTip("Edit workspace")
        btn_edit.clicked.connect(lambda: self.edited.emit(self.ws_id))
        btn_row.addWidget(btn_edit)

        if self.ws_id != "Default" and not self.is_active:
            btn_del = QPushButton("🗑️")
            btn_del.setFixedSize(30, 28)
            btn_del.setObjectName("btn_danger")
            btn_del.setToolTip("Delete workspace")
            btn_del.clicked.connect(lambda: self.deleted.emit(self.ws_id))
            btn_row.addWidget(btn_del)

        btn_row.addStretch()
        layout.addLayout(btn_row)

    def _style(self):
        color = self.ws_info.get("color", "#89b4fa")
        if self.is_active:
            bg    = "#252540"
            border = f"border:2px solid {color};"
        else:
            bg    = "#1e1e2e"
            border = f"border:1px solid #313244;"
        self.setStyleSheet(
            f"QFrame#ws_card{{{border}background:{bg};"
            f"border-radius:12px;}}"
            f"QFrame#ws_card:hover{{background:#252535;"
            f"border-color:{color};}}"
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self.is_active:
            self.clicked.emit(self.ws_id)


class WorkspaceSwitcher(QDialog):
    """
    Full workspace switcher dialog.
    Emits workspace_switched(ws_id) when user switches.
    """

    workspace_switched = pyqtSignal(str)

    def __init__(self, wm: WorkspaceManager, parent=None):
        super().__init__(parent)
        self.wm = wm
        self.setWindowTitle("🖥️ Workspaces")
        self.setMinimumSize(700, 440)
        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        self.setStyleSheet(DARK)
        self._build()
        self._load()

    def _build(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(24, 20, 24, 20)
        main.setSpacing(14)

        # Header
        header = QHBoxLayout()
        title  = QLabel("🖥️ Workspaces")
        title.setStyleSheet("font-size:18px;font-weight:bold;color:#89b4fa;")
        sub    = QLabel("Switch between completely isolated task environments")
        sub.setStyleSheet("font-size:12px;color:#7f849c;")
        header.addWidget(title); header.addSpacing(12); header.addWidget(sub)
        header.addStretch()
        main.addLayout(header)

        # Cards scroll area
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.cards_container = QWidget()
        self.cards_container.setStyleSheet("background:transparent;")
        self.cards_layout    = QHBoxLayout(self.cards_container)
        self.cards_layout.setSpacing(14)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.addStretch()

        self.scroll.setWidget(self.cards_container)
        main.addWidget(self.scroll)

        # Bottom toolbar
        toolbar = QHBoxLayout()
        btn_new   = QPushButton("➕ New Workspace")
        btn_new.setObjectName("btn_primary")
        btn_new.clicked.connect(self._create_workspace)

        btn_dup   = QPushButton("📋 Duplicate Current")
        btn_dup.setObjectName("btn_secondary")
        btn_dup.clicked.connect(self._duplicate_current)

        btn_close = QPushButton("Close")
        btn_close.setObjectName("btn_secondary")
        btn_close.clicked.connect(self.accept)

        toolbar.addWidget(btn_new)
        toolbar.addWidget(btn_dup)
        toolbar.addStretch()
        toolbar.addWidget(btn_close)
        main.addLayout(toolbar)

    def _load(self):
        # Clear existing cards
        while self.cards_layout.count() > 1:
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        active = self.wm.current_workspace_id()
        for ws in self.wm.list_workspaces():
            stats = self.wm.workspace_stats(ws["id"])
            card  = WorkspaceCard(ws, stats, ws["id"] == active, parent=self)
            card.clicked.connect(self._switch_to)
            card.deleted.connect(self._delete_ws)
            card.edited.connect(self._edit_ws)
            self.cards_layout.insertWidget(self.cards_layout.count() - 1, card)

    def _switch_to(self, ws_id: str):
        switched = self.wm.switch(ws_id)
        if switched:
            self.workspace_switched.emit(ws_id)
            self.accept()

    def _create_workspace(self):
        dlg = WorkspaceEditDialog(self.wm, parent=self)
        if dlg.exec_() == QDialog.Accepted:
            self._load()

    def _duplicate_current(self):
        cur = self.wm.current_workspace_info()
        dlg = QInputDialog(self)
        dlg.setStyleSheet(DARK)
        dlg.setWindowTitle("Duplicate Workspace")
        dlg.setLabelText(f"Name for the copy of '{cur['name']}':")
        dlg.setTextValue(f"{cur['name']} (copy)")
        if dlg.exec_():
            name = dlg.textValue().strip()
            if name:
                self.wm.duplicate(cur["id"], name)
                self._load()

    def _delete_ws(self, ws_id: str):
        info = self.wm.get_workspace_info(ws_id)
        name = info["name"] if info else ws_id

        mb = QMessageBox(self); mb.setStyleSheet(DARK)
        mb.setWindowTitle("Delete Workspace")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        mb.setText(
            f"Delete workspace '{name}' and ALL its tasks?\n"
            "This cannot be undone."
        )
        if mb.exec_() == QMessageBox.Yes:
            self.wm.delete(ws_id)
            self._load()

    def _edit_ws(self, ws_id: str):
        dlg = WorkspaceEditDialog(self.wm, ws_id=ws_id, parent=self)
        if dlg.exec_() == QDialog.Accepted:
            self._load()


class WorkspaceEditDialog(QDialog):
    """Create or edit a workspace."""

    def __init__(self, wm: WorkspaceManager, ws_id: str = None, parent=None):
        super().__init__(parent)
        self.wm    = wm
        self.ws_id = ws_id
        self.info  = wm.get_workspace_info(ws_id) if ws_id else None
        self.setWindowTitle("Edit Workspace" if ws_id else "New Workspace")
        self.setMinimumWidth(420)
        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        self.setStyleSheet(DARK)
        self._build()
        if self.info:
            self._populate()

    def _build(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(24, 20, 24, 20)
        main.setSpacing(12)

        form = QFormLayout(); form.setSpacing(10)

        self.inp_name = QLineEdit()
        self.inp_name.setPlaceholderText("e.g. Concour, Work, Personal")
        form.addRow("Name *:", self.inp_name)

        self.inp_desc = QLineEdit()
        self.inp_desc.setPlaceholderText("Short description (optional)")
        form.addRow("Description:", self.inp_desc)

        # Icon picker
        self.cmb_icon = QComboBox()
        for icon in WORKSPACE_ICONS:
            self.cmb_icon.addItem(icon, icon)
        form.addRow("Icon:", self.cmb_icon)

        # Color picker
        self.cmb_color = QComboBox()
        color_names = ["Blue","Green","Orange","Red","Purple","Teal","Yellow","Pink"]
        for c, n in zip(WORKSPACE_COLORS, color_names):
            self.cmb_color.addItem(f"● {n}", c)
        form.addRow("Color:", self.cmb_color)

        main.addLayout(form)

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("Cancel"); btn_cancel.setObjectName("btn_secondary")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("💾 Save"); btn_save.setObjectName("btn_primary")
        btn_save.clicked.connect(self._save)
        btn_row.addWidget(btn_cancel); btn_row.addStretch(); btn_row.addWidget(btn_save)
        main.addLayout(btn_row)

    def _populate(self):
        self.inp_name.setText(self.info.get("name", ""))
        self.inp_desc.setText(self.info.get("description", ""))
        icon = self.info.get("icon", "📁")
        idx  = self.cmb_icon.findData(icon)
        if idx >= 0: self.cmb_icon.setCurrentIndex(idx)
        color = self.info.get("color", "#89b4fa")
        cidx  = self.cmb_color.findData(color)
        if cidx >= 0: self.cmb_color.setCurrentIndex(cidx)

    def _save(self):
        name = self.inp_name.text().strip()
        if not name:
            mb = QMessageBox(self); mb.setStyleSheet(DARK)
            mb.setWindowTitle("Error"); mb.setText("Name cannot be empty"); mb.exec_(); return

        icon  = self.cmb_icon.currentData()
        color = self.cmb_color.currentData()
        desc  = self.inp_desc.text().strip()

        if self.ws_id:
            self.wm.rename(self.ws_id, name, icon=icon, color=color, description=desc)
        else:
            self.wm.create(name, icon=icon, color=color, description=desc)

        self.accept()


# ── Compact workspace bar for the desktop widget ──────────────────────────────

class WorkspaceBar(QWidget):
    """
    Compact horizontal bar showing current workspace.
    Used inside the desktop widget header.
    """
    switch_requested = pyqtSignal()

    def __init__(self, wm: WorkspaceManager, parent=None):
        super().__init__(parent)
        self.wm = wm
        # Create layout once — refresh() only updates the button
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._btn = None
        self._build()

    def _build(self):
        info  = self.wm.current_workspace_info()
        color = info.get("color", "#89b4fa")
        icon  = info.get("icon", "📁")
        name  = info.get("name", "Default")

        if self._btn is None:
            self._btn = QPushButton()
            self._btn.clicked.connect(self.switch_requested.emit)
            self._layout.addWidget(self._btn)

        self._btn.setText(f"{icon} {name}")
        self._btn.setStyleSheet(
            f"QPushButton{{background:{color}22;color:{color};"
            f"border:1px solid {color}44;border-radius:8px;"
            f"padding:3px 10px;font-size:11px;font-weight:bold;}}"
            f"QPushButton:hover{{background:{color}44;}}"
        )

    def refresh(self):
        """Update button text/color for the new active workspace."""
        self._build()
