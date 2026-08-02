"""
debug_scheduler.py
──────────────────
دیباگ اسکدیولر WorkCoach

این ماژول رو از ManagementPanel.__init__  فراخوانی کن:

    from debug.debug_scheduler import dump_scheduler_debug
    dump_scheduler_debug(self.db, self.scheduler)

یه فایل  debug_scheduler_<timestamp>.txt  داخل  data/debug_logs/  می‌سازه.
"""

from __future__ import annotations
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from core.db_manager import DatabaseManager
    from core.smart_scheduler import SmartScheduler


# ─────────────────────────────────────────────────────────────────────────────
def _fmt_slot(slot: dict, idx: int) -> str:
    stype = slot.get("type", "work")
    if stype in ("short_break", "long_break"):
        label = "☕ Short Break" if stype == "short_break" else "🛋  Long Break"
        return f"  [{idx:>3}] {label:<16}  {slot.get('duration', '?')} min"
    title    = slot.get("task_title") or slot.get("task_id") or "?"
    duration = slot.get("duration", "?")
    task_id  = slot.get("task_id", "")
    slot_of  = slot.get("slot_of_task", "")
    return (f"  [{idx:>3}] 🔨 {title:<35}  {duration} min"
            f"  (id={task_id}  slot_of_task={slot_of})")


def _fmt_day_plan(dp) -> list:
    lines = []
    lines.append(f"  📅 Date : {dp.date}  ({dp.date.strftime('%A')})")
    lines.append(f"  ⏱  Total work : {dp.work_min} min")
    lines.append(f"  🗂  Task IDs   : {dp.task_ids}")
    lines.append(f"  🔢 Slots ({len(dp.slots)}):")
    for i, s in enumerate(dp.slots):
        lines.append(_fmt_slot(s, i + 1))
    return lines


