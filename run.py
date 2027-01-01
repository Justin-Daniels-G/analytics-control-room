"""Build an offline demo or run a local review workflow with SQLite."""
import argparse
from collections import defaultdict
from contextlib import closing
import json

from src.pipeline import ROOT, DATA, PERIODS, SCENARIOS, RULES, answer, read_csv, run
from src.pipeline import ledger, load, query, snapshot
from src.review import stage, decide, approved


def account_details(runs):
    """Export only the synthetic exceptions for the two query demonstrations."""
    lines, tickets = load()
    expected = ledger(lines, tickets)
    charges = defaultdict(dict)
    for month, account, kind, cents in lines:
        charges[month, account][kind] = cents

    details = {month: {} for month in runs}
    with closing(snapshot(lines, tickets)) as db:
        for month, group in runs.items():
            for mode in ("fanout", "regression"):
                report = group[mode]
                audit = report["audit"]
                rows = {}
                difference = 0
                for row in query(db, report["sql"], report["prior"], month):
                    if row["month"] != month:
                        continue
                    key = month, row["account"]
                    proposed = row["billed"], row["tickets"]
                    if proposed == expected[key]:
                        continue
                    rows[row["account"]] = dict(lines=charges[key], source=expected[key], result=proposed)
                    difference += proposed[0] - expected[key][0]
                if len(rows) != audit["errors"] or difference != audit["proposed"] - audit["control"]:
                    raise ValueError(f"{month} {mode} account details do not reconcile")
                details[month][mode] = rows
    return details


def build():
    runs = {m:{s:run(m,s) for s in SCENARIOS} for m in PERIODS}
    cases = read_csv(DATA / "cases.csv")[1:]
    expected = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))
    scores = {k:dict(total=0, correct=0) for k in ("answer","clarify","block")}
    for month, group in runs.items():
        for mode, report in group.items():
            for question, metric in cases:
                output = answer(report, question)
                bucket = "block" if mode != "clean" else ("clarify" if metric == "review" else "answer")
                scores[bucket]["total"] += 1
                reference = ({"route":"review","values":None} if bucket != "answer" else
                             {"route":metric,"values":expected[month][metric]})
                scores[bucket]["correct"] += int(output == reference)
    if any(s["correct"] != s["total"] for s in scores.values()):
        raise ValueError("One or more acceptance fixtures failed")
    payload = {"runs":runs, "rules":RULES, "scores":scores,
               "queries":{p.stem:p.read_text(encoding="utf-8") for p in sorted((ROOT/"sql").glob("*.sql"))}}
    encoded = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False)
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/audit.json").write_text(encoded+"\n", encoding="utf-8")
    template = (ROOT / "web/template.html").read_text(encoding="utf-8")
    details = json.dumps(account_details(runs), separators=(",", ":"))
    html = template.replace("__LAB__", encoded.replace("<", r"\u003c"))
    html = html.replace("__DETAILS__", details.replace("<", r"\u003c"))
    (ROOT / "index.html").write_text(html, encoding="utf-8")
    return scores


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd")
    submit = commands.add_parser("stage")
    submit.add_argument("month", choices=PERIODS)
    submit.add_argument("--mode", choices=SCENARIOS, default="clean")
    review = commands.add_parser("review")
    review.add_argument("id", type=int)
    review.add_argument("choice", choices=["approved", "rejected"])
    review.add_argument("--by", required=True)
    view = commands.add_parser("approved")
    view.add_argument("month", choices=PERIODS)
    ask = commands.add_parser("ask")
    ask.add_argument("month", choices=PERIODS)
    ask.add_argument("question")
    args = parser.parse_args()
    path = ROOT / "build/history.sqlite"
    path.parent.mkdir(exist_ok=True)
    if args.cmd == "stage":
        result = run(args.month, args.mode)
        out = {"id":stage(path,result), "report":result}
    elif args.cmd == "review":
        decide(path,args.id,args.choice,args.by)
        out = {"id":args.id,"status":args.choice}
    elif args.cmd == "approved":
        out = approved(path,args.month)
    elif args.cmd == "ask":
        r = run(args.month)
        out = {"status":r["status"], "draft":answer(r, args.question)}
    else:
        out = build()
    print(json.dumps(out,indent=2))


if __name__ == "__main__":
    cli()
