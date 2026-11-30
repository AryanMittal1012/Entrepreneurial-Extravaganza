"""Immutable, synthetic CampusFest source archive and end-of-day analytics."""

import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from openpyxl import load_workbook

IST = timezone(timedelta(hours=5, minutes=30), "Asia/Kolkata")
UTC = timezone.utc
MAPPING = {
    "Read me": (None, None),
    "Field guide": (("source_table", "field"), None),
    "Event": ("event_name", None),
    "Targets": ("effective_at", "effective_at"),
    "Brands": ("brand_id", "created_at"),
    "Sponsor contacts": ("contact_id", "created_at"),
    "Sponsor campaigns": ("sponsor_campaign_id", "created_at"),
    "Sponsor interactions": ("interaction_id", "occurred_at"),
    "Brand qualification": ("history_id", "effective_at"),
    "Partner opportunities": ("opportunity_id", "created_at"),
    "Opportunity history": ("history_id", "effective_at"),
    "Sponsor activations": ("activation_id", "linked_at"),
}
FOREIGN = {
    "brand_id": "Brands",
    "contact_id": "Sponsor contacts",
    "primary_contact_id": "Sponsor contacts",
    "sponsor_campaign_id": "Sponsor campaigns",
    "origin_interaction_id": "Sponsor interactions",
    "opportunity_id": "Partner opportunities",
}


def normalized(value):
    if isinstance(value, datetime):
        return (
            (value if value.tzinfo else value.replace(tzinfo=IST))
            .astimezone(UTC)
            .isoformat()
        )
    if isinstance(value, date):
        return value.isoformat()
    return value


def manifest(conn):
    row = conn.execute("SELECT manifest FROM history_source WHERE id=1").fetchone()
    return json.loads(row[0]) if row else {}


