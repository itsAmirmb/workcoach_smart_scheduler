"""
sound_manager.py
────────────────
Plays sounds using only built-in Windows winsound.
- Supports system sounds and .wav files.
- Can STOP any playing .wav instantly.
- MP3/OGG not supported → shows warning to convert to .wav.

Sound value formats stored in config:
  "builtin:<filename>"  → built-in wav, path resolved at runtime via get_sounds_dir()
  "system:<name>"       → Windows system sound
  "file:<abs_path>"     → user-picked custom wav (absolute path, user's responsibility)
  "mute"                → silent
"""

from __future__ import annotations
import threading
import time
from pathlib import Path
from typing import Callable, Optional
import sys
import shutil

def get_sounds_dir() -> Path:
    """مسیر پوشه sounds — هم در dev هم بعد از PyInstaller exe"""
    if getattr(sys, "frozen", False):
        # حالت exe — PyInstaller همه چیز رو در _MEIPASS می‌ذاره
        base = Path(sys._MEIPASS)
    else:
        base = Path(__file__).resolve().parent.parent
    return base / "sounds"

# اسامی فایل‌های built-in برای هر رویداد
BUILTIN_WAV_NAMES = {
    "session_start":    "session_start.wav",
    "short_break":      "short_break.wav",
    "long_break":       "long_break.wav",
    "confirm_screen":   "confirm_screen.wav",
    "task_start":       "task_start.wav",
    "session_complete": "session_complete.wav",
}


def resolve_sound_value(value: str) -> str:
    """
    مقدار config رو به یه مسیر/sound قابل پخش تبدیل می‌کنه.

    "builtin:<fname>"  → "file:<abs_path>"  (resolve در runtime)
    "file:<abs_path>"  → بدون تغییر (مسیر absolute کاربر)
    "system:..."       → بدون تغییر
    "mute" / خالی      → "mute"

    این تابع تنها جایی‌ه که builtin: resolve می‌شه —
    یعنی مسیر absolute هرگز در config ذخیره نمی‌شه.
    """
    if not value:
        return "mute"
    if value.startswith("builtin:"):
        fname    = value[len("builtin:"):]
        abs_path = get_sounds_dir() / fname
        if abs_path.exists():
            return f"file:{abs_path}"
        # فایل built-in پیدا نشد → fallback به system sound متناظر
        for event_key, bname in BUILTIN_WAV_NAMES.items():
            if bname == fname:
                return DEFAULT_SYSTEM_FALLBACKS.get(event_key, "system:asterisk")
        return "system:asterisk"
    return value


def get_builtin_sound(event_key: str) -> str:
    """
    مقدار config-safe برای یه رویداد built-in برمی‌گردونه.
    اگه فایل وجود داشت → "builtin:<fname>"، وگرنه system fallback.
    """
    fname = BUILTIN_WAV_NAMES.get(event_key, "")
    if fname and (get_sounds_dir() / fname).exists():
        return f"builtin:{fname}"
    return DEFAULT_SYSTEM_FALLBACKS.get(event_key, "mute")


try:
    import winsound
    WINSOUND_AVAILABLE = True
except ImportError:
    WINSOUND_AVAILABLE = False

try:
    from PyQt5.QtWidgets import QMessageBox
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False

SYSTEM_SOUNDS = {
    "system:default":     "MB_OK",
    "system:asterisk":    "MB_ICONASTERISK",
    "system:exclamation": "MB_ICONEXCLAMATION",
    "system:question":    "MB_ICONQUESTION",
    "system:critical":    "MB_ICONHAND",
}

SYSTEM_SOUND_LABELS = {
    "system:default":     "Default",
    "system:asterisk":    "Asterisk",
    "system:exclamation": "Exclamation",
    "system:question":    "Question",
    "system:critical":    "Critical",
    "mute":               "🔇 Mute",
}

# fallback های system sound به ازای هر event (وقتی فایل built-in پیدا نشد)
DEFAULT_SYSTEM_FALLBACKS = {
    "session_start":    "system:asterisk",
    "short_break":      "system:exclamation",
    "long_break":       "system:question",
    "confirm_screen":   "system:critical",
    "task_start":       "system:asterisk",
    "session_complete": "system:default",
}

def _get_default_sounds() -> dict:
    """مقادیر پیش‌فرض config-safe (builtin: اگه فایل وجود داشت)"""
    result = {}
    for key in DEFAULT_SYSTEM_FALLBACKS:
        result[key] = get_builtin_sound(key)
    return result

DEFAULT_SOUNDS = _get_default_sounds()


