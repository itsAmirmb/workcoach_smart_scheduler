"""
session_review.py
─────────────────
Session review dialog — progress tracking with edit support.

Changes vs original:
  1. __init__ accepts logger= and session_id= (both optional, backward-compatible)
  2. _add_task_row records progress_before each task opens
  3. _save logs PROGRESS_SAVED for every task via logger.log_progress_saved()
  4. Bug fix: mark_done() now preserves actual_minutes instead of resetting to 0
"""

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QSlider, QScrollArea, QWidget, QFrame,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont
from db_manager import DatabaseManager

PRIORITY_COLORS = {1: "#a6e3a1", 2: "#89b4fa", 3: "#fab387", 4: "#f38ba8"}
PRIORITY_LABELS = {1: "Low", 2: "Medium", 3: "High", 4: "Urgent"}

DARK_STYLE = """
    QDialog, QWidget { background-color:#1e1e2e; color:#cdd6f4; font-family:'Segoe UI'; }
    QScrollArea       { background:transparent; border:none; }
    QLabel            { background:transparent; color:#cdd6f4; }
    QLabel#subtitle   { color:#a6adc8; font-size:13px; }
    QLabel#task_info  { color:#7f849c; font-size:11px; }
    QLabel#lbl_status { color:#a6e3a1; font-size:12px;
                        background:#1a2a1a; border-radius:6px; padding:6px; }
    QLabel#pct_lbl    { color:#89b4fa; }
    QFrame#task_frame { background:#313244; border-radius:10px; padding:10px; }
    QSlider::groove:horizontal { height:6px; background:#45475a; border-radius:3px; }
    QSlider::handle:horizontal {
        background:#89b4fa; width:18px; height:18px; margin:-6px 0; border-radius:9px;
    }
    QSlider::sub-page:horizontal          { background:#89b4fa; border-radius:3px; }
    QSlider:disabled::handle:horizontal   { background:#45475a; }
    QSlider:disabled::sub-page:horizontal { background:#313244; }
    QPushButton#btn_primary {
        background:#89b4fa; color:#1e1e2e; border:none;
        border-radius:8px; padding:10px 24px; font-size:13px; font-weight:bold;
    }
    QPushButton#btn_primary:hover { background:#b4d0fa; }
    QPushButton#btn_secondary {
        background:#45475a; color:#cdd6f4; border:none;
        border-radius:8px; padding:10px 24px; font-size:13px;
    }
    QPushButton#btn_secondary:hover { background:#585b70; }
    QPushButton#btn_edit {
        background:#fab38722; color:#fab387;
        border:1px solid #fab38744; border-radius:8px; padding:10px 20px; font-size:13px;
    }
    QPushButton#btn_edit:hover { background:#fab38744; }
"""