def dump_scheduler_debug(db, scheduler, output_dir=None):
    now   = datetime.now()
    today = now.date()

    if output_dir is None:
        try:
            from core.db_manager import DATA_DIR
            output_dir = DATA_DIR.parent / "debug_logs"
        except Exception:
            output_dir = Path("debug_logs")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    ts   = now.strftime("%Y%m%d_%H%M%S")
    path = output_dir / f"debug_scheduler_{ts}.txt"

    lines = []

    def h(title):
        lines.append("")
        lines.append("=" * 70)
        lines.append(f"  {title}")
        lines.append("=" * 70)

    # ── Header ────────────────────────────────────────────────────────────────
    lines.append("WorkCoach — Scheduler Debug Dump")
    lines.append(f"Generated : {now.strftime('%Y-%m-%d  %H:%M:%S')}")
    lines.append(f"Today     : {today}  ({today.strftime('%A')})")

    # ══════════════════════════════════════════════════════════════════════════
    # 0. Preferences / UserProfile
    # ══════════════════════════════════════════════════════════════════════════
    h("0. PREFERENCES  (UserProfile + raw config)")

    try:
        profile = scheduler.get_profile()
        cfg     = db.get_config()

        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        work_day_names = [day_names[d] for d in sorted(profile.work_days)]

        lines.append("  ── Work Schedule ─────────────────────────────────────────────")
        lines.append(f"  work_hours_per_day        : {profile.work_hours_per_day} h")
        lines.append(f"  capacity_min/day          : {profile.capacity_minutes_per_day} min")
        lines.append(f"  work_start_hour           : {profile.work_start_hour}:00")
        lines.append(f"  work_days                 : {profile.work_days}  →  {', '.join(work_day_names)}")

        lines.append("")
        lines.append("  ── Pomodoro / Slots ──────────────────────────────────────────")
        lines.append(f"  work_slot_min             : {profile.work_slot_min} min")
        lines.append(f"  short_break_min           : {profile.short_break_min} min")
        lines.append(f"  long_break_min            : {profile.long_break_min} min")
        lines.append(f"  slots_before_long_break   : {profile.slots_before_long}")
        lines.append(f"  max_consecutive_slots     : {profile.max_consecutive_slots}")

        lines.append("")
        lines.append("  ── Task Selection ────────────────────────────────────────────")
        lines.append(f"  selection_mode            : {profile.selection_mode}")
        lines.append(f"  limit_tasks_enabled       : {profile.limit_tasks_enabled}")
        lines.append(f"  max_tasks_per_day_cfg     : {profile.max_tasks_per_day_cfg}  (effective: {profile.max_tasks_per_day})")
        lines.append(f"  min_distinct_tasks_enabled: {profile.min_distinct_tasks_enabled}")
        lines.append(f"  min_distinct_tasks        : {profile.min_distinct_tasks}")
        lines.append(f"  limit_cats_enabled        : {profile.limit_cats_enabled}")
        lines.append(f"  max_categories_per_day    : {profile.max_categories_per_day}")
        lines.append(f"  min_distinct_cats_enabled : {profile.min_distinct_cats_enabled}")
        lines.append(f"  min_distinct_cats         : {profile.min_distinct_cats}")

        lines.append("")
        lines.append("  ── Misc ──────────────────────────────────────────────────────")
        lines.append(f"  learning_enabled          : {profile.learning_enabled}")
        lines.append(f"  sound_enabled             : {profile.sound_enabled}")
        lines.append(f"  widget_opacity            : {profile.widget_opacity}")
        lines.append(f"  widget_always_on_top      : {cfg.get('widget_always_on_top', '?')}")
        lines.append(f"  widget_transparent_bg     : {cfg.get('widget_transparent_bg', '?')}")
        lines.append(f"  ui_scale                  : {cfg.get('ui_scale', '?')}")
        lines.append(f"  theme                     : {cfg.get('theme', '?')}")
        lines.append(f"  notify_before_deadline    : {cfg.get('notify_before_deadline', '?')} min")
        lines.append(f"  setup_completed           : {cfg.get('setup_completed', '?')}")

        lines.append("")
        lines.append("  ── Alarm & Reward ────────────────────────────────────────────")
        lines.append(f"  alarm_enabled             : {cfg.get('alarm_enabled', '?')}")
        lines.append(f"  wait_before_alarm         : {cfg.get('wait_before_alarm', '?')} sec")
        lines.append(f"  alarm_loop_delay          : {cfg.get('alarm_loop_delay', '?')} sec")
        lines.append(f"  reward_on_long_break      : {cfg.get('reward_on_long_break', '?')}")
        lines.append(f"  reward_folder             : {cfg.get('reward_folder', '') or '(disabled)'}")
        lines.append(f"  pause_reason_threshold    : {cfg.get('pause_reason_threshold_min', '?')} min")

        lines.append("")
        lines.append("  ── Sound Events ──────────────────────────────────────────────")
        sound_keys = [
            "sound_session_start", "sound_short_break", "sound_long_break",
            "sound_confirm_screen", "sound_task_start", "sound_session_complete",
        ]
        for k in sound_keys:
            lines.append(f"  {k:<35}: {cfg.get(k, '?')}")

        lines.append("")
        lines.append("  ── Categories ────────────────────────────────────────────────")
        cats = cfg.get("categories", [])
        lines.append(f"  categories ({len(cats)})  : {cats}")

        # learning accuracy factor
        lines.append("")
        lines.append("  ── Learning ──────────────────────────────────────────────────")
        try:
            factor = scheduler._accuracy_factor(profile)
            lines.append(f"  accuracy_factor           : {factor}  (1.0 = estimates are perfect)")
            done_tasks = [t for t in db.get_all_tasks()
                          if t["status"] == "done"
                          and t.get("actual_minutes", 0) > 0
                          and t.get("estimated_minutes", 0) > 0]
            lines.append(f"  done tasks with actuals   : {len(done_tasks)}  (need ≥3 to activate learning)")
        except Exception as e:
            lines.append(f"  accuracy_factor           : ERROR — {e}")

    except Exception as e:
        lines.append(f"  ERROR reading preferences: {e}")

    # ══════════════════════════════════════════════════════════════════════════
    # 1. همه تسک‌های آماده برنامه‌ریزی
    # ══════════════════════════════════════════════════════════════════════════
    h("1. SCHEDULABLE TASKS  (pending + excluded=False)")

    try:
        schedulable = db.get_schedulable_tasks()
    except Exception as e:
        schedulable = []
        lines.append(f"  ERROR: {e}")

    lines.append(f"  Count: {len(schedulable)}")
    lines.append("")

    for t in schedulable:
        deadline_str = t.get("deadline", "—")
        lines.append(
            f"  id={t['id']:<10}  "
            f"pri={t.get('priority', '?')}  "
            f"cat={t.get('category', 'General'):<15}  "
            f"order={str(t.get('order', '?')):<4}  "
            f"progress={t.get('progress_percent', 0):>3}%  "
            f"status={t.get('status', '?'):<8}  "
            f"excl={t.get('excluded', False)}"
        )
        lines.append(f"    title   : {t.get('title', '?')}")
        lines.append(
            f"    deadline: {deadline_str}  "
            f"est={t.get('estimated_minutes', '?')} min  "
            f"actual={t.get('actual_minutes', 0)} min"
        )
        dep = t.get("depends_on") or []
        if dep:
            lines.append(f"    depends : {dep}")
        lines.append("")

    # ══════════════════════════════════════════════════════════════════════════
    # 2. برنامه‌ریزی کامل (build_full_schedule)
    # ══════════════════════════════════════════════════════════════════════════
    h("2. FULL SCHEDULE  (build_full_schedule)")

    try:
        result = scheduler.build_full_schedule()
    except Exception as e:
        lines.append(f"  ERROR calling build_full_schedule: {e}")
        _write(path, lines)
        return path

    lines.append(f"  feasibility_ok : {result.feasibility_ok}")
    lines.append(f"  total slots    : {len(result.slots)}")
    lines.append(f"  day_plans      : {len(result.day_plans)}")

    if result.recommendations:
        lines.append("")
        lines.append("  Recommendations:")
        for r in result.recommendations:
            lines.append(f"    {r}")

    if result.warnings:
        lines.append("")
        lines.append("  Warnings:")
        for w in result.warnings:
            lines.append(f"    {w}")

    # ══════════════════════════════════════════════════════════════════════════
    # 3. Day Plan امروز
    # ══════════════════════════════════════════════════════════════════════════
    h(f"3. TODAY'S DAY PLAN  [{today}  {today.strftime('%A')}]")

    today_plan = next(
        (dp for dp in result.day_plans if dp.date == today), None
    )

    if today_plan:
        lines.extend(_fmt_day_plan(today_plan))
    else:
        lines.append("  (No DayPlan entry for today — showing result.slots directly)")
        lines.append(f"  Total slots: {len(result.slots)}")
        for i, s in enumerate(result.slots):
            lines.append(_fmt_slot(s, i + 1))

    # ══════════════════════════════════════════════════════════════════════════
    # 4. Day Plans روزهای بعد
    # ══════════════════════════════════════════════════════════════════════════
    h("4. NEXT DAYS' DAY PLANS")

    future_plans = [dp for dp in result.day_plans if dp.date > today]

    if not future_plans:
        lines.append("  (No future day plans)")
    else:
        for dp in future_plans:
            lines.append("")
            lines.extend(_fmt_day_plan(dp))

