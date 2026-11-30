"""Role-scoped spreadsheet exchange. Inputs are snapshots produced by service.view."""

import datetime as dt
from decimal import Decimal, InvalidOperation
from io import BytesIO
from zipfile import BadZipFile, ZipFile
import xml.etree.ElementTree as ET

import openpyxl
import xlsxwriter

from service import STAGES
from storage import Problem
from timing import local_day, pre_open, instant

MONEY = "[$₹-en-IN] #,##0.00;[Red]([$₹-en-IN] #,##0.00);[$₹-en-IN] 0.00"
COLORS = {
    "new": "#DDEAF1",
    "awaiting reply": "#F6E9C9",
    "interested": "#DCECE7",
    "decision-maker reached": "#CBEBDB",
    "proposal sent": "#D9DDFA",
    "MoU pending": "#EADCF6",
    "signed": "#A9DEC4",
    "partial payment": "#D3E5FC",
    "paid": "#B2DFC7",
    "lost": "#F8D4D2",
    "opted out": "#E1E3E5",
}
LABELS = {
    "id": "Opportunity ID",
    "version": "Version",
    "brand": "Brand",
    "sector": "Sector",
    "slot": "Inventory slot ID",
    "campaign": "Campaign ID",
    "stage": "Stage",
    "owner": "Owner",
    "contact": "Contact",
    "amount": "Negotiated INR",
    "due": "Next action date",
    "next_action": "Next action",
    "notes": "Notes",
    "source": "Acquisition source",
    "signer": "Signatory",
    "consent": "Consent",
    "risk_reason": "Risk reason",
}


class Writer:
    def __init__(self):
        self.stream = BytesIO()
        self.book = xlsxwriter.Workbook(
            self.stream,
            {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False},
        )
        self.header = self.book.add_format(
            {
                "bold": True,
                "font_color": "white",
                "bg_color": "#17383F",
                "valign": "vcenter",
                "text_wrap": True,
            }
        )
        self.money = self.book.add_format({"num_format": MONEY})
        self.date = self.book.add_format({"num_format": "dd mmm yyyy"})
        self.stages = {
            k: self.book.add_format({"bg_color": v, "font_color": "#203039"})
            for k, v in COLORS.items()
        }

    def table(self, title, headers, rows, *, amounts=(), dates=(), stages=()):
        sh = self.book.add_worksheet(title)
        sh.hide_gridlines(2)
        sh.freeze_panes(1, 0)
        sh.set_row(0, 34)
        sh.write_row(0, 0, headers, self.header)
        widths = [max(13, len(h) + 3) for h in headers]
        count = 0
        for count, row in enumerate(rows, 1):
            for col, value in enumerate(row):
                if value is None:
                    continue
                if col in amounts:
                    sh.write_number(count, col, value / 100, self.money)
                elif col in dates and value:
                    sh.write_datetime(
                        count, col, dt.date.fromisoformat(local_day(value)), self.date
                    )
                elif isinstance(value, str):
                    # write_string always creates a literal, even for =, @, + or - prefixes.
                    sh.write_string(
                        count,
                        col,
                        value,
                        self.stages.get(value) if col in stages else None,
                    )
                else:
                    sh.write(count, col, value)
                widths[col] = min(63, max(widths[col], len(str(value)) + 2))
        sh.autofilter(0, 0, max(1, count), len(headers) - 1)
        for col, width in enumerate(widths):
            sh.set_column(col, col, width)
        return sh

    def finish(self):
        self.book.close()
        return self.stream.getvalue()


def _scope(state):
    return [
        ("Scenario", "Reviewer simulation" if state.get("demo") else "Live plan"),
        ("Authorized role", state["role"]),
        ("Exporter", state["user"]),
        ("Scenario date", state["clock"]),
        ("Exported UTC", dt.datetime.now(dt.timezone.utc).isoformat()),
        ("Access", "Downloaded copies remain accessible after permissions change."),
    ]