def import_book(conn, path):
    """Atomically import a source workbook; keep original bytes and all rejected row references."""
    raw = Path(path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    conn.execute("SAVEPOINT historical_import")
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS history_source(id INTEGER PRIMARY KEY CHECK(id=1), manifest TEXT NOT NULL, original BLOB NOT NULL)"
        )
        existing = manifest(conn)
        if existing:
            if existing["sha256"] != digest:
                raise ValueError(
                    "This archive already contains a different immutable source."
                )
            conn.execute("RELEASE historical_import")
            return existing
        conn.execute("""CREATE TABLE IF NOT EXISTS history_rows(
            sheet TEXT NOT NULL, record_id TEXT NOT NULL, source_row INTEGER NOT NULL,
            at_utc TEXT, payload TEXT NOT NULL, PRIMARY KEY(sheet,record_id))""")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS history_date ON history_rows(sheet,at_utc)"
        )
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        diagnostics, sheets, records = [], {}, {}
        try:
            for sheet, (key, clock) in MAPPING.items():
                rows = iter(book[sheet].values)
                headers = list(next(rows))
                if None in headers or len(set(headers)) != len(headers):
                    raise ValueError(f"Invalid headers in {sheet}")
                unique, seen, duplicates, bad, count = {}, {}, [], set(), 0
                for n, row in enumerate(rows, 2):
                    if all(v is None for v in row):
                        continue
                    count += 1
                    item = dict(
                        zip(
                            headers,
                            [normalized(v) for v in row] + [None] * len(headers),
                        )
                    )
                    keys = (key,) if isinstance(key, str) else key
                    values = [item[k] for k in keys] if keys else [n]
                    if any(v is None or v == "" for v in values):
                        diagnostics.append(
                            dict(
                                sheet=sheet,
                                source_row=n,
                                error="Missing stable identifier",
                            )
                        )
                        continue
                    rid = " / ".join(map(str, values))
                    if rid in seen:
                        if seen[rid][1] == item:
                            duplicates.append([rid, n])
                        else:
                            bad.add(rid)
                            diagnostics.append(
                                dict(
                                    sheet=sheet,
                                    record_id=rid,
                                    source_rows=[seen[rid][0], n],
                                    error="Conflicting stable identifier",
                                )
                            )
                    else:
                        seen[rid] = (n, item)
                for rid, pair in seen.items():
                    if rid not in bad:
                        unique[rid] = pair
                records[sheet] = unique
                sheets[sheet] = dict(
                    headers=headers,
                    key=key,
                    timestamp=clock,
                    raw_rows=count,
                    unique_rows=len(unique),
                    identical_retries=duplicates,
                )
        finally:
            book.close()
        for sheet, rows in records.items():
            for rid, (n, item) in rows.items():
                for field, parent in FOREIGN.items():
                    ref = item.get(field)
                    if ref and sheet != parent and ref not in records[parent]:
                        diagnostics.append(
                            dict(
                                sheet=sheet,
                                record_id=rid,
                                source_row=n,
                                field=field,
                                missing=ref,
                                error="Missing foreign key",
                            )
                        )
                    elif (
                        ref
                        and sheet != parent
                        and field
                        in ("primary_contact_id", "contact_id", "opportunity_id")
                    ):
                        parent_brand = records[parent][ref][1].get("brand_id")
                        if item.get("brand_id") and parent_brand != item["brand_id"]:
                            diagnostics.append(
                                dict(
                                    sheet=sheet,
                                    record_id=rid,
                                    source_row=n,
                                    field=field,
                                    error="Related record belongs to another brand",
                                )
                            )
                clock = MAPPING[sheet][1]
                conn.execute(
                    "INSERT INTO history_rows VALUES(?,?,?,?,?)",
                    (
                        sheet,
                        rid,
                        n,
                        item.get(clock),
                        json.dumps(item, ensure_ascii=False),
                    ),
                )
        info = dict(
            sha256=digest,
            filename=Path(path).name,
            timezone="Asia/Kolkata",
            sheets=sheets,
            diagnostics=diagnostics,
        )
        conn.execute(
            "INSERT INTO history_source VALUES(1,?,?)", (json.dumps(info), raw)
        )
        for table in ("history_source", "history_rows"):
            for event in ("UPDATE", "DELETE", "INSERT"):
                conn.execute(f"""CREATE TRIGGER history_{table}_{event} BEFORE {event} ON {table}
                                 BEGIN SELECT RAISE(ABORT,'Immutable historical source'); END""")
        conn.execute("RELEASE historical_import")
        return info
    except BaseException:
        conn.execute("ROLLBACK TO historical_import")
        conn.execute("RELEASE historical_import")
        raise


def original_workbook(conn):
    return conn.execute("SELECT original FROM history_source WHERE id=1").fetchone()[0]


def evidence(conn, sheet, query="", limit=100, offset=0):
    if sheet not in MAPPING:
        raise ValueError("Unknown historical worksheet")
    if not (1 <= limit <= 1000 and offset >= 0):
        raise ValueError("Invalid page")
    where = "sheet=? AND (instr(lower(payload),lower(?))>0 OR record_id=?)"
    params = (sheet, query, query)
    total = conn.execute(
        f"SELECT count(*) FROM history_rows WHERE {where}", params
    ).fetchone()[0]
    result = conn.execute(
        f"""SELECT payload,record_id,source_row FROM history_rows WHERE {where}
                             ORDER BY source_row LIMIT ? OFFSET ?""",
        (*params, limit, offset),
    )
    return dict(
        sheet=sheet,
        total=total,
        offset=offset,
        rows=[
            dict(json.loads(payload), record_id=rid, source_row=n)
            for payload, rid, n in result
        ],
    )


def _latest(rows, key, fields, diagnostics):
    latest, ambiguous = {}, set()
    for row in sorted(rows, key=lambda r: (r["effective_at"], r["history_id"])):
        rid = row[key]
        prior = latest.get(rid)
        if prior and prior["effective_at"] == row["effective_at"]:
            if any(prior[f] != row[f] for f in fields):
                diagnostics.append(
                    {
                        "entity": rid,
                        "error": "Contradictory simultaneous states",
                        "history_ids": [prior["history_id"], row["history_id"]],
                    }
                )
                ambiguous.add(rid)
        else:
            ambiguous.discard(rid)
        latest[rid] = row
    return {k: v for k, v in latest.items() if k not in ambiguous}


