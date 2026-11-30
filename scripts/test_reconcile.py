"""Reconcile the SQL in sql/ with docs/reference_answers.json (Q60).

Runs every sql/*.sql against an in-memory copy of data/spendtrack.db (the file is not changed) and checks a set of
headline numbers against reference_answers.json, which reference_answers.py computes separately (its own SQL and Python). Also
checks that sql/ uses the window in scripts/config.py, that the answers describe the data the model loads, and
that the git-tracked answers file holds no item names.

Run: python scripts/test_reconcile.py   (exit code 1 on any mismatch)
"""

import csv
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

ROOT = config.ROOT
REF = json.loads((ROOT / "docs" / "reference_answers.json").read_text(encoding="utf-8"))
failures, passes = [], 0


def check(name, got, want, tol=0.01):
    global passes
    ok = (abs(float(got) - float(want)) <= tol) if isinstance(want, (int, float)) and not isinstance(want, bool) else got == want
    if ok:
        passes += 1
    else:
        failures.append(f"{name}: SQL/data gives {got!r}, reference_answers.json has {want!r}")


def run_sql_files(con):
    """Each file's last result as a list of dicts, keyed by file stem (the same statement split as run_sql.py)."""
    out = {}
    for f in sorted((ROOT / "sql").glob("*.sql")):
        sql = f.read_text(encoding="utf-8")
        cur = None
        for stmt in [s for s in sql.split(";") if s.strip() and not all(l.startswith("--") or not l.strip() for l in s.splitlines())]:
            cur = con.execute(stmt)
        if cur is not None and cur.description is not None:
            cols = [d[0] for d in cur.description]
            out[f.stem] = [dict(zip(cols, r)) for r in cur.fetchall()]
    return out


if not config.DB_PATH.is_file():
    sys.exit(f"{config.DB_PATH} is missing: run scripts/build_db.py first.")
src = sqlite3.connect(config.DB_PATH)
con = sqlite3.connect(":memory:")
src.backup(con)
src.close()
R = run_sql_files(con)
one = lambda sql, *a: con.execute(sql, a).fetchone()[0]

# 1. The window: sql/ and the data agree with scripts/config.py.
for f in sorted((ROOT / "sql").glob("*.sql")):
    for a, b in re.findall(r"BETWEEN '(\d{4}-\d{2})' AND '(\d{4}-\d{2})'", f.read_text(encoding="utf-8")):
        check(f"{f.name} window", (a, b), (config.WINDOW_START, config.WINDOW_END))
check("reference window", tuple(REF["_meta"]["window"]), (config.WINDOW_START, config.WINDOW_END))
check("reference full months", REF["F01_typical_month"]["window"], f"{config.WINDOW_START} to {config.WINDOW_END}")
patchy, same = REF["F04_mix_shift"]["patchy_months"], REF["F04_mix_shift"]["same_day_months"]
mix = (ROOT / "sql" / "08_mix_shift.sql").read_text(encoding="utf-8")
check("08 month counts come from dim_date (no typed divisor)", bool(re.search(r"/ \d+\.0", mix)), False)
check("months, before and after", (len(patchy), len(same)), (8, 6))

# 2. The answers describe the data the Power BI model loads (the fingerprint build_pbip.py checks).
with open(config.MODEL_DIR / "fact_entries.csv", encoding="utf-8", newline="") as fh:
    rows = list(csv.DictReader(fh))
check("_meta.entries", len(rows), REF["_meta"]["entries"])
check("_meta.last_day", max(r["day"] for r in rows), REF["_meta"]["last_day"])
check("_meta.data_sha256", config.data_fingerprint(), REF["_meta"]["data_sha256"])
check("_meta.backup_sha256", dict(con.execute("SELECT key, value FROM meta").fetchall())["backup_sha256"], REF["_meta"]["backup_sha256"])

