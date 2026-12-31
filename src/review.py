"""Local review ledger. The database has no external publication channel."""
import json
import sqlite3
from contextlib import closing


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS runs (
        id INTEGER PRIMARY KEY, month TEXT NOT NULL, scenario TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('pending','blocked','approved','rejected')),
        payload TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
        reviewer TEXT, decided TEXT)""")
    return db


def stage(path, result):
    checks = result.get("checks")
    ready = (result["status"] == "pending" and result["summary"]
             and isinstance(checks, list) and checks
             and all(isinstance(c, dict) and c.get("ok") is True for c in checks))
    status = "pending" if ready else "blocked"
    with closing(connect(path)) as db, db:
        return db.execute("INSERT INTO runs(month,scenario,status,payload) VALUES(?,?,?,?)",
                          (result["month"],result["scenario"],status,json.dumps(result))).lastrowid


def decide(path, run_id, choice, reviewer):
    if choice not in ("approved", "rejected") or not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("Choose approved or rejected and provide a reviewer name.")
    with closing(connect(path)) as db, db:
        op = db.execute("""UPDATE runs SET status=?,reviewer=?,decided=CURRENT_TIMESTAMP
                           WHERE id=? AND status='pending'""", (choice,reviewer.strip(),run_id))
        if op.rowcount != 1:
            raise ValueError("Only an existing pending run can be reviewed once.")


def approved(path, month):
    with closing(connect(path)) as db:
        row = db.execute("""SELECT id,payload,reviewer FROM runs
                            WHERE month=? AND status='approved' ORDER BY id DESC LIMIT 1""",
                         (month,)).fetchone()
        if not row:
            return None
        return dict(id=row["id"], reviewer=row["reviewer"], summary=json.loads(row["payload"])["summary"])
