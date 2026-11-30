"""Additional operating workflows. The caller owns the database transaction."""

import datetime as dt
import os
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from directory import permitted
from storage import Problem, now, uid
from service import (
    allow,
    accessible,
    amount_value,
    date_value,
    string,
    check_version,
    scheduling,
    clock_day,
)


def extended(s, ctx, p):
    action = p["action"]
    if action == "task_budget_grant":
        allow(ctx, "head", "finance")
        task = s.get("tasks", p.get("id"))
        if ctx["role"] == "finance":
            accessible(s, ctx, task["deal_id"])
        check_version(task, p)
        s.update(
            "tasks",
            task,
            dict(
                task_budget=amount_value(p.get("budget"), True),
                budget_grantee=task["owner"],
                grant_until=date_value(p.get("until")),
                grant_actor=s.actor,
            ),
        )
    elif action == "event_opening":
        allow(ctx, "admin")
        from timing import instant

        at = instant(string(p, "opening"))
        existing = s.rows("event")
        if existing:
            check_version(existing[0], p)
        s.save(
            "event",
            dict(opening=at.isoformat(), reason=string(p, "reason")),
            "settings",
            existing[0]["version"] if existing else None,
        )
    elif action == "calendar_settings":
        allow(ctx, "admin", "head", "finance")
        owner = string(p, "owner", 300)
        tz = string(p, "timezone", 100)
        try:
            ZoneInfo(tz)
        except (ValueError, ZoneInfoNotFoundError):
            raise Problem("Choose an IANA time zone")
        days = p.get("weekends")
        if (
            not isinstance(days, list)
            or len(set(days)) >= 7
            or any(type(n) != int or n not in range(7) for n in days)
        ):
            raise Problem("Choose at least one working day")
        start = dt.time.fromisoformat(string(p, "start", 5))
        end = dt.time.fromisoformat(string(p, "end", 5))
        if end <= start:
            raise Problem("Office closing must follow opening")
        old = next((x for x in s.rows("calendars") if x["owner"] == owner), {})
        if old:
            check_version(old, p)
        s.save(
            "calendars",
            dict(
                owner=owner,
                timezone=tz,
                weekends=days,
                start=start.isoformat(timespec="minutes"),
                end=end.isoformat(timespec="minutes"),
            ),
            old.get("id"),
            old.get("version"),
        )
    elif action == "save_view":
        allow(ctx, "owner", "head", "finance")
        data = p.get("filters", {})
        if (
            not isinstance(data, dict)
            or not set(data)
            <= set(
                (
                    "q",
                    "stage",
                    "owner",
                    "sector",
                    "slot",
                    "campaign",
                    "sort",
                    "direction",
                )
            )
            or any(not isinstance(v, str) or len(v) > 200 for v in data.values())
        ):
            raise Problem("Unsupported filter")
        s.save(
            "views",
            dict(
                actor=s.actor,
                role=ctx["role"],
                name=string(p, "name", 120),
                filters=data,
            ),
        )
    elif action == "campaign_budget":
        allow(ctx, "finance")
        c = s.get("campaigns", p.get("id"))
        check_version(c, p)
        s.update(
            "campaigns",
            c,
            dict(
                budget=amount_value(p.get("budget"), True),
                original_budget=c.get("original_budget", c["budget"]),
                budget_reason=string(p, "reason"),
            ),
        )
    elif action == "receipt_split":
        allow(ctx, "finance")
        from workflow import mutate

        lines = p.get("lines")
        if (
            not isinstance(lines, list)
            or not 1 <= len(lines) <= 100
            or any(not isinstance(x, dict) for x in lines)
        ):
            raise Problem("Allocate the receipt to instalments")
        amount = amount_value(p.get("amount"))
        if sum(amount_value(a.get("amount")) for a in lines) != amount or len(
            {a.get("id") for a in lines}
        ) != len(lines):
            raise Problem(
                "Allocations must sum to the receipt with one line per instalment"
            )
        transaction = uid()
        for line in lines:
            mutate(
                s,
                ctx,
                dict(
                    line,
                    action="receipt",
                    date=p.get("date"),
                    reason=string(p, "reason", 500, False),
                    transaction=transaction,
                ),
            )
    elif action == "cancel_deal":
        allow(ctx, "head")
        d = accessible(s, ctx, p.get("id"))
        check_version(d, p)
        reason = string(p, "reason")
        if d["stage"] == "lost":
            raise Problem("Deal is already closed")
        s.update("deals", d, dict(stage="lost", cancelled=True, risk_reason=reason))
        s.save(
            "stages",
            dict(deal_id=d["id"], stage="lost", date=clock_day(ctx), actor=s.actor),
        )
        for sl in s.rows("slots"):
            if sl["award"] == d["id"] or sl.get("holder") == d["id"]:
                s.update("slots", sl, dict(award="", holder="", hold_until=""))
        for i in s.rows("instalments"):
            if i["deal_id"] == d["id"]:
                s.update("instalments", i, dict(collectible=False))
        for doc in s.rows("documents"):
            if doc["deal_id"] == d["id"]:
                s.c.execute(
                    "UPDATE shares SET active=0 WHERE space=? AND doc=?",
                    (s.space, doc["id"]),
                )
        s.save(
            "tasks",
            dict(
                deal_id=d["id"],
                owner="finance",
                title="Review cancellation costs, unpaid balance and refunds",
                due=clock_day(ctx),
                status="proposed",
                reason=reason,
            ),
        )
    elif action == "asset_task":
        allow(ctx, "head", "owner")
        d = accessible(s, ctx, p.get("deal_id"))
        if d["stage"] != "signed":
            raise Problem("Delivery assignment requires a signed sponsor")
        s.save(
            "tasks",
            dict(
                deal_id=d["id"],
                title=string(p, "title"),
                owner=string(p, "owner"),
                due=date_value(p.get("due")),
                status="assigned",
                reason="Authorized sponsor deliverable",
                deliverable=True,
            ),
        )
    elif action == "draft_message":
        allow(ctx, "owner", "head")
        d = accessible(s, ctx, p.get("deal_id"))
        address = string(p, "address", 254)
        if not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", address):
            raise Problem("Enter one email address")
        if not permitted(s, d, address):
            raise Problem("Recipient must be the permitted contact on this deal")
        s.save(
            "messages",
            dict(
                deal_id=d["id"],
                owner=d["owner"],
                address=address,
                subject=string(p, "subject", 180),
                body=string(p, "body", 3000),
                status="draft",
                created=now(),
            ),
        )
    elif action in ("review_message", "approve_message", "send_message"):
        row = s.get("messages", p.get("id"))
        d = accessible(s, ctx, row["deal_id"])
        check_version(row, p)
        required, new = {
            "review_message": ("draft", "in review"),
            "approve_message": ("in review", "approved"),
            "send_message": ("approved", "queued"),
        }[action]
        allow(ctx, *(("head",) if action == "approve_message" else ("owner", "head")))
        if row["status"] != required:
            raise Problem("Invalid message transition")
        if action == "send_message":
            permitted_recipient(s, d, row["address"])
            if ctx["demo"]:
                new = "simulated delivery"
            elif (
                os.environ.get("MAIL_ENABLED") != "1"
                or not os.environ.get("SMTP_HOST")
                or not os.environ.get("SMTP_FROM")
            ):
                raise Problem(
                    "Live sending requires configured SMTP and MAIL_ENABLED", 503
                )
            if ctx["demo"]:
                record_sent(s, row, clock_day(ctx), True)
        s.update("messages", row, dict(status=new, updated=now()))
    else:
        raise Problem("Unknown action")
    return {}


