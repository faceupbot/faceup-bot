"""Розрахунок вільних годин за розкладом майстра."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from config import (BREAK_MINUTES, DAYS_AHEAD, MIN_LEAD_HOURS, SLOT_STEP_MINUTES, TIMEZONE,
                    WORK_DAYS, WORK_END, WORK_START)
from database import get_busy_intervals

TZ = ZoneInfo(TIMEZONE)
WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"]
MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня",
          "вересня", "жовтня", "листопада", "грудня"]


def now():
    return datetime.now(TZ)


def _hm(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=TZ)


def to_iso(dt: datetime) -> str:
    """Зберігаємо в UTC, щоб рядки правильно порівнювались у базі."""
    return dt.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def human(dt: datetime) -> str:
    dt = dt.astimezone(TZ)
    return f"{WEEKDAYS[dt.weekday()]}, {dt.day} {MONTHS[dt.month - 1]} о {dt:%H:%M}"


def day_label(d: date) -> str:
    return f"{WEEKDAYS[d.weekday()]} {d.day:02d}.{d.month:02d}"


def _busy(day_start: datetime, day_end: datetime):
    rows = get_busy_intervals(to_iso(day_start - timedelta(hours=12)), to_iso(day_end))
    out = []
    for r in rows:
        start = parse_iso(r["start_at"])
        out.append((start, start + timedelta(minutes=(r["duration"] or 60) + BREAK_MINUTES)))
    return out


def free_slots(d: date, duration: int, current: datetime | None = None) -> list[datetime]:
    current = current or now()
    if d.isoweekday() not in WORK_DAYS:
        return []
    day_start = datetime.combine(d, _hm(WORK_START), TZ)
    day_end = datetime.combine(d, _hm(WORK_END), TZ)
    earliest = current + timedelta(hours=MIN_LEAD_HOURS)
    busy = _busy(day_start, day_end)
    slots = []
    start = day_start
    while start + timedelta(minutes=duration) <= day_end:
        end = start + timedelta(minutes=duration + BREAK_MINUTES)
        if start >= earliest and all(end <= b0 or start >= b1 for b0, b1 in busy):
            slots.append(start)
        start += timedelta(minutes=SLOT_STEP_MINUTES)
    return slots


def is_free(start: datetime, duration: int) -> bool:
    return start in free_slots(start.astimezone(TZ).date(), duration)


def days_with_slots(duration: int, current: datetime | None = None) -> list[date]:
    current = current or now()
    today = current.astimezone(TZ).date()
    days = []
    for i in range(DAYS_AHEAD + 1):
        d = today + timedelta(days=i)
        if free_slots(d, duration, current):
            days.append(d)
    return days
