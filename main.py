import sys

# ── ویندوز: AppUserModelID باید قبل از هر چیزی ست بشه ────────────────────────
# بدون این خط، taskbar ویندوز آیکون پایتون رو نشون میده نه آیکون برنامه
if sys.platform == "win32":
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WorkCoach.App.1")

from PyQt5.QtWidgets import QApplication, QSystemTrayIcon, QMenu, QAction, QMessageBox
from PyQt5.QtGui import QIcon
from PyQt5.QtCore import Qt, QSharedMemory

from core.workspace_manager    import WorkspaceManager
from core.db_manager           import DatabaseManager
from core.smart_scheduler      import SmartScheduler
from core.timer_engine         import TimerEngine
from ui.widget               import DesktopWidget
from ui.panel                import ManagementPanel
from core.theme                import Theme
from core.session_persistence  import SessionPersistence, restore_engine
from core.date_utils           import fmt_datetime as _fmt_dt



import sys
import os
from PyQt5.QtGui import QIcon

def app_icon() -> QIcon:
    if getattr(sys, 'frozen', False):
        # برنامه فریز شده (exe در حال اجراست)
        # اگر حالت One File بود، از _MEIPASS استفاده کن
        if hasattr(sys, '_MEIPASS'):
            base_path = sys._MEIPASS
        else:
            # در حالت One Directory، فایل exe در کنار پوشه _internal است.
            # فایل 1.ico باید در همان پوشه exe قرار گیرد.
            base_path = os.path.dirname(sys.executable)
    else:
        # حالت عادی (اسکریپت پایتون)
        base_path = os.path.dirname(os.path.abspath(__file__))
    
    ico_path = os.path.join(base_path, '1.ico')
    return QIcon(ico_path)


