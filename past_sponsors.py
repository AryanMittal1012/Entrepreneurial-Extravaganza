"""Read archived sponsor relationships at the selected cutoff and keep personal follow-up work separately."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
import json
from history import IST, UTC, _latest
from service import allow, check_version, date_value, string
from storage import Problem, digest

ROLES = ("head", "owner", "finance", "admin")
STATES = ("Shortlisted", "Follow-up planned", "Reviewed", "Removed")


def sponsor_directory(s, ctx, day):
    allow(ctx, *ROLES)
    cutoff = (
        datetime.combine(
            date.fromisoformat(date_value(day)) + timedelta(days=1), time.min, IST
        )
        .astimezone(UTC)
        .isoformat()
    )

    def rows(sheet):
        return [
            json.loads(r[0])
            for r in s.c.execute(
                "SELECT payload FROM history_rows WHERE sheet=? AND at_utc<? ORDER BY at_utc,record_id",
                (sheet, cutoff),
            )
        ]

    profiles = {
        b["brand_id"]: dict(
            id=b["brand_id"],
            name=b["brand_name"],
            sector=b["industry"],
            contacts=[],
            deals=[],
            touches=[],
            work=None,
        )
        for b in rows("Brands")
    }
    for c in rows("Sponsor contacts"):
        if c["brand_id"] in profiles:
            profiles[c["brand_id"]]["contacts"].append(
                dict(id=c["contact_id"], name=c["contact_name"], title=c["job_title"])
            )
    timelines = defaultdict(list)
    versions = rows("Opportunity history")
    for r in versions:
        timelines[r["opportunity_id"]].append(
            dict(stage=r["stage"], date=r["effective_at"], id=r["history_id"])
        )
    latest = _latest(
        versions,
        "opportunity_id",
        ["stage", "confirmed_value_inr", "proposed_value_inr", "owner_id"],
        [],
    )
    for o in rows("Partner opportunities"):
        if o["brand_id"] not in profiles:
            continue
        v = latest.get(o["opportunity_id"], {})
        profiles[o["brand_id"]]["deals"].append(
            dict(
                id=o["opportunity_id"],
                name=o["opportunity_name"],
                campaign=o["originating_campaign_name"],
                contact_id=o["primary_contact_id"],
                support=o["support_type"],
                stage=v.get("stage"),
                proposed=v.get("proposed_value_inr"),
                confirmed=v.get("confirmed_value_inr"),
                timeline=timelines[o["opportunity_id"]],
            )
        )
    for a in rows("Sponsor interactions"):
        if a["brand_id"] in profiles:
            profiles[a["brand_id"]]["touches"].append(
                dict(
                    date=a["occurred_at"],
                    channel=a["channel"],
                    event=a["event_type"],
                    outcome=a["outcome"],
                    contact=a["contact_name"],
                )
            )
    for w in s.rows("past_sponsor_work"):
        if (
            w["actor"] == s.actor
            and w["role"] == ctx["role"]
            and w["brand_id"] in profiles
        ):
            profiles[w["brand_id"]]["work"] = w
    return dict(
        date=day, sponsors=sorted(profiles.values(), key=lambda b: b["name"].casefold())
    )


def save_work(s, ctx, p):
    allow(ctx, *ROLES)
    brand_id = string(p, "brand_id", 100)
    if not s.c.execute(
        "SELECT 1 FROM history_rows WHERE sheet='Brands' AND record_id=?", (brand_id,)
    ).fetchone():
        raise Problem("Sponsor unavailable", 404)
    status = string(p, "status")
    if status not in STATES:
        raise Problem("Invalid follow-up status")
    due = date_value(p.get("due")) if p.get("due") else ""
    note = string(p, "note", 1400, False)
    if status == "Follow-up planned" and (not due or not note):
        raise Problem("Enter a next action and follow-up date")
    key = digest(json.dumps([s.actor, ctx["role"], brand_id]))
    row = next((w for w in s.rows("past_sponsor_work") if w["id"] == key), None)
    if row:
        check_version(row, p)
    elif p.get("version") is not None:
        raise Problem("Refresh this sponsor's record", 409)
    saved = s.save(
        "past_sponsor_work",
        dict(
            actor=s.actor,
            role=ctx["role"],
            brand_id=brand_id,
            status=status,
            due=due,
            note=note,
        ),
        key,
        row["version"] if row else None,
    )
    return dict(id=saved["id"])
