"""Account relationships, billing contacts, assisted attribution and manual inbox matching."""

from storage import Problem, now
from service import accessible, allow, string, check_version, date_value


def attach(s, d):
    name = d["brand"].strip()
    org = next(
        (o for o in s.rows("organizations") if o["name"].casefold() == name.casefold()),
        None,
    )
    if not org:
        org = s.save(
            "organizations",
            dict(name=name, sector=d.get("sector", ""), owner=d["owner"]),
        )
    if org["owner"] != d["owner"]:
        org = s.update("organizations", org, dict(owner=d["owner"]))
        for contact in s.rows("contacts"):
            if contact["org_id"] == org["id"]:
                s.update("contacts", contact, dict(owner=d["owner"]))
    d["org_id"] = org["id"]
    if d.get("contact"):
        address = d["contact"].split("·")[-1].strip()
        contact = next(
            (
                c
                for c in s.rows("contacts")
                if c["address"].casefold() == address.casefold()
                and c["org_id"] == org["id"]
            ),
            None,
        )
        if not contact:
            contact = s.save(
                "contacts",
                dict(
                    name=d["contact"].split("·")[0].strip(),
                    address=address,
                    owner=org["owner"],
                    org_id=org["id"],
                    billing=False,
                    preferred="email",
                    permission=d.get("consent", False),
                ),
            )
        d["primary_contact_id"] = contact["id"]


def operate(s, ctx, p):
    from workflow import mutate

    action = p["action"]
    if action == "contact":
        allow(ctx, "owner", "head")
        d = accessible(s, ctx, p.get("deal_id"))
        org = d.get("org_id")
        if not org:
            attach(s, d)
            d = s.update("deals", d, {})
            org = d["org_id"]
        address = string(p, "address", 254)
        if any(
            c["org_id"] == org and c["address"].casefold() == address.casefold()
            for c in s.rows("contacts")
        ):
            raise Problem("Contact already exists for this organization", 409)
        permission = p.get("permission", False)
        billing = p.get("billing", False)
        if type(permission) != bool or type(billing) != bool:
            raise Problem("Choose contact preferences")
        pref = string(p, "preferred")
        if pref not in ("email", "call", "LinkedIn", "referral", "none"):
            raise Problem("Unsupported preferred channel")
        s.save(
            "contacts",
            dict(
                org_id=org,
                name=string(p, "name"),
                address=address,
                owner=d["owner"],
                permission=permission,
                billing=billing,
                preferred=pref,
            ),
        )
    elif action == "attribution":
        allow(ctx, "finance")
        d = accessible(s, ctx, p.get("deal_id"))
        cid = string(p, "campaign")
        s.get("campaigns", cid)
        if cid == d["campaign"]:
            raise Problem("Select a separate assisting campaign")
        i = s.get("instalments", p.get("instalment_id"))
        if i["deal_id"] != d["id"]:
            raise Problem("Instalment unavailable", 404)
        if any(v["instalment_id"] == i["id"] for v in s.rows("assists")):
            raise Problem("Timing assistance already recorded", 409)
        old = date_value(p.get("previous"))
        revised = date_value(p.get("revised"))
        if revised >= old or revised != i["expected"]:
            raise Problem(
                "Supply the documented earlier revised date from the payment schedule"
            )
        s.save(
            "assists",
            dict(
                campaign=cid,
                deal_id=d["id"],
                instalment_id=i["id"],
                previous=old,
                revised=revised,
                amount=i["amount"],
                evidence=string(p, "source"),
                created=now(),
            ),
        )
    elif action == "capture":
        allow(ctx, "head")
        provider = string(p, "provider_id", 200)
        if any(
            r.get("provider_id") == provider
            for kind in ("activities", "unmatched")
            for r in s.rows(kind)
        ):
            return {"duplicate": True}
        address = string(p, "address", 254)
        matches = matching(s, address)
        fields = {
            k: p.get(k)
            for k in ("provider_id", "outcome", "date", "excerpt", "return_date")
            if p.get(k)
        }
        record = dict(fields, channel="email", contact=address)
        if len(matches) == 1:
            return mutate(
                s, ctx, dict(record, action="activity", deal_id=matches[0]["id"])
            )
        s.save("unmatched", dict(record, status="needs review"))
    elif action == "match":
        allow(ctx, "head")
        row = s.get("unmatched", p.get("id"))
        check_version(row, p)
        if row["status"] != "needs review":
            raise Problem("Message already matched", 409)
        d = accessible(s, ctx, p.get("deal_id"))
        # Manual choice is explicit and retained in the audit.
        result = mutate(s, ctx, dict(row, action="activity", deal_id=d["id"]))
        s.update(
            "unmatched",
            row,
            dict(status="matched", deal_id=d["id"], matched_by=s.actor),
        )
        return result
    else:
        raise Problem("Unknown directory action")
    return {}


def matching(s, address):
    orgs = {
        v["org_id"]
        for v in s.rows("contacts")
        if v["address"].casefold() == address.casefold()
    }
    return [
        d
        for d in s.rows("deals")
        if d.get("org_id") in orgs
        or d.get("contact", "").split("·")[-1].strip().casefold() == address.casefold()
    ]


def permitted(s, deal, address):
    if deal.get("contact", "").split("·")[-1].strip().casefold() == address.casefold():
        return bool(deal.get("consent"))
    return any(
        c["org_id"] == deal.get("org_id")
        and c["address"].casefold() == address.casefold()
        and c["permission"]
        and c["preferred"] == "email"
        for c in s.rows("contacts")
    )
