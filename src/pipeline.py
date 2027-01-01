"""Closed, deterministic question routing and independently checked monthly reporting."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import sqlite3
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RULES = json.loads((DATA / "questions.json").read_text(encoding="utf-8"))
CONTROL = json.loads((DATA / "control.json").read_text(encoding="utf-8"))
SCENARIOS = ("clean", "fanout", "regression", "stale", "duplicate", "swap")
PERIODS = tuple(sorted(CONTROL))[1:]


def route(text):
    key = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    return next((metric for metric, options in RULES.items() if key in options), "review")


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


def load(folder=DATA):
    lines = read_csv(folder / "lines.csv")
    tickets = read_csv(folder / "tickets.csv")
    if lines[0] != ["month", "account", "kind", "cents"] or tickets[0] != ["month", "account", "ticket_id"]:
        raise ValueError("Source schema changed")
    if any(len(row) != 4 or any(not field.strip() for field in row) for row in lines[1:]):
        raise ValueError("Expected month, account, kind and cents on every charge row")
    if any(len(row) != 3 or any(not field.strip() for field in row) for row in tickets[1:]):
        raise ValueError("Expected month, account and ticket ID on every ticket row")
    return [(m, a, k, int(v)) for m, a, k, v in lines[1:]], [tuple(r) for r in tickets[1:]]


def terms(folder):
    rows = read_csv(folder / "enrollments.csv")
    if rows[0] != ["account", "starts", "ends", "cents"] or len(rows) == 1:
        raise ValueError("Missing membership terms")
    ends = {}
    out = []
    for account, start, end, cents in sorted(rows[1:]):
        if (not re.fullmatch(r"[0-9]{5}", account)
                or not all(re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", m) for m in (start, end))
                or end <= start or start < ends.get(account, "")
                or not re.fullmatch(r"[1-9][0-9]{0,8}", cents)):
            raise ValueError("Invalid or overlapping membership terms")
        ends[account] = end
        out.append((account, start, end, int(cents)))
    return out


def snapshot(lines, tickets, enrollments=()):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE enrollments(account TEXT, starts TEXT, ends TEXT, cents INTEGER);
        CREATE TABLE lines(month TEXT, account TEXT, kind TEXT, cents INTEGER);
        CREATE TABLE tickets(month TEXT, account TEXT, ticket_id TEXT);
    """)
    db.executemany("INSERT INTO lines VALUES (?,?,?,?)", lines)
    db.executemany("INSERT INTO tickets VALUES (?,?,?)", tickets)
    db.executemany("INSERT INTO enrollments VALUES (?,?,?,?)", enrollments)
    db.commit()
    db.execute("PRAGMA query_only = ON")
    return db


def query(db, name, prior, current):
    if name not in ("report", "fanout", "regression", "check", "enrollments"):
        raise ValueError("Unsupported query")
    sql = (ROOT / "sql" / (name + ".sql")).read_text(encoding="utf-8")
    return [dict(r) for r in db.execute(sql, {"prior": prior, "current": current})]


def ledger(lines, tickets):
    balances = defaultdict(int)
    for m, a, _, cents in lines:
        balances[m, a] += cents
    events = Counter((m, a) for m, a, _ in tickets)
    return {key: (v, events[key]) for key, v in balances.items()}


def bridge(before, after):
    joined, lost, kept = after.keys()-before.keys(), before.keys()-after.keys(), before.keys() & after.keys()
    changes = [after[k]-before[k] for k in kept]
    parts = {"joined": sum(after[k] for k in joined), "upgrades": sum(x for x in changes if x > 0),
             "downgrades": sum(x for x in changes if x < 0), "departed": -sum(before[k] for k in lost)}
    old, new = sum(before.values()), sum(after.values())
    if old + sum(parts.values()) != new:
        raise ValueError("Movement reconciliation failed")
    return dict(opening=old, closing=new, parts=parts, opening_count=len(before),
                closing_count=len(after), joined=len(joined), lost=len(lost),
                churn=round(100*len(lost)/len(before), 4))