# 3. Headline numbers: SQL files against the Python answers.
o = R["01_overview"][0]
F01 = REF["F01_typical_month"]
check("01 months", o["months"], F01["months"])
check("01 total spend", o["total_spend"], F01["total"])
check("01 average month", o["avg_monthly_spend"], F01["mean"])
check("01 lowest month", o["lowest_month"], F01["lowest"])
check("01 highest month", o["highest_month"], F01["highest"])
# Investing is checked as a share of money logged (Q6): the reference file holds no S$ for it.
check("01 invested share of money logged", round(100 * o["total_invested"] / (o["total_invested"] + o["total_spend"]), 1),
      REF["F09_investing"]["share_of_outflow_pct"], 0.05)

cats = {r["category"]: r for r in R["02_category_mix"]}
for c in REF["F02_where_it_goes"]["categories"]:
    check(f"02 {c['category']} share", cats[c["category"]]["pct_of_spend"], c["share_pct"], 0.05)
    check(f"02 {c['category']} a month", cats[c["category"]]["avg_per_month"], c["per_month"])

m3 = R["03_month_over_month"]
check("03 first 3-month average", m3[2]["rolling_3m"], REF["F03_trend"]["rolling_3m_first"])
check("03 last 3-month average", m3[-1]["rolling_3m"], REF["F03_trend"]["rolling_3m_last"])

for r in R["04_day_of_week"]:
    check(f"04 {r['dow_name']} a day", r["avg_spend"], REF["F05_weekdays"]["avg_per_calendar_day"][r["dow_name"]])

INF = REF["F07_budgets"]["in_force"]
inf_budget = {r["category"]: r["budget"] for r in INF["by_category"]}
for r in R["02_category_mix"]:   # only categories with spending appear in 02
    check(f"02 {r['category']} budget in force", r["budget"], inf_budget.get(r["category"]))

# Repeat purchases: sql/05 and sql/05b group them with the same key as reference_answers.py (flags, then label).
hab = next(r for r in R["05_habits_vs_one_offs"] if r["pattern"].startswith("habit"))
check("05 habit count", hab["items"], REF["F11_habits"]["habit_count"])
check("05 habit share of spend", hab["pct_of_spend"], REF["F11_habits"]["habit_share_pct"], 0.05)
top = {(r["label"], r["category"]): r for r in R["05b_top_habits"]}
for h in REF["F11_habits"]["top"]:
    check(f"05b {h['label']} a month", top[(h["label"], h["category"])]["per_month"], h["per_month"])
    check(f"05b {h['label']} months", top[(h["label"], h["category"])]["months_seen"], h["months"])
check("05b ride-hailing a month, window", top[("Ride-hailing", "Transportation")]["per_month"], REF["EVIDENCE"]["ride_hailing"]["per_month_window"])

# Budgets (Q19, Q20, Q22): every month against the budget in force, over the categories in budget totals.
b06 = {r["category"]: r for r in R["06_budget_vs_actual"]}
check("06 budget categories", sorted(b06), sorted(INF["category_names"]))
check("06 in-force budget total", sum(r["budget"] for r in b06.values()), INF["budget_total"])
for r in INF["by_category"]:
    check(f"06 {r['category']} months over, window", b06[r["category"]]["months_over"], r["months_over"])
    check(f"06 {r['category']} months over, recent", b06[r["category"]]["months_over_recent"], r["months_over_recent"])

check("07 top 10% share", R["07_concentration"][0]["pct_of_spend"], REF["A03_concentration"]["top10pct_share"], 0.05)

shift = {r["category"]: r for r in REF["F04_mix_shift"]["per_month_by_period"]}
for r in R["08_mix_shift"]:
    check(f"08 {r['category']} before", r["per_month_sep_apr"], round(shift[r["category"]]["patchy"]), 0.5)
    check(f"08 {r['category']} after", r["per_month_may_oct"], round(shift[r["category"]]["same_day"]), 0.5)

