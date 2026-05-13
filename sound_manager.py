"""
sound_manager.py
────────────────
Centralized audio system for WorkCoach.
Fixed: better error handling and fallback.
"""

from __future__ import annotations
import threading
import time
import sys
from pathlib import Path
from typing import Callable, Optional

# PyQt5 for GUI messages (optional, only when QApplication exists)
try:
    from PyQt5.QtWidgets import QMessageBox
    from PyQt5.QtCore import QObject, pyqtSignal
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False

# ── System sound names → winsound constants ───────────────────────────────────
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
    "system:critical":    "Critical (alarm)",
    "mute":               "🔇 Mute",
}

DEFAULT_SOUNDS = {
    "session_start":   "system:asterisk",
    "short_break":     "system:exclamation",
    "long_break":      "system:question",
    "confirm_screen":  "system:critical",
    "task_start":      "system:asterisk",
    "session_complete":"system:default",
}

DEFAULT_ALARM_CONFIG = {
    "alarm_enabled":       True,
    "wait_before_alarm":   15,
    "alarm_loop_delay":    2,
}


class SoundManager:
    def __init__(self, db):
        self.db           = db
        self._alarm_thread: Optional[threading.Thread] = None
        self._alarm_stop  = threading.Event()
        self._alarm_active = False
        self._lock         = threading.Lock()

    # ══════════════════════════════════════════════════════════════════════════
    # Public API
    # ══════════════════════════════════════════════════════════════════════════

    def play(self, event: str):
        if not self._global_enabled():
            return
        sound = self._get_sound(event)
        threading.Thread(target=self._play_once, args=(sound,), daemon=True).start()

    def start_alarm(self, on_tick: Callable[[int], None] | None = None):
        self.stop_alarm()
        cfg = self._cfg()
        if not cfg.get("alarm_enabled", True):
            return
        if not self._global_enabled():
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
        """
        Test a sound synchronously (blocks until playback finishes or fails).
        Returns True if succeeded, False otherwise.
        """
        if not sound_value or sound_value == "mute":
            return False
        try:
            self._play_once(sound_value)
            return True
        except Exception as e:
            print(f"[SoundManager] Test failed: {e}")
            # If GUI is available, show message box
            if QT_AVAILABLE:
                try:
                    from PyQt5.QtWidgets import QApplication
                    if QApplication.instance():
                        QMessageBox.warning(None, "Sound Test Failed",
                            f"Cannot play sound:\n{sound_value}\n\n"
                            "Supported formats: .wav (Windows system sounds)\n"
                            "For MP3/OGG, install pygame: pip install pygame")
                except:
                    pass
            return False

    def is_alarm_active(self) -> bool:
        return self._alarm_active

    # ══════════════════════════════════════════════════════════════════════════
    # Alarm loop
    # ══════════════════════════════════════════════════════════════════════════

    def _alarm_loop(self, cfg: dict, on_tick: Callable | None):
        wait   = cfg.get("wait_before_alarm", 15)
        delay  = cfg.get("alarm_loop_delay",   2)
        sound  = self._get_sound("confirm_screen")
        elapsed = 0

        # Silent countdown phase
        while elapsed < wait and not self._alarm_stop.is_set():
            time.sleep(1)
            elapsed += 1
            if on_tick:
                on_tick(elapsed)

        # Alarm phase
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

    # ══════════════════════════════════════════════════════════════════════════
    # Sound playback
    # ══════════════════════════════════════════════════════════════════════════

    def _play_once(self, sound: str):
        """Play a single sound. Blocks calling thread."""
        if not sound or sound == "mute":
            return

        if sound.startswith("system:"):
            self._play_system(sound)
        elif sound.startswith("file:"):
            file_path = sound[5:]  # remove "file:" prefix
            self._play_file(file_path)

    @staticmethod
    def _play_system(sound: str):
        try:
            import winsound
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

    @staticmethod
    def _play_file(path: str):
        """Play a custom file (WAV with winsound, others with pygame if available)."""
        p = Path(path).resolve()
        if not p.exists():
            print(f"[SoundManager] File not found: {p}")
            return

        # First try winsound for .wav
        if p.suffix.lower() == ".wav":
            try:
                import winsound
                winsound.PlaySound(str(p), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
                return
            except Exception as e:
                print(f"[SoundManager] Winsound error: {e}")

        # For MP3/OGG, try pygame
        try:
            import pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.music.load(str(p))
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                time.sleep(0.1)
            pygame.mixer.music.unload()
        except ImportError:
            print("[SoundManager] pygame not installed. Cannot play MP3/OGG.")
            raise RuntimeError("pygame is required for MP3/OGG playback")
        except Exception as e:
            print(f"[SoundManager] pygame error: {e}")
            raise

    # ══════════════════════════════════════════════════════════════════════════
    # Config helpers
    # ══════════════════════════════════════════════════════════════════════════

    def _cfg(self) -> dict:
        return self.db.get_config()

    def _global_enabled(self) -> bool:
        return self._cfg().get("sound_enabled", True)

    def _get_sound(self, event: str) -> str:
        return self._cfg().get(f"sound_{event}", DEFAULT_SOUNDS.get(event, "mute"))