"""The admin's days and clock: one fixed offset for every client (docs/decisions/0014).

Stored times stay in UTC. India has no summer time, so an offset needs no time-zone data.
"""

from datetime import UTC, date, datetime, time, timedelta, timezone

from app.settings import get_settings


def display_zone() -> timezone:
    return timezone(timedelta(minutes=get_settings().display_utc_offset_minutes))


def day_range(first: date, last: date) -> tuple[datetime, datetime]:
    """From the first day's midnight up to, but not including, the one after the last day."""
    start, end = (
        datetime.combine(day, time(), display_zone()).astimezone(UTC)
        for day in (first, last + timedelta(days=1))
    )
    return start, end


def local_text(moment: datetime | None) -> str:
    """A time as a spreadsheet reads it, for example 2026-12-27 00:05:00."""
    return moment.astimezone(display_zone()).strftime("%Y-%m-%d %H:%M:%S") if moment else ""


def zone_label() -> str:
    """For example UTC+05:30."""
    return str(display_zone()) if display_zone().utcoffset(None) else "UTC+00:00"