def run(month, mode="clean", folder=DATA):
    if month not in PERIODS or mode not in SCENARIOS:
        raise ValueError("Unsupported month or scenario")
    prior = sorted(CONTROL)[sorted(CONTROL).index(month)-1]
    periods = (prior, month)
    checks = []
    output = {"month": month, "prior": prior, "scenario": mode, "checks": checks,
              "status": "blocked", "summary": None}
    def check(name, passed, detail):
        checks.append({"name": name, "ok": passed, "detail": detail})
        return passed

    try:
        raw, events = load(folder)
    except (ValueError, IndexError, OSError, csv.Error):
        check("Source contract", False, "Unreadable source or unexpected columns. Restore the input contract.")
        return output
    lines = [r for r in raw if r[0] in periods]
    tickets = [r for r in events if r[0] in periods]
    if mode == "stale":
        lines = [r for r in lines if r[0] != month]
    if mode == "duplicate":
        lines.append(next(r for r in lines if r[0] == month))
    if not check("Reporting period", set(r[0] for r in lines) == set(periods),
                 f"Expected {prior} and {month}. Latest charge month is {max((r[0] for r in lines), default='missing')}."):
        return output
    keys = [(m, a, k) for m, a, k, _ in lines]
    duplicates = len(keys)-len(set(keys))
    plans = {(m,a) for m,a,k,_ in lines if k == "plan"}
    valid = (not duplicates and len({r[2] for r in tickets}) == len(tickets)
             and all((m,a) in plans and k in ("plan", "extra", "credit") and
                     (c < 0 if k == "credit" else c > 0) for m,a,k,c in lines)
             and all((m,a) in plans for m,a,_ in tickets))
    if not check("Keys and signs", valid, f"{duplicates} repeated charge keys. Check charge types, signs, plan links and ticket IDs."):
        return output
    if mode == "swap":
        plans = [i for i, (m, _, k, _) in enumerate(lines) if m == month and k == "plan"]
        a = plans[0]
        b = next((i for i in plans if lines[i][3] != lines[a][3]), None)
        if b is None:
            check("Swap fixture", False, "Two different plan amounts are required.")
            return output
        lines[a], lines[b] = (*lines[a][:3], lines[b][3]), (*lines[b][:3], lines[a][3])
    name = mode if mode in ("fanout", "regression") else "report"
    reference = ledger(lines, tickets)
    try:
        history = read_csv(folder / "approved_history.csv")
        frozen = {(m,a): (int(c),int(t)) for m,a,c,t in history[1:] if m == prior}
        prior_data = {k:v for k,v in reference.items() if k[0] == prior}
        same = (history[0] == ["month","account","billed","tickets"]
                and frozen == prior_data and len(frozen) == sum(r[0] == prior for r in history[1:]))
    except (OSError, ValueError, IndexError, csv.Error):
        same = False
    if not check("Frozen input", same, f"Compared {prior} source balances and ticket counts with saved account history."):
        return output
    try:
        agreements = terms(folder)
    except (OSError, ValueError, IndexError, csv.Error):
        check("Enrollment terms", False, "Check the membership file for missing or overlapping terms.")
        return output
    with closing(snapshot(lines, tickets, agreements)) as db:
        control = query(db, "check", *periods)
        complete = sorted(r["month"] for r in control) == sorted(periods)
        matches = complete and all(dict(CONTROL[r["month"]], month=r["month"]) ==
                      dict(r, lines=sum(x[0] == r["month"] for x in lines)) for r in control)
        if not check("Source totals", matches, "Checked line counts, billed accounts, signed cents and ticket counts against the frozen manifest."):
            return output
        mismatches = query(db, "enrollments", *periods)
        if not check("Enrollment terms", not mismatches,
                     f"{len(mismatches)} differences between active memberships and plan charges."):
            output["exceptions"] = mismatches
            output["checked_total"] = control[-1]["billed"]
            return output
        output["sql"] = name
        candidate = query(db, name, *periods)
    results = {(r["month"],r["account"]): (r["billed"], r["tickets"]) for r in candidate}
    for m, title in [(prior, "Prior month replay"), (month, "Current month tie-out")]:
        expected = {k:v for k,v in reference.items() if k[0] == m}
        actual = {k:v for k,v in results.items() if k[0] == m}
        wrong = [k for k in sorted(set(expected)|set(actual)) if expected.get(k) != actual.get(k)]
        count = sum(r["month"] == m for r in candidate)
        check(title, not wrong and count == len(expected),
              f"{m} · {len(wrong)} account mismatches across {len(expected)} expected accounts.")
        if m == month:
            output["audit"] = dict(proposed=sum(r["billed"] for r in candidate if r["month"] == m),
                                   control=control[-1]["billed"], errors=len(wrong))
            if wrong:
                k = next((key for key in wrong if expected.get(key,(0,))[0] != actual.get(key,(0,))[0]), wrong[0])
                if mode == "fanout":
                    k = next((key for key in wrong if expected[key][1] > 1 and
                              sum(r[:2] == key for r in lines) > 1), k)
                output["audit"]["example"] = dict(account=k[1], expected=expected.get(k), actual=actual.get(k),
                    lines=[[kind,c] for period,a,kind,c in lines if (period,a) == k])
    if not all(c["ok"] for c in checks):
        return output
    before, after = [{k[1]:v[0] for k,v in results.items() if k[0] == m} for m in periods]
    summary = bridge(before, after)
    check("Revenue bridge", True, "Opening billings plus all four movements equal closing billings to the cent.")
    output.update(status="pending", summary=summary)
    return output


def answer(result, prompt):
    metric = route(prompt)
    if result["status"] == "blocked" or metric == "review":
        return {"route": "review", "values": None}
    s = result["summary"]
    fields = {"revenue": ("opening", "closing", "parts"), "members": ("opening_count", "closing_count", "joined", "lost"),
              "churn": ("lost", "opening_count", "churn")}
    return {"route": metric, "values": {k:s[k] for k in fields[metric]}}