# Owner decision (27 Nov 2026): more days logged explain about half of the rise, as a range. sql/09 against the Python.
LOG_EST = REF["EVIDENCE"].get("logging_estimate")
check("09 logging estimate in sql/ and in reference_answers.json", ("09_logging_estimate" in R, LOG_EST is not None), (True, True))
if "09_logging_estimate" in R and LOG_EST:
    s09 = R["09_logging_estimate"][0]
    for col, key in (("extra_logged_days", "extra_logged_days_a_month"), ("small_per_logged_day_before", "small_spend_per_logged_day_before"),
                     ("small_per_logged_day_after", "small_spend_per_logged_day_after"), ("extra_big_buys", "extra_big_buys_a_month"),
                     ("avg_big_buy_after", "avg_big_buy_after"), ("low", "low"), ("high", "high"), ("rise", "net_rise")):
        check(f"09 {col}", s09[col], LOG_EST[key])
    for col in ("low_pct", "high_pct"):
        check(f"09 {col}", s09[col], LOG_EST[col], 0.05)
    check(f"09 the rise is the report's S${LOG_EST['net_rise']:,.0f}", LOG_EST["net_rise"], REF["EVIDENCE"]["rise_split"]["net_rise"], 0.02)
    check("09 0 < low <= high < rise", 0 < LOG_EST["low"] <= LOG_EST["high"] < LOG_EST["net_rise"], True)
    check("09 the parts add up to the rise", round(LOG_EST["low"] + LOG_EST["either"] + LOG_EST["rest"], 2), LOG_EST["net_rise"], 0.02)
    # Allowing for chance (closing review, 27 Nov 2026): the months-resampled range of the low end must bracket it.
    lo95, hi95 = (LOG_EST.get("low_ci95") or [None, None])[:2]
    check("09 resampling range of the low end is present", all(isinstance(v, (int, float)) for v in (lo95, hi95)), True)
    if all(isinstance(v, (int, float)) for v in (lo95, hi95)):
        check("09 resampling range brackets the low end", 0 < lo95 < LOG_EST["low"] < hi95, True)
    # Page 4's caveat: days with an entry kept rising after May. The counts a month, recomputed here.
    check("09 days with an entry in each month since May",
          [one("SELECT COUNT(DISTINCT f.day) FROM fact_entries f JOIN dim_date d USING (day) WHERE d.month = ?", m) for m in same],
          LOG_EST.get("logged_days_by_month_after"))
SQL09 = ROOT / "sql" / "09_logging_estimate.sql"
if SQL09.exists():   # the size threshold typed in sql/09 is the one in scripts/config.py
    check("09 big-purchase threshold is BIG_PURCHASE",
          set(re.findall(r"amount\s*(?:>=|<)\s*(\d+(?:\.\d+)?)", SQL09.read_text(encoding="utf-8"))), {str(config.BIG_PURCHASE)})

# 4. The 26 Nov 2026 decision numbers, recomputed in SQL from the model's flags and budgets.
J = "FROM fact_entries f JOIN dim_date d USING (day)"
SPEND = "f.flow = 'spend' AND d.full_month = 1"
RECENT = "d.logging_period = 'Same-day logging'"
n_same = len(same)
DEC, EV = REF["EVIDENCE"]["decision"], REF["EVIDENCE"]
check("big purchases (S$45 or more)", one(f"SELECT COUNT(*) {J} WHERE {SPEND} AND f.amount >= ?", config.BIG_PURCHASE),
      REF["A02_ticket_distribution"]["big_purchases"]["count"])
# Page 1 (design pass): days with a big buy against days with only smaller buys, a month in each period.
for per, key, n_m in (("Patchy logging", "before", len(patchy)), ("Same-day logging", "after", len(same))):
    kinds = con.execute(f"SELECT f.day, MAX(f.amount >= ?) {J} WHERE {SPEND} AND d.logging_period = ? GROUP BY f.day",
                        (config.BIG_PURCHASE, per)).fetchall()
    check(f"days with a big buy a month, {key}", round(sum(1 for _, b in kinds if b) / n_m, 2),
          EV["logged_days_by_kind"][key]["big_buy_days_a_month"])
    check(f"days with only smaller buys a month, {key}", round(sum(1 for _, b in kinds if not b) / n_m, 2),
          EV["logged_days_by_kind"][key]["small_only_days_a_month"])
