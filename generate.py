"""Build the fixed, fictional subscription ledger from scratch."""
import csv
from pathlib import Path
from random import Random

DATA = Path(__file__).resolve().parent / "data"


def generate(folder=DATA):
    folder.mkdir(exist_ok=True, parents=True)
    rng = Random(1114)
    lines, tickets = [], []
    prices, terms = {}, {}
    for month, first, last in [("2025-01", 1, 240), ("2025-02", 13, 268), ("2025-03", 33, 305)]:
        for i in range(first, last + 1):
            key = str(10_000 + i)
            price = prices.get(i, rng.choice([1800, 2800, 4800, 6800]))
            if i in prices and rng.random() < .14:
                price = max(1800, price + rng.choice([-1000, 1000, 2000]))
            # Capture the fictional membership choice before emitting any charges.
            spans = terms.setdefault(key, [])
            if not spans or spans[-1][3] != price or spans[-1][2] != month:
                spans.append([key, month, None, price])
            spans[-1][2] = f"2025-{int(month[-2:]) + 1:02d}"
            prices[i] = price
            lines.append([month, key, "plan", price])
            if i % 3 == 0:
                lines.append([month, key, "extra", 600])
            if rng.random() < .2:
                lines.append([month, key, "credit", -500])
            for _ in range(rng.choices([0, 1, 2, 3], [50, 26, 16, 8])[0]):
                tickets.append([month, key, f"T{len(tickets)+1:04d}"])
    for name, columns, rows in [
        ("lines", ["month", "account", "kind", "cents"], lines),
        ("tickets", ["month", "account", "ticket_id"], tickets),
    ]:
        with (folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows([columns, *rows])
    return [span for group in terms.values() for span in group]


if __name__ == "__main__":
    generate()