class SessionReviewDialog(QDialog):

    def __init__(self, db: DatabaseManager, worked_task_ids=None, parent=None,
                 title: str    = "🎯 Session Complete!",
                 subtitle: str = "How much progress did you make?",
                 logger=None,           # EventLogger — optional, fully backward-compatible
                 session_id: str = ""):
        super().__init__(parent)
        self.db          = db
        self.title_text  = title
        self.subtitle_text = subtitle
        self.logger      = logger
        self.session_id  = session_id

        self.progress_sliders: dict = {}
        self._progress_before: dict = {}   # task_id → progress at dialog open time
        self._saved = False

        if worked_task_ids is None:
            self.task_ids = [t["id"] for t in db.get_pending_tasks()]
        else:
            self.task_ids = worked_task_ids

        self._build_ui()
        self.setStyleSheet(DARK_STYLE)

    # ── UI ────────────────────────────────────────────────────────────────────

    def _build_ui(self):
        self.setWindowTitle("Session Review")
        self.setMinimumWidth(500)
        self.setWindowFlags(Qt.Window | Qt.WindowCloseButtonHint | Qt.WindowStaysOnTopHint)

        main = QVBoxLayout(self)
        main.setSpacing(16)
        main.setContentsMargins(24, 24, 24, 24)

        lbl_title = QLabel(self.title_text)
        lbl_title.setFont(QFont("Segoe UI", 16, QFont.Bold))
        lbl_title.setAlignment(Qt.AlignCenter)
        main.addWidget(lbl_title)

        lbl_sub = QLabel(self.subtitle_text)
        lbl_sub.setAlignment(Qt.AlignCenter)
        lbl_sub.setObjectName("subtitle")
        main.addWidget(lbl_sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget()
        container.setStyleSheet("background:transparent;")
        tasks_layout = QVBoxLayout(container)
        tasks_layout.setSpacing(12)

        found = False
        for task_id in self.task_ids:
            task = self.db.get_task_by_id(task_id)
            if not task:
                continue
            found = True
            self._add_task_row(tasks_layout, task)

        if not found:
            lbl = QLabel("No active tasks to review")
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setObjectName("subtitle")
            tasks_layout.addWidget(lbl)

        tasks_layout.addStretch()
        scroll.setWidget(container)
        main.addWidget(scroll)

        self.lbl_status = QLabel("")
        self.lbl_status.setAlignment(Qt.AlignCenter)
        self.lbl_status.setObjectName("lbl_status")
        main.addWidget(self.lbl_status)

        btn_row = QHBoxLayout()
        self.btn_skip = QPushButton("Skip")
        self.btn_skip.setObjectName("btn_secondary")
        self.btn_skip.clicked.connect(self.reject)

        self.btn_save = QPushButton("💾 Save Progress")
        self.btn_save.setObjectName("btn_primary")
        self.btn_save.clicked.connect(self._save)

        self.btn_edit = QPushButton("✏️ Edit Again")
        self.btn_edit.setObjectName("btn_edit")
        self.btn_edit.setVisible(False)
        self.btn_edit.clicked.connect(self._enable_edit)

        btn_row.addWidget(self.btn_skip)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_edit)
        btn_row.addWidget(self.btn_save)
        main.addLayout(btn_row)

    def _add_task_row(self, layout, task: dict):
        frame = QFrame()
        frame.setObjectName("task_frame")
        fl = QVBoxLayout(frame)
        fl.setSpacing(8)

        header = QHBoxLayout()
        pri   = task.get("priority", 2)
        color = PRIORITY_COLORS.get(pri, "#89b4fa")

        name_lbl = QLabel(f"📌 {task['title']}")
        name_lbl.setFont(QFont("Segoe UI", 11, QFont.Bold))
        pri_lbl = QLabel(PRIORITY_LABELS.get(pri, ""))
        pri_lbl.setStyleSheet(f"color:{color}; font-size:11px;")

        header.addWidget(name_lbl)
        header.addStretch()
        header.addWidget(pri_lbl)
        fl.addLayout(header)

        est = task.get("estimated_minutes", 0)
        act = task.get("actual_minutes", 0)
        info = QLabel(f"Estimated: {est}m" + (f"  ·  Worked: {act}m" if act else ""))
        info.setObjectName("task_info")
        fl.addWidget(info)

        current_progress = task.get("progress_percent", 0)

        # ── Snapshot BEFORE user edits — this is the "before" for the log ──────
        self._progress_before[task["id"]] = current_progress

        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(current_progress)
        slider.setTickPosition(QSlider.TicksBelow)
        slider.setTickInterval(10)

        pct_lbl = QLabel(f"{current_progress}%")
        pct_lbl.setFixedWidth(44)
        pct_lbl.setAlignment(Qt.AlignCenter)
        pct_lbl.setFont(QFont("Segoe UI", 11, QFont.Bold))
        pct_lbl.setObjectName("pct_lbl")
        slider.valueChanged.connect(lambda v, lbl=pct_lbl: lbl.setText(f"{v}%"))

        slider_row = QHBoxLayout()
        slider_row.addWidget(slider)
        slider_row.addWidget(pct_lbl)
        fl.addLayout(slider_row)

        guide = QHBoxLayout()
        guide.addWidget(QLabel("0%"))
        guide.addStretch()
        guide.addWidget(QLabel("50%"))
        guide.addStretch()
        guide.addWidget(QLabel("100% ✅"))
        fl.addLayout(guide)

        layout.addWidget(frame)
        self.progress_sliders[task["id"]] = slider

    # ── Save ──────────────────────────────────────────────────────────────────

    def _save(self):
        saved = done = 0

        for task_id, slider in self.progress_sliders.items():
            progress_after  = slider.value()
            progress_before = self._progress_before.get(task_id, 0)
            marked_done     = progress_after >= 100

            # ── Persist to DB ──────────────────────────────────────────────────
            if marked_done:
                # Bug fix: read actual_minutes BEFORE mark_done resets it to 0
                task = self.db.get_task_by_id(task_id)
                prev_actual = task.get("actual_minutes", 0) if task else 0
                self.db.mark_done(task_id, actual_minutes=prev_actual)
                done += 1
            else:
                self.db.update_task(
                    task_id,
                    progress_percent=progress_after,
                    status="in_progress" if progress_after > 0 else "todo",
                )

            # ── Log the manual progress entry ──────────────────────────────────
            # Only log if logger is wired up AND something actually changed.
            # Logging a zero-delta entry ("user opened dialog but didn't touch it")
            # would pollute the data, so we skip those.
            if self.logger and self.session_id:
                if progress_after != progress_before or marked_done:
                    task = self.db.get_task_by_id(task_id)
                    title = task["title"] if task else task_id
                    self.logger.log_progress_saved(
                        session_id      = self.session_id,
                        task_id         = task_id,
                        task_title      = title,
                        progress_before = progress_before,
                        progress_after  = progress_after,
                        marked_done     = marked_done,
                    )

            saved += 1

        self._saved = True
        msg = f"✅ {saved} tasks saved"
        if done:
            msg += f"  ·  {done} completed 🎉"
        self.lbl_status.setText(msg)

        for slider in self.progress_sliders.values():
            slider.setEnabled(False)
        self.btn_save.setVisible(False)
        self.btn_edit.setVisible(True)
        self.btn_skip.setText("Close")

    def _enable_edit(self):
        for slider in self.progress_sliders.values():
            slider.setEnabled(True)
        self.btn_edit.setVisible(False)
        self.btn_save.setVisible(True)
        self.btn_save.setText("💾 Save Changes")
        self.lbl_status.setText("✏️ Editing...")

    def get_progress_data(self) -> dict:
        return {tid: s.value() for tid, s in self.progress_sliders.items()}
