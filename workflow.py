import base64
import json
import secrets
import time
from timing import event_input, local_day, safe_slot
from storage import Problem, ROLES, uid, seed, digest, password_hash, now
from service import (
    allow,
    owned,
    accessible,
    view,
    check_version,
    amount_value,
    date_value,
    string,
    scheduling,
    sponsorship_team,
    TASKS,
    STAGES,
    clock_day,
)


def mutate(s, ctx, p):
    action = string(p, "action", 48)
    if action=="past_sponsor_work":
        from past_sponsors import save_work
        return save_work(s,ctx,p)
    role = ctx["role"]
    day = clock_day(ctx)

    def item(kind):
        row = s.get(kind, p.get("id"))
        check_version(row, p)
        return row

    if action in ("role", "clock", "reset"):
        if not ctx["demo"]:
            raise Problem("Reviewer workspace required", 403)
        if action == "role":
            if p.get("role") not in ROLES:
                raise Problem("Unknown role")
            s.c.execute("UPDATE members SET role=? WHERE id=?", (p["role"], s.actor))
        elif action == "clock":
            s.c.execute(
                "UPDATE spaces SET clock=? WHERE id=?",
                (date_value(p.get("date")), s.space),
            )
        else:
            for table in ("shares", "files", "previews", "operations", "records"):
                s.c.execute(f"DELETE FROM {table} WHERE space=?", (s.space,))
            s.c.execute("UPDATE spaces SET clock='2026-11-30' WHERE id=?", (s.space,))
            s.c.execute("UPDATE members SET role='head' WHERE id=?", (s.actor,))
            seed(s, True)
        return {}
    if action in ("member", "remove_member", "member_role"):
        allow(ctx, "admin")
        if ctx["demo"]:
            raise Problem("Live administration required", 403)
        if action == "member":
            name = string(p, "username", 120).lower()
            pw = string(p, "password", 256)
            if len(pw) < 12 or p.get("role") not in ROLES:
                raise Problem(
                    "Choose a valid role and a password of at least 12 characters"
                )
            s.c.execute(
                "INSERT INTO members(id,space,username,password,role) VALUES(?,?,?,?,?)",
                (uid(), s.space, name, password_hash(pw), p["role"]),
            )
        elif action == "member_role":
            if p.get("id") == s.actor or p.get("role") not in ROLES:
                raise Problem("Choose a different member and a valid role")
            member = s.c.execute(
                "SELECT * FROM members WHERE space=? AND id=? AND active=1",
                (s.space, p.get("id")),
            ).fetchone()
            if not member:
                raise Problem("Member unavailable", 404)
            if member["role"] != p.get("previous"):
                raise Problem("Role changed. Refresh membership.", 409)
            s.c.execute(
                "UPDATE members SET role=? WHERE id=?", (p["role"], member["id"])
            )
            s.c.execute(
                "UPDATE shares SET active=0 WHERE space=? AND actor=?",
                (s.space, member["id"]),
            )
            s.c.execute("DELETE FROM sessions WHERE member=?", (member["id"],))
        else:
            if p.get("id") == s.actor:
                raise Problem("Cannot remove current administrator")
            s.c.execute(
                "UPDATE members SET active=0 WHERE id=? AND space=?",
                (p.get("id"), s.space),
            )
            s.c.execute(
                "UPDATE shares SET active=0 WHERE space=? AND actor=?",
                (s.space, p.get("id")),
            )
        return {}
    if action in ("deal_create", "deal_edit"):
        allow(ctx, "owner", "head")
        old = accessible(s, ctx, p["id"]) if action == "deal_edit" else {}
        if old:
            check_version(old, p)
        data = dict(old)
        for key in (
            "brand",
            "sector",
            "contact",
            "notes",
            "next_action",
            "signer",
            "source",
            "risk_reason",
            "owner",
        ):
            if key in p:
                data[key] = string(p, key, 3000, key == "brand")
        if not data.get("brand"):
            raise Problem("Brand is required")
        if not old:
            data.setdefault("owner", role if ctx["demo"] else ctx["user"])
        if role == "head" and data["owner"] != old.get("owner") and not any(
            person["username"] == data["owner"] for person in sponsorship_team(s, ctx)
        ):
            raise Problem("Select an active marketing head or sponsorship secretary")
        same_brand = [
            r
            for r in s.rows("deals")
            if r["brand"].casefold() == data["brand"].casefold()
            and r["id"] != old.get("id")
        ]
        if (
            same_brand
            and any(r["owner"] != data["owner"] for r in same_brand)
            and not (
                old
                and role == "head"
                and old["brand"].casefold() == data["brand"].casefold()
            )
        ):
            raise Problem(
                "Organization assignment requires review by the sponsorship head", 409
            )
        if role == "owner" and not owned(ctx, data["owner"]):
            raise Problem("Assignment requires sponsorship head", 403)
        if old and role == "head" and old["owner"] != data["owner"]:
            for sibling in same_brand:
                s.update("deals", sibling, dict(owner=data["owner"]))
        for key in ("campaign", "slot", "stage", "amount", "due", "consent"):
            if key in p:
                data[key] = p[key]
        for k, v in dict(
            stage="new",
            due=day,
            amount=0,
            notes="",
            contact="",
            sector="",
            source="",
            next_action="",
            signer="",
            consent=False,
        ).items():
            data.setdefault(k, v)
        if "lead_days" in p:
            if type(p["lead_days"]) is not int or not 0 <= p["lead_days"] <= 60:
                raise Problem("Approval lead time must be 0–60 working days")
            data["lead_days"] = p["lead_days"]
        s.get("slots", data.get("slot"))
        s.get("campaigns", data.get("campaign"))
        if data["stage"] not in STAGES or type(data["consent"]) is not bool:
            raise Problem("Invalid stage or consent")
        amount_value(data["amount"], True)
        date_value(data["due"])
        if (
            not old
            and data["stage"] == "signed"
            or old
            and old["stage"] != "signed"
            and data["stage"] == "signed"
        ):
            raise Problem("Record verified execution to sign the deal")
        if old.get("stage") == "signed" and any(
            data[k] != old[k] for k in ("amount", "slot", "stage")
        ):
            raise Problem("Signed terms require a formal amendment")
        r = s.save("deals", data, old.get("id"), old.get("version"))
        if old.get("stage") != r["stage"]:
            s.save(
                "stages",
                dict(deal_id=r["id"], stage=r["stage"], date=day, actor=s.actor),
            )
        if old and any(old.get(k) != r.get(k) for k in ("amount", "slot", "signer")):
            for doc in s.rows("documents"):
                if doc["deal_id"] == r["id"] and doc["status"] not in (
                    "superseded",
                    "executed",
                ):
                    s.update("documents", doc, {"status": "superseded"})
                    s.c.execute(
                        "UPDATE shares SET active=0 WHERE space=? AND doc=?",
                        (s.space, doc["id"]),
                    )
        return {"id": r["id"]}
    if action in ("receipt", "refund", "due"):
        allow(ctx, "finance")
        kind = "receipts" if action == "refund" else "instalments"
        row = s.get(kind, p.get("id"))
        d = accessible(s, ctx, row["deal_id"])
        check_version(row, p)
        if action == "due":
            changes = {"expected": event_input(p.get("expected")), "collectible": True}
            s.update("instalments", row, changes)
            return {}
        value = amount_value(p.get("amount"))
        date = event_input(p.get("date"))
        from finance import open_period

        open_period(s, date)
        if local_day(date) > day:
            raise Problem(
                "Move the simulation clock or use a receipt date through today"
            )
        receipts = s.rows("receipts")
        if action == "refund":
            if (
                local_day(date) < local_day(row["date"])
                or row["amount"] <= 0
                or value
                > row["amount"]
                + sum(r["amount"] for r in receipts if r.get("reversal") == row["id"])
            ):
                raise Problem("Reversal exceeds the available receipt or predates it")
            inst = s.get("instalments", row["instalment_id"])
            reason = string(p, "reason")
        else:
            inst = row
            reason = string(p, "reason", 500, False)
            if value > inst["amount"] - sum(
                r["amount"] for r in receipts if r["instalment_id"] == inst["id"]
            ):
                raise Problem(
                    "Payment exceeds outstanding balance; finance review required"
                )
        s.save(
            "receipts",
            dict(
                deal_id=d["id"],
                instalment_id=inst["id"],
                date=date,
                amount=value if action == "receipt" else -value,
                reason=reason,
                restricted=inst["restricted"],
                transaction=p.get("transaction") or uid(),
                reversal=row["id"] if action == "refund" else None,
            ),
        )
        s.update("instalments", inst, {})
        return {}
    if action in ("close_period", "receive_pending", "apply_pending", "in_kind"):
        from finance import finance_action

        return finance_action(s, ctx, p)
    if action == "goal":
        allow(ctx, "head")
        amount = amount_value(p.get("amount"))
        stretch = amount_value(p.get("stretch"))
        if stretch < amount:
            raise Problem("Stretch goal must cover base goal")
        s.save(
            "goals",
            dict(
                amount=amount,
                stretch=stretch,
                date=date_value(p.get("date")),
                rationale=string(p, "rationale"),
                revision=len(s.rows("goals")) + 1,
            ),
        )
    elif action == "expense":
        allow(ctx, "finance", "owner", "head")
        status = p.get("status")
        campaign = string(p, "campaign")
        s.get("campaigns", campaign)
        if (
            status not in ("requested", "committed", "paid")
            or role != "finance"
            and status != "requested"
        ):
            raise Problem("Unauthorized expense stage", 403)
        data = dict(
            title=string(p, "title"),
            amount=amount_value(p.get("amount")),
            status=status,
            campaign=campaign,
        )
        if p.get("id"):
            allow(ctx, "finance")
            e = item("expenses")
            if e["status"] == "paid":
                raise Problem("Paid expense is closed")
            s.update("expenses", e, data)
        else:
            s.save("expenses", data)
    elif action == "project":
        allow(ctx, "finance")
        row = item("projects")
        status = string(p, "status")
        if status not in ("Proposed", "Approved", "Disbursed", "Closed"):
            raise Problem("Invalid project status")
        s.update(
            "projects",
            row,
            dict(
                status=status,
                received=0
                if row["category"] == "Direct grant"
                else amount_value(p.get("received", 0), True),
            ),
        )
    elif action == "retention":
        from policy import change_policy

        return change_policy(s, ctx, p)
    elif action == "archive":
        from policy import archive

        return archive(s, ctx, p)
    elif action in ("contact", "attribution", "capture", "match"):
        from directory import operate

        return operate(s, ctx, p)
    elif action == "signal":
        from decisions import record_signal

        return record_signal(s, ctx, p)
    elif action == "alert_update":
        from decisions import ack

        return ack(s, ctx, p)
    elif action == "campaign":
        allow(ctx, "head")
        row = item("campaigns")
        s.update("campaigns", row, dict(decision=string(p, "decision"), decided_at=day))
    elif action == "hold":
        allow(ctx, "owner", "head")
        d = accessible(s, ctx, p.get("deal_id"))
        slot = item("slots")
        if (
            slot["id"] != d["slot"]
            or slot["award"]
            or slot.get("hold_until", "") >= day
            and slot.get("holder") != d["id"]
        ):
            raise Problem("Right unavailable. Choose alternative inventory.", 409)
        s.update(
            "slots",
            slot,
            dict(hold_until=scheduling(s, "organizer", day, 5), holder=d["id"]),
        )
    elif action == "task":
        allow(ctx, "head", "owner", "finance")
        d = accessible(s, ctx, p.get("deal_id"))
        s.save(
            "tasks",
            dict(
                deal_id=d["id"],
                title=string(p, "title"),
                owner=string(p, "owner"),
                due=date_value(p.get("due")),
                status="proposed",
                reason="",
            ),
        )
    elif action == "task_update":
        allow(ctx, "head", "owner", "finance", "volunteer", "legal")
        row = next((t for t in view(s, ctx)["tasks"] if t["id"] == p.get("id")), None)
        if not row:
            raise Problem("Record unavailable", 404)
        check_version(row, p)
        status = p.get("status")
        if status == "snooze":
            changes = dict(due=date_value(p.get("due")), reason=string(p, "reason"))
        else:
            if status not in TASKS[row["status"]]:
                raise Problem("Invalid task transition")
            changes = dict(status=status)
        s.update("tasks", row, dict(changes, actor=s.actor, changed=now()))
    elif action == "activity":
        allow(ctx, "head", "owner")
        d = accessible(s, ctx, p.get("deal_id"))
        channel = string(p, "channel")
        outcome = string(p, "outcome")
        if channel not in (
            "email",
            "call",
            "LinkedIn",
            "referral",
            "meeting",
        ) or outcome not in (
            "outgoing",
            "positive",
            "neutral",
            "declined",
            "wrong contact",
            "out of office",
            "bounce",
            "opt-out",
            "already paid",
        ):
            raise Problem("Choose a supported channel and outcome")
        day_logged = date_value(p.get("date", day))
        contact = p.get("contact") or d.get("contact", "")
        if not isinstance(contact, str):
            raise Problem("Invalid contact")
        if len(contact) > 300:
            raise Problem("Invalid contact")
        activities = s.rows("activities")
        if p.get("provider_id") and any(
            a.get("provider_id") == p["provider_id"] for a in activities
        ):
            return {"duplicate": True}
        if outcome == "outgoing" and (
            not d.get("consent")
            or d["stage"] == "opted out"
            or any(
                a["contact"] == contact and a["outcome"] in ("bounce", "opt-out")
                for a in activities
            )
        ):
            raise Problem("Contact preferences block outreach")
        ret = date_value(p.get("return_date")) if outcome == "out of office" else ""
        result = s.save(
            "activities",
            dict(
                deal_id=d["id"],
                contact=contact,
                owner=d["owner"],
                thread=d["id"] + ":" + contact,
                channel=channel,
                outcome=outcome,
                date=day_logged,
                excerpt=string(p, "excerpt", 1200, False),
                return_date=ret,
                provider_id=p.get("provider_id"),
                direction="outgoing" if outcome == "outgoing" else "incoming",
            ),
        )
        for t in s.rows("tasks"):
            if t.get("thread") == result["thread"] and t["status"] not in (
                "done",
                "cancelled",
            ):
                s.update(
                    "tasks", t, dict(status="cancelled", reason="Later interaction")
                )
        if outcome == "opt-out":
            s.update(
                "deals",
                d,
                dict(
                    stage="opted out" if d["stage"] != "signed" else "signed",
                    consent=False,
                ),
            )
        title = {
            "outgoing": "Review unanswered outreach",
            "positive": "Prepare discovery proposal",
            "wrong contact": "Request an authorized referral",
            "bounce": "Research an alternate address",
            "already paid": "Reconcile reported payment",
            "out of office": "Review contact after return",
        }.get(outcome)
        if title:
            initial = ret or scheduling(s, contact, day_logged, 2)
            schedule = safe_slot(s, contact, initial, d["due"], d.get("lead_days", 0))
            s.save(
                "tasks",
                dict(
                    title=title,
                    owner="finance" if outcome == "already paid" else d["owner"],
                    deal_id=d["id"],
                    **schedule,
                    status="proposed",
                    thread=result["thread"],
                    reason="Latest safe date exceeded"
                    if schedule["urgent"]
                    else outcome,
                ),
            )
    elif action == "calendar":
        allow(ctx, "admin", "head", "finance")
        s.save(
            "calendar",
            dict(
                owner=string(p, "owner"),
                date=date_value(p.get("date")),
                source=string(p, "source"),
                verified=day,
                jurisdiction=string(p, "jurisdiction", 120, False),
                timezone=string(p, "timezone", 80, False) or "Asia/Kolkata",
            ),
        )
    elif action == "recalculate":
        allow(ctx, "head", "finance", "admin")
        return sweep(s, day)
    elif action in ("document", "approve", "share", "revoke", "execute"):
        return document_action(s, ctx, p)
    elif action in ("ask", "confirm"):
        from analyst import analyst

        return analyst(s, ctx, p)
    else:
        from operations import extended

        return extended(s, ctx, p)
    return {}


