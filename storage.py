"""Workspace persistence. All application record queries require the current workspace."""

import datetime as dt
import hashlib
import json
import os
import secrets
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("APP_DB", ROOT / "var" / "operations.sqlite3"))
ROLES = ("admin", "head", "owner", "finance", "legal", "volunteer", "guest")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
OPEN = "2026-12-04"
NAME = "Entrepreneurial Extravangza"


class Problem(Exception):
    def __init__(self, message, status=400, **extra):
        self.message, self.status, self.extra = message, status, extra
        super().__init__(message)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def uid():
    return secrets.token_hex(12)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(value, salt=None):
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + "."
        + hashlib.scrypt(value.encode(), salt=salt.encode(), n=2**14, r=8, p=1).hex()
    )


class Connection(sqlite3.Connection):
    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def connect():
    DB.parent.mkdir(exist_ok=True, parents=True)
    c = sqlite3.connect(DB, timeout=15, factory=Connection)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


def migrate(c):
    c.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS spaces(id TEXT PRIMARY KEY, demo INTEGER NOT NULL, clock TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS members(id TEXT PRIMARY KEY, space TEXT NOT NULL REFERENCES spaces, username TEXT UNIQUE NOT NULL, password TEXT, role TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, member TEXT REFERENCES members, csrf TEXT NOT NULL, expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS records(space TEXT REFERENCES spaces, kind TEXT, id TEXT, version INTEGER NOT NULL, data TEXT NOT NULL CHECK(json_valid(data)), PRIMARY KEY(space,kind,id));
    CREATE INDEX IF NOT EXISTS records_deal ON records(space,kind,json_extract(data,'$.deal_id'));
    CREATE INDEX IF NOT EXISTS records_time ON records(space,kind,json_extract(data,'$.date'));
    CREATE TABLE IF NOT EXISTS operations(space TEXT, actor TEXT, op TEXT, signature TEXT, result TEXT, PRIMARY KEY(space,actor,op));
    CREATE TABLE IF NOT EXISTS audit(sequence INTEGER PRIMARY KEY, space TEXT, actor TEXT, action TEXT, entity TEXT, before_hash TEXT, after_hash TEXT, occurred TEXT);
    CREATE TABLE IF NOT EXISTS files(space TEXT, doc TEXT, fmt TEXT, bytes BLOB NOT NULL, PRIMARY KEY(space,doc,fmt));
    CREATE TABLE IF NOT EXISTS shares(token TEXT PRIMARY KEY, space TEXT, doc TEXT, actor TEXT, expires INTEGER, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS previews(token TEXT PRIMARY KEY, space TEXT, actor TEXT, role TEXT, payload TEXT, version INTEGER, expires INTEGER, task TEXT);
    CREATE TABLE IF NOT EXISTS attempts(ip TEXT PRIMARY KEY, count INTEGER, since INTEGER);
    CREATE VIEW IF NOT EXISTS authorized_deals AS
      SELECT r.space,r.id,r.version,r.data FROM records r
      JOIN members m ON m.space=r.space AND m.id=request_actor() AND m.active=1
      JOIN spaces w ON w.id=m.space
      WHERE r.kind='deals' AND r.space=request_space() AND (
        m.role='head'
        OR (m.role='finance' AND (json_extract(r.data,'$.stage')='signed' OR json_extract(r.data,'$.cancelled')=1))
        OR (m.role='owner' AND (json_extract(r.data,'$.owner')=m.username OR (w.demo=1 AND json_extract(r.data,'$.owner')='owner')))
      );
    CREATE UNIQUE INDEX IF NOT EXISTS unique_org_name ON records(space,lower(json_extract(data,'$.name'))) WHERE kind='organizations';
    CREATE UNIQUE INDEX IF NOT EXISTS unique_activity_provider ON records(space,json_extract(data,'$.provider_id')) WHERE kind='activities' AND json_extract(data,'$.provider_id') IS NOT NULL;
    CREATE TRIGGER IF NOT EXISTS prevent_receipt_update BEFORE UPDATE ON records WHEN OLD.kind='receipts'
    BEGIN SELECT RAISE(ABORT,'Receipt corrections require a reversal'); END;
    CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT,'Audit events are append only'); END;
    PRAGMA user_version=2;
    """)


class Store:
    def __init__(self, c, space, actor="worker"):
        self.c, self.space, self.actor = c, space, actor
        c.create_function("request_actor", 0, lambda: actor)
        c.create_function("request_space", 0, lambda: space)

    def rows(self, kind):
        return [
            dict(json.loads(r["data"]), id=r["id"], version=r["version"])
            for r in self.c.execute(
                "SELECT * FROM records WHERE space=? AND kind=? ORDER BY rowid",
                (self.space, kind),
            )
        ]

    def get(self, kind, key):
        r = self.c.execute(
            "SELECT * FROM records WHERE space=? AND kind=? AND id=?",
            (self.space, kind, key),
        ).fetchone()
        if not r:
            raise Problem("Record unavailable", 404)
        return dict(json.loads(r["data"]), id=r["id"], version=r["version"])

    def save(self, kind, data, key=None, version=None):
        value = {k: v for k, v in data.items() if k not in ("id", "version")}
        if kind == "deals":
            from directory import attach

            attach(self, value)
        raw = json.dumps(value, sort_keys=True, ensure_ascii=False)
        before = ""
        if version is None:
            key = key or uid()
            self.c.execute(
                "INSERT INTO records VALUES(?,?,?,1,?)", (self.space, kind, key, raw)
            )
        else:
            old = self.get(kind, key)
            before = digest(json.dumps(old, sort_keys=True))
            updated = self.c.execute(
                "UPDATE records SET version=version+1,data=? WHERE space=? AND kind=? AND id=? AND version=?",
                (raw, self.space, kind, key, version),
            )
            if not updated.rowcount:
                raise Problem(
                    "Record changed. Refresh before saving.",
                    409,
                    current_version=old["version"],
                )
        self.log(kind, key, before, digest(raw))
        return self.get(kind, key)

    def log(self, action, key, before="", after=""):
        self.c.execute(
            "INSERT INTO audit(space,actor,action,entity,before_hash,after_hash,occurred) VALUES(?,?,?,?,?,?,?)",
            (self.space, self.actor, action, key, before, after, now()),
        )

    def update(self, kind, row, changes):
        return self.save(kind, dict(row, **changes), row["id"], row["version"])


CAMPAIGNS = [
    (
        "Headline introductions",
        10000,
        "12 introductions in ten working days; five budget-holder meetings and two priced proposals. Reassign unsigned major rights at D−14.",
    ),
    (
        "Prepaid packages",
        5000,
        "Ten offers in ten working days. Two paid bookings expand outreach; one adds five prospects; zero requires buyer diagnosis. Close at D−7.",
    ),
    (
        "Procurement",
        2000,
        "Four of the first five interested buyers need a finance owner and dated payment route. Request an advance when outside cutoff.",
    ),
    (
        "Founder sessions",
        8000,
        "Eight tailored offers and three budget conversations. Activate an alternate buyer at D−28 without a priced offer.",
    ),
    (
        "Hosted challenge",
        5000,
        "Check budget, fee and landing-page owner at D−35. Stop build spend at D−28 without written commitment and launch date.",
    ),
]
MILESTONES = list(
    zip(
        [
            "2026-10-09",
            "2026-10-30",
            "2026-11-06",
            "2026-11-13",
            "2026-11-20",
            "2026-11-27",
            "2026-11-30",
            "2026-12-03",
            "2026-12-04",
            "2026-12-06",
        ],
        [
            "Open inventory and introductions",
            "Verify challenge readiness",
            "Challenge go/no-go and backup buyers",
            "Major signatures and finance onboarding",
            "Major signature cutoff",
            "Small-package and printing lock",
            "Final-week rescue board",
            "Pre-event reconciliation",
            "Festival opening",
            "Delivery close and sponsor reporting",
        ],
    )
)


def seed(s, demo):
    from documents import SLOTS

    for slot in SLOTS:
        s.save("slots", dict(slot, award="", hold_until=""), slot["id"])
    for i, (name, budget, rule) in enumerate(CAMPAIGNS, 1):
        s.save(
            "campaigns",
            dict(name=name, budget=budget * 100, rule=rule, decision="", owner="head"),
            str(i),
        )
    for i, (name, category, amount) in enumerate(
        [
            ("Women-founder expo access", "CSR", 600000),
            ("Cleanliness pilot", "CSR", 600000),
            ("Startup grant A", "Direct grant", 200000),
            ("Startup grant B", "Direct grant", 200000),
        ]
    ):
        s.save(
            "projects",
            dict(
                name=name,
                category=category,
                amount=amount * 100,
                status="Proposed",
                received=0,
            ),
            str(i + 1),
        )
    if not demo:
        return
    slot = next(
        x
        for x in s.rows("slots")
        if x["package"].lower().startswith("pitch competition")
    )
    d = s.save(
        "deals",
        dict(
            brand="Juniper Foundry",
            sector="Venture services",
            owner="owner",
            contact="Asha · partnerships@example.invalid",
            slot=slot["id"],
            stage="signed",
            amount=80000000,
            campaign="5",
            notes="",
            next_action="Confirm the winner purse transfer",
            due="2026-12-11",
            signer="Designated signatory",
            source="Simulation",
            consent=True,
        ),
        "pitch",
    )
    s.update("slots", slot, {"award": d["id"]})
    for key, date, restricted in [
        ("fee", "2026-11-20", False),
        ("purse", "2026-12-11", True),
    ]:
        s.save(
            "instalments",
            dict(
                deal_id="pitch",
                amount=40000000,
                expected=date,
                restricted=restricted,
                collectible=True,
            ),
            key,
        )
    s.save(
        "receipts",
        dict(
            deal_id="pitch",
            instalment_id="fee",
            amount=40000000,
            date="2026-11-20",
            reason="Simulated event fee",
            restricted=False,
        ),
    )
    for i, (brand, package, stage, campaign) in enumerate(
        [
            ("Canopy Current", "Banking", "proposal sent", "1"),
            ("Lumen Workshop", "Workshop", "interested", "4"),
            ("Indigo Fieldworks", "Pitch track", "awaiting reply", "2"),
        ]
    ):
        slot = next(
            (
                x
                for x in s.rows("slots")
                if x["package"].lower().startswith(package.lower())
            ),
            s.rows("slots")[0],
        )
        s.save(
            "deals",
            dict(
                brand=brand,
                sector="Enterprise services",
                owner="owner" if i == 0 else "team",
                contact=brand.split()[0].lower() + "@example.invalid",
                slot=slot["id"],
                stage=stage,
                amount=slot["price_paise"],
                campaign=campaign,
                notes="",
                next_action="Confirm buyer availability",
                due="2026-11-30",
                signer="",
                source="Simulation",
                consent=True,
            ),
        )
    s.save(
        "tasks",
        dict(
            deal_id="pitch",
            title="Verify stage artwork",
            owner="volunteer",
            due="2026-12-01",
            status="assigned",
            reason="",
        ),
    )