class SoundManager:
    def __init__(self, db):
        self.db = db
        self._alarm_thread: Optional[threading.Thread] = None
        self._alarm_stop = threading.Event()
        self._alarm_active = False
        self._lock = threading.Lock()
        self._current_wav_thread: Optional[threading.Thread] = None
        self._stop_flag = threading.Event()

    # ──────────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────────

    def play(self, event: str):
        """Play sound for event (non‑blocking). Stops any previous sound."""
        if not self._global_enabled():
            return
        sound = resolve_sound_value(self._get_sound(event))
        self.stop_all()
        threading.Thread(target=self._play_once, args=(sound,), daemon=True).start()

    def stop_all(self):
        """Stop any playing .wav and alarm."""
        self._stop_flag.set()
        try:
            winsound.PlaySound(None, 0)
        except:
            pass
        self.stop_alarm()
        self._stop_flag.clear()

    def start_alarm(self, on_tick: Callable[[int], None] | None = None):
        self.stop_alarm()
        cfg = self._cfg()
        if not cfg.get("alarm_enabled", True):
            return
        self._alarm_stop.clear()
        self._alarm_active = True
        self._alarm_thread = threading.Thread(
            target=self._alarm_loop,
            args=(cfg, on_tick),
            daemon=True
        )
        self._alarm_thread.start()

    def stop_alarm(self):
        with self._lock:
            self._alarm_active = False
            self._alarm_stop.set()

    def test_sound(self, sound_value: str) -> bool:
        """Test a sound — non-blocking, stops previous instantly."""
        resolved = resolve_sound_value(sound_value)
        if not resolved or resolved == "mute":
            if QT_AVAILABLE:
                QMessageBox.information(None, "Test", "No sound selected or mute.")
            return False
        self.stop_all()
        try:
            self._play_once(resolved)
            return True
        except Exception as e:
            if QT_AVAILABLE:
                QMessageBox.warning(None, "Test Failed", str(e))
            return False

    def is_alarm_active(self) -> bool:
        return self._alarm_active
    
    def import_custom_sound(self, src_path: str, event_key: str) -> tuple:
        """
        فایل wav انتخاب‌شده رو به پوشه sounds کپی می‌کنه.
        اسم فایل = اسم استاندارد رویداد (session_start.wav و غیره).
        اگه فایل تکراری بود شماره می‌گذاره.
        Returns: (file_value, display_name)
        NOTE: صداهای custom کاربر با "file:" ذخیره می‌شن (absolute) چون
              خارج از پوشه sounds داخلی هستن و کاربر مسئول نگه‌داشتشونه.
        """
        src = Path(src_path)
        if src.suffix.lower() != ".wav":
            raise RuntimeError("Only .wav files are supported.")

        sounds_dir = get_sounds_dir()
        sounds_dir.mkdir(parents=True, exist_ok=True)

        base_name = BUILTIN_WAV_NAMES.get(event_key, src.name)
        stem      = Path(base_name).stem
        dest      = sounds_dir / base_name

        counter = 1
        while dest.exists() and dest.read_bytes() != src.read_bytes():
            dest = sounds_dir / f"{stem}_{counter}.wav"
            counter += 1

        if not dest.exists():
            shutil.copy2(str(src), str(dest))

        display = dest.name
        return f"file:{dest}", display

    # ──────────────────────────────────────────────────────────────────────────
    # Playback
    # ──────────────────────────────────────────────────────────────────────────

    def _play_once(self, sound: str, blocking: bool = False):
        """sound باید قبلاً resolve شده باشه (بدون builtin:)"""
        if not sound or sound == "mute":
            return
        if sound.startswith("system:"):
            self._play_system(sound)
        elif sound.startswith("file:"):
            file_path = sound[5:]
            self._play_file(file_path, blocking)

    @staticmethod
    def _play_system(sound: str):
        try:
            mapping = {
                "system:default":     winsound.MB_OK,
                "system:asterisk":    winsound.MB_ICONASTERISK,
                "system:exclamation": winsound.MB_ICONEXCLAMATION,
                "system:question":    winsound.MB_ICONQUESTION,
                "system:critical":    winsound.MB_ICONHAND,
            }
            winsound.MessageBeep(mapping.get(sound, winsound.MB_ICONEXCLAMATION))
        except Exception as e:
            print(f"[SoundManager] System sound error: {e}")

    def _play_file(self, path: str, blocking: bool = False):
        p = Path(path).resolve()
        if not p.exists():
            raise FileNotFoundError(f"File not found: {p}")
        if p.suffix.lower() != ".wav":
            raise RuntimeError(
                f"Only .wav files supported. '{p.suffix}' is not allowed.\n"
                "Please convert your audio to .wav format."
            )
        self._stop_flag.clear()
        winsound.PlaySound(str(p), winsound.SND_FILENAME | winsound.SND_NODEFAULT | winsound.SND_ASYNC)

    # ──────────────────────────────────────────────────────────────────────────
    # Alarm loop
    # ──────────────────────────────────────────────────────────────────────────

    def _alarm_loop(self, cfg: dict, on_tick: Callable | None):
        wait  = cfg.get("wait_before_alarm", 15)
        delay = cfg.get("alarm_loop_delay", 2)
        sound = resolve_sound_value(self._get_sound("confirm_screen"))
        elapsed = 0
        while elapsed < wait and not self._alarm_stop.is_set():
            time.sleep(1)
            elapsed += 1
            if on_tick:
                on_tick(elapsed)
        while not self._alarm_stop.is_set():
            self._play_once(sound)
            for _ in range(max(1, delay)):
                if self._alarm_stop.is_set():
                    break
                time.sleep(1)
                elapsed += 1
                if on_tick:
                    on_tick(elapsed)
        with self._lock:
            self._alarm_active = False

    # ──────────────────────────────────────────────────────────────────────────
    # Config helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _cfg(self) -> dict:
        return self.db.get_config()

    def _global_enabled(self) -> bool:
        return self._cfg().get("sound_enabled", True)

    def _get_sound(self, event: str) -> str:
        """مقدار خام config رو برمی‌گردونه (هنوز resolve نشده)"""
        return self._cfg().get(f"sound_{event}", DEFAULT_SOUNDS.get(event, "mute"))