def sweep(s, day):
    tasks = s.rows("tasks")
    created = 0
    for slot in s.rows("slots"):
        if slot.get("hold_until") and slot["hold_until"] < day:
            s.update("slots", slot, dict(holder="", hold_until=""))
    for t in tasks:
        if t["status"] in ("done", "cancelled"):
            continue
        if t.get("thread"):
            revised = scheduling(
                s, t["thread"].split(":", 1)[-1], t.get("original_due", t["due"])
            )
            if revised != t["due"]:
                t = s.update(
                    "tasks", t, dict(due=revised, reason="Recipient calendar closure")
                )
        if t["due"] < day and not t.get("escalated"):
            s.update(
                "tasks",
                t,
                dict(escalated=True, escalation_owner="head", escalated_at=day),
            )
            created += 1
    from policy import apply_retention

    apply_retention(s, day)
    from decisions import reminders

    created += reminders(s, day)
    if created:
        s.log("reminder sweep", day)
    return {"changed": created}


def document_action(s, ctx, p):
    from documents import render_document, missing_fields, preview_document

    action = p["action"]
    if action == "document":
        allow(ctx, "head", "owner")
        d = accessible(s, ctx, p.get("deal_id"))
        if "deal_version" in p: check_version(d, {"version":p["deal_version"]})
        slot = s.get("slots", d["slot"])
        kind = p.get("kind")
        if kind not in ("deck", "agreement") or not isinstance(
            p.get("fields", {}), dict
        ):
            raise Problem("Invalid document")
        fields = dict(p.get("fields", {}))
        categories = fields.get("exclusive_categories", [])
        if isinstance(categories, str):
            categories = [
                v.strip().casefold() for v in categories.split(",") if v.strip()
            ]
        if not isinstance(categories, list) or any(
            not isinstance(v, str) or len(v) > 120 for v in categories
        ):
            raise Problem("Invalid exclusivity categories")
        fields["exclusive_categories"] = categories
        if len(json.dumps(fields)) > 30000:
            raise Problem("Document fields too large")
        prior = [
            v
            for v in s.rows("documents")
            if v["deal_id"] == d["id"] and v["kind"] == kind
        ]
        for v in prior:
            if v["status"] not in ("executed", "superseded"):
                s.update("documents", v, {"status": "superseded"})
                s.c.execute(
                    "UPDATE shares SET active=0 WHERE space=? AND doc=?",
                    (s.space, v["id"]),
                )
        fields.update(
            slot_id=d["slot"],
            brand=d["brand"],
            price_paise=d["amount"],
            restricted_paise=min(d["amount"], slot["restricted_paise"]),
            status="prepared",
            version=len(prior) + 1,
        )
        if fields.get("category") == "csr":
            if kind != "deck":
                raise Problem("CSR project proposals require the project deck template")
            project = s.get("projects", fields.get("project_id"))
            if project["category"] != "CSR":
                raise Problem("Choose an eligible project")
            fields.update(
                price_paise=project["amount"],
                restricted_paise=0,
                objective=fields.get("objective") or project["name"],
            )
        schedule = fields.get("schedule")
        if isinstance(schedule, str):
            schedule = json.loads(schedule) if schedule.strip() else None
        if schedule:
            if not isinstance(schedule, list) or len(schedule) > 100:
                raise Problem("Invalid payment schedule")
            for part in schedule:
                if not isinstance(part, dict) or type(part.get("restricted")) != bool:
                    raise Problem("Specify the restriction flag on each milestone")
                amount_value(part.get("amount"))
                part["expected"] = event_input(part.get("expected"))
            if (
                sum(v["amount"] for v in schedule) != fields["price_paise"]
                or sum(v["amount"] for v in schedule if v["restricted"])
                != fields["restricted_paise"]
            ):
                raise Problem(
                    "Payment milestones must reconcile with negotiated fee and prize restrictions"
                )
            fields["milestones"] = "\n".join(
                f"{part['expected']} · INR {part['amount'] / 100:,.2f} · "
                + ("Restricted prize" if part["restricted"] else "Festival fee")
                for part in schedule
            )
        fields["schedule"] = schedule
        row = s.save(
            "documents",
            dict(
                template_revision="2026.1",
                kind=kind,
                deal_id=d["id"],
                title=d["brand"] + " · " + kind,
                revision=len(prior) + 1,
                fields=fields,
                signatory=fields.get("assigned_signatory")
                or ("legal" if ctx["demo"] else ""),
                status="prepared",
                missing=missing_fields(kind, fields),
                preview=preview_document(kind, fields),
                created=now(),
                approvals=[],
            ),
        )
        save_outputs(s, row, render_document)
        return {"id": row["id"]}
    if not any(v["id"] == p.get("id") for v in view(s, ctx)["documents"]):
        raise Problem("Record unavailable", 404)
    row = s.get("documents", p["id"])
    check_version(row, p)
    status = row["status"]
    kind = row["kind"]
    if action == "approve":
        transitions = {
            "prepared": (
                "head",
                "approved" if kind == "deck" else "commercial reviewed",
            ),
            "commercial reviewed": ("finance", "finance reviewed"),
            "finance reviewed": ("legal", "approved"),
            "approved": ("head", "sent"),
        }
        if status not in transitions:
            raise Problem("Document cannot advance", 409)
        expected, new = transitions[status]
        allow(ctx, expected)
        if row["missing"]:
            raise Problem("Missing fields: " + ", ".join(row["missing"]))
        row = s.update(
            "documents",
            row,
            dict(
                status=new,
                preview=preview_document(kind, dict(row["fields"], status=new)),
                approvals=row["approvals"]
                + [dict(actor=s.actor, role=ctx["role"], date=now(), state=new)],
            ),
        )
        if new == "approved":
            save_outputs(s, row, render_document)
    elif action == "share":
        allow(ctx, "head")
        if status not in ("approved", "sent", "executed"):
            raise Problem("Approve the document before sharing")
        token = secrets.token_urlsafe(32)
        s.c.execute(
            "INSERT INTO shares VALUES(?,?,?,?,?,1)",
            (digest(token), s.space, row["id"], s.actor, int(time.time()) + 86400),
        )
        return {"url": "/share/" + token}
    elif action == "revoke":
        allow(ctx, "head")
        s.c.execute(
            "UPDATE shares SET active=0 WHERE space=? AND doc=?", (s.space, row["id"])
        )
    else:
        allow(ctx, "legal")
        if status != "sent" or kind != "agreement" or not owned(ctx, row["signatory"]):
            raise Problem("Designated signatory and sent agreement required", 403)
        try:
            data = base64.b64decode(p.get("file", ""), validate=True)
        except ValueError:
            raise Problem("Invalid attachment")
        if (
            not data.startswith(b"%PDF-")
            or b"%%EOF" not in data[-2048:]
            or len(data) > 5_000_000
        ):
            raise Problem("Upload the verified executed PDF, up to 5 MB")
        from io import BytesIO
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError

        try:
            uploaded = PdfReader(BytesIO(data), strict=True)
            if uploaded.is_encrypted or not uploaded.pages:
                raise Problem("Upload a readable executed PDF")
        except (PyPdfError, ValueError, KeyError, IndexError):
            raise Problem("Invalid executed PDF") from None
        d = s.get("deals", row["deal_id"])
        slot = s.get("slots", d["slot"])
        if (
            slot["award"]
            or slot["hold_until"] >= clock_day(ctx)
            and slot.get("holder") != d["id"]
        ):
            raise Problem("Right already reserved. Choose alternative inventory.", 409)
        if not d["amount"]:
            raise Problem("Set negotiated fee before signing")
        proposed = set(row["fields"].get("exclusive_categories", []))
        if slot["package"] == "Banking":
            proposed.add("banking:" + slot["scope"].casefold())
        for awarded in s.rows("slots"):
            if not awarded["award"]:
                continue
            held = set(awarded.get("exclusive_categories", []))
            if (
                proposed & held
                or "banking" in proposed
                and any(k.startswith("banking:") for k in held)
                or "banking" in held
                and any(k.startswith("banking:") for k in proposed)
            ):
                raise Problem(
                    "Category exclusivity conflicts with an awarded right. Choose a different scope.",
                    409,
                )
        terms = row["fields"]
        due = date_value(terms.get("payment_due") or d["due"])
        s.update(
            "slots",
            slot,
            dict(
                award=d["id"],
                holder="",
                hold_until="",
                exclusive_categories=sorted(proposed),
            ),
        )
        s.update("deals", d, dict(stage="signed"))
        s.save(
            "stages",
            dict(deal_id=d["id"], stage="signed", date=clock_day(ctx), actor=s.actor),
        )
        schedule = terms.get("schedule") or [
            dict(amount=v, restricted=r, expected=due)
            for v, r in (
                (d["amount"] - terms["restricted_paise"], False),
                (terms["restricted_paise"], True),
            )
            if v
        ]
        for part in schedule:
            s.save(
                "instalments",
                dict(
                    deal_id=d["id"],
                    amount=part["amount"],
                    restricted=part["restricted"],
                    expected=part["expected"],
                    collectible=True,
                ),
            )
        s.save(
            "tasks",
            dict(
                title="Confirm approved sponsor deliverables",
                owner=d["owner"],
                due=due,
                status="assigned",
                deal_id=d["id"],
                reason="Executed agreement",
            ),
        )
        s.c.execute(
            "INSERT INTO files VALUES(?,?,?,?)", (s.space, row["id"], "executed", data)
        )
        s.update(
            "documents",
            row,
            dict(status="executed", verified_by=s.actor, verified_at=now()),
        )
    return {}


def save_outputs(s, row, renderer):
    fields = dict(row["fields"], status=row["status"])
    for fmt in ("pdf", "pptx" if row["kind"] == "deck" else "docx"):
        data = renderer(row["kind"], fmt, fields)
        s.c.execute(
            "INSERT OR REPLACE INTO files VALUES(?,?,?,?)",
            (s.space, row["id"], fmt, data),
        )