def _fields(role):
    keys = [
        "id",
        "version",
        "brand",
        "sector",
        "slot",
        "campaign",
        "stage",
        "amount",
        "due",
        "owner",
    ]
    if role in ("head", "owner"):
        keys += ["source", "signer", "next_action", "risk_reason", "consent", "notes"]
    if role == "head":
        keys.append("contact")
    return keys


def _filter(deals, criteria):
    query = str(criteria.get("q") or criteria.get("search") or "").lower().strip()
    selected = []
    for d in deals:
        if d.get("archived"):
            continue
        if query and not any(
            query in str(d.get(k, "")).lower()
            for k in ("brand", "sector", "stage", "owner", "id")
        ):
            continue
        if all(
            not criteria.get(k) or str(d.get(k, "")) == str(criteria[k])
            for k in ("stage", "owner", "sector", "slot", "campaign")
        ):
            selected.append(d)
    sort = criteria.get("sort")
    if sort in LABELS:
        selected.sort(
            key=lambda d: d.get(sort) or (0 if sort in ("amount", "version") else ""),
            reverse=criteria.get("direction") == "desc",
        )
    return selected


def _leads(writer, kind, state, criteria):
    role = state["role"]
    if kind == "leads" and role == "volunteer":
        writer.table(
            "Assigned tasks",
            ["Task ID", "Task", "Due", "Status"],
            [(t["id"], t["title"], t["due"], t["status"]) for t in state["tasks"]],
            dates={2},
        )
        writer.table("Export scope", ["Field", "Value"], _scope(state))
        return
    if role not in ("owner", "head") and not (role == "finance" and kind == "leads"):
        raise Problem("Permission required", 403)
    keys = _fields(role)
    rows = _filter(state["deals"], criteria)
    sheet = writer.table(
        "Opportunities",
        [LABELS[k] for k in keys],
        ([d.get(k) for k in keys] for d in rows),
        amounts={keys.index("amount")},
        dates={keys.index("due")},
        stages={keys.index("stage")},
    )
    if kind == "template":
        stage_col = keys.index("stage")
        sheet.data_validation(
            1, stage_col, 1000, stage_col, {"validate": "list", "source": list(STAGES)}
        )
        instructions = [
            (
                "Existing opportunity",
                "Keep Opportunity ID and Version. Changes require the current version.",
            ),
            (
                "Create opportunity",
                "Leave Opportunity ID and Version empty. Supply brand, inventory slot ID and campaign ID.",
            ),
            (
                "Consent",
                "Enter TRUE or FALSE. An empty consent cell inherits the current preference.",
            ),
            (
                "Price",
                "Enter rupees with up to two decimal places. Signing and receipts use separate workflows.",
            ),
            ("Blank cells", "Blank optional fields preserve their current values."),
        ]
        writer.table("Instructions", ["Field", "Editing guidance"], instructions)
        writer.table(
            "Inventory",
            ["Inventory slot ID", "Package", "Scope"],
            [(s["id"], s["package"], s["scope"]) for s in state["slots"]],
        )
        writer.table(
            "Campaigns",
            ["Campaign ID", "Name"],
            [(c["id"], c["name"]) for c in state["campaigns"]],
        )
    writer.table("Status legend", ["Stage"], [(k,) for k in COLORS], stages={0})
    writer.table(
        "Export scope",
        ["Field", "Value"],
        _scope(state)
        + [
            (k, str(v))
            for k, v in criteria.items()
            if k in ("stage", "sector", "campaign", "owner", "slot", "q", "search")
        ],
    )