# ══════════════════════════════════════════════════════════════════════════
    # 5. get_slots_for_day  برای فردا و پس‌فردا  (تابع مستقل)
    # ══════════════════════════════════════════════════════════════════════════
    h("5. get_slots_for_day()  — NEXT WORK DAYS")

    try:
        next_work_days = scheduler.get_navigable_work_days(today, window=14)
        next_work_days = [d for d in next_work_days if d >= today][:50]
    except Exception as e:
        next_work_days = []
        lines.append(f"  ERROR calling get_navigable_work_days: {e}")

    for target_day in next_work_days:
        lines.append("")
        lines.append(f"  ── {target_day}  ({target_day.strftime('%A')}) ──")
        try:
            slots = scheduler.build_slots_for_date(target_day)
            if not slots:
                lines.append("    (no slots returned)")
            else:
                for i, s in enumerate(slots):
                    lines.append(_fmt_slot(s, i + 1))
        except Exception as e:
            lines.append(f"    ERROR: {e}")


    # ══════════════════════════════════════════════════════════════════════════
    # 6. Scored Tasks
    # ══════════════════════════════════════════════════════════════════════════
    h("6. SCORED TASKS  (sorted by score desc)")

    for rank, st in enumerate(result.scored_tasks, 1):
        t = st.task
        lines.append(
            f"  #{rank:<3}  score={st.score:>10.3f}  "
            f"remaining={st.remaining_min:>5} min  "
            f"overdue={st.is_overdue}  "
            f"feasible={st.feasible}  "
            f"deficit={st.deficit_min} min"
        )
        lines.append(
            f"       id={t['id']:<10}  "
            f"cat={t.get('category', 'General'):<15}  "
            f"title={t.get('title', '?')}"
        )

    _write(path, lines)
    print(f"[debug_scheduler] Dump written → {path}")
    return path


def _write(path, lines):
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
        f.write("\n")