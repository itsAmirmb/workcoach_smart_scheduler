"""
db_manager.py
─────────────
JSON database management — read/write layer
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from core.event_logger import EventLogger

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

DEFAULT_CONFIG = {
    "work_slot_minutes":        25,
    "short_break_minutes":       5,
    "long_break_minutes":       20,
    "slots_before_long_break":   4,
    "work_hours_per_day":        8,
    "work_days":          [0,1,2,3,4],
    "theme":                 "light",
    "widget_position":     [1194, 128],
    "widget_opacity":           1.0,
    "sound_enabled":            True,
    "notify_before_deadline":    30,
    "learning_enabled":         True,
    "categories":          ["General"],
    "category_order":      [],          # ترتیب دستی کتگوری‌ها (خالی = alphabetical)
    "category_sort_mode":  "custom",    # custom | excluded | most_tasks | fewest_tasks | alpha
    # Widget appearance
    "ui_scale":             1.7,
    "widget_always_on_top": True,
    "widget_transparent_bg": False,
    "mini_widget_position": [1352, 210],
    # Sound events (value: "builtin:<fname>" | "system:asterisk" | "file:C:/path.wav" | "mute")
    # NOTE: "builtin:" prefix means a built-in wav whose path is resolved at runtime
    #       via get_sounds_dir() — stays valid even after exe is moved/reinstalled.
    "sound_session_start":    "system:asterisk",
    "sound_short_break":      "system:exclamation",
    "sound_long_break":       "system:question",
    "sound_confirm_screen":   "system:critical",
    "sound_task_start":       "system:asterisk",
    "sound_session_complete": "system:default",
    # Alarm (looping sound on confirm screen)
    "alarm_enabled":          True,
    "wait_before_alarm":      15,   # seconds silence before alarm
    "alarm_loop_delay":        2,   # seconds between repetitions
    # Pause reason
    "pause_reason_threshold_min": 5,
    "reward_folder":          "",          # خالی = غیرفعال
    "reward_on_long_break":   True,
    "setup_completed" : False,
    "debug_enabled":          False,
    # Task selection diversity constraints
    "min_distinct_tasks_enabled": False,
    "min_distinct_tasks":         2,
    "min_distinct_cats_enabled":  False,
    "min_distinct_cats":          2,
}


class DatabaseManager:

    def __init__(self, data_dir: "Path | None" = None):
        self._dir = Path(data_dir) if data_dir else DATA_DIR
        self._dir.mkdir(parents=True, exist_ok=True)
        self.tasks_path    = self._dir / "tasks.json"
        self.sessions_path = self._dir / "sessions.json"
        self.config_path   = self._dir / "config.json"
        self._init_files()
        self.event_logger = EventLogger(self._dir)
        self._migrate_orders()
        

    def _init_files(self):
        if not self.tasks_path.exists():
            self._write(self.tasks_path, [])
        if not self.sessions_path.exists():
            self._write(self.sessions_path, [])
        if not self.config_path.exists():
            self._write(self.config_path, DEFAULT_CONFIG)
        else:
            existing = self._read(self.config_path)
            updated  = False
            for k, v in DEFAULT_CONFIG.items():
                if k not in existing:
                    existing[k] = v
                    updated = True
            if updated:
                self._write(self.config_path, existing)

        # ── اعمال خودکار built-in wav ها ─────────────────────────────────────
        self._apply_builtin_sounds()

    def _apply_builtin_sounds(self):
        """
        اگه فایل wav built-in وجود داشت، مقدار config رو به "builtin:<filename>"
        آپدیت می‌کنه — نه مسیر absolute.
        این باعث می‌شه بعد از جابه‌جایی exe هم صدا درست پیدا بشه.

        قوانین:
        - اگه مقدار فعلی "builtin:" باشه → بدون تغییر (قبلاً ست شده)
        - اگه مقدار فعلی "system:..." یا خالی باشه → آپدیت به builtin
        - اگه مقدار فعلی "file:..." باشه → کاربر صدای custom انتخاب کرده، دست نزن
        - اگه مقدار فعلی "mute" باشه → دست نزن (کاربر خاموشش کرده)
        """
        try:
            from core.sound_manager import get_sounds_dir, BUILTIN_WAV_NAMES
        except ImportError:
            return

        cfg     = self._read(self.config_path)
        updated = False

        for event_key, fname in BUILTIN_WAV_NAMES.items():
            wav_path  = get_sounds_dir() / fname
            cfg_key   = f"sound_{event_key}"
            cur_value = cfg.get(cfg_key, "")

            # فایل built-in وجود داره و کاربر صدای custom یا mute انتخاب نکرده
            if wav_path.exists() and not cur_value.startswith("file:") \
                                  and cur_value != "mute" \
                                  and not cur_value.startswith("builtin:"):
                cfg[cfg_key] = f"builtin:{fname}"
                updated = True

        if updated:
            self._write(self.config_path, cfg)

    def _migrate_orders(self):
        """
        Migration یک‌بار اجرا: تسک‌هایی که order ندارن (None/0) یا
        order تکراری دارن رو بر اساس order فعلی → priority → created_at
        مرتب و fix می‌کنه. اگه همه کتگوری‌ها سالم بودن، هیچ write ای نمی‌زنه.
        """
        tasks = self.get_all_tasks()
        cats: dict = {}
        for t in tasks:
            cat = t.get("category") or "General"
            cats.setdefault(cat, []).append(t)

        needs_write = False
        for cat, cat_tasks in cats.items():
            orders = [t.get("order") for t in cat_tasks]
            has_none = any(o is None or o == 0 for o in orders)
            has_dup  = len(set(o for o in orders if o)) != len([o for o in orders if o])
            if not has_none and not has_dup:
                continue  # این کتگوری سالمه

            sorted_tasks = sorted(
                cat_tasks,
                key=lambda t: (
                    1 if t.get("excluded") else 0,   # excluded همیشه آخر
                    t.get("order") or 9999,
                    -t.get("priority", 2),
                    t.get("created_at", ""),
                )
            )
            id_to_order = {t["id"]: idx + 1 for idx, t in enumerate(sorted_tasks)}
            for t in tasks:
                if t["id"] in id_to_order:
                    t["order"] = id_to_order[t["id"]]
            needs_write = True

        if needs_write:
            self._write(self.tasks_path, tasks)

    @staticmethod
    def _read(path: Path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def _write(path: Path, data):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    # ── Tasks ─────────────────────────────────────────────────────────────────

    def get_all_tasks(self) -> list:
        return self._read(self.tasks_path)

    def get_pending_tasks(self) -> list:
        return [t for t in self.get_all_tasks() if t["status"] != "done"]

    def get_schedulable_tasks(self) -> list:
        """فقط تسک‌هایی که باید در برنامه‌ریزی روزانه قرار گیرند (excluded=False)"""
        return [t for t in self.get_pending_tasks() if not t.get("excluded", False)]
    
    def get_task_by_id(self, task_id: str):
        return next((t for t in self.get_all_tasks() if t["id"] == task_id), None)  

    def add_task(self, title: str, estimated_minutes: int, priority: int,
                 deadline: str, category: str = "General", notes: str = "",
                 excluded: bool = False, depends_on: list = None,
                 order: int = None) -> dict:
        tasks = self.get_all_tasks()
        # اگه order داده نشده، بعد از آخرین تسک همین کتگوری قرار بگیره
        if order is None:
            cat_tasks = [t for t in tasks if t.get("category", "General") == category]
            order = max((t.get("order", 0) for t in cat_tasks), default=0) + 1
        task = {
            "id":                 str(uuid.uuid4())[:8],
            "title":              title,
            "estimated_minutes":  estimated_minutes,
            "priority":           priority,
            "deadline":           deadline,
            "category":           category,
            "notes":              notes,
            "status":             "todo",
            "progress_percent":   0,
            "actual_minutes":     0,
            "excluded":           excluded,
            "depends_on":         depends_on or [],   # list of task_id strings
            "order":              order,               # ترتیب در کتگوری (1-based)
            "created_at":         datetime.now().isoformat(),
        }
        tasks.append(task)
        self._write(self.tasks_path, tasks)
        return task

    def update_task(self, task_id: str, **kwargs) -> bool:
        tasks = self.get_all_tasks()
        for t in tasks:
            if t["id"] == task_id:
                t.update(kwargs)
                t["updated_at"] = datetime.now().isoformat()
                self._write(self.tasks_path, tasks)
                return True
        return False

    def delete_task(self, task_id: str):
        tasks = [t for t in self.get_all_tasks() if t["id"] != task_id]
        self._write(self.tasks_path, tasks)

    def mark_done(self, task_id: str, actual_minutes: int = 0):
        self.update_task(task_id, status="done", progress_percent=100,
                         actual_minutes=actual_minutes,
                         completed_at=datetime.now().isoformat())

    # ── Sessions ──────────────────────────────────────────────────────────────

    def save_session(self, session: dict):
        sessions = self._read(self.sessions_path)
        session.setdefault("id", str(uuid.uuid4())[:8])
        sessions.append(session)
        self._write(self.sessions_path, sessions)

    def get_sessions(self) -> list:
        return self._read(self.sessions_path)

    def get_last_session(self):
        sessions = self.get_sessions()
        return sessions[-1] if sessions else None

    # ── Config ────────────────────────────────────────────────────────────────

    def get_config(self) -> dict:
        return self._read(self.config_path)

    def update_config(self, **kwargs):
        config = self.get_config()
        config.update(kwargs)
        self._write(self.config_path, config)

    def reset_config(self):
        self._write(self.config_path, DEFAULT_CONFIG)

    # ── Categories ────────────────────────────────────────────────────────────

    def get_categories(self) -> list:
        cfg_cats  = set(self.get_config().get("categories", ["General"]))
        task_cats = {t.get("category") or "General" for t in self.get_all_tasks()}
        return sorted(cfg_cats | task_cats)

    def add_category(self, name: str):
        cats = self.get_config().get("categories", ["General"])
        if name not in cats:
            cats.append(name)
            self.update_config(categories=cats)

    def remove_category(self, name: str):
        cats = self.get_config().get("categories", ["General"])
        if name in cats and name != "General":
            cats.remove(name)
            self.update_config(categories=cats)

    def reorder_tasks_in_category(self, category: str, ordered_ids: list):
        """ترتیب تسک‌های یک کتگوری رو طبق لیست ordered_ids آپدیت می‌کنه."""
        tasks = self.get_all_tasks()
        id_to_order = {tid: idx + 1 for idx, tid in enumerate(ordered_ids)}
        for t in tasks:
            if t.get("category", "General") == category and t["id"] in id_to_order:
                t["order"] = id_to_order[t["id"]]
                t["updated_at"] = datetime.now().isoformat()
        self._write(self.tasks_path, tasks)

    def get_blocking_task(self, task: dict) -> "dict | None":
        """
        اگه تسکی در کتگوریش پیش‌نیاز داره (order کمتر از خودش و هنوز done نشده)،
        اون تسک رو برمی‌گردونه. وگرنه None.
        """
        cat = task.get("category", "General")
        my_order = task.get("order", 0)
        if my_order <= 1:
            return None
        # همه تسک‌های همین کتگوری که order کمتری دارن و done نشدن
        cat_tasks = [
            t for t in self.get_all_tasks()
            if t.get("category", "General") == cat
            and t["id"] != task["id"]
            and t.get("order", 0) < my_order
            and t.get("status") != "done"
        ]
        if not cat_tasks:
            return None
        # نزدیک‌ترین پیش‌نیاز (بالاترین order که از خودم کمتره)
        return max(cat_tasks, key=lambda t: t.get("order", 0))

    def rename_category(self, old_name: str, new_name: str):
        cats = self.get_config().get("categories", ["General"])
        if old_name in cats:
            cats[cats.index(old_name)] = new_name
            self.update_config(categories=cats)
        # category_order هم آپدیت بشه
        order = self.get_category_order()
        if old_name in order:
            order[order.index(old_name)] = new_name
            self.set_category_order(order)
        for t in self.get_all_tasks():
            if t.get("category") == old_name:
                self.update_task(t["id"], category=new_name)

    # ── Category Order ────────────────────────────────────────────────────────

    def get_category_order(self) -> list:
        """ترتیب دستی کتگوری‌ها. کتگوری‌های نبود در لیست، آخر قرار می‌گیرند."""
        return self.get_config().get("category_order", [])

    def set_category_order(self, ordered: list):
        """ترتیب جدید کتگوری‌ها رو ذخیره می‌کنه."""
        self.update_config(category_order=ordered)