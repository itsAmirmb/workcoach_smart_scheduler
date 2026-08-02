"""
session_persistence.py
──────────────────────
Best-practice ذخیره و بازیابی وضعیت سشن کاری.

فلسفه:
  - هر ثانیه (یا هر N ثانیه) state به فایل نوشته می‌شه → crash-safe
  - موقع خروج عادی هم می‌نویسه
  - موقع باز شدن اپ، اگه فایل موجود بود → گزینه resume به کاربر نشون داده می‌شه
  - اگه resume نشد یا کاربر رد کرد → فایل پاک می‌شه

استفاده:
    from core.session_persistence import SessionPersistence

    # در TimerEngine یا widget:
    persistence = SessionPersistence(db._dir)

    # ذخیره (هر ثانیه صدا بزن یا در on_tick):
    persistence.save(engine)

    # در on_state_change:
    persistence.save(engine)

    # موقع پایان سشن (finish/stop):
    persistence.clear()

    # هنگام startup:
    snapshot = persistence.load()
    if snapshot:
        # نشون بده به کاربر که سشن قبلی ناتموم هست
        engine.restore(snapshot)
        persistence.clear()

ساختار فایل (data/session_snapshot.json):
{
  "version": 1,
  "saved_at": "2026-06-12T10:30:00",
  "session_id": "abc12345",
  "session_start": "2026-06-12T09:00:00",
  "state": "paused",            # running|paused|waiting
  "current_index": 3,
  "elapsed_sec": 742,
  "task_time": {"tid1": 1500, "tid2": 300},
  "schedule": [...]             # کل schedule
}
"""

import json
import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

_SNAPSHOT_FILE = "session_snapshot.json"
_VERSION       = 1
# حداقل فاصله بین دو ذخیره (ثانیه) — جلوگیری از I/O storm
_MIN_SAVE_INTERVAL_SEC = 5