# Page 4 (design pass): big buys held steady in number but cost more each.
for per, key in (("Patchy logging", "before"), ("Same-day logging", "after")):
    check(f"average big purchase, {key}", round(one(f"SELECT AVG(f.amount) {J} WHERE {SPEND} AND f.amount >= ? AND d.logging_period = ?",
                                                 config.BIG_PURCHASE, per), 2),
          EV["size_groups"]["S$45 or more"][f"avg_purchase_{key}"])
check("ride-hailing a month, May-Oct", round(one(f"SELECT SUM(f.amount) {J} WHERE {SPEND} AND {RECENT} AND f.is_ride_hailing = 1") / n_same, 2),
      DEC["ride_hailing_recent_a_month"])
days = one(f"SELECT COUNT(*) FROM dim_date d WHERE d.full_month = 1 AND {RECENT}")
check("ride-hailing trips a week, May-Oct", round(one(f"SELECT COUNT(*) {J} WHERE {SPEND} AND {RECENT} AND f.is_ride_hailing = 1") / (days / 7), 2),
      DEC["ride_hailing_trips_a_week_recent"])
disc = ", ".join(f"'{c}'" for c in config.DISCRETIONARY)
check("discretionary big buys S$ a month, May-Oct",
      round(one(f"SELECT SUM(f.amount) {J} WHERE {SPEND} AND {RECENT} AND f.amount >= {config.BIG_PURCHASE} AND f.category IN ({disc})") / n_same, 2),
      DEC["discretionary_big_spend_recent_a_month"])
check("fast food orders, window", one(f"SELECT COUNT(*) {J} WHERE {SPEND} AND f.is_fast_food = 1"), EV["fast_food"]["orders_window"])
check("budgets in force, total", one("SELECT SUM(budget_in_force) FROM dim_category WHERE in_budget_total = 1"),
      REF["F07_budgets"]["in_force"]["budget_total"])
check("planned total", one("SELECT SUM(CASE category WHEN 'Food & Dining' THEN ? WHEN 'Subscriptions' THEN ? ELSE budget_in_force END) "
                           "FROM dim_category WHERE in_budget_total = 1", config.NEW_FOOD_BUDGET, config.NEW_SUBSCRIPTIONS_BUDGET), DEC["planned_total"])
F10 = REF["F10_this_month"]
so_far = one("SELECT SUM(amount) FROM fact_entries WHERE flow = 'spend' AND day BETWEEN ? AND ?", F10["month"] + "-01", F10["last_full_day"])
check("month so far, full days", round(so_far, 2), F10["spent_so_far"])
check("pace", round(so_far / F10["days_elapsed"] * F10["days_in_month"], 2), F10["run_rate"])
for key, months in (("patchy", patchy), ("same_day", same)):
    inv = one(f"SELECT SUM(f.amount) {J} WHERE f.flow = 'saving' AND d.month BETWEEN ? AND ?", months[0], months[-1]) or 0
    sp = one(f"SELECT SUM(f.amount) {J} WHERE f.flow = 'spend' AND d.month BETWEEN ? AND ?", months[0], months[-1])
    check(f"investing share, {key}", round(100 * inv / (inv + sp), 1), REF["F09_investing"][f"share_of_money_logged_{key}_pct"])

# Headline numbers the report prints, recomputed here in SQL (page 8 says they are checked in both SQL and Python).
A01, A05R, BIGR, SGR = REF["A01_volume_vs_price"], REF["A05_data_quality"], REF["A02_ticket_distribution"]["big_purchases"], EV["size_groups"]
_spend = one(f"SELECT SUM(f.amount) {J} WHERE {SPEND}")
check("purchases in the window", one(f"SELECT COUNT(*) {J} WHERE {SPEND}"), REF["A02_ticket_distribution"]["purchases"])
check("big buys, share of purchases", round(100 * BIGR["count"] / one(f"SELECT COUNT(*) {J} WHERE {SPEND}"), 1), BIGR["share_of_purchases_pct"])
check("big buys, share of spend", round(100 * one(f"SELECT SUM(f.amount) {J} WHERE {SPEND} AND f.amount >= ?", config.BIG_PURCHASE) / _spend, 1),
      BIGR["share_of_spend_pct"])
