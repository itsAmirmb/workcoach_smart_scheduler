"""
reward_player.py
────────────────
پخش رندوم ویدیو از یک پوشه مشخص به عنوان جایزه Long Break.
- بدون تکرار در یک سشن
- با default player ویندوز
"""

from __future__ import annotations
import random
import subprocess
from pathlib import Path
from typing import Optional


VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv", ".m4v"}


class RewardPlayer:
    def __init__(self):
        self._session_played: list[Path] = []   # فیلم‌های پخش‌شده در این سشن

    def reset_session(self):
        """در شروع سشن جدید صدا بزن تا تکرار ریست بشه."""
        self._session_played.clear()

    def pick(self, folder: str) -> Optional[str]:
        """
        یه ویدیو رندوم انتخاب می‌کنه ولی پخش نمی‌کنه.
        Returns: مسیر کامل فایل یا None
        """
        if not folder:
            return None
        folder_path = Path(folder)
        if not folder_path.exists() or not folder_path.is_dir():
            return None

        all_videos = [
            f for f in folder_path.iterdir()
            if f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS
        ]

        if not all_videos:
            return None

        unplayed = [v for v in all_videos if v not in self._session_played]
        if not unplayed:
            self._session_played.clear()
            unplayed = all_videos

        chosen = random.choice(unplayed)
        self._session_played.append(chosen)
        return str(chosen)

    def play_specific(self, path: str) -> bool:
        """یه فایل مشخص رو پخش می‌کنه."""
        try:
            subprocess.Popen(
                ["cmd", "/c", "start", "", path],
                shell=False,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            return True
        except Exception as e:
            print(f"[RewardPlayer] Failed to play {path}: {e}")
            return False

    def play(self, folder: str) -> Optional[str]:
        """انتخاب و پخش یکجا — برای backward compat."""
        chosen = self.pick(folder)
        if chosen:
            self.play_specific(chosen)
        return chosen