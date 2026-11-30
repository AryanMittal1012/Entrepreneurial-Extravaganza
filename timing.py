"""Date-only planning uses whole local dates. Timestamp inputs preserve the instant."""

from datetime import datetime, time, timedelta, date, timezone
from zoneinfo import ZoneInfo
from storage import IST, Problem

DEFAULT_OPEN = "2026-12-04T00:00:00+05:30"


def event_open(s):
    settings = s.rows("event")
    return datetime.fromisoformat(settings[0]["opening"] if settings else DEFAULT_OPEN)


def instant(value):
    try:
        d = datetime.fromisoformat(value)
        if not d.tzinfo:
            raise ValueError
        return d
    except (TypeError, ValueError):
        raise Problem("Enter an ISO timestamp including its timezone offset")


def event_input(value):
    if isinstance(value, str) and len(value) == 10:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    return instant(value).astimezone(timezone.utc).isoformat()


def local_day(value):
    return (
        value if len(value) == 10 else instant(value).astimezone(IST).date().isoformat()
    )


def pre_open(value, opening):
    if len(value) == 10:
        return value < opening.astimezone(IST).date().isoformat()
    return instant(value) < opening


def slot_time(s, owner, business_day):
    settings = next((v for v in s.rows("calendars") if v["owner"] == owner), {})
    zone = ZoneInfo(settings.get("timezone", "Asia/Kolkata"))
    return datetime.combine(
        date.fromisoformat(business_day),
        time.fromisoformat(settings.get("start", "10:00")),
        zone,
    )


def safe_slot(s, owner, desired, deadline, lead):
    from service import scheduling

    settings = next((v for v in s.rows("calendars") if v["owner"] == "finance"), {})
    weekends = settings.get("weekends", [5, 6])
    closed = {v["date"] for v in s.rows("calendar") if v["owner"] in ("finance", "all")}
    safe = date.fromisoformat(deadline)
    while lead:
        safe -= timedelta(days=1)
        if safe.weekday() not in weekends and safe.isoformat() not in closed:
            lead -= 1
    revised = scheduling(s, owner, desired)
    at = slot_time(s, owner, revised)
    return dict(
        original_due=desired,
        due=revised,
        scheduled_at=at.isoformat(),
        latest_safe=safe.isoformat(),
        urgent=at.astimezone(IST).date() > safe,
    )
