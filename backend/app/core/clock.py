"""Time helpers. Stored times are UTC (NFR-DAT-01); 'today' is Pakistan time (UTC+5, no DST)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

PKT = timezone(timedelta(hours=5), name="Asia/Karachi")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def today_pkt(now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(PKT).date()


def start_of_today_pkt_utc(now: datetime | None = None) -> datetime:
    """Midnight today in Asia/Karachi, expressed in UTC."""
    return datetime.combine(today_pkt(now), time.min, tzinfo=PKT).astimezone(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