for per, key, side, n_m in (("Patchy logging", "patchy", "before", len(patchy)), ("Same-day logging", "same_day", "after", len(same))):
    check(f"purchases a month, {key}", round(one(f"SELECT COUNT(*) {J} WHERE {SPEND} AND d.logging_period = ?", per) / n_m, 1), A01[f"purchases_{key}"])
    check(f"big-buy spend a month, {side}",
          round(one(f"SELECT SUM(f.amount) {J} WHERE {SPEND} AND f.amount >= ? AND d.logging_period = ?", config.BIG_PURCHASE, per) / n_m, 2),
          SGR["S$45 or more"][f"spend_a_month_{side}"])
for per, key, n_m in (("Patchy logging", "patchy", len(patchy)), ("Same-day logging", "same_day", len(same))):
    check(f"spend a month, {key}", round(one(f"SELECT SUM(f.amount) {J} WHERE {SPEND} AND d.logging_period = ?", per) / n_m, 2),
          A01[f"spend_{key}"])
check("the rise as a share of the before average", round(100 * (A01["spend_same_day"] / A01["spend_patchy"] - 1), 1), EV["rise_split"]["net_rise_pct"])
check("subscriptions months over the new budget, last 6",
      sum(one(f"SELECT COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND d.month = ? AND f.category = 'Subscriptions'", m)
          > config.NEW_SUBSCRIPTIONS_BUDGET for m in same), EV["decision"]["subscriptions_months_over_new_budget_last6"])
check("same-day share, May to Oct (batch excluded)",
      round(one(f"SELECT 100.0 * SUM(f.log_timing = 'Same day') / COUNT(*) {J} WHERE d.month BETWEEN ? AND ? AND f.log_timing <> 'Batch-entered'",
                same[0], same[-1]), 1), A05R["same_day_pct_may_oct26"])
_by_month = {m: round(one(f"SELECT 100.0 * SUM(f.log_timing = 'Same day') / COUNT(*) {J} WHERE d.month = ?", m), 1) for m in patchy + same}
check("same-day share by month, range before May", [min(_by_month[m] for m in patchy), max(_by_month[m] for m in patchy)],
      A05R.get("same_day_pct_range_before"))
check("same-day share by month, range since May", [min(_by_month[m] for m in same), max(_by_month[m] for m in same)],
      A05R.get("same_day_pct_range_after"))
check("the costliest day's share of spending", max(r["pct_of_spend"] for r in R["04_day_of_week"]), EV["top_day_share_pct"], 0.05)
check("discretionary big buys, share of spending",
      round(100 * one(f"SELECT SUM(f.amount) {J} WHERE {SPEND} AND f.amount >= {config.BIG_PURCHASE} AND f.category IN "
                      f"({', '.join(chr(39) + c + chr(39) for c in config.DISCRETIONARY)})") / _spend, 1), EV["discretionary_big_share_pct"])
