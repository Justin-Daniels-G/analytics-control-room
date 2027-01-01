# Analytics Control Room

**[Open live demo](https://justin-daniels-g.github.io/Justin-Daniels-G/controls.html)** · [Download interactive HTML](https://github.com/Justin-Daniels-G/analytics-control-room/raw/refs/heads/main/index.html) · [Download source and tests](https://github.com/Justin-Daniels-G/analytics-control-room/archive/refs/heads/main.zip)

**Can you trust a revenue change when the SQL ran successfully?** A join overstated March billings by $3,168 even though the result had one row per account. After correcting the join, I reconciled the $1,037 increase from February to March. This exercise uses three months of fictional membership billing.

![A join tripled one bill from $24 to $72 and raised the March total from $11,380 to $14,548.](results.svg)

Compare the [faulty join](sql/fanout.sql) with the [corrected query](sql/report.sql). Both return one row per account and month. Only the second preserves the original totals.

The browser demo replays twelve saved runs. Its account ledger uses the synthetic billing lines and SQL results. The build checks that the number of mismatches and the sum of their dollar differences match the audit for each affected run. The Python version executes the actual SQL and stores review decisions in a local SQLite database.

## Trace the billing error

1. Start on March’s **Faulty ticket join**. The candidate shows $14,548. A separate sum of billing lines gives $11,380. The difference is $3,168. These are fictional billings.
2. Use the account ledger to compare the 89 March mismatches. The join inflated 61 bills. In 28 other accounts only the ticket count changed. Start with 10045. Its $18 plan and $6 extra join with three tickets. Six rows enter the aggregate. The query turns $24 into $72 and counts six tickets instead of three. Even the faulty output has one row per account after grouping, so checking output uniqueness alone would miss this. Choose 10037 to see a $63 bill that still balances while the ticket count doubles.
3. Select **View corrected report**. Open the SQL panel. Each source now has one row per account and month before the join. February billings of $10,343 increased by $1,037. New members added $1,418 and departures removed $731. Higher and lower bills for continuing members contributed another $350 net.
4. Ask **Did tickets cause churn?** The system routes the question to review. A billing reconciliation can describe which balances moved. Establishing why someone left requires other evidence.
5. Choose **Churn rate** and approve the clean report. Switch to **Credit sign error**. The new run fails while the approved March figure stays available. Browser decisions reset on reload. Use the CLI for persistent history.

## When the total is right and the bills are wrong

Choose **Swapped plan charges** for March. Member 10033 should pay $38 for the plan and gets charged $18. Member 10034 has the opposite error. Both the row count and the $11,380 monthly total still match. [The enrollment check](sql/enrollments.sql) compares each plan line against [a separate membership register](data/enrollments.csv) and blocks the report before the reporting query runs. A previously approved report remains available.

The register holds 372 fictional membership periods. The first month counts and the end month is excluded. The check rejects overlapping terms, missing plan charges, unrecognized accounts and incorrect amounts. It checks the plan component only. Separate controls cover credits and extras at the aggregate level.

The simulation records membership choices before emitting charge lines. Both use the same seeded choices. The register stays fixed during normal rebuilds and the comparison never derives expected charges from the current bill. This catches a later swap, but an error in the shared simulation could affect both files.

## How the safeguards work

- [Inputs](data/) contain fictional charge lines and support tickets. Signed integer cents preserve credits. Each billed member has a plan. Each account can have at most one line of each type per month in this simplified contract.
- [Python pipeline](src/pipeline.py) checks file structure, reporting periods, IDs, signs and source totals. It compares previous-month account balances with a pinned history. The historical comparison detects swapped amounts even if totals still match.
- [Candidate SQL](sql/report.sql) aggregates separately before joining. An [independent control query](sql/check.sql) totals the original sources. A separate Python ledger reconciles each proposed account balance and ticket count. The analytical connection is query-only after fixture loading.
- [Movement bridge](src/pipeline.py) reconciles new, departing and continuing members to the cent. An account absent from the previous month counts as a join. An account present only in the previous month counts as a departure. Churn is departures divided by previous-month members. Net billing is the sum of charges and credits, before collection timing or accounting recognition.
- [Review history](src/review.py) permits one decision per pending run. The approved view uses the highest approved run ID for that reporting month. New blocked or rejected attempts cannot supersede an approval. Reviewer names are self-reported. This local prototype has no identity provider, multi-user permissions or external publishing.
- [Question routing](data/questions.json) normalizes punctuation and case, then matches fixed phrases. It never executes user text as SQL. The supported measures are net billing, active members and churn. Unsupported wording, combined measures and causal requests go to review. No LLM, agent or hosted API is required.

## Acceptance evidence

The [run report](reports/audit.json) includes every check, query and decision state before approval. The [28 scripted prompts](data/cases.csv) run on February and March in six scenarios. The incident fixtures are intentional.

| Check | Passed | Meaning |
|---|---:|---|
| Supported questions on clean inputs | 30 / 30 | Route and structured numbers match pinned answers |
| Unsupported questions on clean inputs | 26 / 26 | Returned no figures and requested review |
| Requests in five faulty scenarios | 280 / 280 | Withheld the business answer |

These are repeatable acceptance checks on known examples. They do not estimate free-form language performance. Diagnostic amounts are shown only in the incident panel. The returned business summary is empty for blocked runs.

## Reproduce

Use Python 3.12. No Python dependencies need installation. In Windows PowerShell, run these commands from this folder. On macOS or Linux substitute python3 for py.

```powershell
py -m unittest discover -s tests -v
py run.py
py run.py ask 2025-03 "Why did revenue change?"
py run.py stage 2025-03
```

Read the staged result and use its returned ID. On a fresh database the first ID is 1.

```powershell
py run.py review 1 approved --by DemoReviewer
py run.py stage 2025-03 --mode fanout
py run.py approved 2025-03
```

Use rejected instead of approved to reject a pending run. Available incident names are fanout, regression, stale, duplicate and swap. Review history stays in build/history.sqlite, excluded from Git. The ask command generates a draft and does not read or modify approvals. Each monthly run is explicitly started. No background scheduler is installed.

Run `node tests/dashboard.cjs` for the optional interaction checks with stubbed browser controls. The checks exercise routing and state transitions without rendering CSS. The GitHub Actions configuration runs both suites and checks regenerated artifacts on push or pull request.

The raw generator, `generate.py`, recreates the charge and ticket CSVs with seed 1114. Enrollment terms, reference history, monthly controls and expected answers stay fixed so a change to the generator cannot silently update the test expectations. The exercise is intentionally limited to three fixed input months and two reporting periods. Future periods require new source records and reviewed controls.

Run `python scripts/figure.py` after rebuilding the report to refresh the chart above.

Justin Gallegos · Analytics Control Room 1.0 · Synthetic data only
