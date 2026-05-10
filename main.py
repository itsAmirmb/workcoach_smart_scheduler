"""
main.py
───────
WorkCoach entry point
"""

import sys
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon, QMenu, QAction
from PyQt5.QtGui import QIcon, QColor, QPixmap, QPainter
from PyQt5.QtCore import Qt

from db_manager           import DatabaseManager
from smart_scheduler      import SmartScheduler
from timer_engine         import TimerEngine
from widget               import DesktopWidget
from panel                import ManagementPanel


def make_tray_icon(color: str = "#89b4fa") -> QIcon:
    px = QPixmap(32, 32); px.fill(Qt.transparent)
    p  = QPainter(px); p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color)); p.setPen(Qt.NoPen)
    p.drawEllipse(2, 2, 28, 28); p.end()
    return QIcon(px)


class WorkCoachApp:

    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setApplicationName("WorkCoach")
        self.app.setQuitOnLastWindowClosed(False)

        self.db        = DatabaseManager()
        self.scheduler = SmartScheduler(self.db)
        self.engine    = TimerEngine(self.db, self.scheduler)

        # First-run setup
        cfg = self.db.get_config()
        if "variety_level" not in cfg:
            self._run_first_time_setup()

        self.panel  = None
        self.widget = DesktopWidget(
            db             = self.db,
            engine         = self.engine,
            panel_callback = self._open_panel,
        )

        self._setup_tray()
        self.widget.show()

    def _run_first_time_setup(self):
        from planner_setup_dialog import PlannerSetupDialog
        dlg = PlannerSetupDialog(self.db)
        dlg.exec_()

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(make_tray_icon(), self.app)
        self.tray.setToolTip("WorkCoach")
        menu = QMenu()

        acts = [
            ("📌 Show Widget",       self.widget.show),
            ("📋 Management Panel",  self._open_panel),
            ("⚙️ Work Preferences",   self._open_setup),
            ("📊 Schedule Analysis",  self._open_analysis),
            None,
            ("▶ Start Session",      self._start_from_tray),
            ("⏸ Pause / Resume",     self._toggle_pause),
            None,
            ("❌ Exit",              self._quit),
        ]
        for act in acts:
            if act is None:
                menu.addSeparator()
            else:
                a = QAction(act[0]); a.triggered.connect(act[1]); menu.addAction(a)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda r: (self.widget.show(), self.widget.raise_()) if r == QSystemTrayIcon.DoubleClick else None
        )
        self.tray.show()

    def _open_panel(self):
        if self.panel is None or not self.panel.isVisible():
            self.panel = ManagementPanel(self.db, self.scheduler)
        self.panel.show(); self.panel.raise_(); self.panel.activateWindow()

    def _open_setup(self):
        from planner_setup_dialog import PlannerSetupDialog
        PlannerSetupDialog(self.db, parent=self.widget).exec_()

    def _open_analysis(self):
        from planner_setup_dialog import RecommendationDialog
        result = self.scheduler.build_full_schedule()
        RecommendationDialog(result, parent=self.widget).exec_()

    def _start_from_tray(self):
        if self.engine.state in ("idle", "finished"):
            self.engine.start()
            self.tray.showMessage("WorkCoach", "Session started! 🚀",
                                  QSystemTrayIcon.Information, 2000)

    def _toggle_pause(self):
        if self.engine.state == "running":    self.engine.pause()
        elif self.engine.state == "paused":   self.engine.resume()

    def _quit(self):
        self.engine.stop(); self.tray.hide(); self.app.quit()

    def run(self) -> int:
        return self.app.exec_()


if __name__ == "__main__":
    sys.exit(WorkCoachApp().run())
