import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import manage
import storage
from storage import Store, uid


class ApplicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.original = storage.DB
        storage.DB = Path(cls.temp.name) / "state.sqlite3"
        manage.init()

    @classmethod
    def tearDownClass(cls):
        storage.DB = cls.original
        cls.temp.cleanup()

    def setUp(self):
        self.cookie = self.csrf = ""
        self.http("/api/demo", {})
        self.state = self.http("/api/state")[1]
        self.csrf = self.state["csrf"]

    def http(self, path, data=None, code=200, **extra):
        plain, _, query = path.partition("?")
        raw = json.dumps(data or {}).encode()
        env = dict(
            PATH_INFO=plain,
            QUERY_STRING=query,
            REQUEST_METHOD="POST" if data is not None else "GET",
            CONTENT_TYPE="application/json",
            CONTENT_LENGTH=str(len(raw)),
            HTTP_COOKIE=self.cookie,
            HTTP_X_CSRF_TOKEN=self.csrf,
            REMOTE_ADDR=getattr(self, "_testMethodName", "test"),
        )
        env.update(extra)
        env["wsgi.input"] = io.BytesIO(raw)
        result = {}

        def start(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers))

        body = b"".join(app.application(env, start))
        if result["headers"]["Content-Type"].startswith("application/json"):
            body = json.loads(body)
        self.assertEqual(result["status"], code, str(body)[:300])
        cookie = result["headers"].get("Set-Cookie")
        if cookie:
            self.cookie = cookie.split(";")[0]
        return result, body

    def action(self, action, code=200, **fields):
        return self.http("/api/action", dict(op=uid(), action=action, **fields), code)[
            1
        ]

    def state_now(self):
        return self.http("/api/state")[1]

    def test_cash_acceptance_and_retries(self):
        self.action("role", role="finance")

        def cash():
            m = self.state_now()["metrics"]
            return tuple(m[k] for k in ("actual", "outstanding", "forecast"))

        self.assertEqual(cash(), (40000000, 40000000, 40000000))
        self.action("due", id="purse", version=1, expected="2026-12-01")
        self.assertEqual(cash(), (40000000, 40000000, 80000000))
        self.action("due", 409, id="purse", version=1, expected="2026-11-30")
        self.action("clock", date="2026-12-01")
        mutation = dict(
            action="receipt",
            op=uid(),
            id="purse",
            version=2,
            date="2026-12-01",
            amount=40000000,
        )
        self.http("/api/action", mutation)
        self.http("/api/action", mutation)
        self.assertEqual(cash(), (80000000, 0, 80000000))
        row = next(
            r for r in self.state_now()["receipts"] if r["instalment_id"] == "purse"
        )
        self.action(
            "refund",
            id=row["id"],
            version=row["version"],
            amount=10000000,
            date="2026-12-01",
            reason="Partial correction",
        )
        self.assertEqual(cash(), (70000000, 10000000, 80000000))
        self.action(
            "refund",
            400,
            id=row["id"],
            version=row["version"],
            amount=40000000,
            date="2026-12-01",
            reason="Invalid excess",
        )
        self.action("reset")
        self.action("role", role="finance")
        self.action("clock", date="2026-12-12")
        self.action(
            "receipt", id="purse", version=1, date="2026-12-11", amount=40000000
        )
        self.assertEqual(cash(), (40000000, 0, 40000000))
        self.action("project", id="3", version=1, status="Disbursed", received=20000000)
        self.assertEqual(cash(), (40000000, 0, 40000000))

    def test_scope_csrf_and_membership(self):
        self.action("role", role="volunteer")
        s = self.state_now()
        self.assertEqual((s["deals"], s["metrics"], len(s["tasks"])), ([], {}, 1))
        self.action("due", 403, id="purse", version=1, expected="2026-12-01")
        self.http("/api/download?kind=budget", code=403)
        self.http("/api/history", code=403)
        self.http(
            "/api/action", dict(action="reset", op=uid()), 403, HTTP_X_CSRF_TOKEN=""
        )
        self.http(
            "/api/action",
            dict(action="reset", op=uid()),
            403,
            HTTP_ORIGIN="https://foreign.invalid",
        )
        self.action("role", role="owner")
        self.assertEqual(len(self.state_now()["deals"]), 2)
        foreign = next(d for d in self.state["deals"] if d["owner"] == "team")
        self.action(
            "deal_edit",
            404,
            id=foreign["id"],
            version=foreign["version"],
            brand="private",
        )
        with storage.connect() as c:
            c.execute("UPDATE members SET active=0 WHERE username=?", (s["user"],))
        self.http("/api/state", code=401)

    def test_tenant_boundaries(self):
        original = self.cookie
        d = self.state["deals"][1]
        self.cookie = ""
        self.http("/api/demo", {})
        self.csrf = self.state_now()["csrf"]
        self.action("deal_edit", 404, id=d["id"], version=d["version"], brand="foreign")
        self.action("reset")
        self.cookie = original
        self.assertTrue(any(v["id"] == d["id"] for v in self.state_now()["deals"]))

    def test_calendar_and_inbox(self):
        d = self.state["deals"][1]
        for date in ("2026-11-06", "2026-11-09"):
            self.action(
                "calendar",
                owner=d["contact"],
                date=date,
                source="Synthetic company closure",
            )
        self.action(
            "activity",
            deal_id=d["id"],
            outcome="out of office",
            channel="email",
            date="2026-11-04",
            return_date="2026-11-06",
            excerpt="Returns after closure",
        )
        t = self.state_now()["tasks"][-1]
        self.assertEqual((t["original_due"], t["due"]), ("2026-11-06", "2026-11-10"))
        payload = dict(
            deal_id=d["id"],
            outcome="positive",
            channel="email",
            date="2026-11-05",
            excerpt="Schedule a call",
            provider_id="test-event",
        )
        self.action("activity", **payload)
        self.action("activity", **payload)
        st = self.state_now()
        self.assertEqual(st["tasks"][-2]["status"], "cancelled")
        self.assertEqual(len(st["activities"]), 2)
        self.action(
            "activity",
            deal_id=d["id"],
            channel="email",
            outcome="opt-out",
            excerpt="Unsubscribe",
        )
        self.action(
            "activity",
            400,
            deal_id=d["id"],
            channel="email",
            outcome="outgoing",
            excerpt="Follow-up",
        )
        for day in ("2026-12-02", "2026-12-03", "2026-12-04"):
            self.action("calendar", owner="finance", date=day, source="Closure")
        self.action("clock", date="2026-12-02")
        self.action("role", role="finance")
        self.action("due", id="purse", version=1, expected="2026-12-03")
        risk = self.state_now()["alerts"][0]
        self.assertEqual(
            (risk["reason"], risk["available"]), ("Calendar conflict", "2026-12-07")
        )

    def test_document_review_share_and_execution(self):
        d = self.state["deals"][1]
        fields = {
            k: "Reviewed fixture"
            for k in (
                "organizer_name",
                "organizer_address",
                "organizer_signatory",
                "sponsor_name",
                "sponsor_address",
                "sponsor_signatory",
                "scope",
                "deliverables",
                "tax_treatment",
                "milestones",
                "cancellation_terms",
                "permitted_marks",
                "reporting",
                "audience",
                "objective",
            )
        }

        def create(kind):
            return self.action("document", deal_id=d["id"], kind=kind, fields=fields)[
                "id"
            ]

        def approve(key):
            doc = next(v for v in self.state_now()["documents"] if v["id"] == key)
            self.action("approve", id=key, version=doc["version"])

        deck = create("deck")
        approve(deck)
        row = self.state_now()["documents"][0]
        url = self.action("share", id=deck, version=row["version"])["url"]
        self.assertTrue(self.http(url)[1].startswith(b"%PDF"))
        self.action("revoke", id=deck, version=row["version"])
        self.http(url, code=404)
        a = create("agreement")
        approve(a)
        self.action("role", role="finance")
        approve(a)
        self.action("role", role="legal")
        approve(a)
        self.action("role", role="head")
        approve(a)
        self.action("role", role="legal")
        _, pdf = self.http("/api/download?kind=doc&id=" + a + "&fmt=pdf")
        doc = self.state_now()["documents"][-1]
        self.action(
            "execute", id=a, version=doc["version"], file=base64.b64encode(pdf).decode()
        )
        self.action("role", role="finance")
        self.assertTrue(
            any(i["deal_id"] == d["id"] for i in self.state_now()["instalments"])
        )
        self.assertEqual(self.state_now()["metrics"]["actual"], 40000000)

    def test_exports_import_and_formula_protection(self):
        import openpyxl

        d = self.state["deals"][1]
        self.action("deal_edit", **dict(id=d["id"], version=1, notes="=untrusted"))
        _, template = self.http("/api/download?kind=template")
        book = openpyxl.load_workbook(io.BytesIO(template))
        sheet = book["Opportunities"]
        headers = {c.value: c.column for c in sheet[1]}
        row = next(
            i
            for i in range(2, sheet.max_row + 1)
            if sheet.cell(i, headers["Opportunity ID"]).value == d["id"]
        )
        self.assertEqual(sheet.cell(row, headers["Notes"]).data_type, "s")
        sheet.cell(row, headers["Notes"]).value = "Reviewed"
        stream = io.BytesIO()
        book.save(stream)
        book.close()
        preview = self.action(
            "import_preview", file=base64.b64encode(stream.getvalue()).decode()
        )
        self.assertEqual((len(preview["rows"]), preview["errors"]), (1, []))
        self.action("import_commit", id=preview["id"])
        self.action("import_commit", 409, id=preview["id"])
        self.assertEqual(
            next(i for i in self.state_now()["deals"] if i["id"] == d["id"])["notes"],
            "Reviewed",
        )
        self.action("role", role="finance")
        _, data = self.http("/api/download?kind=budget")
        w = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        self.assertEqual(len(w.sheetnames), 8)
        self.assertEqual(w["Summary"]["B2"].value, 400000)
        self.assertEqual(
            w["Summary"]["B4"].value, self.state_now()["metrics"]["forecast"] / 100
        )
        w.close()
        self.action("role", role="volunteer")
        _, data = self.http("/api/download?kind=leads")
        w = openpyxl.load_workbook(io.BytesIO(data))
        self.assertEqual(w.sheetnames, ["Assigned tasks", "Export scope"])
        w.close()

    def test_analyst_plans_requery_and_confirmation(self):
        with patch.dict("os.environ", {"MODEL_API_KEY": ""}):
            self.action("ask", 503, question="What is outstanding?")

        def ask(plan):
            with patch("analyst._provider", return_value=plan):
                return self.action("ask", question="Use authorized records")

        h = ask(
            dict(tool="historical_metrics", metric="qualification", date="2025-03-14")
        )
        self.assertIn("53 currently", h["answer"])
        self.assertTrue(h["evidence"])
        h = ask(dict(tool="historical_metrics", metric="qualification", day_offset=1))
        self.assertIn("55 currently", h["answer"])
        self.assertIn(
            "unknown",
            ask(dict(tool="historical_metrics", metric="cash_collected"))["answer"],
        )
        self.assertIn("Due after opening", ask(dict(tool="risk_queue"))["answer"])
        proposal = dict(tool="preview_task", selector="pitch", owner="finance")
        token = ask(proposal)["preview"]["token"]
        self.action("confirm", token=token, cancel=True)
        self.action("confirm", 404, token=token)
        token = ask(proposal)["preview"]["token"]
        a = self.action("confirm", token=token)
        b = self.action("confirm", token=token)
        self.assertEqual(a["task_id"], b["task_id"])
        expired = ask(proposal)["preview"]["token"]
        with storage.connect() as c:
            r = c.execute(
                "SELECT * FROM previews WHERE token=?", (storage.digest(expired),)
            ).fetchone()
            import analyst

            key = expired.partition(".")[0]
            s = Store(c, r["space"], r["actor"])
            ctx = {**self.state, "actor": r["actor"], "space": s.space}
            earlier = 1
            replacement = (
                key
                + "."
                + analyst._signature(key, s, ctx, r["payload"], r["version"], earlier)
            )
            c.execute(
                "UPDATE previews SET token=?,expires=? WHERE token=?",
                (storage.digest(replacement), earlier, r["token"]),
            )
        self.action("confirm", 409, token=replacement)
        self.action("role", role="volunteer")
        with patch(
            "analyst._provider",
            return_value=dict(tool="deal_details", selector="pitch"),
        ):
            self.action("ask", 403, question="Private negotiation")

    def test_synthetic_mail_and_spend(self):
        d = self.state["deals"][1]
        self.action(
            "draft_message",
            deal_id=d["id"],
            address=d["contact"],
            subject="Review",
            body="Authorized follow-up",
        )
        for action in ("review_message", "approve_message", "send_message"):
            m = self.state_now()["messages"][0]
            self.action(action, id=m["id"], version=m["version"])
        self.assertEqual(
            self.state_now()["messages"][0]["status"], "simulated delivery"
        )
        self.assertEqual(self.state_now()["activities"][0]["direction"], "outgoing")
        self.action("role", role="finance")
        self.action(
            "expense", title="Printing", amount=30000, status="committed", campaign="1"
        )
        e = self.state_now()["expenses"][0]
        self.action(
            "expense",
            id=e["id"],
            version=e["version"],
            title=e["title"],
            amount=e["amount"],
            status="paid",
            campaign=e["campaign"],
        )
        m = self.state_now()["metrics"]
        self.assertEqual((m["paid"], m["committed"]), (30000, 0))

    def test_pending_allocation_cutoff_and_close(self):
        self.action("role", role="admin")
        self.action(
            "event_opening",
            opening="2026-12-04T10:00:00+05:30",
            reason="Approved opening",
        )
        self.action("role", role="finance")
        self.action("clock", date="2026-12-04")
        self.action("due", id="purse", version=1, expected="2026-12-04T09:00:00+05:30")
        self.action(
            "receive_pending",
            deal_id="pitch",
            amount=40000000,
            date="2026-12-04T09:30:00+05:30",
            reason="Bank credit awaiting allocation",
        )
        st = self.state_now()
        self.assertEqual(
            (
                st["metrics"]["actual"],
                st["metrics"]["pending"],
                st["metrics"]["unrestricted"],
            ),
            (80000000, 40000000, 40000000),
        )
        self.action("close_period", 400, through="2026-12-04", reason="Closing")
        r = st["intake"][0]
        self.action(
            "apply_pending",
            id=r["id"],
            version=1,
            lines=[dict(id="purse", version=2, amount=40000000)],
        )
        m = self.state_now()["metrics"]
        self.assertEqual(
            (m["actual"], m["pending"], m["restricted"], m["outstanding"]),
            (80000000, 0, 40000000, 0),
        )
        self.action(
            "close_period", through="2026-12-04", reason="Reconciliation complete"
        )
        r = self.state_now()["receipts"][-1]
        self.action(
            "refund",
            409,
            id=r["id"],
            version=1,
            date="2026-12-04",
            amount=100,
            reason="Closed period",
        )
        self.action(
            "in_kind",
            409,
            brand="Synthetic",
            description="Projector",
            amount=100000,
            date="2026-12-01",
        )

    def test_contact_matching_and_reminder_catchup(self):
        d = self.state["deals"][1]
        self.action(
            "contact",
            deal_id=d["id"],
            name="Buyer",
            address="buyer@example.invalid",
            billing=True,
            permission=True,
            preferred="email",
        )
        self.action(
            "capture",
            provider_id="capture-1",
            date=self.state["clock"],
            address="buyer@example.invalid",
            outcome="positive",
            excerpt="Discuss scope",
        )
        st = self.state_now()
        self.assertEqual(st["activities"][-1]["deal_id"], d["id"])
        self.action(
            "capture",
            provider_id="capture-2",
            date=self.state["clock"],
            address="unknown@example.invalid",
            outcome="neutral",
            excerpt="Question",
        )
        row = self.state_now()["unmatched"][0]
        self.action("match", id=row["id"], version=1, deal_id=d["id"])
        self.action("recalculate")
        self.action("recalculate")
        st = self.state_now()
        self.assertEqual(st["unmatched"], [])
        self.assertEqual(
            len({a["rule_key"] for a in st["reminders"]}), len(st["reminders"])
        )
        a = st["reminders"][0]
        self.action(
            "alert_update",
            id=a["id"],
            version=a["version"],
            status="snoozed",
            reason="Owner reviewing",
            until="2026-12-01",
        )
        self.action("clock", date="2026-12-01")
        self.action("recalculate")
        self.assertEqual(
            next(r for r in self.state_now()["reminders"] if r["id"] == a["id"])[
                "status"
            ],
            "open",
        )

    def test_team_and_personal_sponsorship_registers(self):
        pw = uid()
        names = ["team-test-head", "team-test-asha", "team-test-dev"]
        with storage.connect() as c:
            for name, role in zip(names, ["head", "owner", "owner"]):
                c.execute("INSERT INTO members VALUES(?,?,?,?,?,1)",
                          (uid(), "live", name, storage.password_hash(pw), role))

        def login(name):
            self.http("/api/login", dict(username=name, password=pw))
            state = self.state_now()
            self.csrf = state["csrf"]
            return state

        def create(brand, state, **extra):
            return self.action("deal_create", brand=brand, slot=state["slots"][0]["id"],
                               campaign=state["campaigns"][0]["id"], **extra)

        head = login(names[0])
        create("Head portfolio", head)
        create("Assigned sponsor", head, owner=names[1])
        create("Invalid assignment", head, owner="unknown-person", code=400)
        dev = login(names[2])
        create("Secretary portfolio", dev)
        create("Forged assignment", dev, owner=names[1], code=403)
        self.assertEqual([d["brand"] for d in self.state_now()["deals"]], ["Secretary portfolio"])
        asha = login(names[1])
        self.assertEqual([d["brand"] for d in asha["deals"]], ["Assigned sponsor"])
        self.assertEqual([p["username"] for p in asha["sponsorship_team"]], [names[1]])
        team = login(names[0])
        self.assertEqual({d["owner"] for d in team["deals"]}, set(names))

    def test_live_login_role_control_and_revocation(self):
        pw = uid()
        with storage.connect() as c:
            c.execute(
                "INSERT INTO members VALUES(?,?,?,?,?,1)",
                (uid(), "live", "test-organizer", storage.password_hash(pw), "admin"),
            )
        self.http("/api/login", dict(username="test-organizer", password=pw))
        self.csrf = self.state_now()["csrf"]
        self.action("role", 403, role="finance")
        self.action("member", username="test-finance", password=pw, role="finance")
        admin_cookie, admin_csrf = self.cookie, self.csrf
        member = next(
            r for r in self.state_now()["members"] if r["username"] == "test-finance"
        )
        self.http("/api/login", dict(username="test-finance", password=pw))
        live_cookie = self.cookie
        st = self.state_now()
        self.assertFalse(st["demo"])
        self.assertEqual(st["deals"], [])
        self.cookie, self.csrf = admin_cookie, admin_csrf
        self.action("remove_member", id=member["id"])
        self.cookie = live_cookie
        self.http("/api/state", code=401)

    def test_competing_title_signatures_and_stale_approvals(self):
        from concurrent.futures import ThreadPoolExecutor
        from pypdf import PdfWriter

        signed = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=400, height=400)
        writer.write(signed)
        pdf = base64.b64encode(signed.getvalue()).decode()
        fields = {
            k: "Synthetic agreement term"
            for k in (
                "organizer_name",
                "organizer_address",
                "organizer_signatory",
                "sponsor_name",
                "sponsor_address",
                "sponsor_signatory",
                "scope",
                "deliverables",
                "tax_treatment",
                "milestones",
                "cancellation_terms",
                "permitted_marks",
                "reporting",
            )
        }
        ids = []
        for brand in ("Synthetic North", "Synthetic South"):
            d = self.action(
                "deal_create",
                brand=brand,
                slot="title-1",
                campaign="1",
                amount=190000000,
                owner="owner",
            )["id"]
            key = self.action("document", deal_id=d, kind="agreement", fields=fields)[
                "id"
            ]
            ids.append((d, key))
        d, key = ids[0]
        self.action("approve", id=key, version=1)
        self.action("deal_edit", id=d, version=1, amount=180000000)
        stale = next(r for r in self.state_now()["documents"] if r["id"] == key)
        self.assertEqual(stale["status"], "superseded")
        ids[0] = (
            d,
            self.action("document", deal_id=d, kind="agreement", fields=fields)["id"],
        )
        for role in ("head", "finance", "legal", "head"):
            self.action("role", role=role)
            for _, key in ids:
                r = next(v for v in self.state_now()["documents"] if v["id"] == key)
                self.action("approve", id=key, version=r["version"])
        self.action("role", role="legal")
        candidates = [r for r in self.state_now()["documents"] if r["status"] == "sent"]

        def execute(r):
            raw = json.dumps(
                dict(
                    action="execute",
                    op=uid(),
                    id=r["id"],
                    version=r["version"],
                    file=pdf,
                )
            ).encode()
            env = dict(
                PATH_INFO="/api/action",
                REQUEST_METHOD="POST",
                CONTENT_TYPE="application/json",
                CONTENT_LENGTH=str(len(raw)),
                HTTP_COOKIE=self.cookie,
                HTTP_X_CSRF_TOKEN=self.csrf,
            )
            env["wsgi.input"] = io.BytesIO(raw)
            code = []
            list(
                app.application(
                    env, lambda status, headers: code.append(int(status.split()[0]))
                )
            )
            return code[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(execute, candidates)), [200, 409])
        self.action("role", role="head")
        self.assertEqual(
            sum(
                d["stage"] == "signed"
                for d in self.state_now()["deals"]
                if d["slot"] == "title-1"
            ),
            1,
        )

    def test_task_budget_grant_and_retention(self):
        task = self.state["tasks"][0]
        self.action("role", role="finance")
        self.action(
            "task_budget_grant",
            id=task["id"],
            version=task["version"],
            budget=50000,
            until="2026-12-01",
        )
        self.action("role", role="volunteer")
        self.assertEqual(self.state_now()["tasks"][0]["task_budget"], 50000)
        self.action("clock", date="2026-12-02")
        self.assertNotIn("task_budget", self.state_now()["tasks"][0])
        self.action("role", role="head")
        self.action(
            "activity",
            deal_id="pitch",
            outcome="neutral",
            channel="call",
            excerpt="Private reviewed excerpt",
            date="2026-11-01",
        )
        self.action("role", role="admin")
        self.action("retention", days=7, reason="Organization retention schedule")
        self.action("recalculate")
        self.action("role", role="head")
        self.assertEqual(self.state_now()["activities"][-1]["excerpt"], "")

    def test_agreement_record_fill_and_ai_selection(self):
        request = {"deal_id":"pitch"}
        _,draft=self.http("/api/agreement-fill",request)
        self.assertIn("organizer_name",draft["needed"])
        self.assertNotIn("deliverables",draft["needed"])
        self.assertEqual(len(draft["fields"]["schedule"]),2)
        self.assertIn("Payment schedule",draft["sources"]["milestones"])
        self.assertFalse(self.state_now()["documents"])
        with patch("agreement_fill.provider_call",return_value={"deliverables":[0],"reporting":[0]}) as provider:
            _,ai=self.http("/api/agreement-fill",dict(request,ai=True))
        self.assertIn("AI selection",ai["sources"]["deliverables"])
        self.assertEqual(set(provider.call_args.args[-1]),{"deliverables","reporting"})
        self.assertNotIn("sponsor_address",ai["fields"])
        fields=dict(ai["fields"],organizer_name="Reviewed legal identity")
        self.action("document",kind="agreement",deal_id="pitch",deal_version=draft["deal_version"],fields=fields)
        _,next_draft=self.http("/api/agreement-fill",request)
        self.assertEqual(next_draft["fields"]["organizer_name"],"Reviewed legal identity")
        self.assertIn("revision",next_draft["sources"]["organizer_name"])
        self.action("role",role="volunteer")
        self.http("/api/agreement-fill",request,403)
        self.action("role",role="owner")
        other=next(d for d in self.state["deals"] if d["owner"]=="team")
        self.http("/api/agreement-fill",dict(deal_id=other["id"]),404)

    def test_past_sponsor_directory_and_followup(self):
        path="/api/past-sponsors?date=2025-04-20"
        brands=self.http(path)[1]["sponsors"]
        self.assertEqual((len(brands),sum(len(b["contacts"]) for b in brands),sum(len(b["deals"]) for b in brands)),(180,270,58))
        beardo=next(b for b in brands if b["name"]=="Beardo")
        self.assertEqual({d["stage"] for d in beardo["deals"]},{"partner_confirmed","lost"})
        early=self.http("/api/past-sponsors?date=2025-01-01")[1]
        self.assertFalse(early["sponsors"])
        work=dict(brand_id=beardo["id"],status="Follow-up planned",due="2026-12-01",note="Review previous partnership")
        self.action("past_sponsor_work",**work)
        saved=next(b["work"] for b in self.http(path)[1]["sponsors"] if b["id"]==beardo["id"])
        self.assertEqual(saved["note"],work["note"])
        self.action("past_sponsor_work",409,version=0,**work)
        self.action("past_sponsor_work",version=saved["version"],**dict(work,status="Reviewed"))
        self.action("role",role="finance")
        self.assertFalse(any(b["work"] for b in self.http(path)[1]["sponsors"]))
        self.action("role",role="volunteer")
        self.http(path,code=403)
        self.action("past_sponsor_work",403,**work)

    def test_database_analyst_reports_without_provider(self):
        with patch("analyst._provider",side_effect=AssertionError("Report contacted provider")):
            ask=lambda q:self.action("ask",question=q)
            reply=ask("How many deals are going on as of now?")
            self.assertIn("3 open deals out of 4",reply["answer"])
            self.assertTrue(reply["evidence"])
            self.assertIn("Canopy Current",ask("Which ones?")["answer"])
            self.action("deal_create",brand="Analyst test",slot="title-1",campaign="1",amount=100)
            self.assertIn("4 open deals out of 5",ask("How many open opportunities do we have?")["answer"])
            self.assertIn("Suggested next step",ask("Compare campaign performance")["answer"])
            self.assertIn("Juniper Foundry",ask("Which payments are at risk?")["answer"])
            self.assertIn("finance",ask("What should we do next?")["answer"])
            self.action("role",role="finance")
            self.assertIn("0 open deals out of 1",ask("How many deals are going on as of now?")["answer"])
            self.action("role",role="volunteer")
            self.action("ask",403,question="Compare campaign performance")

    def test_research_joins_authorized_evidence_and_checks_citations(self):
        plan = {"tool":"research", "scope":"operations", "search_terms":"Juniper Foundry instalments payment risk"}
        self.action("role",role="owner")
        def model(function, instructions, payload):
            sources = payload["evidence"]
            facts = json.dumps(sources)
            self.assertNotIn("Indigo Fieldworks", facts)
            self.assertNotIn("@example", facts)
            self.assertNotIn("contact_name", facts)
            match = next(r for r in sources if r["facts"].get("risk")=="Due after opening")
            return {"findings":[{"text":"The instalment falls after opening. Verify the expected collection date.",
                                 "sources":[match["source"]]}]}
        with patch("analyst._provider",return_value=plan), patch("analyst.provider_call",side_effect=model):
            result = self.action("ask",question="Why is Juniper a collection risk?")
            self.assertEqual(result["evidence"][0]["kind"],"instalments")
            self.assertIn("[1]",result["answer"])
        with patch("analyst._provider",return_value=plan), patch("analyst.provider_call",return_value={
                "findings":[{"text":"Unsupported claim","sources":[999]}]}):
            result = self.action("ask",question="Explain further")
            self.assertNotIn("Unsupported claim",result["answer"])
            self.assertIn("Retrieved evidence",result["answer"])
        plan.update(scope="historical",date="2025-03-14",search_terms="CampusFest campaign")
        with patch("analyst._provider",return_value=plan), patch("analyst.provider_call",return_value={
                "findings":[{"text":"Historical performance summary","sources":[1]}]}):
            result = self.action("ask",question="Analyze past campaigns")
            self.assertEqual(result["as_of"],"2025-03-14")
            self.assertEqual(result["evidence"][0]["facts"]["qualified"],53)
            self.action("role",role="volunteer")
            self.action("ask",403,question="Analyze past campaigns")

    def test_investigation_calculates_deadline_and_reads_more_records(self):
        calls=[]
        def model(schema,instructions,payload):
            cards=payload["evidence"]
            calls.append(payload)
            if len(calls)==1:
                cutoff=next(c for c in cards if c["label"]=="Cash at the requested deadline")
                self.assertEqual(cutoff["facts"]["through_date_inclusive_IST"],"2026-11-20")
                self.assertEqual(cutoff["facts"]["net_cash_received"],"₹4,00,000")
                self.assertIsNone(cutoff["facts"]["signed_schedule_cash_forecast"])
                return {"action":"read","dataset":"deals","query":"Canopy"}
            if len(calls)==2:
                return {"action":"answer","answer":"The pipeline is active [1]."}
            n=payload["requested_deadline"]["cash_calculation_source"]
            lead=next(c["number"] for c in cards if c["facts"].get("brand")=="Canopy Current")
            return {"action":"answer","answer":f"₹4,00,000 received. Follow up on the Canopy proposal [{n}, {lead}]."}
        with patch.dict("os.environ",{"MODEL_API_KEY":"test-only"}), patch("analyst.provider_call",side_effect=model):
            result=self.action("ask",question="How much sponsorship will we get till 2 weeks before the event, and how can we increase it?")
        self.assertEqual(len(calls),3)
        self.assertIn("[1][2]",result["answer"])
        self.assertEqual(result["evidence"][1]["kind"],"deals")

    def test_investigation_secretary_scope_and_future_checkpoint(self):
        self.action("clock",date="2026-11-18")
        self.action("role",role="owner")
        def model(schema,instructions,payload):
            self.assertNotIn("Indigo Fieldworks",json.dumps(payload))
            n=payload["requested_deadline"]["cash_calculation_source"]
            fact=payload["evidence"][n-1]["facts"]
            self.assertEqual(fact["net_cash_received"],"₹0")
            self.assertEqual(fact["signed_schedule_cash_forecast"],"₹4,00,000")
            return {"action":"answer","answer":f"The dated signed schedule forecasts ₹4,00,000 [{n}]."}
        with patch.dict("os.environ",{"MODEL_API_KEY":"test-only"}), patch("analyst.provider_call",side_effect=model):
            self.action("ask",question="Estimate sponsorship two weeks before opening.")

    def test_cash_checkpoint_date_changes_in_same_chat(self):
        def model(schema,instructions,payload):
            return {"action":"answer","answer":" ".join(
                f"{day} [{source}]" for day,source in payload["cash_checkpoints"].items())}
        def ask(question):
            return [(c["through_date_inclusive_IST"], c["signed_schedule_cash_forecast"] or c["net_cash_received"])
                    for c in self.action("ask",question=question)["cash_checkpoints"]]
        with patch.dict("os.environ",{"MODEL_API_KEY":"test-only"}), patch("analyst.provider_call",side_effect=model):
            self.assertEqual(ask("How much sponsorship by November 20th?"),[("2026-11-20","₹4,00,000")])
            self.assertEqual(ask("What about the 19th?"),[("2026-11-19","₹0")])
            self.assertEqual(ask("Compare 04/12/2026 and 2026-12-11"),[
                ("2026-12-04","₹4,00,000"),("2026-12-11","₹8,00,000")])
            self.assertEqual(ask("Three weeks before the event?"),[("2026-11-13","₹0")])

    def test_provider_quota_message(self):
        from urllib.error import HTTPError
        from analyst import _provider
        error=HTTPError("https://example.invalid",429,"too many requests",{},io.BytesIO(b'{"error":{"code":"credit_balance_exhausted"}}'))
        with patch.dict("os.environ",{"MODEL_API_KEY":"test-only"}),patch("urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect=error
            with self.assertRaisesRegex(storage.Problem,"no available API credit"):
                _provider("Free-form question",{})
