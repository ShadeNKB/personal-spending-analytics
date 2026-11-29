"""The monthly check page 7 promises (Q50): the three tracking numbers for the latest full month, against their targets.

Reads data/spendtrack.db (build it first: build_db.py, or refresh.py which runs everything) and the targets in
docs/reference_answers.json, which are computed on the pinned May to Oct 2026 baseline and do not move.

Run: python scripts/monthly_check.py [YYYY-MM]   (default: the latest month the data covers in full)
"""

import calendar
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

ROOT = config.ROOT


def month_label(m):
    return f"{calendar.month_abbr[int(m[5:])]} {m[:4]}"


def numbers(con, month):
    """The three tracking numbers (and change 1's two budgets) for one month."""
    one = lambda sql, *a: con.execute(sql, a).fetchone()[0]
    J = "FROM fact_entries f JOIN dim_date d USING (day) WHERE f.flow = 'spend' AND d.month = ?"
    disc = ", ".join(f"'{c}'" for c in config.DISCRETIONARY)
    days = calendar.monthrange(int(month[:4]), int(month[5:]))[1]
    return {
        "food": one(f"SELECT COALESCE(SUM(f.amount), 0) {J} AND f.category = 'Food & Dining'", month),
        "subscriptions": one(f"SELECT COALESCE(SUM(f.amount), 0) {J} AND f.category = 'Subscriptions'", month),
        "discretionary": one(f"SELECT COALESCE(SUM(f.amount), 0) {J} AND f.amount >= ? AND f.category IN ({disc})", month, config.BIG_PURCHASE),
        "ride": one(f"SELECT COALESCE(SUM(f.amount), 0) {J} AND f.is_ride_hailing = 1", month),
        "trips_a_week": one(f"SELECT COUNT(*) {J} AND f.is_ride_hailing = 1", month) / (days / 7),
    }


def verdicts(n, dec):
    """Met (True) or missed (False), per change. Change 1 meets its target when neither budget is exceeded."""
    return {
        "1 Budget what it costs": n["food"] <= dec["new_food_budget"] and n["subscriptions"] <= dec["new_subscriptions_budget"],
        "2 24-hour pause": n["discretionary"] < dec["discretionary_big_spend_target"],
        "3 Fewer ride-hailing trips": n["ride"] < dec["ride_hailing_target"],
    }


def trial_status(marks, n_months=len(config.TRIAL_MONTHS)):
    """The trial rule (D, Q40): keep a rule met in at least 2 of the 3 months; change or drop it as soon as 2 of 3 can no
    longer be met (any 2 misses, in any order); otherwise it is still undecided."""
    met, months_left = sum(marks), n_months - len(marks)
    if met >= 2:
        return "keep it"
    if met + months_left < 2:
        return "change or drop it (2 of 3 can no longer be met)"
    return "undecided"


def main(argv):
    if not config.DB_PATH.is_file():
        sys.exit(f"{config.DB_PATH} is missing: run scripts/build_db.py first.")
    con = sqlite3.connect(config.DB_PATH)
    dec = json.loads((ROOT / "docs" / "reference_answers.json").read_text(encoding="utf-8"))["EVIDENCE"]["decision"]
    complete = [m for (m,) in con.execute("SELECT DISTINCT month FROM dim_date WHERE month_complete = 1 ORDER BY month")]
    if not complete:
        sys.exit("The data covers no full month yet.")
    month = argv[1] if len(argv) > 1 else complete[-1]
    if month not in complete:
        sys.exit(f"{month} is not a full month in this data (full months: {complete[0]} to {complete[-1]}).")
    meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
    n = numbers(con, month)
    ok = verdicts(n, dec)
    k = dec["ride_hailing_max_trips_a_week"]
    stage = ("a trial month" if month in config.TRIAL_MONTHS else "before the trial" if month < config.TRIAL_MONTHS[0] else "after the trial")
    word = lambda b: "met" if b else "MISSED"
    print(f"Monthly check: {month_label(month)} ({stage}; data to {meta['last_full_day']}, backup {meta['backup']})")
    print(f"  1 Budget what it costs   food S${n['food']:,.0f} (budget S${dec['new_food_budget']}), "
          f"subscriptions S${n['subscriptions']:,.0f} (budget S${dec['new_subscriptions_budget']})  -> {word(ok['1 Budget what it costs'])}")
    print(f"  2 24-hour pause          S${n['discretionary']:,.0f} on discretionary buys of S${config.BIG_PURCHASE} or more "
          f"(aim under S${dec['discretionary_big_spend_target']})  -> {word(ok['2 24-hour pause'])}")
    print(f"  3 Fewer ride-hailing     S${n['ride']:,.0f} (aim under S${dec['ride_hailing_target']}); "
          f"{n['trips_a_week']:.1f} trips a week (rule: at most {k})  -> {word(ok['3 Fewer ride-hailing trips'])}")
    # The trial so far, and the decision rule (D, Q40).
    done = [m for m in config.TRIAL_MONTHS if m in complete]
    if done:
        print(f"Trial so far ({', '.join(month_label(m) for m in done)}; decision on {config.DECISION_DATE}):")
        for change in ok:
            marks = [verdicts(numbers(con, m), dec)[change] for m in done]
            print(f"  {change:<26} met {sum(marks)} of {len(done)}: {trial_status(marks)}")


if __name__ == "__main__":
    main(sys.argv)