def _budget(w, state):
    if state["role"] != "finance":
        raise Problem("Finance permission required", 403)
    metrics = state["metrics"]
    summary = w.table("Summary", ["Measure", "INR"], [])
    deals = state["deals"]
    w.table(
        "Commercial Deals",
        ["Opportunity ID", "Brand", "Stage", "Agreed INR", "Campaign ID"],
        [(d["id"], d["brand"], d["stage"], d["amount"], d["campaign"]) for d in deals],
        amounts={3},
        stages={2},
    )
    ledger = []
    for i in state["instalments"]:
        ledger.append(
            (
                "Instalment",
                i["id"],
                i["deal_id"],
                i["id"],
                i["expected"],
                i["amount"],
                i["paid"],
                i["balance"],
                0,
                i["forecast_balance"],
                0,
                i["risk"],
            )
        )
    for r in state["receipts"]:
        actual = r["amount"] if pre_open(r["date"], instant(state["opening_at"])) else 0
        ledger.append(
            (
                "Refund" if r["amount"] < 0 else "Receipt",
                r["id"],
                r["deal_id"],
                r["instalment_id"],
                r["date"],
                r["amount"],
                None,
                None,
                actual,
                0,
                actual if r["restricted"] else 0,
                None,
            )
        )
    for r in state["intake"]:
        actual = r["amount"] if pre_open(r["date"], instant(state["opening_at"])) else 0
        ledger.append(
            (
                "Pending allocation",
                r["id"],
                r["deal_id"],
                None,
                r["date"],
                r["amount"],
                None,
                None,
                actual,
                0,
                0,
                "Pending allocation",
                actual,
            )
        )
    w.table(
        "Instalments & Receipts",
        [
            "Record type",
            "Record ID",
            "Opportunity ID",
            "Instalment ID",
            "Date",
            "Amount INR",
            "Applied INR",
            "Outstanding INR",
            "Pre-event receipt INR",
            "Collectible pre-event INR",
            "Restricted receipt INR",
            "Status",
            "Pending allocation INR",
        ],
        ledger,
        amounts={5, 6, 7, 8, 9, 10, 12},
        dates={4},
    )
    expenses = state["expenses"]
    w.table(
        "Expenses",
        [
            "Expense ID",
            "Description",
            "Campaign ID",
            "Status",
            "Amount INR",
            "Paid INR",
            "Remaining commitment INR",
        ],
        [
            (
                e["id"],
                e["title"],
                e["campaign"],
                e["status"],
                e["amount"],
                e["amount"] if e["status"] == "paid" else 0,
                e["amount"] if e["status"] == "committed" else 0,
            )
            for e in expenses
        ],
        amounts={4, 5, 6},
    )
    w.table(
        "Prize Restrictions",
        [
            "Instalment ID",
            "Opportunity ID",
            "Restricted due INR",
            "Applied INR",
            "Remaining INR",
        ],
        [
            (i["id"], i["deal_id"], i["amount"], i["paid"], i["balance"])
            for i in state["instalments"]
            if i["restricted"]
        ],
        amounts={2, 3, 4},
    )
    for name, category in (("CSR Projects", "CSR"), ("Direct Grants", "Direct grant")):
        w.table(
            name,
            [
                "Project ID",
                "Project",
                "Status",
                "Proposed amount INR",
                "Organizer receipts INR",
            ],
            [
                (p["id"], p["name"], p["status"], p["amount"], p["received"])
                for p in state["projects"]
                if p["category"] == category
            ],
            amounts={3, 4},
        )
    campaigns = state["campaigns"]
    assumptions = w.table(
        "Assumptions",
        ["Field", "Value", "Original budget INR", "Revised budget INR"],
        [
            *_scope(state),
            ("Opening cutoff", state["opening_at"]),
            (
                "Base cash target",
                "Set target" if metrics["goal"] is None else metrics["goal"] / 100,
            ),
            (
                "Stretch cash target",
                "Set target"
                if metrics["stretch"] is None
                else metrics["stretch"] / 100,
            ),
            *(
                (c["id"], c["name"], c.get("original_budget", c["budget"]), c["budget"])
                for c in campaigns
            ),
        ],
        amounts={2, 3},
    )

    def sumcol(sheet, col, rows):
        return f"SUM('{sheet}'!{col}2:{col}{max(2, len(rows) + 1)})"

    def ledger_total(col):
        return sumcol("Instalments & Receipts", col, ledger)

    revised = sum(c["budget"] for c in campaigns)
    entries = [
        (
            "Actual pre-event commercial cash",
            "=" + ledger_total("I"),
            metrics["actual"],
        ),
        ("Signed outstanding", "=" + ledger_total("H"), metrics["outstanding"]),
        ("Signed pre-event forecast", "=B2+" + ledger_total("J"), metrics["forecast"]),
        ("Restricted cash received", "=" + ledger_total("K"), metrics["restricted"]),
        ("Paid expenses", "=" + sumcol("Expenses", "F", expenses), metrics["paid"]),
        (
            "Outstanding commitments",
            "=" + sumcol("Expenses", "G", expenses),
            metrics["committed"],
        ),
        (
            "Available unrestricted cash",
            "=B2-B5-B6-B7-" + ledger_total("M"),
            metrics["unrestricted"],
        ),
        (
            "Revised campaign budget",
            "=SUM(Assumptions!D2:D" + str(assumptions.dim_rowmax + 1) + ")",
            revised,
        ),
        (
            "Remaining campaign budget",
            "=B9-B6-B7",
            revised - metrics["paid"] - metrics["committed"],
        ),
    ]
    for row, (label, formula, cached) in enumerate(entries, 1):
        summary.write_string(row, 0, label)
        summary.write_formula(row, 1, formula, w.money, cached / 100)
    summary.set_column(0, 0, 39)
    summary.set_column(1, 1, 23)
    summary.autofilter(0, 0, len(entries), 1)


