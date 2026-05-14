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
    variety_level:        int   = 2      # 1=focus(1 task/day) … 5=high(5 tasks/day)
    short_break_min:      int   = 5
    long_break_min:       int   = 20
    work_slot_min:        int   = 25
    slots_before_long:    int   = 4
    max_consecutive_slots: int  = 2      # max slots same task before forced switch
    category_diversity:   bool  = False  # enforce tasks from different categories
    max_categories_per_day: int = 2      # how many distinct categories per day
    sound_enabled:        bool  = True
    widget_opacity:       float = 0.92
    learning_enabled:     bool  = True

    @property
    def max_tasks_per_day(self) -> int:
        return self.variety_level                  # 1–5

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
            variety_level       = cfg.get("variety_level",       2),
            short_break_min     = cfg.get("short_break_minutes", 5),
            long_break_min      = cfg.get("long_break_minutes",  20),
            work_slot_min       = cfg.get("work_slot_minutes",   25),
            slots_before_long   = cfg.get("slots_before_long_break", 4),
            max_consecutive_slots  = cfg.get("max_consecutive_slots",    2),
            category_diversity     = cfg.get("category_diversity",     False),
            max_categories_per_day = cfg.get("max_categories_per_day",  2),
            sound_enabled          = cfg.get("sound_enabled",           True),
            widget_opacity      = cfg.get("widget_opacity",      0.92),
            learning_enabled    = cfg.get("learning_enabled",    True),
        )

    def save_profile(self, profile: UserProfile):
        self.db.update_config(
            work_hours_per_day      = profile.work_hours_per_day,
            work_start_hour         = profile.work_start_hour,
            work_days               = profile.work_days,
            variety_level           = profile.variety_level,
            short_break_minutes     = profile.short_break_min,
            long_break_minutes      = profile.long_break_min,
            work_slot_minutes       = profile.work_slot_min,
            slots_before_long_break  = profile.slots_before_long,
            max_consecutive_slots    = profile.max_consecutive_slots,
            category_diversity       = profile.category_diversity,
            max_categories_per_day   = profile.max_categories_per_day,
            sound_enabled           = profile.sound_enabled,
            widget_opacity          = profile.widget_opacity,
            learning_enabled        = profile.learning_enabled,
        )

    def build_full_schedule(self) -> ScheduleResult:
        """
        Full pipeline:
        1. Score all tasks
        2. Analyse feasibility + generate recommendations
        3. Build today's slot sequence for timer_engine
        4. Build multi-day plan (for display)
        """
        profile = self.get_profile()
        tasks   = self.db.get_pending_tasks()

        if not tasks:
            return ScheduleResult([], [], [], ["No pending tasks — you're all caught up! 🎉"], [], True)

        scored        = self._score_tasks(tasks, profile)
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

        # Variety recommendation
        if profile.variety_level == 1:
            recommendations.append(
                "🎯 Deep Focus mode: you'll work on 1 task per day — great for complex work"
            )
        elif profile.variety_level >= 4:
            recommendations.append(
                "🔀 High Variety mode: up to 5 different tasks/day — good for momentum"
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

    def _build_today_slots(self, scored: List[ScoredTask], profile: UserProfile) -> List[dict]:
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
        work_slot      = profile.work_slot_min
        short_break    = profile.short_break_min
        long_break     = profile.long_break_min
        long_after     = profile.slots_before_long
        max_tasks      = profile.max_tasks_per_day
        max_consec     = profile.max_consecutive_slots   # new field

        # Select today's candidate tasks
        # Category diversity filter
        cat_diversity = profile.category_diversity
        max_cats      = profile.max_categories_per_day

        if cat_diversity:
            import math
            # When diversity is ON, effective task count = max(variety, max_cats)
            # so every required category gets at least one representative
            effective_tasks = max(max_tasks, max_cats)
            per_cat_limit   = max(1, math.ceil(effective_tasks / max(max_cats, 1)))

            # Group tasks by category (preserve score order within each group)
            cat_groups: dict = {}
            for st in scored:
                cat = st.task.get("category", "General")
                cat_groups.setdefault(cat, []).append(st)

            # Round-robin selection: pick per_cat_limit tasks from each category
            # Priority: categories with highest-scored first task go first
            sorted_cats = sorted(
                cat_groups.keys(),
                key=lambda c: cat_groups[c][0].score,
                reverse=True
            )
            # Only take up to max_cats categories
            active_cats = sorted_cats[:max_cats]

            candidates: List[ScoredTask] = []
            # Fill round-robin: 1 from each cat, then 2nd from each, etc.
            for round_n in range(per_cat_limit):
                for cat in active_cats:
                    tasks_in_cat = cat_groups.get(cat, [])
                    if round_n < len(tasks_in_cat):
                        st = tasks_in_cat[round_n]
                        if st not in candidates:
                            candidates.append(st)

            # Trim to effective_tasks if we have too many
            candidates = candidates[:effective_tasks]

            # If still short, fill from remaining scored tasks
            if len(candidates) < max_tasks:
                for st in scored:
                    if len(candidates) >= max_tasks:
                        break
                    if st not in candidates:
                        candidates.append(st)
        else:
            candidates = scored[:max_tasks]

        if not candidates:
            return []

        # Remaining budget per task (minutes left to allocate today)
        budgets: Dict[str, int] = {}
        for st in candidates:
            budgets[st.task["id"]] = min(st.remaining_min, cap_remaining)

        # Build interleaved work-slot sequence
        sequence     = self._interleave_tasks(candidates, budgets, work_slot, cap_remaining, max_consec)

        # Now build final slot list with breaks inserted
        slots      = []
        work_count = 0
        slot_index = 0

        for task_id, duration in sequence:
            # Find the ScoredTask
            st = next((s for s in candidates if s.task["id"] == task_id), None)
            if st is None:
                continue

            # Compute slot_of_task label
            task_slots_before = sum(1 for (tid, _) in sequence[:sequence.index((task_id, duration))] if tid == task_id)
            task_total = sum(1 for (tid, _) in sequence if tid == task_id)

            slots.append({
                "type":          "work",
                "task_id":       st.task["id"],
                "task_title":    st.task["title"],
                "task_priority": st.task.get("priority", 2),
                "task_category": st.task.get("category", "General"),
                "deadline":      st.task.get("deadline", ""),
                "duration":      duration,
                "slot_index":    slot_index,
                "slot_of_task":  f"{task_slots_before+1}/{task_total}",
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

        return slots

    def _interleave_tasks(
        self,
        candidates: List[ScoredTask],
        budgets: Dict[str, int],
        work_slot: int,
        cap: int,
        max_consecutive: int,
    ) -> List[tuple]:
        """
        Core interleaving algorithm.

        Returns list of (task_id, duration_minutes) tuples.

        Rules (in priority order):
        1. Never exceed max_consecutive slots on the same task in a row
        2. When forced to switch, pick lowest switch-cost task:
             same category  → cost 1  (minimal mental shift)
             different cat  → cost 2
             just switched  → cost 3  (avoid A→B→A ping-pong)
        3. If only one task left, allow consecutive (no choice)
        4. Always pick highest-score eligible task otherwise
        5. Daily Arc: tasks scored highest go in first 40% of slots
           (morning = peak cognitive load)
        """
        # Build mutable budget copy
        remaining: Dict[str, int] = {tid: v for tid, v in budgets.items() if v > 0}
        task_map: Dict[str, ScoredTask] = {st.task["id"]: st for st in candidates}

        sequence: List[tuple] = []
        consecutive_count = 0
        last_task_id      = None
        prev_task_id      = None   # for ping-pong detection
        total_cap         = cap

        while remaining and sum(remaining.values()) > 0 and total_cap > 0:
            eligible = [tid for tid, r in remaining.items() if r > 0]
            if not eligible:
                break

            # Force switch if max_consecutive reached (unless only 1 task left)
            must_switch = (consecutive_count >= max_consecutive
                           and last_task_id is not None
                           and len(eligible) > 1)

            if must_switch:
                pool = [tid for tid in eligible if tid != last_task_id]
            else:
                pool = eligible

            # Score each candidate: primary=task score, tiebreak=switch cost
            def pick_score(tid: str) -> float:
                st   = task_map[tid]
                base = st.score

                # Switch cost penalty (higher = worse choice)
                if tid == last_task_id:
                    switch_penalty = 0.0      # continuing same task = no penalty
                elif last_task_id and task_map[last_task_id].task.get("category") == st.task.get("category"):
                    switch_penalty = 0.5      # same category = cheap switch
                elif tid == prev_task_id:
                    switch_penalty = 2.0      # ping-pong = expensive
                else:
                    switch_penalty = 1.0      # normal switch

                # Daily Arc: first 40% of total capacity = favour highest score
                used_ratio = 1 - (total_cap / max(sum(budgets.values()), 1))
                arc_bonus  = base * 0.2 if used_ratio < 0.4 else 0.0

                return base + arc_bonus - switch_penalty

            chosen = max(pool, key=pick_score)

            # Allocate one slot
            duration = min(work_slot, remaining[chosen], total_cap)
            if duration <= 0:
                remaining.pop(chosen, None)
                continue

            sequence.append((chosen, duration))
            remaining[chosen] -= duration
            if remaining[chosen] <= 0:
                del remaining[chosen]

            total_cap -= duration

            # Update consecutive tracking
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
        Each day gets up to variety_level tasks and capacity_minutes work.
        """
        today     = date.today()
        task_queue = [(st.task.copy(), st.remaining_min) for st in scored]
        day_plans  = []
        max_days   = 30   # look-ahead limit

        d = today
        for _ in range(max_days):
            if not task_queue:
                break
            if d.weekday() not in profile.work_days:
                d += timedelta(days=1)
                continue

            plan    = DayPlan(date=d)
            cap     = profile.capacity_minutes_per_day
            n_tasks = 0

            for idx, (task, rem) in enumerate(task_queue):
                if cap <= 0 or n_tasks >= profile.max_tasks_per_day:
                    break

                alloc = min(rem, cap)
                n_slots = max(1, math.ceil(alloc / profile.work_slot_min))
                for i in range(n_slots):
                    dur = min(profile.work_slot_min, rem - i * profile.work_slot_min, cap)
                    if dur <= 0:
                        break
                    plan.slots.append({
                        "type":       "work",
                        "task_id":    task["id"],
                        "task_title": task["title"],
                        "duration":   max(1, dur),
                    })
                    plan.work_min += dur
                    cap           -= dur

                if task["id"] not in plan.task_ids:
                    plan.task_ids.append(task["id"])
                task_queue[idx] = (task, rem - alloc)
                n_tasks += 1

            # Remove fully allocated tasks
            task_queue = [(t, r) for t, r in task_queue if r > 0]
            day_plans.append(plan)
            d += timedelta(days=1)

        return day_plans

    # ═════════════════════════════════════════════════════════════════════════
    # Helpers
    # ═════════════════════════════════════════════════════════════════════════

    @staticmethod
    def _make_break(index: int, duration: int, break_type: str) -> dict:
        return {"type": break_type, "task_id": None, "task_title": None,
                "duration": duration, "slot_index": index, "slot_of_task": None}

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