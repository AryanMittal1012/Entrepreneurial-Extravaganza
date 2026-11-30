"""Bank intake, classification, in-kind support and close controls."""

from service import allow, accessible, amount_value, check_version, clock_day, string
from timing import event_input, local_day
from storage import Problem, now


def open_period(s, date):
    close = s.rows("close")
    if close and local_day(date) <= close[0]["through"]:
        raise Problem("Finance period is closed", 409)


def finance_action(s, ctx, p):
    from workflow import mutate

    allow(ctx, "finance")
    action = p["action"]
    if action == "close_period":
        date = local_day(event_input(p.get("through")))
        if date > clock_day(ctx):
            raise Problem("Closing date must be through today")
        prior = s.rows("close")
        if prior:
            check_version(prior[0], p)
            if date < prior[0]["through"]:
                raise Problem("Close dates must advance")
        if any(
            r["status"] == "pending" and local_day(r["date"]) <= date
            for r in s.rows("intake")
        ):
            raise Problem("Resolve pending receipt allocations before closing")
        s.save(
            "close",
            dict(through=date, reason=string(p, "reason"), actor=s.actor, at=now()),
            "period",
            prior[0]["version"] if prior else None,
        )
    elif action == "in_kind":
        date = event_input(p.get("date"))
        open_period(s, date)
        s.save(
            "in_kind",
            dict(
                brand=string(p, "brand"),
                description=string(p, "description"),
                amount=amount_value(p.get("amount"), True),
                date=date,
                status="Received",
            ),
        )
    elif action == "receive_pending":
        d = accessible(s, ctx, p.get("deal_id"))
        value = amount_value(p.get("amount"))
        date = event_input(p.get("date"))
        open_period(s, date)
        if d["stage"] != "signed" or local_day(date) > clock_day(ctx):
            raise Problem("Use a signed sponsor and a posted receipt date")
        s.save(
            "intake",
            dict(
                deal_id=d["id"],
                amount=value,
                date=date,
                reason=string(p, "reason"),
                status="pending",
                restricted=None,
            ),
        )
    elif action == "apply_pending":
        row = s.get("intake", p.get("id"))
        accessible(s, ctx, row["deal_id"])
        check_version(row, p)
        if row["status"] != "pending":
            raise Problem("Receipt already allocated", 409)
        lines = p.get("lines")
        if not isinstance(lines, list) or any(
            s.get("instalments", a.get("id"))["deal_id"] != row["deal_id"]
            for a in lines
            if isinstance(a, dict)
        ):
            raise Problem("Allocate to the same sponsor opportunity")
        mutate(
            s,
            ctx,
            dict(
                action="receipt_split",
                amount=row["amount"],
                date=row["date"],
                reason=row["reason"],
                lines=lines,
            ),
        )
        s.update("intake", row, dict(status="allocated", allocated_at=now()))
    else:
        raise Problem("Unsupported finance action")
    return {}
