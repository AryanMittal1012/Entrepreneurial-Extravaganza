"""Planning rules consume observed per-campaign evidence. They propose internal action only."""

from datetime import date
from storage import Problem
from timing import event_open
from service import accessible, allow, string, date_value, clock_day, check_version

SIGNALS = {
    "1": ("introduction", "budget-holder meeting", "priced proposal"),
    "2": ("offer", "paid booking"),
    "3": ("interested buyer", "finance route verified", "advance requested"),
    "4": ("tailored offer", "budget conversation", "priced proposal"),
    "5": (
        "budget owner verified",
        "fee verified",
        "landing owner verified",
        "written commitment",
        "launch date verified",
    ),
}


def record_signal(s, ctx, p):
    allow(ctx, "owner", "head", "finance")
    d = accessible(s, ctx, p.get("deal_id"))
    cid = d["campaign"]
    kind = string(p, "signal")
    if kind not in SIGNALS[cid]:
        raise Problem("Select evidence applicable to the acquisition campaign")
    day = date_value(p.get("date"))
    if day > clock_day(ctx):
        raise Problem("Observed evidence cannot be future dated")
    s.save(
        "signals",
        dict(
            campaign=cid,
            deal_id=d["id"],
            signal=kind,
            date=day,
            source=string(p, "source"),
            actor=s.actor,
        ),
    )
    return {}


def diagnostics(s, day, deals, activities, instalments, campaigns):
    ids = {d["id"] for d in deals}
    signals = [v for v in s.rows("signals") if v["deal_id"] in ids and v["date"] <= day]
    opening = event_open(s).date()
    days = (opening - date.fromisoformat(day)).days
    for c in campaigns:
        cid = c["id"]
        cohort = [d for d in deals if d["campaign"] == cid]
        evidence = [v for v in signals if v["campaign"] == cid]
        counts = {
            k: len({v["deal_id"] for v in evidence if v["signal"] == k})
            for k in SIGNALS[cid]
        }
        if cid == "1":
            decision = (
                "Activate alternate buyers for unsigned major rights"
                if days <= 14
                and any(d["stage"] not in ("signed", "lost") for d in cohort)
                else "Review access to budget holders"
                if counts["introduction"] >= 12 and counts["budget-holder meeting"] < 5
                else "Review proposition and pricing"
                if counts["budget-holder meeting"] >= 5
                and counts["priced proposal"] < 2
                else "Continue warm introductions"
            )
        elif cid == "2":
            paid = len(
                {
                    i["deal_id"]
                    for i in instalments
                    if i["balance"] == 0
                    and i["paid"] > 0
                    and any(d["id"] == i["deal_id"] for d in cohort)
                }
            )
            counts["paid booking"] = max(counts["paid booking"], paid)
            decision = (
                "Close or prepay remaining small rights"
                if days <= 7
                else "Expand outreach"
                if counts["paid booking"] >= 2
                else "Approach five more prospects"
                if counts["paid booking"] == 1
                else "Diagnose offer and audience"
                if counts["offer"] >= 10
                else "Complete the ten-offer cohort"
            )
        elif cid == "3":
            interested = sorted(
                (e for e in evidence if e["signal"] == "interested buyer"),
                key=lambda e: e["date"],
            )
            first = list(dict.fromkeys(e["deal_id"] for e in interested))[:5]
            routes = {
                e["deal_id"]
                for e in evidence
                if e["signal"] == "finance route verified"
            }
            decision = f"Verified payment routes for {len(routes.intersection(first))} of {len(first)} early interested buyers. Review advances for payments after opening."
        elif cid == "4":
            decision = (
                "Activate alternate track buyer"
                if days <= 28 and not counts["priced proposal"]
                else "Review budget-owner access"
                if counts["tailored offer"] >= 8 and counts["budget conversation"] < 3
                else "Continue tailored founder outreach"
            )
        else:
            ready = all(counts[k] for k in SIGNALS[cid][:3])
            written = all(counts[k] for k in SIGNALS[cid][3:])
            decision = (
                "Stop build spend and reassign time"
                if days <= 28 and not written
                else "Verify budget, fee and landing-page owner"
                if days <= 35 and not ready
                else "Review launch and delivery evidence"
            )
        c.update(signals=counts, advice=decision, incremental_lift=None)


def reminders(s, day):
    from service import view

    ctx = dict(role="head", demo=False, user="worker", csrf="", clock=day)
    ctx["worker_pass"] = True
    state = view(s, ctx)
    existing = {a["rule_key"]: a for a in s.rows("alerts")}
    pending = []
    for a in state["alerts"]:
        pending.append(
            (
                f"payment/{a['id']}/{a['reason']}/{a['due']}",
                a["deal_id"],
                a["reason"],
                a["owner"],
                a["due"],
                a["amount"],
                a["next_action"],
            )
        )
    for d in state["deals"]:
        remaining = (
            date.fromisoformat(state["opening_date"]) - date.fromisoformat(day)
        ).days
        if (
            remaining <= 14
            and d["slot"].startswith(
                ("title-", "co-title-", "platinum-", "expo-", "pitch-lead-")
            )
            and d["stage"] not in ("signed", "lost", "opted out")
        ):
            pending.append(
                (
                    "major/" + d["id"],
                    d["id"],
                    "Major signature milestone missed",
                    d["owner"],
                    d["due"],
                    d["amount"],
                    "Consider an available smaller package",
                )
            )
    for t in state["tasks"]:
        if t.get("urgent") and t["status"] not in ("done", "cancelled"):
            pending.append(
                (
                    "followup/" + t["id"],
                    t["deal_id"],
                    "Recipient unavailable before latest safe slot",
                    t["owner"],
                    t["latest_safe"],
                    0,
                    "Review authorized alternate contact or revise forecast",
                )
            )
    current = set()
    for key, deal, reason, owner, due, amount, next_action in pending:
        current.add(key)
        if key not in existing:
            s.save(
                "alerts",
                dict(
                    rule_key=key,
                    deal_id=deal,
                    reason=reason,
                    owner=owner,
                    due=due,
                    amount=amount,
                    next_action=next_action,
                    status="open",
                    created=day,
                ),
            )
        elif (
            existing[key]["status"] == "snoozed"
            and existing[key]["until"] <= day
            or existing[key]["status"] == "resolved"
        ):
            s.update("alerts", existing[key], dict(status="open"))
    for key, r in existing.items():
        if key not in current and r["status"] != "resolved":
            s.update("alerts", r, dict(status="resolved"))
    return len(current - set(existing))


def ack(s, ctx, p):
    allow(ctx, "head", "owner", "finance")
    row = s.get("alerts", p.get("id"))
    accessible(s, ctx, row["deal_id"])
    check_version(row, p)
    status = string(p, "status")
    if status not in ("acknowledged", "snoozed"):
        raise Problem("Unknown alert action")
    changes = dict(status=status, actor=s.actor, reason_for_action=string(p, "reason"))
    if status == "snoozed":
        changes["until"] = date_value(p.get("until"))
        if changes["until"] <= clock_day(ctx):
            raise Problem("Snooze date must be in the future")
    s.update("alerts", row, changes)
    return {}