def snapshot(conn, date_iso):
    day = date.fromisoformat(str(date_iso))
    cutoff = (
        datetime.combine(day + timedelta(days=1), time.min, IST)
        .astimezone(UTC)
        .isoformat()
    )

    def eligible(sheet):
        return [
            json.loads(r[0])
            for r in conn.execute(
                "SELECT payload FROM history_rows WHERE sheet=? AND at_utc<? ORDER BY at_utc,record_id",
                (sheet, cutoff),
            )
        ]

    diagnostics = []
    brands = {r["brand_id"] for r in eligible("Brands")}
    contacts = {
        r["contact_id"] for r in eligible("Sponsor contacts") if r["brand_id"] in brands
    }
    campaign_rows = eligible("Sponsor campaigns")
    campaigns = {r["sponsor_campaign_id"] for r in campaign_rows}
    opps = {
        r["opportunity_id"]: r
        for r in eligible("Partner opportunities")
        if r["brand_id"] in brands
    }
    quals = [r for r in eligible("Brand qualification") if r["brand_id"] in brands]
    current = _latest(quals, "brand_id", ["qualification_status"], diagnostics)
    histories = [
        r for r in eligible("Opportunity history") if r["opportunity_id"] in opps
    ]
    latest = _latest(
        histories,
        "opportunity_id",
        ["stage", "confirmed_value_inr", "proposed_value_inr", "owner_id"],
        diagnostics,
    )
    qualified = [
        r for r in current.values() if r["qualification_status"] == "qualified"
    ]
    signed = [r for r in latest.values() if r["stage"] == "partner_confirmed"]
    targets = eligible("Targets")
    target = targets[-1] if targets else {}
    events = [
        r
        for r in eligible("Sponsor interactions")
        if r["brand_id"] in brands
        and (not r["contact_id"] or r["contact_id"] in contacts)
        and (not r["sponsor_campaign_id"] or r["sponsor_campaign_id"] in campaigns)
    ]
    by_id = {r["interaction_id"]: r for r in events}

    def origin(at, source_type):
        for _ in range(len(by_id)):
            parent = by_id.get(at.get("origin_interaction_id"))
            if (
                not parent
                or parent["attempt_id"] != at["attempt_id"]
                or parent["occurred_at"] > at["occurred_at"]
            ):
                return None
            if parent["event_type"] == source_type:
                return parent["attempt_id"]
            at = parent
        return None

    def funnel(group):
        sent = {
            r["attempt_id"]
            for r in group
            if r["event_type"] == "outreach_sent" and r["attempt_id"]
        }
        replies = {
            origin(r, "outreach_sent") for r in group if r["event_type"] == "replied"
        } & sent
        response_cohorts = {}
        for source in ("web_inbound", "introduction_received"):
            attempts = {
                r["attempt_id"]
                for r in group
                if r["event_type"] == source and r["attempt_id"]
            }
            linked = {
                origin(r, source) for r in group if r["event_type"] == "meeting_booked"
            } & attempts
            response_cohorts[source] = dict(
                denominator=len(attempts),
                booked_meetings=len(linked),
                rate=len(linked) / len(attempts) if attempts else None,
            )
        return dict(
            events=len(group),
            attempts=len({r["attempt_id"] for r in group if r["attempt_id"]}),
            contacts=len({r["contact_id"] for r in group if r["contact_id"]}),
            brands=len({r["brand_id"] for r in group}),
            outbound_attempts=len(sent),
            replied_outbound_attempts=len(replies),
            outbound_reply_rate=len(replies) / len(sent) if sent else None,
            response_cohorts=response_cohorts,
            opted_in=None,
            event_counts=dict(Counter(r["event_type"] for r in group)),
        )

    counts = funnel(events)
    money = {}
    for kind in ("cash", "in_kind"):
        group = [r for r in signed if opps[r["opportunity_id"]]["support_type"] == kind]
        money[kind + "_count"] = len(group)
        money[kind + "_inr"] = (
            sum(r["confirmed_value_inr"] for r in group)
            if all(r["confirmed_value_inr"] is not None for r in group)
            else None
        )
    reached = defaultdict(set)
    progression = defaultdict(dict)
    for r in histories:
        reached[r["stage"]].add(r["opportunity_id"])
        progression[r["opportunity_id"]].setdefault(r["stage"], r["effective_at"])
    funnel_stages = (
        "prospecting",
        "contacted",
        "proposal_sent",
        "negotiating",
        "partner_confirmed",
    )
    conversions = []
    for start, end in zip(funnel_stages, funnel_stages[1:]):
        cohort = reached.get(start, set())
        advanced = {
            oid
            for oid in cohort
            if end in progression[oid]
            and progression[oid][end] > progression[oid][start]
        }
        conversions.append(
            dict(
                from_stage=start,
                to_stage=end,
                denominator=len(cohort),
                numerator=len(advanced),
                rate=len(advanced) / len(cohort) if cohort else None,
            )
        )
    comparisons = []
    for campaign in campaign_rows:
        campaign_id = campaign["sponsor_campaign_id"]
        sourced = [
            r
            for r in signed
            if opps[r["opportunity_id"]]["sponsor_campaign_id"] == campaign_id
        ]
        comparison = funnel(
            [e for e in events if e["sponsor_campaign_id"] == campaign_id]
        )
        comparison.update(campaign)
        comparison["confirmed_opportunities"] = len(sourced)
        comparison["qualified_brands"] = sum(
            r["sponsor_campaign_id"] == campaign_id for r in qualified
        )
        fees = [
            r["confirmed_value_inr"]
            for r in sourced
            if opps[r["opportunity_id"]]["support_type"] == "cash"
        ]
        comparison["confirmed_cash_type_inr"] = None if None in fees else sum(fees)
        comparisons.append(comparison)
    return dict(
        scenario="CampusFest 2025",
        as_of=day.isoformat(),
        cutoff_exclusive=cutoff,
        timezone="Asia/Kolkata",
        qualified=len(qualified),
        ever_qualified=len(
            {r["brand_id"] for r in quals if r["qualification_status"] == "qualified"}
        ),
        qualified_goal=target.get("qualified_brands_goal"),
        confirmed_goal=target.get("confirmed_partnerships_goal"),
        target=target,
        confirmed=len(signed),
        **money,
        collected_cash_inr=None,
        stages=dict(Counter(r["stage"] for r in latest.values())),
        stage_reached={k: len(v) for k, v in reached.items()},
        interactions=counts["event_counts"],
        distinct_attempts=counts["attempts"],
        funnel=counts,
        stage_conversion=conversions,
        campaigns=comparisons,
        activations=[
            r for r in eligible("Sponsor activations") if r["opportunity_id"] in opps
        ],
        evidence={
            "Brand qualification": [r["history_id"] for r in qualified],
            "Opportunity history": [r["history_id"] for r in signed],
            "Targets": [target["effective_at"]] if target else [],
        },
        diagnostics=diagnostics,
    )


if __name__ == "__main__":
    import argparse
    import sqlite3

    parser = argparse.ArgumentParser(
        description="Import the immutable CampusFest historical workbook."
    )
    parser.add_argument("database", help="Path to the application SQLite database")
    parser.add_argument(
        "workbook",
        nargs="?",
        default=str(Path(__file__).with_name("Sponsor Dataset.xlsx")),
    )
    args = parser.parse_args()
    database = sqlite3.connect(args.database)
    try:
        result = import_book(database, args.workbook)
        print(json.dumps(result, indent=2))
    finally:
        database.close()