def export_xlsx(kind, state, filters=None):
    writer = Writer()
    if kind == "budget":
        _budget(writer, state)
    elif kind in ("leads", "template"):
        _leads(writer, kind, state, filters or {})
    else:
        raise Problem("Unknown export")
    return writer.finish()


def error_xlsx(errors):
    w = Writer()
    w.table(
        "Import errors",
        ["Source row", "Field", "Issue"],
        [(e["row"], e.get("field", ""), e["error"]) for e in errors],
    )
    return w.finish()


def _validated_entries(data):
    if not isinstance(data, bytes) or len(data) > 2_000_000:
        raise Problem("Choose an XLSX file up to 2 MB")
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 160 or sum(e.file_size for e in entries) > 12_000_000:
                raise Problem("Workbook exceeds the import limit")
            for item in entries:
                name = item.filename.lower()
                if name.endswith((".bin", ".vml")) or "/externallinks/" in name:
                    raise Problem(
                        "Use an XLSX without macros, controls or external links"
                    )
                if name.endswith((".xml", ".rels")):
                    raw = archive.read(item)
                    if b"<!DOCTYPE" in raw.replace(b"\x00", b"").upper():
                        raise Problem("Invalid XML in workbook")
        return openpyxl.load_workbook(
            BytesIO(data), read_only=True, data_only=False, keep_links=False
        )
    except (
        ValueError,
        KeyError,
        OSError,
        ET.ParseError,
        BadZipFile,
        TypeError,
        IndexError,
        RuntimeError,
    ) as exc:
        raise Problem("Cannot read this XLSX workbook") from exc


def _input(key, value):
    if key in ("id", "slot", "campaign", "owner"):
        return str(value).strip()
    if key == "amount":
        try:
            val = Decimal(str(value)) * 100
        except InvalidOperation:
            raise ValueError("Enter a rupee amount") from None
        if (
            not val.is_finite()
            or val != val.to_integral_value()
            or not 0 <= val <= 10**14
        ):
            raise ValueError(
                "Use a nonnegative rupee amount with at most two decimal places"
            )
        return int(val)
    if key == "version":
        if isinstance(value, bool) or not str(value).isdigit() or int(value) < 1:
            raise ValueError("Use the current integer version")
        return int(value)
    if key == "consent":
        if str(value).lower() not in ("false", "true"):
            raise ValueError("Use TRUE or FALSE")
        return str(value).lower() == "true"
    if key == "due":
        if isinstance(value, dt.datetime):
            value = value.date()
        try:
            return dt.date.fromisoformat(str(value)).isoformat()
        except ValueError:
            raise ValueError("Enter a valid date") from None
    if not isinstance(value, str) or not value.strip() or len(value) > 3000:
        raise ValueError("Enter text of up to 3000 characters")
    return value.strip()


