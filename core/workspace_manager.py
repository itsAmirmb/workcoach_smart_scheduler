"""
workspace_manager.py
─────────────────────
Virtual Desktop concept for WorkCoach.

Each workspace is a completely isolated environment with its own:
  - tasks, sessions, config
  - categories, scheduler settings
  - progress history

Structure:
  data/
    global.json            ← workspace list + current active
    workspaces/
      Default/
        tasks.json
        sessions.json
        config.json
      Concour/
        ...
      University/
        ...
"""

import json
import shutil
from pathlib import Path
from datetime import datetime
from core.db_manager import DatabaseManager


GLOBAL_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
WORKSPACES_DIR  = GLOBAL_DATA_DIR / "workspaces"
GLOBAL_FILE     = GLOBAL_DATA_DIR / "global.json"

DEFAULT_GLOBAL = {
    "current": "Default",
    "workspaces": [
        {
            "id":          "Default",
            "name":        "Default",
            "icon":        "🏠",
            "color":       "#89b4fa",
            "created_at":  datetime.now().isoformat(),
            "description": "Main workspace",
        }
    ],
}


class WorkspaceManager:
    """
    Manages workspace lifecycle and switching.

    Usage:
        wm  = WorkspaceManager()
        db  = wm.current_db()        # DatabaseManager for active workspace
        wm.switch("Concour")         # switch active workspace
        wm.create("University", "🎓", "#a6e3a1")
    """

    def __init__(self):
        WORKSPACES_DIR.mkdir(parents=True, exist_ok=True)
        if not GLOBAL_FILE.exists():
            self._write_global(DEFAULT_GLOBAL)
        self._migrate_legacy()
        self._ensure_workspace_dirs()

    # ── Global file I/O ───────────────────────────────────────────────────────

    def _read_global(self) -> dict:
        with open(GLOBAL_FILE, encoding="utf-8") as f:
            return json.load(f)

    def _write_global(self, data: dict):
        with open(GLOBAL_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    # ── Migration: move old flat data/ files into Default workspace ───────────

    def _migrate_legacy(self):
        default_dir = WORKSPACES_DIR / "Default"
        default_dir.mkdir(exist_ok=True)
        for fname in ("tasks.json", "sessions.json", "config.json"):
            src = GLOBAL_DATA_DIR / fname
            dst = default_dir / fname
            if src.exists() and not dst.exists():
                shutil.copy(src, dst)

    def _ensure_workspace_dirs(self):
        g = self._read_global()
        for ws in g["workspaces"]:
            (WORKSPACES_DIR / ws["id"]).mkdir(exist_ok=True)

    # ── Read workspace list ───────────────────────────────────────────────────

    def list_workspaces(self) -> list:
        return self._read_global()["workspaces"]

    def current_workspace_id(self) -> str:
        return self._read_global()["current"]

    def current_workspace_info(self) -> dict:
        g   = self._read_global()
        cur = g["current"]
        return next((w for w in g["workspaces"] if w["id"] == cur), g["workspaces"][0])

    def get_workspace_info(self, ws_id: str) -> dict | None:
        g = self._read_global()
        return next((w for w in g["workspaces"] if w["id"] == ws_id), None)

    # ── DatabaseManager for a workspace ──────────────────────────────────────

    def current_db(self) -> DatabaseManager:
        return self.db_for(self.current_workspace_id())

    def db_for(self, ws_id: str) -> DatabaseManager:
        data_dir = WORKSPACES_DIR / ws_id
        data_dir.mkdir(exist_ok=True)
        return DatabaseManager(data_dir=data_dir)

    # ── Workspace stats (for switcher UI) ─────────────────────────────────────

    def workspace_stats(self, ws_id: str) -> dict:
        try:
            db      = self.db_for(ws_id)
            tasks   = db.get_all_tasks()
            pending = sum(1 for t in tasks if t.get("status") != "done")
            done    = len(tasks) - pending
            mins    = sum(t.get("estimated_minutes", 0) for t in tasks
                          if t.get("status") != "done")
            last    = db.get_last_session()
            return {
                "total":    len(tasks),
                "pending":  pending,
                "done":     done,
                "rem_min":  mins,
                "last_session": last["started_at"][:10] if last else None,
            }
        except Exception:
            return {"total": 0, "pending": 0, "done": 0, "rem_min": 0, "last_session": None}

    # ── Switch ────────────────────────────────────────────────────────────────

    def switch(self, ws_id: str) -> bool:
        """Set active workspace. Returns True if changed."""
        g = self._read_global()
        if not any(w["id"] == ws_id for w in g["workspaces"]):
            return False
        if g["current"] == ws_id:
            return False
        g["current"] = ws_id
        self._write_global(g)
        return True

    # ── Create ────────────────────────────────────────────────────────────────

    def create(self, name: str, icon: str = "📁", color: str = "#89b4fa",
                description: str = "") -> str:
        """Create a new workspace. Returns its id."""
        g      = self._read_global()
        ws_id  = name.strip().replace(" ", "_")

        # Ensure unique id
        existing_ids = {w["id"] for w in g["workspaces"]}
        base, n = ws_id, 2
        while ws_id in existing_ids:
            ws_id = f"{base}_{n}"; n += 1

        ws_dir = WORKSPACES_DIR / ws_id
        ws_dir.mkdir(exist_ok=True)

        g["workspaces"].append({
            "id":          ws_id,
            "name":        name.strip(),
            "icon":        icon,
            "color":       color,
            "created_at":  datetime.now().isoformat(),
            "description": description,
        })
        self._write_global(g)
        return ws_id

    # ── Rename ────────────────────────────────────────────────────────────────

    def rename(self, ws_id: str, new_name: str, icon: str = None,
               color: str = None, description: str = None):
        g = self._read_global()
        for ws in g["workspaces"]:
            if ws["id"] == ws_id:
                ws["name"] = new_name.strip()
                if icon        is not None: ws["icon"]        = icon
                if color       is not None: ws["color"]       = color
                if description is not None: ws["description"] = description
                break
        self._write_global(g)

    # ── Delete ────────────────────────────────────────────────────────────────

    def delete(self, ws_id: str) -> bool:
        """Delete workspace and all its data. Cannot delete the last one."""
        g = self._read_global()
        if len(g["workspaces"]) <= 1:
            return False
        if ws_id == "Default":
            return False   # Default is protected

        g["workspaces"] = [w for w in g["workspaces"] if w["id"] != ws_id]

        # If deleted the active one, switch to Default
        if g["current"] == ws_id:
            g["current"] = g["workspaces"][0]["id"]

        self._write_global(g)

        ws_dir = WORKSPACES_DIR / ws_id
        if ws_dir.exists():
            shutil.rmtree(ws_dir)

        return True

    # ── Duplicate ─────────────────────────────────────────────────────────────

    def duplicate(self, ws_id: str, new_name: str) -> str:
        """Copy all tasks/config from ws_id into a new workspace."""
        src_info   = self.get_workspace_info(ws_id)
        icon       = src_info.get("icon",  "📋") if src_info else "📋"
        color      = src_info.get("color", "#89b4fa") if src_info else "#89b4fa"
        new_id     = self.create(new_name, icon, color, f"Copy of {ws_id}")
        src_dir    = WORKSPACES_DIR / ws_id
        dst_dir    = WORKSPACES_DIR / new_id
        for fname in ("tasks.json", "sessions.json", "config.json"):
            src = src_dir / fname
            dst = dst_dir / fname
            if src.exists():
                shutil.copy(src, dst)
        return new_id
