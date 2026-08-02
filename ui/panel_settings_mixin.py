"""
panel_settings_mixin.py
────────────────────────
Mixin برای ManagementPanel — همه چیز مربوط به Settings tab:
  • _build_settings_tab
  • _save_settings
  • _toggle_theme
  • _export_data / _import_data
"""

from pathlib import Path

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton,
    QFrame, QScrollArea, QGroupBox,
    QFormLayout, QCheckBox, QSpinBox,
    QDoubleSpinBox, QComboBox, QLineEdit,
    QFileDialog, QMessageBox,
)
from PyQt5.QtCore import Qt

from core.theme import Theme
from core.import_export import export_data, import_data


class SettingsMixin:
    """
    هیچ __init__ ای نداره.
    به self.db، self.widget_ref، و self.deadline_table دسترسی داره.
    """

    # ── Settings Tab ──────────────────────────────────────────────────────────

    def _build_settings_tab(self) -> QWidget:
        from core.sound_manager import SoundManager, SYSTEM_SOUND_LABELS, DEFAULT_SOUNDS, get_builtin_sound, BUILTIN_WAV_NAMES

        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        inner  = QWidget(); inner.setStyleSheet("background:transparent;")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(16,16,16,16); layout.setSpacing(16)
        scroll.setWidget(inner); outer.addWidget(scroll)

        cfg = self.db.get_config()
        snd = SoundManager(self.db)

        # ── Import / Export ───────────────────────────────────────────────────
        grp_io = QGroupBox("📁 Backup & Transfer")
        io_layout = QHBoxLayout(grp_io)
        btn_export = QPushButton("💾 Export Data")
        btn_export.setObjectName("btn_secondary")
        btn_export.clicked.connect(lambda: self._export_data())
        btn_import = QPushButton("📂 Import Data")
        btn_import.setObjectName("btn_secondary")
        btn_import.clicked.connect(lambda: self._import_data())
        io_layout.addWidget(btn_export)
        io_layout.addWidget(btn_import)
        io_layout.addStretch()
        layout.addWidget(grp_io)

        # ── Appearance ────────────────────────────────────────────────────────
        grp_appearance = QGroupBox("🎨 Appearance")
        app_layout = QHBoxLayout(grp_appearance)
        self.btn_theme_toggle = QPushButton(
            "☀️ Switch to Light" if Theme.is_dark() else "🌙 Switch to Dark"
        )
        self.btn_theme_toggle.setObjectName("btn_secondary")
        self.btn_theme_toggle.clicked.connect(self._toggle_theme)
        app_layout.addWidget(self.btn_theme_toggle)
        app_layout.addStretch()
        layout.addWidget(grp_appearance)

        # ── Calendar Type ─────────────────────────────────────────────────────
        grp_cal = QGroupBox("📆 Calendar / تقویم")
        cal_form = QFormLayout(grp_cal)
        self.cmb_calendar = QComboBox()
        self.cmb_calendar.addItem("🌍 Gregorian  (میلادی)", "gregorian")
        self.cmb_calendar.addItem("☀️ Jalali / Shamsi  (شمسی ۱۴۰۵)", "jalali")
        _cal_type = cfg.get("calendar_type", "gregorian")
        self.cmb_calendar.setCurrentIndex(0 if _cal_type == "gregorian" else 1)
        cal_info = QLabel("Affects all date displays: deadlines, day headers, planner cards.")
        cal_info.setObjectName("info"); cal_info.setWordWrap(True)
        cal_form.addRow("Date format:", self.cmb_calendar)
        cal_form.addRow("", cal_info)
        layout.addWidget(grp_cal)

        # ── Size ──────────────────────────────────────────────────────────────
        grp_ui = QGroupBox("💻 Widget Size"); form3 = QFormLayout(grp_ui)
        self.spin_opacity = QDoubleSpinBox(); self.spin_opacity.setRange(0.3,1.0); self.spin_opacity.setSingleStep(0.05)
        self.spin_opacity.setValue(cfg.get("widget_opacity",0.92))
        self.spin_scale = QDoubleSpinBox(); self.spin_scale.setRange(0.7,2.5); self.spin_scale.setSingleStep(0.1)
        self.spin_scale.setDecimals(1); self.spin_scale.setSuffix("x")
        self.spin_scale.setValue(cfg.get("ui_scale",1.0))
        self.spin_scale.setToolTip("0.8=small  1.0=normal  1.5=large  2.0=xlarge")
        self.chk_transp = QCheckBox("Transparent background"); self.chk_transp.setChecked(cfg.get("widget_transparent_bg",True))
        self.chk_aot    = QCheckBox("Always on top");          self.chk_aot.setChecked(cfg.get("widget_always_on_top",True))
        form3.addRow("Opacity:", self.spin_opacity)
        form3.addRow("UI Scale:", self.spin_scale)
        form3.addRow("Background:", self.chk_transp)
        form3.addRow("Window:", self.chk_aot)
        layout.addWidget(grp_ui)

        # ── Timing ────────────────────────────────────────────────────────────
        grp_t = QGroupBox("⏱️ Timing"); form = QFormLayout(grp_t)
        self.spin_work  = QSpinBox(); self.spin_work.setRange(5,120);  self.spin_work.setSuffix(" min")
        self.spin_short = QSpinBox(); self.spin_short.setRange(1,30);  self.spin_short.setSuffix(" min")
        self.spin_long  = QSpinBox(); self.spin_long.setRange(5,60);   self.spin_long.setSuffix(" min")
        self.spin_after      = QSpinBox(); self.spin_after.setRange(1,10)
        self.spin_max_consec = QSpinBox(); self.spin_max_consec.setRange(1,6)
        self.spin_work.setValue(cfg.get("work_slot_minutes",25))
        self.spin_short.setValue(cfg.get("short_break_minutes",5))
        self.spin_long.setValue(cfg.get("long_break_minutes",20))
        self.spin_after.setValue(cfg.get("slots_before_long_break",4))
        self.spin_max_consec.setValue(cfg.get("max_consecutive_slots",2))
        form.addRow("Work slot duration:", self.spin_work)
        form.addRow("Short break:", self.spin_short)
        form.addRow("Long break:", self.spin_long)
        form.addRow("Slots before long break:", self.spin_after)
        form.addRow("Max consecutive slots:", self.spin_max_consec)
        layout.addWidget(grp_t)

        # ── Work Hours ────────────────────────────────────────────────────────
        grp_h = QGroupBox("📅 Work Hours"); form2 = QFormLayout(grp_h)
        self.spin_hours = QDoubleSpinBox(); self.spin_hours.setRange(1,16)
        self.spin_hours.setSuffix(" h"); self.spin_hours.setSingleStep(0.5); self.spin_hours.setDecimals(1)
        self.spin_hours.setValue(float(cfg.get("work_hours_per_day", 8)))
        form2.addRow("Work hours per day:", self.spin_hours)
        layout.addWidget(grp_h)

        # ── Sound Events ──────────────────────────────────────────────────────
        grp_snd = QGroupBox("🔔 Sound Events")
        snd_layout = QVBoxLayout(grp_snd)
        self.chk_sound = QCheckBox("Enable all sounds")
        self.chk_sound.setChecked(cfg.get("sound_enabled", True))
        snd_layout.addWidget(self.chk_sound)

        SOUND_EVENTS = [
            ("session_start",    "▶ Session starts"),
            ("short_break",      "☕ Short break starts"),
            ("long_break",       "🌿 Long break starts"),
            ("confirm_screen",   "⏸ Confirm screen appears"),
            ("task_start",       "🔥 Next task starts"),
            ("session_complete", "🎉 All tasks complete"),
        ]

        BUILTIN_SOUNDS = list(SYSTEM_SOUND_LABELS.items())

        from core.sound_manager import get_sounds_dir, BUILTIN_WAV_NAMES
        for ev_key, fname in BUILTIN_WAV_NAMES.items():
            wav_path = get_sounds_dir() / fname
            if wav_path.exists():
                BUILTIN_WAV_SOUNDS_MAP = True
                break

        self._sound_combos = {}

        for event_key, event_label in SOUND_EVENTS:
            row = QHBoxLayout()
            row.setSpacing(6)

            lbl = QLabel(event_label)
            lbl.setFixedWidth(200)
            lbl.setStyleSheet(f"color:{Theme.color('text_sub')};font-size:12px;background:transparent;")
            row.addWidget(lbl)

            cmb = QComboBox()

            builtin_fname = BUILTIN_WAV_NAMES.get(event_key, "")
            builtin_path  = get_sounds_dir() / builtin_fname
            if builtin_path.exists():
                cmb.addItem(f"🎵 {builtin_fname}  [built-in]", f"file:{builtin_path}")

            for val, name in BUILTIN_SOUNDS:
                cmb.addItem(name, val)

            cmb.addItem("📂 Custom file...", "__browse__")

            cur = cfg.get(f"sound_{event_key}", DEFAULT_SOUNDS.get(event_key, "mute"))

            if not cur.startswith("file:") and builtin_path.exists():
                cur = f"file:{builtin_path}"

            idx2 = cmb.findData(cur)
            if idx2 >= 0:
                cmb.setCurrentIndex(idx2)
            elif cur.startswith("file:"):
                short = Path(cur[5:]).name
                cmb.insertItem(cmb.count() - 1, f"🎵 {short}", cur)
                cmb.setCurrentIndex(cmb.count() - 2)

            def _on_change(index, c=cmb, ek=event_key):
                if c.itemData(index) != "__browse__":
                    return
                path, _ = QFileDialog.getOpenFileName(
                    self, "Select Sound File", "", "WAV files (*.wav)"
                )
                if not path:
                    c.setCurrentIndex(0)
                    return
                try:
                    file_val, display = snd.import_custom_sound(path, ek)
                    existing_idx = c.findData(file_val)
                    if existing_idx >= 0:
                        c.setCurrentIndex(existing_idx)
                    else:
                        c.insertItem(c.count() - 1, f"🎵 {display}", file_val)
                        c.setCurrentIndex(c.count() - 2)
                except RuntimeError as e:
                    QMessageBox.warning(self, "Invalid File", str(e))
                    c.setCurrentIndex(0)

            cmb.currentIndexChanged.connect(_on_change)
            self._sound_combos[event_key] = cmb
            row.addWidget(cmb, 1)

            btn_test = QPushButton("▶ Test")
            btn_test.setObjectName("btn_secondary")
            btn_test.setFixedWidth(70)
            btn_test.clicked.connect(lambda _, c=cmb: snd.test_sound(c.currentData() or "mute"))
            row.addWidget(btn_test)

            snd_layout.addLayout(row)

        layout.addWidget(grp_snd)

        # ── Alarm Settings ────────────────────────────────────────────────────
        grp_alarm = QGroupBox("🚨 Confirm Screen Alarm")
        alarm_form = QFormLayout(grp_alarm)
        self.chk_alarm = QCheckBox("Enable looping alarm")
        self.chk_alarm.setChecked(cfg.get("alarm_enabled", True))
        self.spin_wait = QSpinBox()
        self.spin_wait.setRange(0, 120)
        self.spin_wait.setSuffix(" sec")
        self.spin_wait.setValue(cfg.get("wait_before_alarm", 15))
        self.spin_delay = QSpinBox()
        self.spin_delay.setRange(1, 30)
        self.spin_delay.setSuffix(" sec")
        self.spin_delay.setValue(cfg.get("alarm_loop_delay", 2))

        self.chk_alarm.toggled.connect(self.spin_wait.setEnabled)
        self.chk_alarm.toggled.connect(self.spin_delay.setEnabled)
        self.spin_wait.setEnabled(cfg.get("alarm_enabled", True))
        self.spin_delay.setEnabled(cfg.get("alarm_enabled", True))

        btn_test_alarm = QPushButton("▶ Test Alarm")
        btn_test_alarm.setObjectName("btn_secondary")
        btn_test_alarm.clicked.connect(lambda: snd.test_sound(
            self._sound_combos.get("confirm_screen", QComboBox()).currentData() or "mute"
        ))

        alarm_form.addRow("Looping alarm:", self.chk_alarm)
        alarm_form.addRow("Wait before alarm:", self.spin_wait)
        alarm_form.addRow("Delay between plays:", self.spin_delay)
        alarm_form.addRow("", btn_test_alarm)
        layout.addWidget(grp_alarm)

        # ── Reward Video ──────────────────────────────────────────────────────
        grp_reward = QGroupBox("🎬 Long Break Reward")
        form_r     = QFormLayout(grp_reward)

        self.chk_reward = QCheckBox("Play a random video on long break")
        self.chk_reward.setChecked(cfg.get("reward_on_long_break", True))
        form_r.addRow("Enable:", self.chk_reward)

        reward_row = QHBoxLayout()
        self.edit_reward_folder = QLineEdit()
        self.edit_reward_folder.setPlaceholderText("No folder selected — feature disabled")
        self.edit_reward_folder.setReadOnly(True)
        self.edit_reward_folder.setText(cfg.get("reward_folder", ""))
        self.edit_reward_folder.setStyleSheet(
            f"color:{Theme.color('text')};background:{Theme.color('bg_surface0')};"
            f"border-radius:6px;padding:4px 8px;"
        )

        btn_browse_reward = QPushButton("📂 Browse")
        btn_browse_reward.setObjectName("btn_secondary")
        btn_browse_reward.setFixedWidth(90)

        btn_clear_reward = QPushButton("✕")
        btn_clear_reward.setObjectName("btn_secondary")
        btn_clear_reward.setFixedWidth(32)
        btn_clear_reward.setToolTip("Clear folder — disables reward")

        def _browse_reward():
            folder = QFileDialog.getExistingDirectory(self, "Select Video Folder")
            if folder:
                self.edit_reward_folder.setText(folder)

        def _clear_reward():
            self.edit_reward_folder.setText("")

        btn_browse_reward.clicked.connect(_browse_reward)
        btn_clear_reward.clicked.connect(_clear_reward)

        reward_row.addWidget(self.edit_reward_folder)
        reward_row.addWidget(btn_browse_reward)
        reward_row.addWidget(btn_clear_reward)
        form_r.addRow("Video folder:", reward_row)

        info_r = QLabel("Supported: mp4 · mkv · avi · mov · wmv · webm\n"
                        "Each video plays once per session before repeating.")
        info_r.setObjectName("info"); info_r.setWordWrap(True)
        form_r.addRow("", info_r)

        layout.addWidget(grp_reward)

        # ── Learning ──────────────────────────────────────────────────────────
        grp_misc = QGroupBox("🧠 Learning"); form5 = QFormLayout(grp_misc)
        self.chk_learning = QCheckBox("Learn from my actual work times")
        self.chk_learning.setChecked(cfg.get("learning_enabled", True))
        form5.addRow("Smart estimation:", self.chk_learning)
        layout.addWidget(grp_misc)

        # ── Developer / Debug ─────────────────────────────────────────────────
        grp_debug = QGroupBox("🛠️ Developer"); form_dbg = QFormLayout(grp_debug)
        self.chk_debug = QCheckBox("Write scheduler debug file on panel open")
        self.chk_debug.setChecked(cfg.get("debug_enabled", False))
        info_dbg = QLabel("When enabled, a debug_scheduler_*.txt file is saved next to the data folder each time the panel opens.")
        info_dbg.setObjectName("info"); info_dbg.setWordWrap(True)
        form_dbg.addRow("Debug logging:", self.chk_debug)
        form_dbg.addRow("", info_dbg)
        layout.addWidget(grp_debug)

        btn_s = QPushButton("💾 Save Settings")
        btn_s.setObjectName("btn_primary")
        btn_s.clicked.connect(self._save_settings)
        layout.addWidget(btn_s, alignment=Qt.AlignLeft)
        layout.addStretch()

        w.setLayout(outer)
        return w

    def _toggle_theme(self):
        new_mode = "light" if Theme.is_dark() else "dark"
        Theme.set_mode(new_mode, self.db)
        self.btn_theme_toggle.setText(
            "☀️ Switch to Light" if Theme.is_dark() else "🌙 Switch to Dark"
        )
        self._apply_style()
        self._load_tasks()
        self._load_stats()

        if self.widget_ref:
            self.widget_ref._apply_style()
            self.widget_ref.update()
            mini = getattr(self.widget_ref, '_mini', None)
            if mini:
                mini._apply_style()
                mini._apply_scale()
                mini._sync()
                mini.update()
            app = getattr(self.widget_ref, '_app_ref', None)
            if app and hasattr(app, '_refresh_tray_menu'):
                app._refresh_tray_menu()

    def _export_data(self):
        export_data(self.db, self)

    def _import_data(self):
        if import_data(self.db, self):
            self._load_tasks()
            self._load_stats()
            if self.widget_ref:
                self.widget_ref._apply_style()

    def _save_settings(self):
        sound_updates = {}
        for event_key, cmb in getattr(self, "_sound_combos", {}).items():
            val = cmb.currentData()
            if val and val != "__browse__":
                sound_updates[f"sound_{event_key}"] = val

        self.db.update_config(
            work_slot_minutes=self.spin_work.value(),
            short_break_minutes=self.spin_short.value(),
            long_break_minutes=self.spin_long.value(),
            slots_before_long_break=self.spin_after.value(),
            max_consecutive_slots=self.spin_max_consec.value(),
            work_hours_per_day=float(self.spin_hours.value()),
            sound_enabled=self.chk_sound.isChecked(),
            widget_opacity=self.spin_opacity.value(),
            ui_scale=self.spin_scale.value(),
            widget_transparent_bg=self.chk_transp.isChecked(),
            widget_always_on_top=self.chk_aot.isChecked(),
            alarm_enabled=self.chk_alarm.isChecked(),
            wait_before_alarm=self.spin_wait.value(),
            alarm_loop_delay=self.spin_delay.value(),
            learning_enabled=self.chk_learning.isChecked(),
            debug_enabled=self.chk_debug.isChecked(),
            reward_on_long_break = self.chk_reward.isChecked(),
            reward_folder        = self.edit_reward_folder.text().strip(),
            calendar_type        = self.cmb_calendar.currentData(),
            **sound_updates,
        )

        if self.widget_ref:
            try:
                cfg = self.db.get_config()
                self.widget_ref.setWindowOpacity(cfg.get("widget_opacity", 0.92))
                scale = cfg.get("ui_scale", 1.0)
                self.widget_ref.setFixedWidth(int(300 * scale))
                self.widget_ref._apply_style()
                self.widget_ref.update()
            except Exception:
                pass

        mb = QMessageBox(self)
        mb.setStyleSheet(Theme.get("msg"))
        mb.setWindowTitle("Saved")
        mb.setText("Settings saved ✅")
        mb.exec_()

        # تاریخ‌ها ممکنه عوض شده باشن (میلادی ↔ شمسی)
        self._load_tasks()
        self._load_stats()