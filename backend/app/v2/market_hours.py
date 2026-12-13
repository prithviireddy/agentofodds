"""US equity market hours in New York time (FEAT-0007): weekdays 09:30 to 16:00, NYSE holidays closed, early closes at 13:00.

The holiday and early-close lists cover through 2027 only. Extend them before relying on later dates.
"""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
SESSION_OPEN = time(9, 30)
REGULAR_CLOSE = time(16, 0)
EARLY_CLOSE = time(13, 0)
SETTLEMENT_DELAY = timedelta(minutes=15)

HOLIDAYS = {
    date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 26),
    date(2027, 5, 31), date(2027, 6, 18), date(2027, 7, 5), date(2027, 9, 6), date(2027, 11, 25),
    date(2027, 12, 24),
}
EARLY_CLOSES = {date(2026, 12, 24), date(2027, 11, 26)}


def session_close(day: date) -> time | None:
    """The closing time in New York on this date, or None when the market is shut (weekend or holiday)."""
    if day.weekday() >= 5 or day in HOLIDAYS:
        return None
    return EARLY_CLOSE if day in EARLY_CLOSES else REGULAR_CLOSE


def is_open(now: datetime) -> bool:
    """True when the regular session is running at this aware instant."""
    local = now.astimezone(NEW_YORK)
    close = session_close(local.date())
    return close is not None and SESSION_OPEN <= local.time() < close


def next_open(now: datetime) -> datetime | None:
    """The next regular session open after this instant, as an aware datetime. None while the market is open."""
    if is_open(now):
        return None
    local = now.astimezone(NEW_YORK)
    for offset in range(0, 3660):  # covers a long holiday run; the holiday list ends in 2027 anyway
        day = local.date() + timedelta(days=offset)
        if session_close(day) is None:
            continue
        opening = datetime.combine(day, SESSION_OPEN, tzinfo=NEW_YORK)
        if opening > now:
            return opening.astimezone(timezone.utc)
    return None


def complete_at(day: date) -> datetime | None:
    """When this trading day's session is complete in New York: the close plus 15 minutes, so the last trade has
    settled. None when the market is shut that day (weekend or holiday)."""
    close = session_close(day)
    if close is None:
        return None
    return datetime.combine(day, close, tzinfo=NEW_YORK) + SETTLEMENT_DELAY
