"""
smart_scheduler.py
──────────────────
Professional scheduling algorithm

Scoring Formula:
    base_score  = priority_weight * urgency_ratio
    urgency     = remaining_work_hours / max(hours_until_deadline, 0.1)
    final_score = base_score * completion_boost * overdue_penalty

Priority weights: 1→1  2→3  3→8  4→20  (exponential — urgent tasks dominate)
Completion boost: tasks > 60% done get +30% to finish them off
Overdue penalty:  past-deadline tasks get 10× score (must do now)

Daily distribution:
    - Respects user's variety preference (1=deep focus, 5=high variety)
    - Caps tasks/day at variety_level
    - Fills capacity with highest-score tasks first
    - Protects deadline-critical tasks by reserving capacity near deadline
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timedelta, date
from typing import List, Dict, Optional
import math

from db_manager import DatabaseManager


# ── Priority weights (exponential growth intentional) ─────────────────────────
PRIORITY_WEIGHTS = {1: 1.0, 2: 3.0, 3: 8.0, 4: 20.0}


# ─────────────────────────────────────────────────────────────────────────────
# Data Structures
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class UserProfile:
    work_hours_per_day:   float = 8.0
    work_start_hour:      int   = 9
    work_days:            List[int] = field(default_factory=lambda: [0,1,2,3,4])
    short_break_min:      int   = 5
    long_break_min:       int   = 20
    work_slot_min:        int   = 25
    slots_before_long:    int   = 4
    max_consecutive_slots: int  = 2      # max slots same task before forced switch
    sound_enabled:        bool  = True
    widget_opacity:       float = 0.92
    learning_enabled:     bool  = True

    selection_mode:         str   = "score"   # "free" | "score" | "balanced"
    limit_tasks_enabled:    bool  = True
    max_tasks_per_day_cfg:  int   = 3
    limit_cats_enabled:     bool  = False
    max_categories_per_day: int   = 2
    min_distinct_tasks_enabled: bool = False
    min_distinct_tasks:         int  = 2
    min_distinct_cats_enabled:  bool = False
    min_distinct_cats:          int  = 2
    anti_fatigue_enabled:       bool = False   # post-process: interleave work slots anti-fatigue

    @property
    def max_tasks_per_day(self) -> int:
        return self.max_tasks_per_day_cfg if self.limit_tasks_enabled else 99


    

    @property
    def capacity_minutes_per_day(self) -> int:
        return int(self.work_hours_per_day * 60)


@dataclass
class ScoredTask:
    task:              dict
    score:             float
    remaining_min:     int
    hours_until_dl:    float
    is_overdue:        bool
    feasible:          bool
    deficit_min:       int    = 0    # minutes short if infeasible


@dataclass
class DayPlan:
    date:          date
    slots:         List[dict] = field(default_factory=list)
    work_min:      int = 0
    task_ids:      List[str] = field(default_factory=list)


@dataclass
class ScheduleResult:
    slots:            List[dict]          # flat list for timer_engine
    day_plans:        List[DayPlan]       # per-day breakdown
    scored_tasks:     List[ScoredTask]
    recommendations:  List[str]
    warnings:         List[str]
    feasibility_ok:   bool


@dataclass
class _SimState:
    """
    نتیجه simulation یکپارچه برای تمام روزهای آینده.
    توسط _build_sim_state ساخته می‌شه و در build_slots_for_date /
    build_slots_for_date_range مصرف می‌شه.
    """
    slots_by_date: Dict[date, List[dict]]  # روز → slot های نهایی
    done_ids:      set                     # آی‌دی تسک‌های تموم‌شده
    sim_scored:    list                    # List[ScoredTask] بعد از simulation


# ─────────────────────────────────────────────────────────────────────────────
# Smart Scheduler
# ─────────────────────────────────────────────────────────────────────────────

class SmartScheduler:

    def __init__(self, db: DatabaseManager):
        self.db = db

    # ═════════════════════════════════════════════════════════════════════════
    # Public API
    # ═════════════════════════════════════════════════════════════════════════

    def get_profile(self) -> UserProfile:
        cfg = self.db.get_config()
        return UserProfile(
            work_hours_per_day  = cfg.get("work_hours_per_day",  8.0),
            work_start_hour     = cfg.get("work_start_hour",     9),
            work_days           = cfg.get("work_days",           [0,1,2,3,4]),
            short_break_min     = cfg.get("short_break_minutes", 5),
            long_break_min      = cfg.get("long_break_minutes",  20),
            work_slot_min       = cfg.get("work_slot_minutes",   25),
            slots_before_long   = cfg.get("slots_before_long_break", 4),
            max_consecutive_slots  = cfg.get("max_consecutive_slots",    2),
            sound_enabled          = cfg.get("sound_enabled",           True),
            widget_opacity      = cfg.get("widget_opacity",      0.92),
            learning_enabled    = cfg.get("learning_enabled",    True),

            selection_mode          = cfg.get("selection_mode",         "score"),
            limit_tasks_enabled     = cfg.get("limit_tasks_enabled",    True),
            max_tasks_per_day_cfg   = cfg.get("max_tasks_per_day_cfg",  3),
            limit_cats_enabled      = cfg.get("limit_cats_enabled",     False),
            max_categories_per_day  = cfg.get("max_categories_per_day", 2),
            min_distinct_tasks_enabled = cfg.get("min_distinct_tasks_enabled", False),
            min_distinct_tasks         = cfg.get("min_distinct_tasks",         2),
            min_distinct_cats_enabled  = cfg.get("min_distinct_cats_enabled",  False),
            min_distinct_cats          = cfg.get("min_distinct_cats",          2),
            anti_fatigue_enabled       = cfg.get("anti_fatigue_enabled",       False),
        )

    def save_profile(self, profile: UserProfile):
        self.db.update_config(
            work_hours_per_day      = profile.work_hours_per_day,
            work_start_hour         = profile.work_start_hour,
            work_days               = profile.work_days,
            short_break_minutes     = profile.short_break_min,
            long_break_minutes      = profile.long_break_min,
            work_slot_minutes       = profile.work_slot_min,
            slots_before_long_break  = profile.slots_before_long,
            max_consecutive_slots    = profile.max_consecutive_slots,
            sound_enabled           = profile.sound_enabled,
            widget_opacity          = profile.widget_opacity,
            learning_enabled        = profile.learning_enabled,

            selection_mode          = profile.selection_mode,
            limit_tasks_enabled     = profile.limit_tasks_enabled,
            max_tasks_per_day_cfg   = profile.max_tasks_per_day_cfg,
            limit_cats_enabled      = profile.limit_cats_enabled,
            max_categories_per_day  = profile.max_categories_per_day,
            min_distinct_tasks_enabled = profile.min_distinct_tasks_enabled,
            min_distinct_tasks         = profile.min_distinct_tasks,
            min_distinct_cats_enabled  = profile.min_distinct_cats_enabled,
            min_distinct_cats          = profile.min_distinct_cats,
            anti_fatigue_enabled       = profile.anti_fatigue_enabled,
        )

    def _get_cat_order_map(self) -> Dict[str, Dict[str, int]]:
        """
        یه map برمی‌گردونه: {category: {task_id: order}}
        برای همه تسک‌های موجود در DB (نه فقط pending).
        """
        result: Dict[str, Dict[str, int]] = {}
        for t in self.db.get_all_tasks():
            cat = t.get("category", "General")
            result.setdefault(cat, {})[t["id"]] = t.get("order", 9999)
        return result

    def _is_blocked(self, task: dict, scheduled_ids: set,
                    cat_order_map: Dict[str, Dict[str, int]]) -> bool:
        """
        یه تسک blocked هست اگه در همون کتگوری تسکی با order کمتر وجود داشته باشه
        که هنوز scheduled نشده و done نیست.

        scheduled_ids: مجموعه task_id هایی که قبلاً در sequence قرار گرفتن
                       یا status=done دارن.
        """
        cat      = task.get("category", "General")
        my_order = task.get("order", 9999)
        if my_order <= 1:
            return False
        orders_in_cat = cat_order_map.get(cat, {})
        for tid, ord_val in orders_in_cat.items():
            if ord_val < my_order and tid not in scheduled_ids:
                return True
        return False

    def _sort_by_dependency(self, tasks: list) -> list:
        """
        تسک‌ها رو به ترتیبی مرتب می‌کنه که:
        1. داخل هر کتگوری: order کمتر = زودتر (پیش‌نیاز رعایت می‌شه)
        2. بین کتگوری‌ها: score بالاتر زودتر — ولی هیچ تسکی از پیش‌نیازش جلو نمی‌افته

        این ترتیب برای scored_tasks (ranking و day_plan) استفاده می‌شه.
        """
        done_ids = {t["id"] for t in self.db.get_all_tasks() if t.get("status") == "done"}
        cat_order_map = self._get_cat_order_map()

        # داخل هر کتگوری تسک‌ها رو sort کن
        from collections import defaultdict
        cat_queues: Dict[str, list] = defaultdict(list)
        for t in tasks:
            cat_queues[t.get("category", "General")].append(t)
        for cat in cat_queues:
            cat_queues[cat].sort(key=lambda t: t.get("order", 9999))

        result: list = []
        placed_ids: set = set(done_ids)
        remaining_tasks = {t["id"]: t for t in tasks}

        max_iter = len(tasks) * len(tasks) + 10
        for _ in range(max_iter):
            if not remaining_tasks:
                break
            # از هر کتگوری، اول unblocked task رو پیدا کن
            available = []
            for cat, queue in cat_queues.items():
                for t in queue:
                    if t["id"] not in remaining_tasks:
                        continue
                    if not self._is_blocked(t, placed_ids, cat_order_map):
                        available.append(t)
                        break   # فقط اول unblocked هر کتگوری

            if not available:
                # همه blocked — بقیه رو به همون ترتیب order اضافه کن
                for cat in sorted(cat_queues.keys()):
                    for t in cat_queues[cat]:
                        if t["id"] in remaining_tasks:
                            result.append(t)
                break

            # بالاترین score رو انتخاب کن
            best = max(available, key=lambda t: t.get("_score", 0))
            result.append(best)
            placed_ids.add(best["id"])
            del remaining_tasks[best["id"]]

        return result

    def build_full_schedule(self) -> ScheduleResult:
        """
        Full pipeline:
        1. Score all tasks
        2. Analyse feasibility + generate recommendations
        3. Build today's slot sequence for timer_engine
        4. Build multi-day plan (for display)
        """
        profile = self.get_profile()
        # tasks   = self.db.get_pending_tasks()
        tasks = self.db.get_schedulable_tasks()
        
        if not tasks:
            return ScheduleResult([], [], [], ["No pending tasks — you're all caught up! 🎉"], [], True)

        scored        = self._score_tasks(tasks, profile)
        # اضافه کردن score به هر task برای استفاده در _sort_by_dependency
        for st in scored:
            st.task["_score"] = st.score
        scored_ordered = self._sort_by_dependency([st.task for st in scored])
        # بازسازی scored بر اساس ترتیب جدید
        task_to_scored = {st.task["id"]: st for st in scored}
        scored = [task_to_scored[t["id"]] for t in scored_ordered if t["id"] in task_to_scored]
        # پاکسازی _score موقت
        for st in scored:
            st.task.pop("_score", None)
        recommendations, warnings, feasible = self._analyse(scored, profile)
        today_slots   = self._build_today_slots(scored, profile)
        day_plans     = self._build_day_plans(scored, profile)

        return ScheduleResult(
            slots           = today_slots,
            day_plans       = day_plans,
            scored_tasks    = scored,
            recommendations = recommendations,
            warnings        = warnings,
            feasibility_ok  = feasible,
        )

    def build_schedule(self) -> list:
        """Compatibility shim — returns today's flat slot list."""
        return self.build_full_schedule().slots

    # ═════════════════════════════════════════════════════════════════════════
    # Step 1 — Score Tasks
    # ═════════════════════════════════════════════════════════════════════════

    def _score_tasks(self, tasks: list, profile: UserProfile) -> List[ScoredTask]:
        now    = datetime.now()
        factor = self._accuracy_factor(profile)
        scored = []

        for task in tasks:
            # Remaining work (adjusted for real-world performance)
            est       = task.get("estimated_minutes", 30)
            progress  = task.get("progress_percent",   0)
            remaining = max(1, int(est * (1 - progress / 100) * factor))

            # Time until deadline
            try:
                dl             = datetime.fromisoformat(task["deadline"])
                hours_until_dl = (dl - now).total_seconds() / 3600
                is_overdue     = hours_until_dl < 0
            except Exception:
                hours_until_dl = 999.0
                is_overdue     = False

            # Priority weight (exponential)
            pri    = task.get("priority", 2)
            p_wt   = PRIORITY_WEIGHTS.get(pri, 3.0)

            # Urgency ratio: remaining_hours / available_hours
            rem_hours = remaining / 60
            if is_overdue:
                urgency = rem_hours * 10          # overdue → very high score
            else:
                avail   = max(hours_until_dl, 0.1)
                urgency = rem_hours / avail        # > 1 means we're already late

            # Score = urgency component + completion bonus
            # Completion bonus is ADDITIVE so high-progress tasks win
            # even when remaining work is small (and thus urgency is low)
            # Bonus = priority_weight * (progress/100)^2 * 10
            # e.g. 90% P2 → 3.0 * 0.81 * 10 = 24.3  (beats most fresh tasks)
            #      50% P3 → 8.0 * 0.25 * 10 = 20.0
            #       0% P3 → 0 bonus, only urgency counts
            completion_bonus = p_wt * (progress / 100) ** 2 * 10

            score = p_wt * urgency + completion_bonus

            # Feasibility: can we finish before deadline?
            avail_min = self._available_minutes_until(
                dl if not is_overdue else now,
                profile
            ) if not is_overdue else 0
            feasible  = avail_min >= remaining
            deficit   = max(0, remaining - avail_min)

            scored.append(ScoredTask(
                task          = task,
                score         = score,
                remaining_min = remaining,
                hours_until_dl= hours_until_dl,
                is_overdue    = is_overdue,
                feasible      = feasible,
                deficit_min   = deficit,
            ))

        # Sort: highest score first
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored

    # ═════════════════════════════════════════════════════════════════════════
    # Step 2 — Analyse & Recommend
    # ═════════════════════════════════════════════════════════════════════════

    def _analyse(self, scored: List[ScoredTask], profile: UserProfile):
        recommendations: List[str] = []
        warnings:        List[str] = []
        all_feasible = True

        total_remaining = sum(s.remaining_min for s in scored)
        daily_cap       = profile.capacity_minutes_per_day
        h, m            = divmod(total_remaining, 60)
        dh, dm          = divmod(daily_cap, 60)

        recommendations.append(
            f"📊 Total remaining work: {h}h {m}m  ·  "
            f"Daily capacity: {dh}h {dm}m"
        )

        # Overdue tasks
        overdue = [s for s in scored if s.is_overdue]
        if overdue:
            warnings.append(
                f"🔴 {len(overdue)} task(s) are PAST their deadline — do these first:"
            )
            for s in overdue:
                warnings.append(f"   → {s.task['title']} ({s.remaining_min}m remaining)")

        # Infeasible tasks
        infeasible = [s for s in scored if not s.feasible and not s.is_overdue]
        if infeasible:
            all_feasible = False
            warnings.append(f"⚠️ {len(infeasible)} task(s) cannot be completed before deadline:")
            for s in infeasible:
                dh2, dm2 = divmod(s.deficit_min, 60)
                h_dl = s.hours_until_dl
                warnings.append(
                    f"   → '{s.task['title']}'  |  "
                    f"short by {dh2}h {dm2}m  |  "
                    f"deadline in {h_dl:.1f}h"
                )

        # Daily load recommendations
        days_needed = math.ceil(total_remaining / max(daily_cap, 1))
        if days_needed > 1:
            recommendations.append(
                f"📅 At your current pace, all work takes ~{days_needed} working days"
            )

    

        # Specific action suggestions
        if infeasible:
            recommendations.append("💡 To meet all deadlines, consider:")
            recommendations.append("   • Extend your daily work hours in Settings")
            recommendations.append("   • Push back non-critical deadlines")
            recommendations.append("   • Reduce scope on lower-priority tasks")

        # If total work > 3 days, suggest focus on top 3
        top3 = scored[:3]
        if len(scored) > 3 and days_needed >= 3:
            names = ", ".join(f"'{s.task['title'][:20]}'" for s in top3)
            recommendations.append(f"🏆 Top priority today: {names}")

        return recommendations, warnings, all_feasible

    # ═════════════════════════════════════════════════════════════════════════
    # Step 3 — Build Today's Slot Sequence
    # ═════════════════════════════════════════════════════════════════════════

    def _build_today_slots(self, scored: List[ScoredTask], profile: UserProfile,
                           done_ids_override: "set | None" = None) -> List[dict]:
        """
        Context-Switching aware slot builder.

        Algorithm:
        1. Select today's tasks (top-scored, up to variety_level)
        2. Build an interleaved sequence using Strategic Interleaving:
           - max_consecutive: max slots on same task before forced switch
           - Switch Cost Matrix: prefer switching to same-category tasks
           - Daily Arc: high-priority tasks fill morning slots first
           - After max_consecutive, pick lowest switch-cost next task
        3. Insert breaks (short/long) after each work slot
        """
        cap_remaining  = profile.capacity_minutes_per_day
        import math

        work_slot   = profile.work_slot_min
        short_break = profile.short_break_min
        long_break  = profile.long_break_min
        long_after  = profile.slots_before_long
        max_consec  = profile.max_consecutive_slots

        # ── Step 1: انتخاب candidate ها بر اساس mode ──────────────────────────────
        def _group_by_cat(tasks):
            groups = {}
            for st in tasks:
                cat = st.task.get("category", "General")
                groups.setdefault(cat, []).append(st)
            return groups

        if profile.selection_mode == "balanced":
            # Round-robin بین کتگوری‌ها — هر کتگوری سهم مساوی می‌گیره
            groups = _group_by_cat(scored)
            sorted_cats = sorted(groups, key=lambda c: groups[c][0].score, reverse=True)
            candidates, round_n = [], 0
            while True:
                added = False
                for cat in sorted_cats:
                    if round_n < len(groups[cat]):
                        candidates.append(groups[cat][round_n])
                        added = True
                round_n += 1
                if not added:
                    break

        elif profile.selection_mode == "score":
            # بهترین score ها اول — بدون توجه به کتگوری
            candidates = list(scored)

        else:  # "free"
            candidates = list(scored)

        # ── Step 2: enforce diversity constraints (min AND max) ──────────────────
        #   2a. Cat MAX  — drop lowest-score cats above the cap
        #   2b. Task MAX — keep top-N, preserve dependencies
        #   2c. Task MIN — pull extras if fewer than min_distinct_tasks selected
        #   2d. Cat  MIN — pull one task per missing cat if fewer than min_distinct_cats
        # All floors are best-effort: silently skip if the DB has fewer than requested.

        cat_order_map = self._get_cat_order_map()
        done_ids_now  = (done_ids_override
                         if done_ids_override is not None
                         else {t["id"] for t in self.db.get_all_tasks()
                               if t.get("status") == "done"})

        # 2a — Category MAX
        if profile.limit_cats_enabled:
            groups      = _group_by_cat(candidates)
            sorted_cats = sorted(groups, key=lambda c: groups[c][0].score, reverse=True)
            allowed_cats = set(sorted_cats[:profile.max_categories_per_day])
            candidates   = [st for st in candidates
                            if st.task.get("category", "General") in allowed_cats]

        # 2b — Task MAX (with dependency preservation)
        if profile.limit_tasks_enabled:
            selected: list    = []
            selected_ids: set = set()
            for st in candidates:
                if len(selected) >= profile.max_tasks_per_day_cfg:
                    break
                selected.append(st)
                selected_ids.add(st.task["id"])
            extras: list = []
            for st in selected:
                if self._is_blocked(st.task, done_ids_now, cat_order_map):
                    for st2 in scored:
                        if (st2.task["id"] not in selected_ids
                                and st2.task.get("category") == st.task.get("category")
                                and st2.task.get("order", 9999) < st.task.get("order", 9999)):
                            if st2 not in extras:
                                extras.append(st2)
                                selected_ids.add(st2.task["id"])
            candidates = extras + selected

        # 2c — Task MIN floor
        # فقط اگه کمتر از min_distinct_tasks داریم تسک اضافه می‌کنیم،
        # و هرگز از max_tasks_per_day_cfg تجاوز نمی‌کنیم (hard cap).
        avail_task_count = len(scored)
        current_task_ids = {st.task["id"] for st in candidates}
        current_cats     = {st.task.get("category", "General") for st in candidates}

        hard_cap = profile.max_tasks_per_day_cfg if profile.limit_tasks_enabled else 99

        if (profile.min_distinct_tasks_enabled
                and avail_task_count >= profile.min_distinct_tasks
                and len(current_task_ids) < profile.min_distinct_tasks):
            allowed_extra_cats = (
                current_cats.copy() if profile.limit_cats_enabled else None
            )
            for st in scored:
                if len(current_task_ids) >= profile.min_distinct_tasks:
                    break
                if len(current_task_ids) >= hard_cap:
                    break
                if st.task["id"] in current_task_ids:
                    continue
                if (allowed_extra_cats is not None
                        and st.task.get("category", "General") not in allowed_extra_cats):
                    continue
                if self._is_blocked(st.task, done_ids_now, cat_order_map):
                    for st2 in scored:
                        if (st2.task["id"] not in current_task_ids
                                and st2.task.get("category") == st.task.get("category")
                                and st2.task.get("order", 9999) < st.task.get("order", 9999)):
                            if len(current_task_ids) < hard_cap:
                                candidates.append(st2)
                                current_task_ids.add(st2.task["id"])
                                current_cats.add(st2.task.get("category", "General"))
                            break
                    else:
                        continue
                if len(current_task_ids) < hard_cap:
                    candidates.append(st)
                    current_task_ids.add(st.task["id"])
                    current_cats.add(st.task.get("category", "General"))

        # 2d — Category MIN floor
        # همان منطق: hard_cap رعایت می‌شه.
        avail_cats      = {st.task.get("category", "General") for st in scored}
        avail_cat_count = len(avail_cats)

        if (profile.min_distinct_cats_enabled
                and avail_cat_count >= profile.min_distinct_cats
                and len(current_cats) < profile.min_distinct_cats):
            missing_cats = sorted(
                [c for c in avail_cats if c not in current_cats],
                key=lambda c: max(
                    (st.score for st in scored
                     if st.task.get("category", "General") == c), default=0
                ),
                reverse=True
            )
            for cat in missing_cats:
                if len(current_cats) >= profile.min_distinct_cats:
                    break
                if len(current_task_ids) >= hard_cap:
                    break
                for st in scored:
                    if st.task.get("category", "General") != cat:
                        continue
                    if st.task["id"] in current_task_ids:
                        continue
                    if self._is_blocked(st.task, done_ids_now, cat_order_map):
                        for st2 in scored:
                            if (st2.task["id"] not in current_task_ids
                                    and st2.task.get("category") == cat
                                    and st2.task.get("order", 9999) < st.task.get("order", 9999)):
                                if len(current_task_ids) < hard_cap:
                                    candidates.append(st2)
                                    current_task_ids.add(st2.task["id"])
                                    current_cats.add(cat)
                                break
                        else:
                            continue
                    if len(current_task_ids) < hard_cap:
                        candidates.append(st)
                        current_task_ids.add(st.task["id"])
                        current_cats.add(cat)
                    break
        if not candidates:
            return []

        # Remaining budget per task (minutes left to allocate today)
        budgets: Dict[str, int] = {}
        for st in candidates:
            budgets[st.task["id"]] = min(st.remaining_min, cap_remaining)

        # Build interleaved work-slot sequence
        sequence     = self._interleave_tasks(candidates, budgets, work_slot, cap_remaining, max_consec,
                                              done_ids_override=done_ids_now)

        # Now build final slot list with breaks inserted
        slots      = []
        work_count = 0
        slot_index = 0

        # پیش‌محاسبه تعداد کل slot هر تسک و counter پیشرفت
        task_total_slots: Dict[str, int] = {}
        for tid, _ in sequence:
            task_total_slots[tid] = task_total_slots.get(tid, 0) + 1
        task_slot_counter: Dict[str, int] = {}  # شمارنده slot فعلی هر تسک

        for seq_idx, (task_id, duration) in enumerate(sequence):
            # Find the ScoredTask
            st = next((s for s in candidates if s.task["id"] == task_id), None)
            if st is None:
                continue

            # Compute slot_of_task label — counter-based (نه index-based)
            task_slot_counter[task_id] = task_slot_counter.get(task_id, 0) + 1
            task_slots_before = task_slot_counter[task_id]
            task_total = task_total_slots[task_id]

            slots.append({
                "type":          "work",
                "task_id":       st.task["id"],
                "task_title":    st.task["title"],
                "task_priority": st.task.get("priority", 2),
                "task_category": st.task.get("category", "General"),
                "deadline":      st.task.get("deadline", ""),
                "duration":      duration,
                "slot_index":    slot_index,
                "slot_of_task":  f"{task_slots_before}/{task_total}",
                "score":         round(st.score, 2),
            })
            slot_index  += 1
            work_count  += 1

            # Insert break
            remaining_after = sum(d for _, d in sequence[work_count:])
            if remaining_after > 0:
                if work_count % long_after == 0:
                    slots.append(self._make_break(slot_index, long_break, "long_break"))
                else:
                    slots.append(self._make_break(slot_index, short_break, "short_break"))
                slot_index += 1

        return (
            self._anti_fatigue_reorder(slots, profile)
            if profile.anti_fatigue_enabled
            else slots
        )

    def _interleave_tasks(
        self,
        candidates: List[ScoredTask],
        budgets: Dict[str, int],
        work_slot: int,
        cap: int,
        max_consecutive: int,
        done_ids_override: "set | None" = None,
    ) -> List[tuple]:
        """
        Core interleaving algorithm — dependency-aware.

        Returns list of (task_id, duration_minutes) tuples.

        Rules (in priority order):
        1. تسک‌هایی که پیش‌نیاز pending در همون کتگوری دارن SKIP می‌شن
           تا پیش‌نیازشون در sequence قرار بگیره
        2. Never exceed max_consecutive slots on the same task in a row
        3. When forced to switch, pick lowest switch-cost task
        4. Always pick highest-score eligible + unblocked task
        """
        # Build mutable budget copy
        remaining: Dict[str, int] = {tid: v for tid, v in budgets.items() if v > 0}
        task_map: Dict[str, ScoredTask] = {st.task["id"]: st for st in candidates}

        # pre-compute: cat_order_map فقط از candidates (نه همه DB تسک‌ها)
        # چون candidates ممکنه subset باشه، باید با DB چک کنیم
        cat_order_map = self._get_cat_order_map()

        # شامل done شده‌ها — برای چک dependency تسک‌هایی که done شدن block نمی‌کنن
        done_ids = (done_ids_override
                    if done_ids_override is not None
                    else {t["id"] for t in self.db.get_all_tasks()
                          if t.get("status") == "done"})

        sequence: List[tuple] = []
        # placed_ids: تسک‌هایی که حداقل یه slot در sequence دارن + done شده‌ها
        # وقتی یه تسک کاملاً تموم می‌شه (remaining=0) به completed_ids اضافه می‌شه
        completed_ids: set = set(done_ids)
        # تسک‌هایی که حداقل شروع شدن (یه slot دارن)
        started_ids: set   = set(done_ids)

        consecutive_count = 0
        last_task_id      = None
        prev_task_id      = None
        total_cap         = cap

        while remaining and sum(remaining.values()) > 0 and total_cap > 0:
            # eligible = تسک‌هایی که budget دارن و dependency‌شون رعایت شده
            # dependency rule: تسک X در کتگوری C با order=N blocked هست
            # اگه در cat_order_map[C] تسکی با order < N وجود داشته باشه
            # که هنوز در completed_ids نیست
            unblocked = []
            blocked_ids_now = set()
            for tid, rem in remaining.items():
                if rem <= 0:
                    continue
                task_obj = task_map[tid].task
                if self._is_blocked(task_obj, completed_ids, cat_order_map):
                    blocked_ids_now.add(tid)
                else:
                    unblocked.append(tid)

            if not unblocked:
                # همه blocked — dependency cycle یا edge case
                # fallback: اجازه بده blocked تسک‌ها هم بیان تا deadlock نشه
                unblocked = [tid for tid, r in remaining.items() if r > 0]

            eligible = unblocked

            if not eligible:
                break

            # Force switch if max_consecutive reached (unless only 1 unblocked task left)
            must_switch = (consecutive_count >= max_consecutive
                           and last_task_id is not None
                           and last_task_id in eligible
                           and len(eligible) > 1)

            if must_switch:
                pool = [tid for tid in eligible if tid != last_task_id]
            else:
                pool = eligible

            # Score each candidate
            def pick_score(tid: str) -> float:
                st   = task_map[tid]
                base = st.score

                if tid == last_task_id:
                    switch_factor = 0.0
                elif tid == prev_task_id:
                    switch_factor = 0.30
                elif last_task_id and task_map[last_task_id].task.get("category") == st.task.get("category"):
                    switch_factor = 0.05
                else:
                    switch_factor = 0.10

                used_ratio = 1 - (total_cap / max(sum(budgets.values()), 1))
                arc_bonus  = base * 0.15 if used_ratio < 0.4 else 0.0

                return base * (1 - switch_factor) + arc_bonus

            chosen = max(pool, key=pick_score)

            # Allocate one slot
            duration = min(work_slot, remaining[chosen], total_cap)
            if duration <= 0:
                remaining.pop(chosen, None)
                completed_ids.add(chosen)
                continue

            # tail_threshold: اگه باقی‌مانده تسک کمتر از آستانه باشه،
            # همون slot رو کمی بزرگ‌تر کن تا tail کوچک حذف بشه.
            # شرط: نمی‌تونه از cap روز فراتر بره.
            tail_threshold = 15
            leftover = remaining[chosen] - duration
            if 0 < leftover <= tail_threshold and duration + leftover <= total_cap:
                duration += leftover

            sequence.append((chosen, duration))
            remaining[chosen] -= duration
            started_ids.add(chosen)

            if remaining[chosen] <= 0:
                del remaining[chosen]
                completed_ids.add(chosen)   # ← کاملاً تموم شد، پیش‌نیاز بعدی unblock می‌شه

            total_cap -= duration

            if chosen == last_task_id:
                consecutive_count += 1
            else:
                prev_task_id      = last_task_id
                last_task_id      = chosen
                consecutive_count = 1

        return sequence


    def _build_day_plans(self, scored: List[ScoredTask], profile: UserProfile) -> List[DayPlan]:
        """
        Projects work across future working days.
        Respects the same min/max task and category constraints as _build_today_slots.
        """
        today      = date.today()
        # task_queue: list of [ScoredTask, remaining_min] — mutable remaining
        import copy as _copy
        task_queue = [[_copy.copy(st), st.remaining_min] for st in scored]
        for entry in task_queue:
            entry[0].task = _copy.copy(entry[0].task)

        day_plans = []
        max_days  = 100
        cat_order_map = self._get_cat_order_map()
        # done_ids_sim: کپی قابل تغییر — وقتی تسکی تموم میشه اضافه میشه
        done_ids      = {t["id"] for t in self.db.get_all_tasks() if t.get("status") == "done"}

        d           = today
        work_days_scheduled = 0
        while work_days_scheduled < max_days:
            if not task_queue:
                break
            if d.weekday() not in profile.work_days:
                d += timedelta(days=1)
                continue
            work_days_scheduled += 1

            # ── Select candidates for this day (mirrors _build_today_slots Step 2) ──
            all_available = [entry[0] for entry in task_queue if entry[1] > 0]

            # 2a — Cat MAX
            if profile.limit_cats_enabled:
                def _grp(lst):
                    g = {}
                    for st in lst:
                        g.setdefault(st.task.get("category", "General"), []).append(st)
                    return g
                grps = _grp(all_available)
                sorted_cats = sorted(grps, key=lambda c: grps[c][0].score, reverse=True)
                allowed = set(sorted_cats[:profile.max_categories_per_day])
                all_available = [st for st in all_available
                                 if st.task.get("category", "General") in allowed]

            # 2b — Task MAX (with dependency preservation)
            day_candidates: list    = []
            day_ids:         set    = set()
            if profile.limit_tasks_enabled:
                for st in all_available:
                    if len(day_candidates) >= profile.max_tasks_per_day_cfg:
                        break
                    day_candidates.append(st)
                    day_ids.add(st.task["id"])
                # pull in blockers
                extras = []
                for st in day_candidates:
                    if self._is_blocked(st.task, done_ids, cat_order_map):
                        for st2 in [e[0] for e in task_queue if e[1] > 0]:
                            if (st2.task["id"] not in day_ids
                                    and st2.task.get("category") == st.task.get("category")
                                    and st2.task.get("order", 9999) < st.task.get("order", 9999)):
                                if st2 not in extras:
                                    extras.append(st2)
                                    day_ids.add(st2.task["id"])
                day_candidates = extras + day_candidates
            else:
                day_candidates = list(all_available)
                day_ids = {st.task["id"] for st in day_candidates}

            # 2c — Task MIN floor
            avail_count  = sum(1 for e in task_queue if e[1] > 0)
            current_cats = {st.task.get("category", "General") for st in day_candidates}
            if (profile.min_distinct_tasks_enabled
                    and avail_count >= profile.min_distinct_tasks
                    and len(day_ids) < profile.min_distinct_tasks):
                for entry in task_queue:
                    if len(day_ids) >= profile.min_distinct_tasks:
                        break
                    if entry[1] <= 0:
                        continue
                    st = entry[0]
                    if st.task["id"] in day_ids:
                        continue
                    day_candidates.append(st)
                    day_ids.add(st.task["id"])
                    current_cats.add(st.task.get("category", "General"))

            # 2d — Cat MIN floor
            all_cats = {e[0].task.get("category", "General") for e in task_queue if e[1] > 0}
            if (profile.min_distinct_cats_enabled
                    and len(all_cats) >= profile.min_distinct_cats
                    and len(current_cats) < profile.min_distinct_cats):
                missing = [c for c in all_cats if c not in current_cats]
                for cat in missing:
                    if len(current_cats) >= profile.min_distinct_cats:
                        break
                    for entry in task_queue:
                        st = entry[0]
                        if st.task.get("category", "General") == cat \
                                and st.task["id"] not in day_ids and entry[1] > 0:
                            day_candidates.append(st)
                            day_ids.add(st.task["id"])
                            current_cats.add(cat)
                            break

            # ── Build day plan from selected candidates ────────────────────────
            plan = DayPlan(date=d)
            cap  = profile.capacity_minutes_per_day

            # build a lookup: task_id → remaining in this session
            rem_map = {entry[0].task["id"]: entry[1] for entry in task_queue}

            for st in day_candidates:
                if cap <= 0:
                    break
                tid = st.task["id"]
                rem = rem_map.get(tid, 0)
                if rem <= 0:
                    continue
                alloc   = min(rem, cap)
                n_slots = max(1, math.ceil(alloc / profile.work_slot_min))
                for i in range(n_slots):
                    dur = min(profile.work_slot_min,
                              rem - i * profile.work_slot_min, cap)
                    if dur <= 0:
                        break
                    plan.slots.append({
                        "type":       "work",
                        "task_id":    tid,
                        "task_title": st.task["title"],
                        "duration":   max(1, dur),
                    })
                    plan.work_min += dur
                    cap           -= dur

                if tid not in plan.task_ids:
                    plan.task_ids.append(tid)
                rem_map[tid] = rem - alloc

            # Write back consumed minutes to task_queue
            for entry in task_queue:
                tid = entry[0].task["id"]
                if tid in rem_map:
                    entry[1] = rem_map[tid]

            # Remove fully allocated tasks + آپدیت done_ids برای dependency صحیح روزهای بعد
            newly_done = {e[0].task["id"] for e in task_queue if e[1] <= 0}
            done_ids |= newly_done
            task_queue = [e for e in task_queue if e[1] > 0]

            if plan.work_min > 0:
                day_plans.append(plan)
            d += timedelta(days=1)

        return day_plans

    # ═════════════════════════════════════════════════════════════════════════
    # Public: build slot sequence for an arbitrary target date
    # ═════════════════════════════════════════════════════════════════════════

    def _build_sim_state(self) -> "_SimState":
        """
        یک بار simulation رو از امروز می‌سازه و نتیجه رو به عنوان
        _SimState برمی‌گردونه. هر call به build_slots_for_date باید
        از همین state استفاده کنه تا ghost-task نداشته باشیم.

        _SimState شامل:
          • sim_scored : List[ScoredTask]  — remaining_min هر تسک بعد از simulation
          • done_ids   : set[str]          — آی‌دی تسک‌های تموم‌شده در simulation
          • slots_by_date : Dict[date, List[dict]]  — slot های از پیش ساخته‌شده
        """
        import copy as _copy

        profile = self.get_profile()
        tasks   = self.db.get_schedulable_tasks()
        if not tasks:
            return _SimState({}, set(), [])

        scored = self._score_tasks(tasks, profile)
        for st in scored:
            st.task["_score"] = st.score
        scored_ordered = self._sort_by_dependency([st.task for st in scored])
        task_to_scored = {st.task["id"]: st for st in scored}
        scored = [task_to_scored[t["id"]] for t in scored_ordered if t["id"] in task_to_scored]
        for st in scored:
            st.task.pop("_score", None)

        # deep-copy برای simulation (originals دست‌نخورده می‌مونن)
        sim_scored: list = []
        for st in scored:
            ns      = _copy.copy(st)
            ns.task = _copy.copy(st.task)
            sim_scored.append(ns)

        done_ids_sim = {t["id"] for t in self.db.get_all_tasks() if t.get("status") == "done"}
        slots_by_date: dict = {}

        today = date.today()
        d     = today

        # simulation window: تا 120 روز آینده یا تا اتمام تسک‌ها
        end_date = today + timedelta(days=120)

        while d <= end_date:
            if d.weekday() not in profile.work_days:
                d += timedelta(days=1)
                continue

            available = [st for st in sim_scored if st.remaining_min > 0]
            if not available:
                break

            # مرتب‌سازی بر اساس score برای اطمینان از determinism
            available.sort(key=lambda s: s.score, reverse=True)

            day_slots = self._build_today_slots(
                available, profile, done_ids_override=done_ids_sim
            )

            # ذخیره slot های روز (برای target day استفاده می‌شه)
            slots_by_date[d] = day_slots

            # محاسبه مقدار مصرف‌شده هر تسک از روی slot های برگشتی
            consumed: Dict[str, int] = {}
            for slot in day_slots:
                if slot.get("type") == "work":
                    tid = slot["task_id"]
                    consumed[tid] = consumed.get(tid, 0) + slot["duration"]

            # اگه هیچ تسکی مصرف نشد (edge case) از بی‌نهایت جلوگیری کن
            if not consumed:
                d += timedelta(days=1)
                continue

            # آپدیت remaining_min و done_ids_sim
            for st in sim_scored:
                tid = st.task["id"]
                if tid in consumed:
                    st.remaining_min = max(0, st.remaining_min - consumed[tid])
                    if st.remaining_min <= 0:
                        done_ids_sim.add(tid)

            d += timedelta(days=1)

        return _SimState(slots_by_date, done_ids_sim, sim_scored)

    def build_slots_for_date(self, target: date) -> List[dict]:
        """
        Build a full slot sequence for *target* date.
        • today      → same as build_schedule()
        • future day → از simulation یکپارچه استفاده می‌کنه تا ghost-task نداشته باشیم.
        • non-work day → returns []
        """
        profile = self.get_profile()
        if target.weekday() not in profile.work_days:
            return []
        tasks = self.db.get_schedulable_tasks()
        if not tasks:
            return []

        today = date.today()
        if target <= today:
            scored = self._score_tasks(tasks, profile)
            for st in scored:
                st.task["_score"] = st.score
            scored_ordered = self._sort_by_dependency([st.task for st in scored])
            task_to_scored = {st.task["id"]: st for st in scored}
            scored = [task_to_scored[t["id"]] for t in scored_ordered if t["id"] in task_to_scored]
            for st in scored:
                st.task.pop("_score", None)
            return self._build_today_slots(scored, profile)

        # برای روزهای آینده، simulation یکپارچه
        sim = self._build_sim_state()
        return sim.slots_by_date.get(target, [])

    def build_slots_for_date_range(self, dates: List[date]) -> Dict[date, List[dict]]:
        """
        Efficient batch version: simulation فقط یک بار می‌سازه
        و slot های تمام روزهای درخواستی رو برمی‌گردونه.

        استفاده:
            days  = scheduler.get_navigable_work_days(today, window=14)
            slots = scheduler.build_slots_for_date_range(days)
        """
        profile = self.get_profile()
        tasks   = self.db.get_schedulable_tasks()
        if not tasks:
            return {d: [] for d in dates}

        today      = date.today()
        work_dates = {d for d in dates if d.weekday() in profile.work_days}
        result     = {d: [] for d in dates}

        # امروز و گذشته رو جداگانه handle کن
        today_dates   = {d for d in work_dates if d <= today}
        future_dates  = {d for d in work_dates if d  > today}

        if today_dates:
            scored = self._score_tasks(tasks, profile)
            for st in scored:
                st.task["_score"] = st.score
            scored_ordered = self._sort_by_dependency([st.task for st in scored])
            task_to_scored = {st.task["id"]: st for st in scored}
            scored = [task_to_scored[t["id"]] for t in scored_ordered if t["id"] in task_to_scored]
            for st in scored:
                st.task.pop("_score", None)
            today_slots = self._build_today_slots(scored, profile)
            for d in today_dates:
                result[d] = today_slots

        if future_dates:
            sim = self._build_sim_state()
            for d in future_dates:
                result[d] = sim.slots_by_date.get(d, [])

        return result

    def get_navigable_work_days(self, around: date, window: int = 14) -> List[date]:
        """Returns sorted work-day dates within *window* days after *around*."""
        profile = self.get_profile()
        result: List[date] = []
        d = around
        end = around + timedelta(days=window)
        while d <= end:
            if d.weekday() in profile.work_days:
                result.append(d)
            d += timedelta(days=1)
        return sorted(set(result))

    # ═════════════════════════════════════════════════════════════════════════
    # Helpers
    # ═════════════════════════════════════════════════════════════════════════

    @staticmethod
    def _make_break(index: int, duration: int, break_type: str) -> dict:
        return {"type": break_type, "task_id": None, "task_title": None,
                "duration": duration, "slot_index": index, "slot_of_task": None}

    @staticmethod
    def _anti_fatigue_reorder(slots: List[dict], profile: "UserProfile") -> List[dict]:
        """
        Post-process یه slot list تموم‌شده با منطق anti-fatigue.

        کاری که می‌کنه:
          1. work slots رو جدا می‌کنه
          2. با همون الگوریتم _interleave (max_consecutive_slots) بازآرایی می‌کنه
          3. breaks رو rebuild می‌کنه (short/long بر اساس پروفایل)
          4. slot_index و slot_of_task رو recalc می‌کنه

        نکته: این تابع فقط روی ترتیب work slots تأثیر می‌ذاره؛ محتوا و duration
        دست‌نخورده باقی می‌مونن. اگه فقط یک نوع task وجود داشته باشه، بی‌اثره.
        """
        work_slots  = [s for s in slots if s["type"] == "work"]
        short_break = profile.short_break_min
        long_break  = profile.long_break_min
        long_after  = profile.slots_before_long
        max_c       = profile.max_consecutive_slots

        # ── Interleave work slots ─────────────────────────────────────────────
        rem, result_w, last, consec = work_slots[:], [], None, 0
        while rem:
            chosen = None
            # اگه باید switch کنیم، اولین تسک دیگه رو انتخاب کن
            if consec >= max_c and last is not None:
                for s in rem:
                    if s["task_id"] != last:
                        chosen = s
                        break
            # اگه switch اجباری نیست یا تسک دیگه‌ای نیست، همون ادامه بده
            if chosen is None:
                chosen = rem[0]
            result_w.append(chosen)
            rem.remove(chosen)
            consec = (consec + 1) if chosen["task_id"] == last else 1
            last   = chosen["task_id"]

        # ── Rebuild با breaks ─────────────────────────────────────────────────
        out        = []
        work_count = 0
        for slot in result_w:
            out.append(slot)
            work_count += 1
            if work_count < len(result_w):
                btype = "long_break"  if work_count % long_after == 0 else "short_break"
                bdur  = long_break    if work_count % long_after == 0 else short_break
                out.append({
                    "type": btype, "task_id": None, "task_title": None,
                    "duration": bdur, "slot_index": 0, "slot_of_task": None,
                })

        # ── Recalc slot_index ─────────────────────────────────────────────────
        for i, s in enumerate(out):
            s["slot_index"] = i

        # ── Recalc slot_of_task ───────────────────────────────────────────────
        counts: Dict[str, int] = {}
        for s in out:
            if s["type"] == "work" and s.get("task_id"):
                counts[s["task_id"]] = counts.get(s["task_id"], 0) + 1
        seen: Dict[str, int] = {}
        for s in out:
            if s["type"] == "work" and s.get("task_id"):
                tid = s["task_id"]
                seen[tid] = seen.get(tid, 0) + 1
                s["slot_of_task"] = f"{seen[tid]}/{counts[tid]}"

        return out

    def _accuracy_factor(self, profile: UserProfile) -> float:
        """Learning: how much longer tasks actually take vs estimates."""
        if not profile.learning_enabled:
            return 1.0
        done = [
            t for t in self.db.get_all_tasks()
            if t["status"] == "done"
            and t.get("actual_minutes", 0) > 0
            and t.get("estimated_minutes", 0) > 0
        ]
        if len(done) < 3:
            return 1.0
        n       = len(done)
        weights = list(range(1, n + 1))
        ratios  = [t["actual_minutes"] / t["estimated_minutes"] for t in done]
        factor  = sum(r * w for r, w in zip(ratios, weights)) / sum(weights)
        return round(max(0.5, min(3.0, factor)), 2)

    def _available_minutes_until(self, deadline: datetime, profile: UserProfile) -> int:
        now     = datetime.now()
        total   = 0
        current = now
        cap     = profile.capacity_minutes_per_day
        while current < deadline:
            if current.weekday() in profile.work_days:
                day_end = current.replace(hour=23, minute=59, second=59)
                avail   = (min(day_end, deadline) - current).total_seconds() / 60
                total  += min(avail, cap)
            current = (current + timedelta(days=1)).replace(hour=0, minute=0, second=0)
        return int(total)

    def get_workload_message(self) -> str:
        """Short summary string for the Stats tab."""
        result = self.build_full_schedule()
        lines  = result.recommendations + result.warnings
        return "\n".join(lines) if lines else "No tasks."

    def deadline_feasibility(self) -> list:
        """Returns list of tasks with deadline info, days left, category, and shortage."""
        profile = self.get_profile()
        tasks = self.db.get_pending_tasks()
        scored = self._score_tasks(tasks, profile)
        today = datetime.now()
        result = []
        
        for s in scored:
            dl_str = s.task.get("deadline", "")
            dl_datetime = None
            days_until = None
            if dl_str:
                # پشتیبانی از چند فرمت تاریخ
                for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                    try:
                        dl_datetime = datetime.strptime(dl_str, fmt)
                        days_until = (dl_datetime.date() - today.date()).days
                        break
                    except:
                        continue
            result.append({
                "task_id":           s.task["id"],
                "task_title":        s.task["title"],
                "deadline":          dl_str,
                "deadline_datetime": dl_datetime,
                "priority":          s.task.get("priority", 2),
                "feasible":          s.feasible,
                "shortage_min":      s.deficit_min,
                "days_until_deadline": days_until,
                "category":          s.task.get("category", "General"),
            })
        return result