def permitted_recipient(s, d, address):
    blocked = any(
        a.get("contact", "").split("·")[-1].strip().lower() == address.lower()
        and a["outcome"] in ("bounce", "opt-out")
        for a in s.rows("activities")
    )
    if blocked or d["stage"] in ("opted out", "lost") or not permitted(s, d, address):
        raise Problem("Contact preferences block sending")


def record_sent(s, m, day, simulated):
    s.save(
        "activities",
        dict(
            deal_id=m["deal_id"],
            contact=m["address"],
            owner=m["owner"],
            thread=m["deal_id"] + ":" + m["address"],
            channel="email",
            outcome="outgoing",
            date=day,
            excerpt="",
            return_date="",
            provider_id=m["id"],
            direction="outgoing",
            simulated=simulated,
        ),
    )
    due = scheduling(s, m["address"], day, 2)
    s.save(
        "tasks",
        dict(
            title="Review unanswered outreach",
            owner=m["owner"],
            deal_id=m["deal_id"],
            due=due,
            original_due=due,
            status="proposed",
            thread=m["deal_id"] + ":" + m["address"],
            reason="Awaiting reply",
        ),
    )


def deliver_queue():
    """Claim durably before SMTP. Uncertain delivery is reviewed by a person."""
    import smtplib
    import ssl
    from email.message import EmailMessage
    from storage import connect, Store, IST

    if os.environ.get("MAIL_ENABLED") != "1":
        return
    while True:
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                """SELECT r.space,r.id FROM records r JOIN spaces w ON r.space=w.id WHERE w.demo=0 AND r.kind='messages' AND json_extract(r.data,'$.status')='queued' LIMIT 1"""
            ).fetchone()
            if not row:
                return
            s = Store(c, row["space"])
            m = s.get("messages", row["id"])
            d = s.get("deals", m["deal_id"])
            try:
                permitted_recipient(s, d, m["address"])
            except Problem:
                s.update("messages", m, dict(status="blocked"))
                continue
            s.update(
                "messages", m, dict(status="delivery unverified", attempted_at=now())
            )
        result = "delivery unverified"
        try:
            msg = EmailMessage()
            msg["From"] = os.environ["SMTP_FROM"]
            msg["To"] = m["address"]
            msg["Subject"] = m["subject"]
            msg["Message-ID"] = (
                "<" + m["id"] + "@" + os.environ["SMTP_FROM"].rsplit("@", 1)[-1] + ">"
            )
            msg.set_content(m["body"])
            with smtplib.SMTP_SSL(
                os.environ["SMTP_HOST"],
                int(os.environ.get("SMTP_PORT", "465")),
                timeout=12,
                context=ssl.create_default_context(),
            ) as smtp:
                if os.environ.get("SMTP_USERNAME"):
                    smtp.login(os.environ["SMTP_USERNAME"], os.environ["SMTP_PASSWORD"])
                smtp.send_message(msg)
            result = "sent"
        except (OSError, smtplib.SMTPException, ValueError, KeyError):
            pass
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            s = Store(c, row["space"])
            m = s.get("messages", row["id"])
            s.update("messages", m, dict(status=result, updated=now()))
            if result == "sent":
                record_sent(s, m, dt.datetime.now(IST).date().isoformat(), False)
