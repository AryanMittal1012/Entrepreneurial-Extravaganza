"""WSGI entry point. Run manage.py init before starting workers."""

import base64
from http import cookies, HTTPStatus
import json
import logging
import mimetypes
import os
import secrets
import sqlite3
import time
from urllib.parse import parse_qs, urlsplit
from storage import ROOT, Problem, Store, connect, digest, password_hash, seed, uid
from service import allow, view
from workflow import mutate
import history

MIME = {
    "pdf": "application/pdf",
    "executed": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
STATIC = {
    "/": "index.html",
    "/app.js": "app.js",
    "/style.css": "style.css",
    "/static/app.js": "app.js",
    "/static/style.css": "style.css",
}
SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
ORIGIN = os.environ.get("PUBLIC_ORIGIN", "").rstrip("/")


def reply(value, status=200, headers=()):
    return (
        status,
        [("Content-Type", "application/json; charset=utf-8"), *headers],
        json.dumps(value, ensure_ascii=False, default=str).encode(),
    )


def binary(data, fmt, name):
    return (
        200,
        [
            ("Content-Type", MIME[fmt]),
            ("Content-Disposition", 'attachment; filename="' + name + '"'),
        ],
        bytes(data),
    )


def session(c, env):
    jar = cookies.SimpleCookie()
    try:
        jar.load(env.get("HTTP_COOKIE", ""))
    except cookies.CookieError:
        pass
    key = jar.get("ee_session")
    row = c.execute(
        """SELECT m.id AS actor,m.username AS user,m.role,m.space,w.demo,w.clock,se.csrf
      FROM sessions se JOIN members m ON m.id=se.member JOIN spaces w ON w.id=m.space
      WHERE se.token=? AND se.expires>? AND m.active=1""",
        (digest(key.value) if key else "", int(time.time())),
    ).fetchone()
    return dict(row) if row else None


def start_session(c, actor):
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    c.execute(
        "INSERT INTO sessions VALUES(?,?,?,?)",
        (digest(token), actor, csrf, int(time.time()) + 86400),
    )
    return reply(
        dict(ok=True, csrf=csrf),
        headers=[
            (
                "Set-Cookie",
                "ee_session="
                + token
                + "; HttpOnly; SameSite=Strict; Path=/; Max-Age=86400"
                + ("; Secure" if SECURE else ""),
            )
        ],
    )


def throttle(c, env, group, maximum, seconds):
    # REMOTE_ADDR is supplied by the WSGI server. Forwarded headers are untrusted.
    ip = digest(group + env.get("REMOTE_ADDR", "local"))
    t = int(time.time())
    c.execute(
        """INSERT INTO attempts VALUES(?,1,?) ON CONFLICT(ip) DO UPDATE SET
      count=CASE WHEN since+?<=? THEN 1 ELSE count+1 END,
      since=CASE WHEN since+?<=? THEN excluded.since ELSE since END""",
        (ip, t, seconds, t, seconds, t),
    )
    n = c.execute("SELECT count FROM attempts WHERE ip=?", (ip,)).fetchone()[0]
    c.commit()
    if n > maximum:
        raise Problem("Too many requests. Try again later.", 429)
    c.execute("BEGIN IMMEDIATE")


def route(c, e):
    path = e.get("PATH_INFO", "/")
    method = e["REQUEST_METHOD"]
    is_write = method == "POST"
    query = {k: v[-1] for k, v in parse_qs(e.get("QUERY_STRING", "")).items()}
    if method == "GET" and path in STATIC:
        f = ROOT / "static" / STATIC[path]
        return (
            200,
            [("Content-Type", mimetypes.guess_type(f.name)[0] + "; charset=utf-8")],
            f.read_bytes(),
        )
    if method == "GET" and path == "/health":
        c.execute("SELECT id FROM spaces LIMIT 1")
        return reply({"status": "ok"})
    if method not in ("GET", "POST"):
        raise Problem("Method unavailable", 405)
    p = {}
    if is_write:
        origin = e.get("HTTP_ORIGIN")
        if origin and (
            origin != ORIGIN
            if ORIGIN
            else urlsplit(origin).netloc != e.get("HTTP_HOST")
        ):
            raise Problem("Origin rejected", 403)
        if e.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
            raise Problem("JSON required", 415)
        size = int(e.get("CONTENT_LENGTH") or 0)
        if not 0 <= size <= 7_000_000:
            raise Problem("Request too large", 413)
        p = json.loads(e["wsgi.input"].read(size) or b"{}")
        if not isinstance(p, dict):
            raise Problem("JSON object required")
    c.execute("BEGIN IMMEDIATE" if is_write else "BEGIN")
    if path.startswith("/share/") and method == "GET":
        result = c.execute(
            """SELECT f.bytes FROM shares sh JOIN members m ON m.id=sh.actor AND m.active=1 AND (m.role='head' OR EXISTS(SELECT 1 FROM spaces w WHERE w.id=m.space AND w.demo=1))
           JOIN files f ON f.space=sh.space AND f.doc=sh.doc AND f.fmt='pdf'
           WHERE sh.token=? AND sh.active=1 AND sh.expires>?""",
            (digest(path[7:]), int(time.time())),
        ).fetchone()
        if not result:
            raise Problem("Share unavailable", 404)
        return binary(result[0], "pdf", "shared-document.pdf")
    ctx = session(c, e)
    if path == "/api/demo" and is_write:
        if ctx and ctx["demo"]:
            return reply({"ok": True, "csrf": ctx["csrf"]})
        throttle(c, e, "demo", 16, 3600)
        space = uid()
        actor = uid()
        c.execute("INSERT INTO spaces VALUES(?,1,'2026-11-30')", (space,))
        c.execute(
            "INSERT INTO members VALUES(?,?,?,NULL,'head',1)",
            (actor, space, "reviewer-" + actor),
        )
        seed(Store(c, space, actor), True)
        return start_session(c, actor)
    if path == "/api/login" and is_write:
        throttle(c, e, "login", 20, 900)
        username = str(p.get("username", "")).lower()[:120]
        member = c.execute(
            "SELECT * FROM members WHERE username=? AND active=1 AND password IS NOT NULL",
            (username,),
        ).fetchone()
        pw = str(p.get("password", ""))[:256]
        candidate = password_hash(
            pw, member["password"].split(".")[0] if member else None
        )
        if not member or not secrets.compare_digest(candidate, member["password"]):
            raise Problem("Invalid login", 401)
        return start_session(c, member["id"])
    if not ctx:
        raise Problem("Sign in or open a reviewer workspace", 401)
    s = Store(c, ctx["space"], ctx["actor"])
    if is_write and not secrets.compare_digest(
        e.get("HTTP_X_CSRF_TOKEN", ""), ctx["csrf"]
    ):
        raise Problem("Refresh your session", 403)
    if path == "/api/logout" and is_write:
        c.execute("DELETE FROM sessions WHERE csrf=?", (ctx["csrf"],))
        return reply(
            {"ok": True},
            headers=[
                (
                    "Set-Cookie",
                    "ee_session=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/",
                )
            ],
        )
    if path == "/api/agreement-fill" and is_write:
        from agreement_fill import agreement_inputs, select_clauses
        draft = agreement_inputs(s, ctx, p.get("deal_id"))
        if p.get("ai") is True:
            c.rollback()
            chosen = select_clauses(draft)
            c.execute("BEGIN")
            if session(c,e) != ctx: raise Problem("Session changed. Reopen the draft.",409)
            if agreement_inputs(s,ctx,p.get("deal_id")) != draft:
                raise Problem("Source records changed. Reopen the draft.",409)
            for field, clause in chosen.items():
                draft["fields"][field] = clause["value"]
                draft["sources"][field] = clause["source"]
        draft.pop("candidates")
        return reply(draft)
    if path == "/api/state" and not is_write:
        return reply(view(s, ctx))
    if path == "/api/past-sponsors" and not is_write:
        from past_sponsors import sponsor_directory
        return reply(sponsor_directory(s,ctx,query.get("date","2025-04-20")))
    if path == "/api/leads" and not is_write:
        allow(ctx, "head", "owner", "finance")
        from exchange import _filter

        offset = max(0, int(query.get("offset", 0)))
        limit = max(1, min(100, int(query.get("limit", 25))))
        rows = _filter(view(s, ctx)["deals"], query)
        return reply(
            dict(
                rows=rows[offset : offset + limit],
                offset=offset,
                total=len(rows),
                limit=limit,
            )
        )
    if path in ("/api/history", "/api/evidence", "/api/manifest") and not is_write:
        allow(ctx, "head", "admin", "finance", "owner")
        if path.endswith("history"):
            return reply(history.snapshot(c, query.get("date", "2025-04-20")))
        if path.endswith("manifest"):
            return reply(history.manifest(c))
        return reply(
            history.evidence(
                c,
                query.get("sheet", "Field guide"),
                query.get("q", ""),
                offset=max(0, int(query.get("offset", 0))),
            )
        )
    if path == "/api/download" and not is_write:
        kind = query.get("kind")
        if kind == "source":
            allow(ctx, "head", "admin")
            return binary(
                history.original_workbook(c), "xlsx", "CampusFest-source.xlsx"
            )
        state = view(s, ctx)
        if kind == "doc":
            key = query.get("id")
            if not any(r["id"] == key for r in state["documents"]):
                raise Problem("Document unavailable", 404)
            fmt = query.get("fmt", "pdf")
            data = c.execute(
                "SELECT bytes FROM files WHERE space=? AND doc=? AND fmt=?",
                (s.space, key, fmt),
            ).fetchone()
            if not data:
                raise Problem("File unavailable", 404)
            return binary(
                data[0],
                fmt,
                "document-" + key + "." + ("pdf" if fmt == "executed" else fmt),
            )
        if kind in ("leads", "budget", "template", "errors"):
            from exchange import export_xlsx, error_xlsx

            if kind == "budget":
                allow(ctx, "finance")
            elif kind == "leads":
                allow(ctx, "head", "owner", "finance", "volunteer")
            else:
                allow(ctx, "head", "owner")
            if kind == "errors":
                row = s.get("imports", query.get("id"))
                if row["actor"] != s.actor:
                    raise Problem("File unavailable", 404)
                data = error_xlsx(row["errors"])
            else:
                data = export_xlsx(kind, state, query)
            s.log("download " + kind, ctx["role"])
            return binary(data, "xlsx", kind + ".xlsx")
    if path == "/api/action" and is_write:
        op = p.get("op")
        action = p.get("action")
        if not isinstance(op, str) or not 8 <= len(op) <= 120:
            raise Problem("Operation identifier required")
        signature = digest(json.dumps(p, sort_keys=True))
        prior = c.execute(
            "SELECT * FROM operations WHERE space=? AND actor=? AND op=?",
            (s.space, s.actor, op),
        ).fetchone()
        # Bind cached results to the role that issued the operation.
        signature = digest(signature + ctx["role"])
        if prior:
            if prior["signature"] != signature:
                raise Problem("Operation no longer available", 409)
            return reply(json.loads(prior["result"]))
        if action in ("import_preview", "import_commit"):
            from exchange import preview_import

            allow(ctx, "head", "owner")
            if action == "import_preview":
                raw = base64.b64decode(p.get("file", ""), validate=True)
                from zipfile import ZipFile
                from io import BytesIO

                with ZipFile(BytesIO(raw)) as z:
                    if (
                        len(z.infolist()) > 200
                        or sum(v.file_size for v in z.infolist()) > 16_000_000
                    ):
                        raise Problem("Workbook too large")
                preview = preview_import(raw, view(s, ctx))
                row = s.save(
                    "imports",
                    dict(
                        **preview,
                        actor=s.actor,
                        role=ctx["role"],
                        used=False,
                        created=__import__("storage").now(),
                    ),
                )
                result = dict(
                    id=row["id"], rows=preview["rows"], errors=preview["errors"]
                )
            else:
                row = s.get("imports", p.get("id"))
                if (
                    row["actor"] != s.actor
                    or row["role"] != ctx["role"]
                    or row["used"]
                    or row["errors"]
                ):
                    raise Problem("Import unavailable or contains errors", 409)
                for change in row["rows"]:
                    mutate(s, ctx, change)
                s.update("imports", row, dict(used=True))
                result = dict(count=len(row["rows"]))
        elif action == "ask":
            from analyst import analyst, _provider, provider_call

            from rag import synthesize

            def outside_lock(function, *args):
                c.rollback()
                provider_error = None
                try:
                    output = function(*args)
                except Problem as err:
                    provider_error = err
                c.execute("BEGIN IMMEDIATE")
                current = session(c, e)
                if current != ctx:
                    raise Problem(
                        "Session changed during analysis. Refresh and ask again.", 409
                    )
                if c.execute(
                    "SELECT 1 FROM operations WHERE space=? AND actor=? AND op=?",
                    (s.space, s.actor, op),
                ).fetchone():
                    raise Problem(
                        "Question already processed. Refresh the workspace.", 409
                    )
                if provider_error:
                    raise provider_error
                return output

            result = analyst(s, ctx, p, planner=lambda *args: outside_lock(_provider, *args),
                             generate=lambda *args: outside_lock(synthesize, *args),
                             agent_call=lambda *args: outside_lock(provider_call, *args))
        else:
            result = mutate(s, ctx, p)
        result = dict(ok=True, **result)
        # Avoid storing conversations, bearer tokens or sensitive record payloads in the retry ledger.
        cached = {
            k: v
            for k, v in result.items()
            if k in ("ok", "id", "count", "changed", "duplicate", "task_id")
        }
        c.execute(
            "INSERT INTO operations VALUES(?,?,?,?,?)",
            (s.space, s.actor, op, signature, json.dumps(cached)),
        )
        s.log(action, str(result.get("id", "")))
        return reply(result)
    raise Problem("Resource unavailable", 404)


def application(environ, start_response):
    c = connect()
    try:
        status, headers, body = route(c, environ)
        c.commit()
    except Problem as err:
        c.rollback()
        status, headers, body = reply(dict(error=err.message, **err.extra), err.status)
    except (
        ValueError,
        TypeError,
        KeyError,
        sqlite3.IntegrityError,
        __import__("zipfile").BadZipFile,
    ):
        c.rollback()
        status, headers, body = reply(
            {"error": "Invalid or conflicting input. Check the record and try again."},
            400,
        )
    except Exception as err:
        c.rollback()
        logging.error("Request failed (%s)", type(err).__name__)
        status, headers, body = reply(
            {"error": "Request failed. Contact the workspace administrator."}, 500
        )
    finally:
        c.close()
    headers.extend(
        [
            ("Cache-Control", "no-store"),
            ("Content-Length", str(len(body))),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
            ("X-Frame-Options", "DENY"),
            (
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            ),
        ]
    )
    start_response(str(status) + " " + HTTPStatus(status).phrase, headers)
    return [body]