def preview_import(data, state):
    role = state["role"]
    if role not in ("head", "owner"):
        raise Problem("Permission required", 403)
    wb = _validated_entries(data)
    errors, rows = [], []
    by_id = {d["id"]: d for d in state["deals"]}
    slots = {s["id"] for s in state["slots"]}
    campaigns = {c["id"] for c in state["campaigns"]}
    labels = {LABELS[k]: k for k in _fields(role)}
    seen = set()
    try:
        if "Opportunities" not in wb.sheetnames:
            raise Problem("Choose a workbook with the Opportunities template sheet")
        sheet = wb["Opportunities"]
        if (sheet.max_row or 0) > 1001 or (sheet.max_column or 0) > len(labels):
            raise Problem("Use up to 1000 rows and only authorized template columns")
        sheet.reset_dimensions()
        iterator = sheet.iter_rows()
        headers = [c.value for c in next(iterator, ())]
        if (
            not headers
            or len(set(headers)) != len(headers)
            or not set(headers) <= set(labels)
        ):
            raise Problem("Use only unique authorized template headers")
        if not {
            "Opportunity ID",
            "Version",
            "Brand",
            "Inventory slot ID",
            "Campaign ID",
        } <= set(headers):
            raise Problem("Required template headers are missing")
        for row, cells in enumerate(iterator, 2):
            if row > 1001:
                raise Problem("Use up to 1000 opportunity rows")
            if not any(c.value is not None for c in cells):
                continue
            payload = {}
            field = ""
            try:
                if len(cells) > len(headers):
                    raise ValueError("Unexpected data beyond the template columns")
                for cell, header in zip(cells, headers):
                    field = header
                    if cell.data_type in ("f", "e"):
                        raise ValueError("Use a literal value")
                    if cell.value is not None:
                        payload[labels[header]] = _input(labels[header], cell.value)
                field = "Opportunity ID"
                key = payload.get("id")
                previous = by_id.get(key, {})
                if key:
                    if not previous:
                        raise ValueError("Record unavailable")
                    if key in seen:
                        raise ValueError("Duplicate opportunity ID")
                    seen.add(key)
                    field = "Version"
                    if payload.get("version") != previous["version"]:
                        raise ValueError("Record changed. Download a fresh template")
                elif "version" in payload:
                    raise ValueError("New records require a blank version")
                merged = {**previous, **payload}
                for fld, values in (
                    ("slot", slots),
                    ("campaign", campaigns),
                    ("stage", STAGES),
                ):
                    field = LABELS[fld]
                    if merged.get(fld, "new" if fld == "stage" else None) not in values:
                        raise ValueError("Select an available value")
                field = "Brand"
                if not merged.get("brand"):
                    raise ValueError("Brand is required")
                field = "Owner"
                if (
                    role == "owner"
                    and "owner" in payload
                    and not (
                        payload["owner"] == state["user"]
                        or state.get("demo")
                        and payload["owner"] == "owner"
                    )
                ):
                    raise ValueError("Reassignment requires the sponsorship head")
                field = "Stage"
                if previous.get("stage") == "signed" and any(
                    previous[k] != merged[k] for k in ("amount", "stage", "slot")
                ):
                    raise ValueError("Signed terms require an amendment")
                if (
                    merged.get("stage") == "signed"
                    and previous.get("stage") != "signed"
                ):
                    raise ValueError("Record verified execution to sign")
                changes = {
                    k: v
                    for k, v in payload.items()
                    if k not in ("id", "version") and v != previous.get(k)
                }
                if not key or changes:
                    rows.append(
                        dict(
                            action="deal_edit",
                            id=key,
                            version=previous["version"],
                            **changes,
                        )
                        if key
                        else dict(action="deal_create", **changes)
                    )
            except ValueError as exc:
                errors.append(dict(row=row, field=field, error=str(exc)))
    finally:
        wb.close()
    return {"rows": rows, "errors": errors}