class SessionPersistence:
    """
    مدیریت ذخیره/بازیابی state سشن.

    thread-safe: چون GIL Python از race condition ساده جلوگیری می‌کنه،
    ولی برای اطمینان بیشتر از atomic write (write → rename) استفاده می‌کنیم.
    """

    def __init__(self, data_dir: Path):
        self._path    = Path(data_dir) / _SNAPSHOT_FILE
        self._tmp     = Path(data_dir) / (_SNAPSHOT_FILE + ".tmp")
        self._last_saved_at: datetime | None = None

    # ── Public API ────────────────────────────────────────────────────────────

    def save(self, engine, force: bool = False) -> bool:
        """
        وضعیت engine رو ذخیره می‌کنه.

        Args:
            engine: نمونه TimerEngine
            force:  اگه True باشه، صرف‌نظر از فاصله زمانی ذخیره می‌کنه

        Returns:
            True اگه ذخیره شد، False اگه throttle یا خطا
        """
        # فقط حالت‌هایی که ارزش ذخیره دارن
        if engine.state not in ("running", "paused", "waiting"):
            return False

        # throttle — هر N ثانیه یک‌بار کافیه (مگر force=True)
        now = datetime.now()
        if not force and self._last_saved_at:
            elapsed = (now - self._last_saved_at).total_seconds()
            if elapsed < _MIN_SAVE_INTERVAL_SEC:
                return False

        snapshot = self._build_snapshot(engine)
        return self._write_atomic(snapshot)

    def load(self) -> dict | None:
        """
        Snapshot ذخیره‌شده رو می‌خونه.

        Returns:
            dict اگه snapshot معتبر وجود داشت، وگرنه None
        """
        if not self._path.exists():
            return None
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("version") != _VERSION:
                log.warning("session_persistence: version mismatch, ignoring snapshot")
                self.clear()
                return None
            return data
        except Exception as e:
            log.error("session_persistence: failed to load snapshot: %s", e)
            self.clear()
            return None

    def clear(self):
        """فایل snapshot رو پاک می‌کنه."""
        try:
            if self._path.exists():
                self._path.unlink()
            if self._tmp.exists():
                self._tmp.unlink()
        except Exception as e:
            log.error("session_persistence: failed to clear snapshot: %s", e)

    def has_snapshot(self) -> bool:
        """True اگه snapshot ذخیره‌شده‌ای وجود داشته باشه."""
        return self._path.exists()

    def snapshot_info(self) -> dict | None:
        """
        اطلاعات خلاصه snapshot برای نمایش به کاربر.

        Returns:
            {"saved_at": "...", "state": "...", "current_index": N,
             "total_slots": N, "session_start": "..."}  یا None
        """
        data = self.load()
        if not data:
            return None
        schedule     = data.get("schedule", [])
        work_done    = sum(
            1 for s in schedule
            if s.get("type") == "work" and s.get("slot_index", 0) < data.get("current_index", 0)
        )
        work_total   = sum(1 for s in schedule if s.get("type") == "work")
        return {
            "saved_at":      data.get("saved_at", ""),
            "state":         data.get("state", ""),
            "current_index": data.get("current_index", 0),
            "total_slots":   len(schedule),
            "work_done":     work_done,
            "work_total":    work_total,
            "session_start": data.get("session_start", ""),
            "session_id":    data.get("session_id", ""),
        }

    # ── Internal ──────────────────────────────────────────────────────────────

    def _build_snapshot(self, engine) -> dict:
        return {
            "version":       _VERSION,
            "saved_at":      datetime.now().isoformat(timespec="seconds"),
            "session_id":    engine.session_id or "",
            "session_start": engine.session_start.isoformat() if engine.session_start else "",
            "state":         engine.state,
            "current_index": engine.current_index,
            "elapsed_sec":   engine.elapsed_sec,
            "task_time":     dict(engine.task_time),
            "schedule":      engine.schedule,
        }

    def _write_atomic(self, data: dict) -> bool:
        """
        Atomic write: ابتدا به .tmp می‌نویسه، بعد rename می‌کنه.
        این تضمین می‌کنه فایل اصلی هیچ‌وقت نیمه‌کاره نباشه.
        """
        try:
            with open(self._tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self._tmp.replace(self._path)   # atomic on POSIX; near-atomic on Windows
            self._last_saved_at = datetime.now()
            return True
        except Exception as e:
            log.error("session_persistence: failed to write snapshot: %s", e)
            return False


# ─────────────────────────────────────────────────────────────────────────────
# Mixin برای TimerEngine — اضافه کردن restore() بدون تغییر کلاس اصلی
# ─────────────────────────────────────────────────────────────────────────────

def restore_engine(engine, snapshot: dict) -> bool:
    """
    وضعیت engine رو از snapshot بازیابی می‌کنه.

    باید **قبل** از start() صدا بزنیش.
    بعدش engine.resume() یا engine.confirm_continue() رو صدا بزن
    تا سشن ادامه پیدا کنه.

    Returns:
        True اگه restore موفق بود
    """
    try:
        engine.schedule        = snapshot["schedule"]
        engine.current_index   = snapshot["current_index"]
        engine.elapsed_sec     = snapshot["elapsed_sec"]
        engine.session_id      = snapshot.get("session_id") or engine.session_id
        engine.task_time       = snapshot.get("task_time", {})

        start_str = snapshot.get("session_start", "")
        if start_str:
            engine.session_start = datetime.fromisoformat(start_str)
        else:
            engine.session_start = datetime.now()

        # حالت ایمن برای resume: paused
        # (کاربر باید خودش resume یا confirm_continue بزنه)
        engine.state = "paused"

        # thread رو شروع کن (در حالت paused loop صبر می‌کنه)
        engine._stop_event.clear()
        import threading
        engine._thread = threading.Thread(target=engine._loop, daemon=True)
        engine._thread.start()

        return True
    except Exception as e:
        log.error("session_persistence: restore_engine failed: %s", e)
        return False
