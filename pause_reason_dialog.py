"""
pause_reason_dialog.py
──────────────────────
دیالوگ دلیل pause — نشون داده میشه بعد از Resume.

طراحی:
  - Timer قبلاً resume شده، این دیالوگ فقط یه لاگ سبک‌وزنه
  - کاربر با یه کلیک دلیل رو انتخاب میکنه (هیچ تایپی لازم نیست)
  - "Other" یه text input ساده باز میکنه
  - Skip کاملاً قابل قبوله — هیچ فشاری وجود نداره
  - پنجره کوچیک و غیرمزاحمه (WindowStaysOnTopHint نداره تا تایمر قابل استفاده بمونه)

config key:  pause_reason_threshold_min  (default: 5)
"""

from __future__ import annotations

from PyQt5.QtCore    import Qt
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QInputDialog,
)

from event_logger import PAUSE_REASONS

STYLE = """
    QDialog, QWidget { background:#1e1e2e; color:#cdd6f4; font-family:'Segoe UI'; }
    QLabel           { background:transparent; }
    QLabel#title     { color:#89b4fa; font-size:14px; font-weight:bold; }
    QLabel#subtitle  { color:#6c7086; font-size:11px; }
    QLabel#dur       { color:#fab387; font-size:12px; font-weight:bold; }
    QPushButton#reason_btn {
        background:#313244; color:#cdd6f4;
        border:1px solid #45475a; border-radius:10px;
        padding:14px 10px; font-size:13px; min-height:52px;
    }
    QPushButton#reason_btn:hover { background:#45475a; border-color:#89b4fa; color:#89b4fa; }
    QPushButton#btn_skip {
        background:transparent; color:#6c7086;
        border:none; font-size:11px; padding:4px 10px;
    }
    QPushButton#btn_skip:hover { color:#a6adc8; }
"""

INPUT_STYLE = """
    QDialog, QWidget { background:#1e1e2e; color:#cdd6f4; font-family:'Segoe UI'; }
    QLabel           { background:transparent; color:#cdd6f4; }
    QLineEdit        { background:#313244; color:#cdd6f4;
                       border:1px solid #45475a; border-radius:6px; padding:6px; }
    QPushButton      { background:#313244; color:#cdd6f4; border:none;
                       border-radius:6px; padding:6px 16px; }
    QPushButton:default { background:#89b4fa; color:#1e1e2e; font-weight:bold; }
    QPushButton:hover   { background:#45475a; }
"""


def _fmt_dur(sec: int) -> str:
    m, s = divmod(sec, 60)
    if m == 0:
        return f"{s}s"
    return f"{m}m {s}s" if s else f"{m}m"


class PauseReasonDialog(QDialog):
    """
    پنجره‌ای که بعد از Resume باز میشه اگه pause طولانی‌تر از threshold بود.

    Usage (در _on_pause_resume بعد از engine.resume()):
        dur_sec = engine.last_pause_duration_sec
        if should_ask_pause_reason(dur_sec, db):
            dlg = PauseReasonDialog(
                pause_duration_sec = dur_sec,
                pause_started_at   = engine.last_pause_started_at,
                slot_type          = engine.current_slot["type"] if engine.current_slot else "work",
                session_id         = engine.session_id,
                logger             = db.event_logger,
                parent             = widget,
            )
            dlg.exec_()
    """

    def __init__(self, pause_duration_sec: int, pause_started_at: str,
                 slot_type: str, session_id: str, logger, parent=None):
        super().__init__(parent)
        self.pause_duration_sec = pause_duration_sec
        self.pause_started_at   = pause_started_at
        self.slot_type          = slot_type
        self.session_id         = session_id
        self.logger             = logger

        self.setWindowTitle("Quick pause log")
        self.setMinimumWidth(380)
        self.setMaximumWidth(420)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool)
        
        self.setStyleSheet(STYLE)
        self._build()

    

    def _build(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(20, 18, 20, 16)
        main.setSpacing(10)

        lbl_title = QLabel("⏸ What happened during the pause?")
        lbl_title.setObjectName("title")
        main.addWidget(lbl_title)

        row = QHBoxLayout()
        row.addWidget(QLabel("Pause lasted:"))
        dur_lbl = QLabel(_fmt_dur(self.pause_duration_sec))
        dur_lbl.setObjectName("dur")
        row.addWidget(dur_lbl)
        row.addStretch()
        main.addLayout(row)

        # sub = QLabel("Pick a reason (or skip — the timer is already running)")
        # sub.setObjectName("subtitle")
        # sub.setWordWrap(True)
        # main.addWidget(sub)

        # ── Reason grid ───────────────────────────────────────────────────────
        grid = QGridLayout()
        grid.setSpacing(8)
        for i, (key, label) in enumerate(PAUSE_REASONS):
            btn = QPushButton(label)
            btn.setObjectName("reason_btn")
            btn.setFocusPolicy(Qt.NoFocus)        # ← دیگه با Tab/Space/Enter فعال نمیشه
            btn.setAutoDefault(False)            # ← دکمه‌ی پیش‌فرض نباشه
            if key == "other":
                btn.clicked.connect(self._ask_other)
            else:
                btn.clicked.connect(lambda _, k=key: self._save(k, ""))
            grid.addWidget(btn, i // 2, i % 2)
        main.addLayout(grid)

        # # ── Skip ──────────────────────────────────────────────────────────────
        # skip_row = QHBoxLayout()
        # skip_row.addStretch()
        # btn_skip = QPushButton("Skip — don't log")
        # btn_skip.setObjectName("btn_skip")
        # btn_skip.clicked.connect(self.reject)
        # skip_row.addWidget(btn_skip)
        # main.addLayout(skip_row)

    def _ask_other(self):
        dlg = QInputDialog(self)
        dlg.setStyleSheet(INPUT_STYLE)
        dlg.setWindowTitle("What happened?")
        dlg.setLabelText("Briefly describe the reason:")
        dlg.setInputMode(QInputDialog.TextInput)
        if dlg.exec_() == QInputDialog.Accepted:
            notes = dlg.textValue().strip()
            self._save("other", notes)

    def _save(self, category: str, notes: str):
        self.logger.log_pause_reason(
            session_id         = self.session_id,
            category           = category,
            notes              = notes,
            pause_duration_sec = self.pause_duration_sec,
            pause_started_at   = self.pause_started_at,
            slot_type          = self.slot_type,
        )
        self.accept()


# ─────────────────────────────────────────────────────────────────────────────
# Helper
# ─────────────────────────────────────────────────────────────────────────────

def should_ask_pause_reason(pause_duration_sec: int, db) -> bool:
    """
    True اگه pause طولانی‌تر از threshold بود.

    config key: pause_reason_threshold_min  (default: 5)
    مقدار 0 = همیشه بپرس حتی برای pause های کوتاه.
    """
    threshold_min = db.get_config().get("pause_reason_threshold_min", 5)
    return pause_duration_sec >= (threshold_min * 60)
