"""Authorized read model shared by HTTP, exports and the analyst."""

import datetime as dt
from storage import IST, MILESTONES, Problem
from timing import event_open, local_day, pre_open, slot_time

STAGES = (
    "new",
    "awaiting reply",
    "interested",
    "decision-maker reached",
    "proposal sent",
    "MoU pending",
    "signed",
    "lost",
    "opted out",
)
TASKS = {
    "proposed": ("confirmed", "cancelled"),
    "confirmed": ("assigned", "cancelled"),
    "assigned": ("in progress", "cancelled"),
    "in progress": ("done", "cancelled"),
    "done": (),
    "cancelled": (),
}


def date_value(value):
    try:
        return dt.date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        raise Problem("Enter a valid ISO calendar date")


def amount_value(value, zero=False):
    if type(value) is not int or not (0 if zero else 1) <= value <= 10**14:
        raise Problem("Enter a positive amount in integer paise")
    return value


def string(p, key, limit=500, required=True):
    v = p.get(key, "")
    if not isinstance(v, str) or len(v) > limit or (required and not v.strip()):
        raise Problem("Invalid " + key.replace("_", " "))
    return v.strip()


def allow(ctx, *roles):
    if ctx["role"] not in roles:
        raise Problem("Permission required", 403)


def owned(ctx, owner):
    return owner == ctx["user"] or (ctx["demo"] and owner == ctx["role"])


def visible_deal(ctx, d):
    role = ctx["role"]
    return (
        role == "head"
        or role == "owner"
        and owned(ctx, d["owner"])
        or role == "finance"
        and (d["stage"] == "signed" or d.get("cancelled"))
    )


def accessible(s, ctx, key):
    d = s.get("deals", key)
    if not visible_deal(ctx, d):
        raise Problem("Record unavailable", 404)
    return d


def sponsorship_team(s, ctx):
    """Assignment choices use the same workspace identity stored on deals."""
    if ctx["demo"]:
        return [
            {"username": "head", "name": "Marketing head (demo)", "role": "head"},
            {"username": "owner", "name": "Asha (demo)", "role": "owner"},
            {"username": "team", "name": "Dev (demo)", "role": "owner"},
        ]
    return [dict(row) for row in s.c.execute(
        "SELECT username, username AS name, role FROM members "
        "WHERE space=? AND active=1 AND role IN ('head','owner') ORDER BY username",
        (s.space,),
    )]


def check_version(row, p):
    if p.get("version") != row["version"]:
        raise Problem(
            "This record changed. Refresh before saving.",
            409,
            current_version=row["version"],
        )


def clock_day(ctx):
    return (
        ctx["clock"]
        if ctx["demo"] or ctx.get("worker_pass")
        else dt.datetime.now(IST).date().isoformat()
    )


def scheduling(s, owner, initial, days=0):
    """Return first available recipient business date following a working-day offset."""
    settings = next((v for v in s.rows("calendars") if v["owner"] == owner), {})
    closed = {v["date"] for v in s.rows("calendar") if v["owner"] in (owner, "all")}
    weekends = settings.get("weekends", [5, 6])
    day = dt.date.fromisoformat(initial)
    for _ in range(740):
        if day.weekday() not in weekends and day.isoformat() not in closed:
            if days <= 0:
                return day.isoformat()
            days -= 1
        day += dt.timedelta(days=1)
    raise Problem("Calendar has no available business slot")


