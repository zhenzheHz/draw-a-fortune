"""以 Asia/Taipei 為準的日期工具。"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from config import TZ


def now() -> datetime:
    return datetime.now(TZ)


def today(at: datetime | None = None) -> date:
    """台北時間的今天。傳入 aware datetime 時換算成台北日期（方便測試換日）。"""
    if at is None:
        return now().date()
    if at.tzinfo is None:
        raise ValueError("at 必須帶時區")
    return at.astimezone(TZ).date()


def timestamp() -> str:
    return now().isoformat(timespec="seconds")


def week_range(day: date) -> tuple[date, date]:
    """day 所在週的週一到週日。"""
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=6)


def month_range(day: date) -> tuple[date, date]:
    start = day.replace(day=1)
    next_month = (start + timedelta(days=32)).replace(day=1)
    return start, next_month - timedelta(days=1)
