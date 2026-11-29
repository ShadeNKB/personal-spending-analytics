"""Make a SpendTrack backup of invented spending, so anyone can run the pipeline without the author's data.

Nothing here comes from a real person: every name, amount, date and budget is drawn from the lists below with a fixed
seed, so the file is the same on every machine. It has the features the analysis looks for: two logging periods, a batch
typed in late, a costly weekday, a few big buys that carry the total, a mix shift in May 2026, one trip, part months at
both ends.

Run:    python scripts/make_sample_data.py [seed]
Output: sample/spendtrack-sample.json (gitignored), read by: python scripts/build_db.py sample/spendtrack-sample.json
"""

from __future__ import annotations

import datetime as dt
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sample" / "spendtrack-sample.json"
SEED = 2026
FIRST, LAST, EXPORT = dt.date(2025, 8, 4), dt.date(2026, 11, 20), "2026-11-21T10:30:00+08:00"
BETTER_LOGGING = dt.date(2026, 5, 1)
BATCH_FOR, BATCH_DAY = dt.date(2025, 10, 20), dt.date(2025, 10, 26)   # some older entries were typed in on this day

# category -> (entries a week before May 2026, after, [(item, low, high)])
PLAN = {
    "Food & Dining": (3.6, 6.8, [("Noodles", 4, 8), ("Chicken rice", 4, 7), ("Coffee", 2, 7), ("Dinner with friends", 18, 45), ("McDonald's", 7, 14)]),
    "Transportation": (1.6, 1.8, [("Grab ride", 7, 22), ("Bus and train top-up", 10, 20)]),
    "Groceries": (0.6, 0.9, [("Weekly groceries", 18, 48)]),
    "Shopping": (0.7, 1.0, [("Clothes", 20, 70), ("Household things", 8, 35), ("Electronics", 60, 220)]),
    "Gaming": (1.2, 0.5, [("In-game purchase", 5, 50)]),
    "Social & Leisure": (0.5, 0.7, [("Cinema", 12, 18), ("Sports court", 8, 20)]),
    "Healthcare": (0.1, 0.1, [("Clinic visit", 30, 90)]),
    "Grooming": (0.3, 0.3, [("Haircut", 12, 28)]),
    "Entertainment": (0.3, 0.0, [("Concert ticket", 40, 120)]),
}
BUDGETS = {"Food & Dining": 260, "Transportation": 140, "Shopping": 180, "Gaming": 90, "Social & Leisure": 70, "Healthcare": 40,
           "Grooming": 35, "Subscriptions": 60, "Travel": 120, "Groceries": 110, "Entertainment": 60, "Investment": 250}


def make(seed: int = SEED) -> dict:
    rng = random.Random(seed)
    rows: list[dict] = []

    def add(day: dt.date, item: str, category: str, amount: float, kind: str = "expense") -> None:
        late = 0 if (rng.random() < 0.95 if day >= BETTER_LOGGING else rng.random() < 0.2) else rng.randint(1, 6)
        logged_day = BATCH_DAY if day < BATCH_FOR and rng.random() < 0.6 else min(day + dt.timedelta(days=late), LAST)
        logged = dt.datetime.combine(logged_day, dt.time(rng.randint(9, 22), rng.randint(0, 59)))
        row = {"id": f"s{len(rows) + 1:05d}", "itemName": item, "amount": round(amount, 2), "category": category, "day": day.isoformat(),
               "date": f"{day.isoformat()}T12:00:00", "notes": "", "createdAt": logged.isoformat() + "+08:00"}
        if kind != "expense":
            row["ext"] = {"kind": kind}
        rows.append(row)

    day = FIRST
    while day <= LAST:
        after = day >= BETTER_LOGGING
        if after or rng.random() < 0.72:   # before May 2026 whole days went unlogged
            for category, (before_rate, after_rate, items) in PLAN.items():
                rate = (after_rate if after else before_rate) / 7 * (1.7 if day.isoweekday() == 6 else 0.9)
                while rng.random() < rate:
                    item, low, high = rng.choice(items)
                    add(day, item, category, rng.triangular(low, high, low + (high - low) * 0.3) * (1.25 if day.isoweekday() == 6 else 1))
                    rate -= 1
        if day.day == 1:
            add(day, "Index fund", "Investment", 100 if after else 250)
            add(day, "Pay", "", 1000, "income")
        if day.day == 6 and day >= dt.date(2026, 4, 6):
            add(day, "Streaming", "Subscriptions", 12.9)
            add(day, "Software plan", "Subscriptions", rng.choice([25, 25, 110]))
        day += dt.timedelta(days=1)
    for d in range(18, 22):
        add(dt.date(2026, 9, d), "Trip", "Travel", rng.uniform(50, 120))
    add(dt.date(2026, 2, 20), "Returned clothes", "Shopping", 32.4, "refund")
    add(dt.date(2026, 6, 9), "Entered twice", "Food & Dining", 6.8)
    deleted = [rows[-1]["id"]]
    rows.sort(key=lambda r: (r["day"], r["id"]))
    return {"version": "sample", "exportDate": EXPORT, "expenses": rows, "categories": sorted(BUDGETS), "budgets": BUDGETS,
            "budgetUpdatedAt": {c: "2026-05-20T04:00:00.000Z" for c in BUDGETS}, "deletedIds": deleted}


def main() -> None:
    data = make(int(sys.argv[1]) if len(sys.argv) > 1 else SEED)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(data['expenses'])} invented entries, {FIRST} to {LAST}")


if __name__ == "__main__":
    main()