def view(s, ctx):
    role = ctx["role"]
    day = clock_day(ctx)
    opening = event_open(s)
    opening_day = opening.astimezone(IST).date().isoformat()
    if ctx.get("worker_pass"):
        deals = s.rows("deals")
    else:
        import json

        deals = [
            dict(json.loads(r["data"]), id=r["id"], version=r["version"])
            for r in s.c.execute("SELECT * FROM authorized_deals")
        ]
    ids = {d["id"] for d in deals}
    receipts = [
        r
        for r in s.rows("receipts")
        if r["deal_id"] in ids and local_day(r["date"]) <= day
    ]
    inst = [dict(i) for i in s.rows("instalments") if i["deal_id"] in ids]
    alerts = []
    for i in inst:
        i["paid"] = sum(r["amount"] for r in receipts if r["instalment_id"] == i["id"])
        d = next(d for d in deals if d["id"] == i["deal_id"])
        owner = d.get("billing_owner") or "finance"
        expected_day = local_day(i["expected"])
        i["available"] = scheduling(s, owner, max(day, expected_day))
        available_at = slot_time(s, owner, i["available"])
        i["available_at"] = available_at.isoformat()
        i["eligible"] = bool(
            i["collectible"]
            and pre_open(i["expected"], opening)
            and expected_day >= day
            and available_at < opening
        )
        i["balance"] = i["amount"] - i["paid"]
        i["risk"] = (
            (
                "Due after opening"
                if not pre_open(i["expected"], opening)
                else "Overdue"
                if expected_day < day
                else "Calendar conflict"
                if available_at >= opening
                else "Scheduled"
            )
            if i["balance"]
            else "Paid"
        )
        if i["balance"] and i["risk"] != "Scheduled":
            alerts.append(
                dict(
                    id=i["id"],
                    deal_id=d["id"],
                    title=d["brand"],
                    reason=i["risk"],
                    amount=i["balance"],
                    due=i["expected"],
                    owner=owner,
                    available=i["available"],
                    next_action="Review forecast or request an authorized advance",
                )
            )
    tasks = [
        t
        for t in s.rows("tasks")
        if role == "head"
        or (
            owned(ctx, t["owner"])
            or (role in ("owner", "finance") and t["deal_id"] in ids)
        )
        and role not in ("admin", "guest")
        and (role != "owner" or t["deal_id"] in ids)
    ]
    for task in tasks:
        if role not in ("head", "finance") and (
            not owned(ctx, task.get("budget_grantee"))
            or task.get("grant_until", "") < day
        ):
            for key in ("task_budget", "budget_grantee", "grant_until", "grant_actor"):
                task.pop(key, None)
        if role == "finance":
            task.pop("thread", None)
        if role == "volunteer":
            for key in ("thread", "reason_for_action", "grant_actor"):
                task.pop(key, None)
    activities = [
        a
        for a in s.rows("activities")
        if a["deal_id"] in ids and role in ("head", "owner")
    ]
    if role == "finance":
        for d in deals:
            for key in ("contact", "notes", "signer", "source", "primary_contact_id"):
                d.pop(key, None)
    expenses = s.rows("expenses") if role in ("head", "finance") else []
    actual = sum(r["amount"] for r in receipts if pre_open(r["date"], opening))
    restricted = sum(
        r["amount"]
        for r in receipts
        if pre_open(r["date"], opening) and r["restricted"]
    )
    pending = [
        r
        for r in s.rows("intake")
        if r["deal_id"] in ids
        and r["status"] == "pending"
        and local_day(r["date"]) <= day
    ]
    pending_pre = sum(r["amount"] for r in pending if pre_open(r["date"], opening))
    actual += pending_pre
    for d in deals:
        # Reserve unapplied cash against that sponsor's forecast until finance allocates it.
        remaining = sum(r["amount"] for r in pending if r["deal_id"] == d["id"])
        for i in (v for v in inst if v["deal_id"] == d["id"]):
            i["forecast_balance"] = i["balance"] if i["eligible"] else 0
            reserved = min(remaining, i["forecast_balance"])
            remaining -= reserved
            i["forecast_balance"] -= reserved
    forecast = actual + sum(i["forecast_balance"] for i in inst)
    paid = sum(e["amount"] for e in expenses if e["status"] == "paid")
    committed = sum(e["amount"] for e in expenses if e["status"] == "committed")
    slots = s.rows("slots") if role in ("head", "owner", "finance") else []
    for slot in slots:
        if slot["award"] and slot["award"] not in ids:
            slot["award"] = "Reserved"
        if slot.get("holder") and slot["holder"] not in ids:
            slot["holder"] = "Reserved"
    goals = (
        [g for g in s.rows("goals") if g["date"] <= day]
        if role in ("head", "finance", "admin")
        else []
    )
    goal = max(goals, key=lambda g: (g["date"], g["revision"]), default={})
    metrics = dict(
        actual=actual,
        outstanding=sum(i["balance"] for i in inst),
        forecast=forecast,
        restricted=restricted,
        pending=pending_pre,
        unrestricted=actual - restricted - pending_pre - paid - committed,
        paid=paid,
        committed=committed,
        capacity=sum(i["price_paise"] for i in slots),
        goal=goal.get("amount"),
        stretch=goal.get("stretch"),
        weighted=sum(
            d["amount"]
            * {
                "interested": 20,
                "decision-maker reached": 35,
                "proposal sent": 50,
                "MoU pending": 75,
            }.get(d["stage"], 0)
            // 100
            for d in deals
        ),
    )
    docs = [
        d
        for d in s.rows("documents")
        if (
            (role == "head" or role == "owner" and d["deal_id"] in ids)
            or role == "finance"
            and d["kind"] == "agreement"
            and d["status"]
            in (
                "commercial reviewed",
                "finance reviewed",
                "approved",
                "sent",
                "executed",
            )
            or role == "legal"
            and owned(ctx, d.get("signatory"))
            and d["kind"] == "agreement"
            and d["status"] in ("finance reviewed", "approved", "sent", "executed")
        )
    ]
    docs = [{k: v for k, v in d.items() if k not in ("fields",)} for d in docs]
    campaigns = s.rows("campaigns") if role in ("head", "owner", "finance") else []
    for c in campaigns:
        group = [d for d in deals if d["campaign"] == c["id"]]
        c.update(
            proposals=sum(d["stage"] == "proposal sent" for d in group),
            sample=len(group),
            cash=sum(
                r["amount"]
                for r in receipts
                if any(d["id"] == r["deal_id"] for d in group)
            ),
            spend=sum(
                e["amount"]
                for e in expenses
                if e["campaign"] == c["id"] and e["status"] == "paid"
            ),
        )
    from decisions import diagnostics

    diagnostics(s, day, deals, activities, inst, campaigns)
    result = dict(
        role=role,
        demo=bool(ctx["demo"]),
        user=ctx["user"],
        clock=day,
        csrf=ctx["csrf"],
        metrics=metrics if role in ("head", "owner", "finance") else {},
        deals=deals,
        instalments=inst,
        receipts=[
            {k: v for k, v in r.items() if k != "reason" or role == "finance"}
            for r in receipts
        ],
        tasks=tasks,
        activities=activities,
        campaigns=campaigns,
        slots=slots,
        documents=docs,
        milestones=[dict(date=d, title=t) for d, t in MILESTONES],
        alerts=alerts,
        expenses=expenses,
        projects=s.rows("projects") if role in ("head", "finance") else [],
        goals=goals,
        calendar=s.rows("calendar") if role in ("admin", "head", "finance") else [],
        members=[],
        sponsorship_team=[person for person in sponsorship_team(s, ctx)
                          if role == "head" or owned(ctx, person["username"])]
                         if role in ("head", "owner") else [],
        analyst_enabled=bool(__import__("os").environ.get("MODEL_API_KEY")),
    )
    if role == "admin" and not ctx["demo"]:
        result["members"] = [
            dict(r)
            for r in s.c.execute(
                "SELECT id,username,role,active FROM members WHERE space=?", (s.space,)
            )
        ]
    orgs = {d.get("org_id") for d in deals}
    result["contacts"] = [
        c
        for c in s.rows("contacts")
        if c["org_id"] in orgs
        and (role in ("head", "owner") or role == "finance" and c["billing"])
    ]
    result["unmatched"] = (
        [r for r in s.rows("unmatched") if r["status"] == "needs review"]
        if role == "head"
        else []
    )
    result["intake"] = [
        {k: v for k, v in r.items() if k != "reason" or role == "finance"}
        for r in pending
    ]
    result["in_kind"] = s.rows("in_kind") if role in ("head", "finance") else []
    result["retention"] = (s.rows("policy") or [{}])[0] if role == "admin" else {}
    result["finance_close"] = (s.rows("close") or [{}])[0] if role == "finance" else {}
    result["assists"] = [
        a
        for a in s.rows("assists")
        if a["deal_id"] in ids and role in ("head", "finance")
    ]
    result["reminders"] = [
        a for a in s.rows("alerts") if a["deal_id"] in ids and a["status"] != "resolved"
    ]
    result["opening_date"] = opening_day
    result["opening_at"] = opening.astimezone(IST).isoformat()
    result["event_version"] = (s.rows("event") or [{}])[0].get("version")
    result["saved_views"] = [
        v for v in s.rows("views") if v["actor"] == s.actor and v["role"] == role
    ]
    result["messages"] = [
        v
        for v in s.rows("messages")
        if role in ("head", "owner") and v["deal_id"] in ids
    ]
    result["calendars"] = (
        s.rows("calendars") if role in ("head", "admin", "finance") else []
    )
    for d in deals:
        related = [a for a in activities if a["deal_id"] == d["id"]]
        last = max(related, key=lambda a: (a["date"], a["id"]), default={})
        d["last_touch"] = last.get("date")
        d["reply_outcome"] = last.get("outcome")
        d["duplicate_warning"] = (
            sum(other["brand"].casefold() == d["brand"].casefold() for other in deals)
            > 1
        )
        repayments = [i for i in inst if i["deal_id"] == d["id"]]
        d["payment_status"] = (
            "paid"
            if repayments and all(i["balance"] == 0 for i in repayments)
            else "partial payment"
            if any(i["paid"] > 0 for i in repayments)
            else ""
        )
    return result