# The forecast: the average of the last 3 window months, and its walk-forward test on the last 8 (page 6).
_ms = [m for (m,) in con.execute("SELECT DISTINCT month FROM dim_date WHERE full_month = 1 ORDER BY month")]
_mspend = {m: one(f"SELECT COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND d.month = ?", m) for m in _ms}
check("forecast = average of the last 3 months", round(sum(_mspend[m] for m in _ms[-3:]) / 3, 2), REF["F08_forecast"]["forecast"], 0.05)
_tests = [(_mspend[m], sum(_mspend[x] for x in _ms[i - 3:i]) / 3) for i, m in enumerate(_ms) if i >= len(_ms) - 8]
_mae = sum(abs(a - p) for a, p in _tests) / len(_tests)
check("forecast: typical miss over 8 test months", round(_mae, 2), REF["A08_forecast_accuracy"]["mae"])
check("forecast: months inside the typical range", sum(abs(a - p) <= _mae for a, p in _tests), EV["forecast"]["held_within_typical_error"])
check("forecast: months it ran low", sum(p < a for a, p in _tests), EV["forecast"]["months_forecast_low"])
check("food months over the new budget, last 6",
      sum(one(f"SELECT COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND d.month = ? AND f.category = 'Food & Dining'", m) > config.NEW_FOOD_BUDGET
          for m in same), EV["decision"]["food_months_over_new_budget_last6"])

# Change 1 is judged on both new budgets (MEMO, monthly_check.py): the months since May over either, recomputed here.
_c1 = 0
for m in same:
    _food = one(f"SELECT COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND d.month = ? AND f.category = 'Food & Dining'", m)
    _subs = one(f"SELECT COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND d.month = ? AND f.category = 'Subscriptions'", m)
    _c1 += _food > config.NEW_FOOD_BUDGET or _subs > config.NEW_SUBSCRIPTIONS_BUDGET
check("change 1: months since May over either new budget", _c1, DEC.get("change1_months_over_either_last6"))

# The trial rule (D, Q40) as monthly_check.py applies it: keep a rule met in at least 2 of the 3 months; change or drop it
# as soon as 2 of 3 can no longer be met (any 2 misses, not only 2 in a row); otherwise it is undecided.
import monthly_check  # noqa: E402
for marks, want in (([], "undecided"), ([True], "undecided"), ([False], "undecided"), ([True, True], "keep it"),
                    ([True, False], "undecided"), ([False, False], "change or drop it"), ([False, True, False], "change or drop it"),
                    ([True, False, True], "keep it"), ([True, False, False], "change or drop it")):
    got = monthly_check.trial_status(marks, 3) if hasattr(monthly_check, "trial_status") else None
    check(f"trial rule for {marks}", (got or "").split(" (")[0], want)

# 5. Privacy (Q2): the git-tracked answers file carries no item names, only labels and flags.
text = json.dumps(REF, ensure_ascii=False).lower()
labels = {l.lower() for (l,) in con.execute("SELECT DISTINCT display_label FROM fact_entries UNION SELECT category FROM dim_category")}
leaks = [i for (i,) in con.execute("SELECT DISTINCT LOWER(TRIM(item)) FROM fact_entries") if len(i) >= 4 and i not in labels and f'"{i}"' in text]
check("item names in reference_answers.json", len(leaks), 0)
allowed = config.allowed_words()
anywhere = [i for (i,) in con.execute("SELECT DISTINCT LOWER(TRIM(item)) FROM fact_entries")
            if len(i) >= 4 and i not in labels and i not in allowed and re.search(r"(?<![a-z])" + re.escape(i) + r"(?![a-z])", text)]
check("item names anywhere in reference_answers.json's text (count only)", len(anywhere), 0)
# No single purchase and no grand total: the keys that held them must not come back.
for key in ("top5", "total_amount", "subscriptions_big_charges", "spend_total_by_month", "top10pct_min_amount", "big_buys_by_category", "biggest_category_changes"):
    check(f"{key} is not in reference_answers.json", f'"{key}"' in text, False)
# Q6: investing only as shares. LF only, like every file the build writes.
check("S$ investing keys in reference_answers.json", sorted(k for k in REF["F09_investing"] if not (k.endswith("_pct") or k == "question")), [])
check("carriage returns in reference_answers.json", (ROOT / "docs" / "reference_answers.json").read_bytes().count(b"\r"), 0)

print(f"{passes} checks passed, {len(failures)} failed")
for f in failures:
    print("  FAIL", f)
sys.exit(1 if failures else 0)
