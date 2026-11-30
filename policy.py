"""Organization policy settings, contact redaction and retention."""

from datetime import date, timedelta
from service import allow, check_version, string
from storage import Problem, now


def change_policy(s, ctx, p):
    allow(ctx, "admin")
    days = p.get("days")
    if type(days) != int or not 1 <= days <= 3650:
        raise Problem("Choose a retention window of 1–3650 days")
    current = s.rows("policy")
    if current:
        check_version(current[0], p)
    s.save(
        "policy",
        dict(days=days, reason=string(p, "reason"), changed=now()),
        "retention",
        current[0]["version"] if current else None,
    )
    return {}


def apply_retention(s, day):
    rules = s.rows("policy")
    if not rules:
        return
    cutoff = (date.fromisoformat(day) - timedelta(days=rules[0]["days"])).isoformat()
    for kind, stamp, fields in (
        ("activities", "date", ("excerpt",)),
        ("messages", "created", ("body", "subject")),
        ("unmatched", "date", ("excerpt",)),
        ("imports", "created", ("rows", "errors")),
    ):
        for row in s.rows(kind):
            if not row.get(stamp) or row[stamp][:10] >= cutoff or row.get("redacted"):
                continue
            if kind == "messages" and row["status"] in ("approved", "queued"):
                continue
            redacted = {k: [] if kind == "imports" else "" for k in fields}
            if kind == "imports":
                redacted["used"] = True
            if kind == "messages" and row["status"] in ("draft", "in review"):
                redacted["status"] = "archived"
            s.update(kind, row, dict(redacted, redacted=day))


def archive(s, ctx, p):
    allow(ctx, "head", "owner")
    from service import accessible

    d = accessible(s, ctx, p.get("id"))
    check_version(d, p)
    if d["stage"] not in ("lost", "opted out"):
        raise Problem("Close the opportunity before archiving")
    s.update(
        "deals",
        d,
        dict(archived=True, archive_reason=string(p, "reason"), archived_at=now()),
    )
    return {}
