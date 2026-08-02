"""
date_utils.py
─────────────
توابع کمکی برای نمایش تاریخ میلادی یا شمسی بر اساس تنظیمات کاربر.

استفاده:
    from core.date_utils import fmt_date, fmt_datetime, is_jalali_enabled

    fmt_date(db, some_date)          → "۱۴۰۵/۰۳/۲۱"  یا  "2026-06-11"
    fmt_datetime(db, some_datetime)  → "۱۴۰۵/۰۳/۲۱ ۱۴:۳۰"  یا  "2026-06-11 14:30"
    fmt_day_header(db, some_date)    → "چهارشنبه، ۲۱ خرداد"  یا  "Wednesday, Jun 11"
"""

from __future__ import annotations
from datetime import date, datetime
from typing import Union

# ── نام‌های فارسی ──────────────────────────────────────────────────────────────
_JALALI_MONTHS = [
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
]
_JALALI_WEEKDAYS = {
    0: "دوشنبه",
    1: "سه‌شنبه",
    2: "چهارشنبه",
    3: "پنج‌شنبه",
    4: "جمعه",
    5: "شنبه",
    6: "یکشنبه",
}


def is_jalali_enabled(db) -> bool:
    """مقدار calendar_type رو از config میخونه (پیش‌فرض: False = میلادی)."""
    try:
        return db.get_config().get("calendar_type", "gregorian") == "jalali"
    except Exception:
        return False


def _to_jdate(d: date):
    """تبدیل date میلادی به jdatetime.date (lazy import)."""
    import jdatetime  # type: ignore
    return jdatetime.date.fromgregorian(year=d.year, month=d.month, day=d.day)


def fmt_date(db, d: Union[date, None], *, short: bool = False) -> str:
    """
    تاریخ را به صورت رشته برمی‌گرداند.
      short=False  →  ۱۴۰۵/۰۳/۲۱   یا   2026-06-11
      short=True   →  ۰۳/۲۱         یا   06/11
    """
    if d is None:
        return ""
    try:
        if is_jalali_enabled(db):
            jd = _to_jdate(d)
            if short:
                return f"{jd.month:02d}/{jd.day:02d}"
            return f"{jd.year}/{jd.month:02d}/{jd.day:02d}"
        else:
            if short:
                return d.strftime("%m/%d")
            return d.strftime("%Y-%m-%d")
    except Exception:
        return str(d)


def fmt_datetime(db, dt: Union[datetime, None]) -> str:
    """
    datetime را به صورت رشته برمی‌گرداند.
      شمسی  →  ۱۴۰۵/۰۳/۲۱ ۱۴:۳۰
      میلادی →  2026-06-11 14:30
    """
    if dt is None:
        return ""
    try:
        time_str = dt.strftime("%H:%M")
        date_str = fmt_date(db, dt.date())
        return f"{date_str} {time_str}"
    except Exception:
        return str(dt)


def fmt_deadline_str(db, deadline_iso: str) -> str:
    """
    رشته ISO deadline (مثل '2026-06-11T23:59') را به فرمت نمایشی تبدیل می‌کند.
    اگر خالی بود، رشته خالی برمی‌گرداند.
    """
    if not deadline_iso:
        return ""
    try:
        dt = datetime.fromisoformat(deadline_iso[:16])
        return fmt_datetime(db, dt)
    except Exception:
        return deadline_iso[:16].replace("T", " ")


def fmt_day_header(db, d: date, show_weekday: bool = True) -> str:
    """
    برچسب سربرگ روز برای پلنر.
      شمسی  →  چهارشنبه، ۲۱ خرداد
      میلادی →  Wednesday, Jun 11
    اگر show_weekday=False باشد فقط تاریخ برمی‌گرداند.
    """
    try:
        if is_jalali_enabled(db):
            jd = _to_jdate(d)
            month_name = _JALALI_MONTHS[jd.month - 1]
            if show_weekday:
                weekday_name = _JALALI_WEEKDAYS.get(d.weekday(), "")
                return f"{weekday_name}، {jd.day} {month_name}"
            return f"{jd.day} {month_name} {jd.year}"
        else:
            if show_weekday:
                return d.strftime("%A, %b %d")
            return d.strftime("%b %d, %Y")
    except Exception:
        return str(d)