class WorkCoachApp:

    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setApplicationName("WorkCoach")
        self.app.setWindowIcon(app_icon())          # taskbar / alt-tab icon
        self.app.setQuitOnLastWindowClosed(False)

        # ── Single‑instance lock ──────────────────────────────────────────
        self._shared_mem = QSharedMemory("WorkCoach_SingleInstance")
        if self._shared_mem.attach():
            # قبلاً یک نسخه در حال اجراست
            QMessageBox.warning(
                None,
                "WorkCoach",
                "WorkCoach is already running.\n"
                "Only one instance can be open at a time."
            )
            sys.exit(0)
        if not self._shared_mem.create(1):
            # ایجاد حافظه مشترک با شکست مواجه شد (مثلاً خطای سیستمی)
            QMessageBox.critical(
                None,
                "WorkCoach",
                "Failed to create shared memory instance.\n"
                "Please close other copies and try again."
            )
            sys.exit(1)

        self.wm = WorkspaceManager()

        # Core objects — rebuilt on every workspace switch
        self.db          = None
        self.scheduler   = None
        self.engine      = None
        self.widget      = None
        self.panel       = None
        self.persistence = None   # SessionPersistence — ذخیره/بازیابی سشن

        self._boot_workspace()

        # First-run setup
        cfg = self.db.get_config()
        if not cfg.get("setup_completed", False):
            self._run_setup()

        self._setup_tray()
    
    # ── LOG_Menu ───────────────────────────────────────────────

    def _open_logs(self):
        from ui.session_log_dialog import SessionLogDialog
        SessionLogDialog(self.db.event_logger, db=self.db, parent=self.widget).exec_()

    # ── Boot / Switch workspace ───────────────────────────────────────────────

    def _boot_workspace(self):
        """Create all core objects for the current workspace."""
        self.db        = self.wm.current_db()
        Theme.apply(self.db)
        self.scheduler = SmartScheduler(self.db)
        self.engine    = TimerEngine(self.db, self.scheduler, logger=self.db.event_logger)

        # ── Session persistence ───────────────────────────────────────────
        self.persistence = SessionPersistence(self.db._dir)
        self._hook_persistence()

        if self.widget is None:
            self.widget = DesktopWidget(
                db              = self.db,
                engine          = self.engine,
                panel_callback  = self._open_panel,
                ws_callback     = self._open_switcher,
                wm              = self.wm,
            )
            self.widget._app_ref = self
            self.widget.setWindowIcon(app_icon())   # اطمینان از آیکون صحیح در taskbar
            self.widget.show()
            # بررسی سشن ذخیره‌شده — فقط اولین بار (نه موقع workspace switch)
            from PyQt5.QtCore import QTimer
            QTimer.singleShot(500, self._check_resume)
        else:
            # Hot-swap: update widget's references and refresh UI
            self.widget.db     = self.db
            self.widget.engine = self.engine
            self.engine.on_tick          = lambda e, t, s: None
            self.engine.on_slot_complete = lambda c, n: self.widget._bridge.slot_completed.emit()
            self.engine.on_session_end   = lambda:       self.widget._bridge.session_ended.emit()
            self.engine.on_state_change  = lambda s:     self.widget._bridge.state_changed.emit(s)
            self.engine.on_break_ended = lambda bt: self.widget._bridge.break_ended.emit(bt)

            self.widget.ws_bar.refresh()
            # Force button state reset — new engine is always "idle"
            self.widget._apply_state("idle")
            self.widget._refresh_ui()

    def _switch_workspace(self, ws_id: str):
        """Stop engine, switch workspace, rebuild everything."""
        if self.engine and self.engine.state in ("running", "paused"):
            # ذخیره سشن قبل از سوئیچ workspace
            if self.persistence:
                self.persistence.save(self.engine, force=True)
            self.engine.stop()

        self.wm.switch(ws_id)

        # Close panel (it holds a stale db reference)
        if self.panel and self.panel.isVisible():
            self.panel.close()
        self.panel = None

        self._boot_workspace()

        # Update tray tooltip
        info = self.wm.current_workspace_info()
        self.tray.setToolTip(f"WorkCoach — {info['icon']} {info['name']}")

    # ── System Tray ───────────────────────────────────────────────────────────

    def _setup_tray(self):
        info = self.wm.current_workspace_info()
        self.tray = QSystemTrayIcon(app_icon(), self.app)
        self.tray.setToolTip(f"WorkCoach — {info['icon']} {info['name']}")

        menu = QMenu()
        acts = [
            ("📌 Show Widget",       self.widget.show),
            ("📊 Session Logs",  self._open_logs),
            ("🖥️ Switch Workspace",  self._open_switcher),
            ("📋 Management Panel",  self._open_panel),
            ("⚙️ Work Preferences",  self._run_setup),
            ("📊 Schedule Analysis", self._open_analysis),
            None,
            ("▶ Start Session",      self._start),
            ("⏸ Pause / Resume",     self._toggle_pause),
            None,
            ("❌ Exit",              self._quit),
        ]
        for act in acts:
            if act is None:
                menu.addSeparator()
            else:
                a = QAction(act[0], menu)   # parent=menu prevents garbage collection
                a.triggered.connect(act[1])
                menu.addAction(a)

        
        menu.setStyleSheet(f"""
            QMenu {{
                background:{Theme.color('bg_base')}; color:{Theme.color('text')};
                border:1px solid {Theme.color('border')}; font-family:'Segoe UI'; font-size:13px;
                padding:4px;
            }}
            QMenu::item {{ padding:8px 24px; border-radius:4px; }}
            QMenu::item:selected {{ background:{Theme.color('bg_surface0')}; color:{Theme.color('text')}; }}
            QMenu::separator {{ background:{Theme.color('border')}; height:1px; margin:4px 8px; }}
        """)

        self.tray.setContextMenu(menu)
        # Left-click OR double-click → show widget
        def _tray_activated(reason):
            if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
                self.widget.show()
                self.widget.raise_()
                self.widget.activateWindow()
        self.tray.activated.connect(_tray_activated)
        self.tray.show()


    def _refresh_tray_menu(self):
        menu = self.tray.contextMenu()
        if menu:
            menu.setStyleSheet(f"""
                QMenu {{
                    background:{Theme.color('bg_base')}; color:{Theme.color('text')};
                    border:1px solid {Theme.color('border')}; font-family:'Segoe UI'; font-size:13px;
                    padding:4px;
                }}
                QMenu::item {{ padding:8px 24px; border-radius:4px; }}
                QMenu::item:selected {{ background:{Theme.color('bg_surface0')}; color:{Theme.color('text')}; }}
                QMenu::separator {{ background:{Theme.color('border')}; height:1px; margin:4px 8px; }}
            """)

    # ── Workspace Switcher ────────────────────────────────────────────────────

    def _open_switcher(self):
        from ui.workspace_switcher import WorkspaceSwitcher
        dlg = WorkspaceSwitcher(self.wm, parent=self.widget)
        dlg.workspace_switched.connect(self._switch_workspace)
        dlg.exec_()

    # ── Panel ─────────────────────────────────────────────────────────────────

    def _open_panel(self):
        if self.panel is None or not self.panel.isVisible():
            self.panel = ManagementPanel(self.db, self.scheduler, widget_ref=self.widget)
        self.panel.show()
        self.panel.raise_()
        self.panel.activateWindow()

    # ── Other ─────────────────────────────────────────────────────────────────

    def _run_setup(self):
        from ui.planner_setup_dialog import PlannerSetupDialog
        PlannerSetupDialog(self.db, parent=self.widget).exec_()

    def _open_analysis(self):
        from ui.planner_setup_dialog import RecommendationDialog
        RecommendationDialog(self.scheduler.build_full_schedule(), db=self.db, parent=self.widget).exec_()

    def _start(self):
        if self.engine.state in ("idle", "finished"):
            self.engine.start()
            self.tray.showMessage("WorkCoach", "Session started! 🚀",
                                  QSystemTrayIcon.Information, 2000)

    def _toggle_pause(self):
        if   self.engine.state == "running": self.engine.pause()
        elif self.engine.state == "paused":  self.engine.resume()

    def _quit(self):
        # ذخیره سشن قبل از خروج
        if self.engine and self.persistence:
            if self.engine.state in ("running", "paused", "waiting"):
                self.persistence.save(self.engine, force=True)
            else:
                self.persistence.clear()
        if self.engine: self.engine.stop()
        self.tray.hide()
        self.app.quit()

    # ── Session Persistence Hooks ─────────────────────────────────────────────

    def _hook_persistence(self):
        """
        به callbacks های engine وصل می‌شه تا به‌طور خودکار state ذخیره بشه.
        هر بار که engine تغییر state می‌ده یا tick می‌زنه، ذخیره انجام می‌شه.
        """
        pers = self.persistence
        eng  = self.engine
        if not pers:
            return

        _orig_tick         = eng.on_tick
        _orig_state_change = eng.on_state_change

        def _on_tick(elapsed, total, slot):
            # هر N ثانیه ذخیره (throttle داخل save() مدیریت می‌شه)
            pers.save(eng)
            if _orig_tick:
                _orig_tick(elapsed, total, slot)

        def _on_state_change(new_state):
            if new_state in ("running", "paused", "waiting"):
                pers.save(eng, force=True)
            elif new_state in ("finished", "idle"):
                pers.clear()          # سشن تموم شد → snapshot لازم نیست
            if _orig_state_change:
                _orig_state_change(new_state)

        eng.on_tick         = _on_tick
        eng.on_state_change = _on_state_change

    def _check_resume(self):
        """
        بررسی می‌کنه آیا snapshot ذخیره‌شده‌ای وجود داره.
        اگه بله، به کاربر پیشنهاد resume می‌ده.
        باید بعد از ساخته شدن widget صدا زده بشه.
        """
        if not self.persistence or not self.persistence.has_snapshot():
            return

        info = self.persistence.snapshot_info()
        if not info:
            return

        # فرمت زمان ذخیره
        try:
            from datetime import datetime as _dt
            saved_dt = _dt.fromisoformat(info["saved_at"])
            saved_str = _fmt_dt(self.db, saved_dt)
        except Exception:
            saved_str = info.get("saved_at", "")

        state_fa = {"paused": "مکث‌شده", "running": "در حال اجرا",
                    "waiting": "انتظار تأیید"}.get(info["state"], info["state"])

        msg = (
            f"یک سشن کاری ذخیره‌شده پیدا شد:\n\n"
            f"  🕐 ذخیره شده در:  {saved_str}\n"
            f"  📊 وضعیت:  {state_fa}\n"
            f"  ✅ اسلات‌های کامل: {info['work_done']} از {info['work_total']}\n\n"
            f"آیا می‌خواهید سشن را ادامه دهید؟"
        )

        from PyQt5.QtWidgets import QMessageBox
        reply = QMessageBox.question(
            self.widget,
            "ادامه سشن قبلی",
            msg,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )

        if reply == QMessageBox.Yes:
            snapshot = self.persistence.load()
            if snapshot and restore_engine(self.engine, snapshot):
                self.persistence.clear()         # snapshot خوانده شد
                self._hook_persistence()         # hook مجدد (engine reset شده)
                # اعلام به widget که state تغییر کرده
                if self.engine.on_state_change:
                    self.engine.on_state_change("paused")
            else:
                self.persistence.clear()
        else:
            self.persistence.clear()

    def run(self) -> int:
        return self.app.exec_()


if __name__ == "__main__":
    sys.exit(WorkCoachApp().run())