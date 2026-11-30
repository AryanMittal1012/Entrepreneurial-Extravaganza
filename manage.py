import argparse
import datetime as dt
import getpass
import time
from wsgiref.simple_server import make_server, WSGIRequestHandler
from storage import ROOT, connect, migrate, Store, seed, uid, password_hash, IST
from history import import_book


def init():
    with connect() as c:
        migrate(c)
        import_book(c, ROOT / "Sponsor Dataset.xlsx")
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM spaces WHERE id='live'").fetchone():
            c.execute("INSERT INTO spaces VALUES('live',0,'')")
            seed(Store(c, "live"), False)
        for row in c.execute("SELECT id FROM spaces").fetchall():
            s = Store(c, row["id"])
            for d in s.rows("deals"):
                if not d.get("org_id"):
                    s.update("deals", d, {})


def work():
    from workflow import sweep

    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        for w in c.execute("SELECT * FROM spaces"):
            sweep(
                Store(c, w["id"]),
                w["clock"] if w["demo"] else dt.datetime.now(IST).date().isoformat(),
            )
        c.execute("DELETE FROM sessions WHERE expires<?", (int(time.time()),))
        c.execute("DELETE FROM previews WHERE expires<?", (int(time.time()),))
    from operations import deliver_queue

    deliver_queue()


class QuietHandler(WSGIRequestHandler):
    def log_request(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=("init", "serve", "worker", "tick", "create-admin", "purge-demo"),
    )
    parser.add_argument("--port", type=int, default=8126)
    parser.add_argument("--username")
    opt = parser.parse_args()
    if opt.command == "init":
        init()
        print("Database ready.")
    elif opt.command == "create-admin":
        init()
        name = opt.username or input("Administrator username: ")
        value = getpass.getpass("New password (12 characters minimum): ")
        if not name.strip() or len(value) < 12:
            parser.error("Username and strong password required")
        with connect() as c:
            c.execute(
                "INSERT INTO members VALUES(?,?,?,?,?,1)",
                (uid(), "live", name.strip().lower(), password_hash(value), "admin"),
            )
    elif opt.command == "serve":
        from app import application

        init()
        print(f"Reviewer app at http://127.0.0.1:{opt.port}", flush=True)
        make_server(
            "127.0.0.1", opt.port, application, handler_class=QuietHandler
        ).serve_forever()
    elif opt.command == "purge-demo":
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            # Only expired, abandoned reviewer spaces qualify for cleanup.
            for row in c.execute(
                "SELECT id FROM spaces w WHERE demo=1 AND NOT EXISTS(SELECT 1 FROM members m JOIN sessions s ON s.member=m.id WHERE m.space=w.id AND s.expires>?)",
                (int(time.time()),),
            ).fetchall():
                key = row[0]
                for table in (
                    "files",
                    "shares",
                    "records",
                    "operations",
                    "audit",
                    "previews",
                ):
                    c.execute(f"DELETE FROM {table} WHERE space=?", (key,))
                c.execute(
                    "DELETE FROM sessions WHERE member IN (SELECT id FROM members WHERE space=?)",
                    (key,),
                )
                c.execute("DELETE FROM members WHERE space=?", (key,))
                c.execute("DELETE FROM spaces WHERE id=?", (key,))
    elif opt.command == "tick":
        work()
    else:
        while True:
            work()
            time.sleep(60)
