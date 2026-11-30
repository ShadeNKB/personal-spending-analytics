"""Answer every dashboard question with SQL/Python, independently of Power BI.

Writes docs/reference_answers.json. The Power BI numbers are reconciled against this file.
Window: the full months of the pinned evidence window (scripts/config.py; dim_date.full_month = 1).
Spend = flow 'spend' (no refunds exist yet). The file is git-tracked, so it holds no item names: repeat purchases
appear under their generic display labels, and brands only as flags computed by build_db.py (Q2, Q3).
"""

import calendar
import csv
import json
import math
import sqlite3
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

ROOT = config.ROOT
if not config.DB_PATH.is_file():
    sys.exit(f"{config.DB_PATH} is missing: run scripts/build_db.py first.")
con = sqlite3.connect(config.DB_PATH)
q = lambda sql, *a: con.execute(sql, a).fetchall()
one = lambda sql, *a: con.execute(sql, a).fetchone()[0]
META = dict(q("SELECT key, value FROM meta"))

FULL = [m for (m,) in q("SELECT DISTINCT month FROM dim_date WHERE full_month = 1 ORDER BY month")]
WINDOW_MONTHS = [m for (m,) in q("SELECT DISTINCT month FROM dim_date WHERE month BETWEEN ? AND ? ORDER BY month", config.WINDOW_START, config.WINDOW_END)]
if FULL != WINDOW_MONTHS or not FULL or FULL[0] != config.WINDOW_START or FULL[-1] != config.WINDOW_END:
    raise SystemExit(f"The data does not cover the whole window {config.WINDOW_START} to {config.WINDOW_END} (full months: {FULL}).")
N = len(FULL)
PATCHY = [m for (m,) in q("SELECT DISTINCT month FROM dim_date WHERE full_month = 1 AND logging_period = 'Patchy logging' ORDER BY month")]
SAMEDAY = [m for (m,) in q("SELECT DISTINCT month FROM dim_date WHERE full_month = 1 AND logging_period = 'Same-day logging' ORDER BY month")]
SPEND = "f.flow = 'spend' AND d.full_month = 1"
J = "FROM fact_entries f JOIN dim_date d USING (day)"


def monthly(where="1=1"):
    got = dict(q(f"SELECT d.month, SUM(f.amount) {J} WHERE {SPEND} AND {where} GROUP BY d.month"))
    return {m: round(got.get(m, 0.0), 2) for m in FULL}


def mean_of(months, series):
    return round(sum(series[m] for m in months) / len(months), 2)


A = {}
tot = monthly()
vals = list(tot.values())
A["F01_typical_month"] = {
    "question": "How much do I spend in a typical month?",
    "mean": round(sum(vals) / N, 2), "median": round(st.median(vals), 2),
    "lowest": min(vals), "highest": max(vals), "months": N, "window": f"{FULL[0]} to {FULL[-1]}",
    "lowest_month": min(FULL, key=lambda m: tot[m]), "highest_month": max(FULL, key=lambda m: tot[m]), "total": round(sum(vals), 2),
}
cats = q(f"SELECT f.category, SUM(f.amount) {J} WHERE {SPEND} GROUP BY 1 ORDER BY 2 DESC")
total = sum(v for _, v in cats)
A["F02_where_it_goes"] = {
    "question": "Where does my money go?",
    "categories": [{"category": c, "per_month": round(v / N, 2), "share_pct": round(100 * v / total, 1)} for c, v in cats],
    "top3_share_pct": round(100 * sum(v for _, v in cats[:3]) / total, 1),
}
roll = [round(sum(vals[i - 2:i + 1]) / 3, 2) for i in range(2, N)]
A["F03_trend"] = {
    "question": "Am I spending more than before?",
    "rolling_3m_first": roll[0], "rolling_3m_last": roll[-1],
    "last_month": vals[-1], "prev_month": vals[-2], "mom_change_pct": round(100 * (vals[-1] / vals[-2] - 1), 1),
}
shift = []
for c, _ in cats:
    s = monthly(f"f.category = '{c.replace(chr(39), chr(39) * 2)}'")
    a, b = mean_of(PATCHY, s), mean_of(SAMEDAY, s)
    shift.append({"category": c, "patchy": a, "same_day": b, "change": round(b - a, 2)})
A["F04_mix_shift"] = {"question": "Which categories are growing or shrinking?", "patchy_months": PATCHY, "same_day_months": SAMEDAY, "per_month_by_period": sorted(shift, key=lambda r: -r["change"])}

wd = q(f"""SELECT d.dow, d.dow_name, COUNT(*) AS days, SUM(COALESCE(s.amt, 0)) FROM dim_date d
          LEFT JOIN (SELECT day, SUM(amount) amt FROM fact_entries WHERE flow = 'spend' GROUP BY day) s USING (day)
          WHERE d.full_month = 1 GROUP BY d.dow ORDER BY d.dow""")
A["F05_weekdays"] = {
    "question": "Which days of the week cost the most?",
    "avg_per_calendar_day": {name: round(v / n, 2) for _, name, n, v in wd},
    "weekend_share_pct": round(100 * sum(v for dow, _, _, v in wd if dow >= 6) / total, 1),
}
# How steady is the weekday pattern? Medians, and the dearest day's rank inside each month.
daily = q("""SELECT d.month, d.dow_name, COALESCE(s.amt, 0) FROM dim_date d
             LEFT JOIN (SELECT day, SUM(amount) amt FROM fact_entries WHERE flow = 'spend' GROUP BY day) s USING (day)
             WHERE d.full_month = 1""")
by_dow = {}
for _, name, amt in daily:
    by_dow.setdefault(name, []).append(amt)
avg_day = A["F05_weekdays"]["avg_per_calendar_day"]
top_day = max(avg_day, key=avg_day.get)
ranks = []
for m in FULL:
    in_month = {name: st.mean(a for mm, n, a in daily if mm == m and n == name) for name in by_dow}
    ranks.append(sorted(in_month, key=in_month.get, reverse=True).index(top_day) + 1)
others = [v for name, v in avg_day.items() if name != top_day]
A["F05_weekdays"].update({
    "top_day": top_day, "other_days_low": min(others), "other_days_high": max(others),
    "median_per_calendar_day": {name: round(st.median(by_dow[name])) for _, name, _, _ in wd},   # whole S$: a middle day is one real day
    "top_day_is_dearest_in_months": sum(r == 1 for r in ranks), "top_day_in_top2_in_months": sum(r <= 2 for r in ranks),
    "top_day_mean_without_3_biggest": round(st.mean(sorted(by_dow[top_day], reverse=True)[3:]), 2),
    "even_weekend_share_pct": round(100 * 2 / 7, 1),
})
# Is the dearest day's lead chance? Permutation test: shuffle the weekday labels across the calendar days
# 10,000 times (fixed seed, so it reproduces) and count how often the gap is at least as large as observed.
import random
amounts = [a for _, _, a in daily]
is_top = [n == top_day for _, n, _ in daily]
k = sum(is_top)
gap = lambda flags: st.mean(a for a, f in zip(amounts, flags) if f) - st.mean(a for a, f in zip(amounts, flags) if not f)
observed = gap(is_top)
rng, reps, hits = random.Random(2026), 10_000, 0
for _ in range(reps):
    pick = set(rng.sample(range(len(amounts)), k))
    hits += gap([i in pick for i in range(len(amounts))]) >= observed
A["F05_weekdays"]["permutation_test"] = {
    "statistic": f"mean spend per calendar day, {top_day} minus all other days", "observed_gap": round(observed, 2),
    "days": len(amounts), "top_days": k, "reshuffles": reps, "as_large_or_larger": hits, "p_value": round((hits + 1) / (reps + 1), 4),
    # Q35: the day was picked as the dearest of 7 after looking, so the p-value is multiplied by 7 (Bonferroni).
    "p_value_allowing_for_7_days": round(min(1.0, 7 * (hits + 1) / (reps + 1)), 4),
}
# The biggest purchase: its category and month are enough for the page text. Its amount is used below and never written,
# because this file holds no single purchase.
BIGGEST = q(f"SELECT f.category, f.amount, d.month {J} WHERE {SPEND} ORDER BY f.amount DESC, f.id LIMIT 1")[0]
A["F06_biggest_purchase"] = {"question": "Which category and month held my biggest purchase?", "category": BIGGEST[0], "month": BIGGEST[2]}
over = []
for c, budget in q("SELECT category, monthly_budget FROM dim_category WHERE monthly_budget > 1 AND category <> 'Investment'"):
    s = monthly(f"f.category = '{c.replace(chr(39), chr(39) * 2)}'")
    over.append({"category": c, "budget": budget, "avg": round(sum(s.values()) / N, 2), "months_over": sum(v > budget for v in s.values())})
# app_budget_now: the app's budgets at export (dim_category.monthly_budget), over every category with one above S$1
# (Investment is saving; the S$1 placeholder is not a budget). Kept for reference only: the pages and the docs judge
# every month against the budgets in force at the end of the window (in_force, below).
APP = {"note": "the app's budgets at export; superseded by in_force for every page and finding",
       "by_category": sorted(over, key=lambda r: (-r["months_over"], -r["avg"]))}
A["F07_budgets"] = {"question": "Do I stay within budget?", "app_budget_now": APP}
gap = sorted(({"category": r["category"], "avg_minus_budget": round(r["avg"] - r["budget"], 2)} for r in over), key=lambda r: -r["avg_minus_budget"])
food_s = monthly("f.category = 'Food & Dining'")
food_b = next(r["budget"] for r in over if r["category"] == "Food & Dining")
APP.update({
    "budget_total": sum(r["budget"] for r in over), "avg_spend_total": round(sum(r["avg"] for r in over), 2),
    "spend_share_of_budget_pct": round(100 * sum(r["avg"] for r in over) / sum(r["budget"] for r in over), 1),
    "categories": len(over), "over_on_average": [g for g in gap if g["avg_minus_budget"] > 0],
    "over_total": round(sum(g["avg_minus_budget"] for g in gap if g["avg_minus_budget"] > 0), 2),
    "unused_total": round(-sum(g["avg_minus_budget"] for g in gap if g["avg_minus_budget"] < 0), 2),
    "most_unused": {"category": gap[-1]["category"], "unused": round(-gap[-1]["avg_minus_budget"], 2)},
    "food_budget": food_b, "food_months_over": sum(v > food_b for v in food_s.values()),
    "food_months_over_last6": sum(food_s[m] > food_b for m in FULL[-6:]),
})
# The same comparison on the same-day-logging months only, where the logging is complete.
recent_by_cat = {r["category"]: r["same_day"] for r in shift}
rgap = sorted(({"category": r["category"], "budget": r["budget"], "recent_avg": recent_by_cat.get(r["category"], 0.0),
                "recent_minus_budget": round(recent_by_cat.get(r["category"], 0.0) - r["budget"], 2)} for r in over),
              key=lambda r: -r["recent_minus_budget"])
APP["recent"] = {
    "months": f"{SAMEDAY[0]} to {SAMEDAY[-1]}", "spend_total": round(sum(r["recent_avg"] for r in rgap), 2),
    "spend_share_of_budget_pct": round(100 * sum(r["recent_avg"] for r in rgap) / APP["budget_total"], 1),
    "by_category": rgap, "over": [r for r in rgap if r["recent_minus_budget"] > 0],
    "over_total": round(sum(r["recent_minus_budget"] for r in rgap if r["recent_minus_budget"] > 0), 2),
    "unused_total": round(-sum(r["recent_minus_budget"] for r in rgap if r["recent_minus_budget"] < 0), 2),
    "most_unused": {"category": rgap[-1]["category"], "unused": round(-rgap[-1]["recent_minus_budget"], 2), "budget": rgap[-1]["budget"]},
}
# Q19, Q20, Q22: every month judged against the budgets in force at the end of the window (data/budgets.csv), over
# the categories counted in budget totals (dim_category.in_budget_total). app_budget_now keeps the app's budgets at export.
IN_FORCE = q("SELECT category, budget_in_force FROM dim_category WHERE in_budget_total = 1 ORDER BY category")
inf_rows = []
for c, budget in IN_FORCE:
    s = monthly(f"f.category = '{c.replace(chr(39), chr(39) * 2)}'")
    inf_rows.append({"category": c, "budget": budget, "avg": round(sum(s.values()) / N, 2), "months_over": sum(v > budget for v in s.values()),
                     "recent_avg": recent_by_cat.get(c, 0.0), "months_over_recent": sum(s[m] > budget for m in SAMEDAY)})
inf_total = sum(r["budget"] for r in inf_rows)
inf_by_month = {m: round(sum(monthly(f"f.category = '{r['category'].replace(chr(39), chr(39) * 2)}'")[m] for r in inf_rows), 2) for m in FULL}
igap = sorted(({"category": r["category"], "budget": r["budget"], "recent_avg": r["recent_avg"],
                "recent_minus_budget": round(r["recent_avg"] - r["budget"], 2)} for r in inf_rows), key=lambda r: -r["recent_minus_budget"])
food_inf = next(r["budget"] for r in inf_rows if r["category"] == "Food & Dining")
app_budgets = {c: (b, on) for c, b, on in q("SELECT category, monthly_budget, budget_updated_on FROM dim_category")}
window_last_day = f"{config.WINDOW_END}-{calendar.monthrange(int(config.WINDOW_END[:4]), int(config.WINDOW_END[5:]))[1]:02d}"
excluded_why = []
for c in config.BUDGET_EXCLUDED:
    saved = one(f"SELECT COUNT(*) {J} WHERE f.flow = 'saving' AND d.full_month = 1 AND f.category = ?", c)
    last = one(f"SELECT MAX(d.month) {J} WHERE {SPEND} AND f.category = ?", c)
    if saved:
        excluded_why.append({"category": c, "reason": "saving"})
    elif last is None:
        excluded_why.append({"category": c, "reason": "no spending"})
    elif last < FULL[-1]:
        excluded_why.append({"category": c, "reason": "none since", "since": FULL[FULL.index(last) + 1]})
    else:
        raise SystemExit(f"{c} is in BUDGET_EXCLUDED (scripts/config.py) but has spending in {last}: review the exclusion.")
A["F07_budgets"]["in_force"] = {
    "note": "budgets in force at the end of the window (data/budgets.csv); categories in budget totals only",
    "as_of": window_last_day, "excluded": config.BUDGET_EXCLUDED, "excluded_why": excluded_why,
    "budget_total": inf_total, "categories": len(inf_rows), "category_names": [r["category"] for r in inf_rows],
    "avg_spend_total": round(sum(r["avg"] for r in inf_rows), 2),
    "by_category": sorted(inf_rows, key=lambda r: (-r["months_over"], -r["avg"])),
    "food_budget": food_inf,
    "food_months_over": sum(v > food_inf for v in food_s.values()),
    "food_months_over_last6": sum(food_s[m] > food_inf for m in FULL[-6:]),
    "months_total_over": [m for m in SAMEDAY if inf_by_month[m] > inf_total],
    "months_total_over_window": [m for m in FULL if inf_by_month[m] > inf_total],
    "recent": {
        "months": f"{SAMEDAY[0]} to {SAMEDAY[-1]}", "spend_total": round(sum(r["recent_avg"] for r in igap), 2),
        "spend_share_of_budget_pct": round(100 * sum(r["recent_avg"] for r in igap) / inf_total, 1),
        "by_category": igap, "over": [r for r in igap if r["recent_minus_budget"] > 0],
        "over_total": round(sum(r["recent_minus_budget"] for r in igap if r["recent_minus_budget"] > 0), 2),
        "unused_total": round(-sum(r["recent_minus_budget"] for r in igap if r["recent_minus_budget"] < 0), 2),
        "most_unused": {"category": igap[-1]["category"], "unused": round(-igap[-1]["recent_minus_budget"], 2), "budget": igap[-1]["budget"]},
    },
    # Budgets the app changed after the window (budgetUpdatedAt in the backup), e.g. Subscriptions S$150 -> S$500.
    "changed_after_window": [
        {"category": c, "from": b, "to": app_budgets[c][0], "on": app_budgets[c][1]}
        for c, b in q("SELECT category, budget_in_force FROM dim_category WHERE budget_in_force IS NOT NULL ORDER BY category")
        if app_budgets[c][0] is not None and float(app_budgets[c][0]) != float(b) and app_budgets[c][1] > window_last_day
    ],
}
with open(config.MODEL_DIR / "forecast.csv", encoding="utf-8") as fh:
    frow = [r for r in csv.DictReader(fh) if r["forecast"]][0]
A["F08_forecast"] = {
    "question": "How much will I spend next month?",
    "month": frow["month"], "forecast": float(frow["forecast"]), "low": float(frow["low"]), "high": float(frow["high"]), "method": frow["method"],
}
inv = one(f"SELECT SUM(f.amount) {J} WHERE f.flow = 'saving' AND d.full_month = 1")
# Q6: investing appears only as a share of money logged, never in S$, in this git-tracked file too.
A["F09_investing"] = {
    "question": "How much do I put away?",
    "share_of_outflow_pct": round(100 * inv / (inv + total), 1),
}
# Q6, Q10: investing as a share of money logged (spend + invested), before and since May 2026; never in S$ on the pages.
for key, months in (("patchy", PATCHY), ("same_day", SAMEDAY)):
    inv_p = one(f"SELECT COALESCE(SUM(f.amount), 0) {J} WHERE f.flow = 'saving' AND d.full_month = 1 AND d.month BETWEEN ? AND ?", months[0], months[-1])
    spend_p = sum(tot[m] for m in months)
    A["F09_investing"][f"share_of_money_logged_{key}_pct"] = round(100 * inv_p / (inv_p + spend_p), 1)
    A["F09_investing"][f"_logged_{key}"] = (inv_p + spend_p) / len(months)
lp, ls = A["F09_investing"].pop("_logged_patchy"), A["F09_investing"].pop("_logged_same_day")
A["F09_investing"]["money_logged_change_pct"] = round(100 * (ls / lp - 1), 1)   # spend + invested a month: about flat
# Q42: the month so far on full days only. The export was taken during its last day (08:51 SGT on 26 Nov 2026), so
# the last full day is the day before the export, in SGT; the pace scales the full days to the whole month.
last_full = META["last_full_day"]
cur, days_done = last_full[:7], int(last_full[8:])
days_in_month = calendar.monthrange(int(cur[:4]), int(cur[5:]))[1]
mtd = one("SELECT COALESCE(SUM(f.amount), 0) FROM fact_entries f WHERE f.flow = 'spend' AND f.day BETWEEN ? AND ?", f"{cur}-01", last_full)
A["F10_this_month"] = {
    "question": "Where am I this month?",
    "month": cur, "spent_so_far": round(mtd, 2), "days_elapsed": days_done, "days_in_month": days_in_month,
    "run_rate": round(mtd / days_done * days_in_month, 2), "forecast": float(frow["forecast"]),
    "last_full_day": last_full, "export_sgt": META["export_sgt"],
    "note": "full days only: the day of the export is left out",
}
# Repeat purchases (Q3, Q17, Q18): the unit is the generic label (Ride-hailing, Fast food, In-game purchases, ...); an item
# with only the fallback label "<category> item" stays its own unit. Rows carry the label, never the item name.
# The same key is spelled out in sql/05_habits_vs_one_offs.sql and sql/05b_top_habits.sql (test_reconcile.py checks them).
HABIT_KEY = ("CASE WHEN f.is_ride_hailing = 1 THEN 'Ride-hailing' WHEN f.is_fast_food = 1 THEN 'Fast food' "
             "WHEN f.display_label = f.category || ' item' THEN 'item:' || LOWER(TRIM(f.item)) ELSE f.display_label END")
hab = q(f"""SELECT MIN(f.display_label), f.category, COUNT(DISTINCT d.month), COUNT(*), SUM(f.amount) {J}
           WHERE {SPEND} GROUP BY {HABIT_KEY}, f.category HAVING COUNT(DISTINCT d.month) >= {config.HABIT_MIN_MONTHS} ORDER BY 5 DESC""")
A["F11_habits"] = {
    "question": f"What are my spending habits (bought in {config.HABIT_MIN_MONTHS}+ of {N} months)?",
    "min_months": config.HABIT_MIN_MONTHS,
    "top": [{"label": i, "category": c, "months": m, "times": n, "per_month": round(v / N, 2), "share_pct": round(100 * v / total, 1)}
            for i, c, m, n, v in hab[:5]],
    "habit_count": len(hab), "habit_share_pct": round(100 * sum(v for *_, v in hab) / total, 1),
    "top_per_month": round(hab[0][4] / N, 2),
}
nospend = {m: one("SELECT COUNT(*) FROM dim_date d WHERE d.month = ? AND d.day NOT IN (SELECT day FROM fact_entries WHERE flow = 'spend')", m) for m in FULL}
A["F12_no_spend_days"] = {
    "question": "How often do I spend nothing?",
    "per_month_avg": round(sum(nospend.values()) / N, 1), "first3_avg": round(sum(nospend[m] for m in FULL[:3]) / 3, 1),
    "last3_avg": round(sum(nospend[m] for m in FULL[-3:]) / 3, 1), "caveat": "a day with no entry is not proof of no spending, especially before May 2026",
}

cnt = {m: one(f"SELECT COUNT(*) {J} WHERE {SPEND} AND d.month = ?", m) for m in FULL}
n1, n2 = sum(cnt[m] for m in PATCHY) / len(PATCHY), sum(cnt[m] for m in SAMEDAY) / len(SAMEDAY)
s1, s2 = mean_of(PATCHY, tot), mean_of(SAMEDAY, tot)
t1, t2 = s1 / n1, s2 / n2
A["A01_volume_vs_price"] = {
    "question": "Did spending rise because I buy more often or pay more each time?",
    "patchy": f"{PATCHY[0]} to {PATCHY[-1]}", "same_day": f"{SAMEDAY[0]} to {SAMEDAY[-1]}",
    "spend_patchy": s1, "spend_same_day": s2, "purchases_patchy": round(n1, 2), "purchases_same_day": round(n2, 2),
    "avg_ticket_patchy": round(t1, 2), "avg_ticket_same_day": round(t2, 2),
    "volume_effect": round((n2 - n1) * (t1 + t2) / 2, 2), "price_effect": round((t2 - t1) * (n1 + n2) / 2, 2),
}
# Q28: food rose partly through more, smaller entries (what better logging would also produce).
for key, months in (("patchy", PATCHY), ("same_day", SAMEDAY)):
    fn, fv = q(f"SELECT COUNT(*), SUM(f.amount) {J} WHERE {SPEND} AND f.category = 'Food & Dining' AND d.month BETWEEN ? AND ?", months[0], months[-1])[0]
    A["A01_volume_vs_price"][f"food_purchases_{key}"] = round(fn / len(months), 2)
    A["A01_volume_vs_price"][f"food_ticket_{key}"] = round(fv / fn, 2)
tickets = [a for (a,) in q(f"SELECT f.amount {J} WHERE {SPEND}")]
bands = q(f"SELECT f.ticket_band, f.ticket_band_order, COUNT(*), SUM(f.amount) {J} WHERE {SPEND} GROUP BY 1, 2 ORDER BY 2")
A["A02_ticket_distribution"] = {
    "question": "Is the average purchase misleading?",
    "mean_ticket": round(sum(tickets) / len(tickets), 2), "median_ticket": round(st.median(tickets)), "purchases": len(tickets),
    "bands": [{"band": b, "purchases": n, "share_of_purchases_pct": round(100 * n / len(tickets), 1), "share_of_spend_pct": round(100 * v / total, 1)} for b, _, n, v in bands],
}
BIG = config.BIG_PURCHASE  # the lower edge of the "S$45 to S$100" band
big = [a for a in tickets if a >= BIG]
A["A02_ticket_distribution"]["big_purchases"] = {
    "threshold": BIG, "count": len(big), "per_month": round(len(big) / N, 1),
    "share_of_purchases_pct": round(100 * len(big) / len(tickets), 1), "share_of_spend_pct": round(100 * sum(big) / total, 1),
}
dec = q(f"SELECT f.spend_decile, SUM(f.amount) {J} WHERE {SPEND} GROUP BY 1 ORDER BY 1")
A["A03_concentration"] = {
    "question": "Is spending many small buys or a few big ones?",
    "top10pct_share": round(100 * dec[0][1] / total, 1), "top20pct_share": round(100 * (dec[0][1] + dec[1][1]) / total, 1),
}
vol = []
for c, v in cats:
    s = list(monthly(f"f.category = '{c.replace(chr(39), chr(39) * 2)}'").values())
    if v / N >= 20:
        vol.append({"category": c, "mean": round(st.mean(s), 2), "cv": round(st.pstdev(s) / st.mean(s), 2)})
A["A04_predictability"] = {
    "question": "Which categories are predictable and which are erratic?",
    "note": "coefficient of variation of monthly totals (population SD / mean); categories averaging S$20+ a month",
    "by_category": sorted(vol, key=lambda r: r["cv"]),
}
# Same-day share excludes the one-off 11 Nov 2025 backfill (Batch-entered), as page 8's headline does.
# Before: from the month the batch was typed in to the last patchy month; after: the same-day-logging months.
period = lambda lo, hi: q(f"SELECT SUM(f.log_timing = 'Same day'), COUNT(*) {J} WHERE d.month BETWEEN ? AND ? AND f.log_timing <> 'Batch-entered'", lo, hi)[0]
SAME_BEFORE = [(one("SELECT MIN(logged_day) FROM fact_entries WHERE log_timing = 'Batch-entered'") or PATCHY[0])[:7], PATCHY[-1]]
SAME_AFTER = [SAMEDAY[0], SAMEDAY[-1]]
a1, b1 = period(*SAME_BEFORE)
a2, b2 = period(*SAME_AFTER)
logged = {m: one("SELECT COUNT(DISTINCT day) FROM fact_entries f JOIN dim_date d USING (day) WHERE d.month = ?", m) for m in FULL}
A["A05_data_quality"] = {
    "question": "How reliable is this data?",
    "batch_entered": one("SELECT COUNT(*) FROM fact_entries WHERE log_timing = 'Batch-entered'"),
    "batch_entered_on": one("SELECT MIN(logged_day) FROM fact_entries WHERE log_timing = 'Batch-entered'"),
    "same_day_pct_nov25_apr26": round(100 * a1 / b1, 1), "same_day_pct_may_oct26": round(100 * a2 / b2, 1),
    "same_day_pct_months_before": SAME_BEFORE, "same_day_pct_months_after": SAME_AFTER,
    "logged_days_first3": round(sum(logged[m] for m in FULL[:3]) / 3, 1), "logged_days_last3": round(sum(logged[m] for m in FULL[-3:]) / 3, 1),
    "duplicates_confirmed_real": 1,
    "entries_total": one("SELECT COUNT(*) FROM fact_entries"),
    # Page 8 counts entries to the data date, like every page; the export day itself is a part day.
    "entries_to_data_date": one("SELECT COUNT(*) FROM fact_entries WHERE day <= ?", last_full),
    "batch_first_day": one("SELECT MIN(day) FROM fact_entries WHERE log_timing = 'Batch-entered'"),
    "batch_last_day": one("SELECT MAX(day) FROM fact_entries WHERE log_timing = 'Batch-entered'"),
    "logged_days_early_avg": round(sum(logged[m] for m in PATCHY) / len(PATCHY), 1),
    "logged_days_recent_avg": round(sum(logged[m] for m in SAMEDAY) / len(SAMEDAY), 1),
    "investing_entries_full_months": one(f"SELECT COUNT(*) {J} WHERE f.flow = 'saving' AND d.full_month = 1"),
    "log_timing_counts": dict(q("SELECT log_timing, COUNT(*) FROM fact_entries GROUP BY log_timing_order, log_timing ORDER BY log_timing_order")),
}
mu, sd = st.mean(vals), st.pstdev(vals)
peak = max(FULL, key=lambda m: tot[m])
prev = FULL[FULL.index(peak) - 1]
bridge = q(f"""SELECT f.category, SUM(CASE WHEN d.month = ? THEN f.amount ELSE 0 END) - SUM(CASE WHEN d.month = ? THEN f.amount ELSE 0 END) AS chg
              {J} WHERE {SPEND} AND d.month IN (?, ?) GROUP BY 1 ORDER BY ABS(chg) DESC LIMIT 4""", peak, prev, peak, prev)
A["A06_outlier_month"] = {
    "question": "Which month was unusual, and what drove it?",
    "month": peak, "spend": tot[peak], "z_score": round((tot[peak] - mu) / sd, 2), "vs_month": prev, "change": round(tot[peak] - tot[prev], 2),
    # Names only: beside the biggest purchase's category and month, an amount would give that purchase away.
    "led_by": [c for c, _ in bridge],
}
half = dict(q(f"SELECT d.month_half, SUM(f.amount) {J} WHERE {SPEND} GROUP BY 1"))
A["A07_within_month"] = {
    "question": "Do I spend more early or late in the month?",
    "first_half_share_pct": round(100 * half["1st-15th"] / total, 1), "second_half_share_pct": round(100 * half["16th-end"] / total, 1),
    "note": "the 1st-15th has 15 days; the 16th-end has 13-16, so compare per day",
    "per_day_first_half": round(half["1st-15th"] / (15 * N), 2),
    "per_day_second_half": round(half["16th-end"] / one("SELECT COUNT(*) FROM dim_date WHERE full_month = 1 AND day_of_month > 15"), 2),
}
with open(config.MODEL_DIR / "backtest.csv", encoding="utf-8") as fh:
    bt = list(csv.DictReader(fh))
A["A08_forecast_accuracy"] = {
    "question": "How accurate is the forecast?",
    "mae_by_method": {m: round(st.mean(float(r["abs_error"]) for r in bt if r["method"] == m), 2) for m in dict.fromkeys(r["method"] for r in bt)},
    "test_months": len({r["month"] for r in bt}),
}
chosen = [r for r in bt if r["chosen"] == "1"]
worst = max(chosen, key=lambda r: float(r["abs_error"]))
mae = st.mean(float(r["abs_error"]) for r in chosen)
BENCH = "long-run average"
rivals = [v for m, v in A["A08_forecast_accuracy"]["mae_by_method"].items() if m not in (chosen[0]["method"], BENCH)]
A["A08_forecast_accuracy"].update({
    "chosen_method": chosen[0]["method"], "mae": round(mae, 2),
    "mape_pct": round(100 * st.mean(float(r["abs_error"]) / float(r["actual"]) for r in chosen), 1),
    "mae_pct_of_avg_test_month": round(100 * mae / st.mean(float(r["actual"]) for r in chosen), 1),
    "worst_month": worst["month"], "worst_abs_error": float(worst["abs_error"]),
    "worst_predicted": float(worst["predicted"]), "worst_actual": float(worst["actual"]),
    "mae_without_worst": round(st.mean(float(r["abs_error"]) for r in chosen if r is not worst), 2),
    "rival_mae_low": min(rivals), "rival_mae_high": max(rivals),
    "first_test_month": min(r["month"] for r in chosen), "last_test_month": max(r["month"] for r in chosen),
    "benchmark_mae": A["A08_forecast_accuracy"]["mae_by_method"].get(BENCH), "benchmark_method": BENCH,
})
# Page 1's strip: the same-day share in each full month (every entry counts, the batch too), as a range in each period.
_sd = {m: round(100 * one(f"SELECT 1.0 * SUM(f.log_timing = 'Same day') / COUNT(*) {J} WHERE d.month = ?", m), 1) for m in FULL}
A["A05_data_quality"]["same_day_pct_range_before"] = [min(_sd[m] for m in PATCHY), max(_sd[m] for m in PATCHY)]
A["A05_data_quality"]["same_day_pct_range_after"] = [min(_sd[m] for m in SAMEDAY), max(_sd[m] for m in SAMEDAY)]
per_logged = lambda ms: round(sum(tot[m] for m in ms) / sum(logged[m] for m in ms), 2)
A["A09_logging_adjusted"] = {
    "question": "How much of the rise is better logging?",
    "spend_per_logged_day_first4": per_logged(FULL[:4]), "spend_per_logged_day_last3": per_logged(FULL[-3:]),
    "rolling_3m_rise_ratio": round(roll[-1] / roll[0], 2),
}
# First 3 vs last 3 full months: spend ratio = (days with an entry ratio) x (spend per logged day ratio), exactly.
# The share of the rise that comes from more logged days is taken on the log scale, where the two factors add up.
ld1, ld2 = sum(logged[m] for m in FULL[:3]), sum(logged[m] for m in FULL[-3:])
A["A09_logging_adjusted"].update({
    "logged_days_ratio": round(ld2 / ld1, 2),
    "spend_per_logged_day_first3": per_logged(FULL[:3]),
    "spend_per_logged_day_ratio_first3_last3": round(per_logged(FULL[-3:]) / per_logged(FULL[:3]), 2),
    "logging_share_of_rise_pct": round(100 * math.log(ld2 / ld1) / math.log(roll[-1] / roll[0]), 1),
})
food_recent = next(r for r in shift if r["category"] == "Food & Dining")["same_day"]
# Ride-hailing uses the one definition of Q18 (build_db.py: is_ride_hailing).
ride_recent = one(f"SELECT COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND f.is_ride_hailing = 1 AND d.logging_period = 'Same-day logging'") / len(SAMEDAY)
A["A10_what_if"] = {
    "question": "What would I save a year by bringing Food back to budget and halving ride-hailing?",
    "food_recent_per_month": food_recent, "food_budget": food_inf,
    "ride_hailing_recent_per_month": round(ride_recent, 2),
    "annual_saving": round(12 * ((food_recent - food_inf) + ride_recent / 2), 2),
}

# ---------------------------------------------------------------- professor review (25 Nov 2026): evidence lines
# Every test uses a fixed seed so the numbers reproduce exactly.


def t_two_sided_p(t, df, steps=20000):
    """Two-sided p-value of Student's t by numeric integration of the density (no SciPy needed)."""
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    pdf = lambda x: c * (1 + x * x / df) ** (-(df + 1) / 2)
    a, b = 0.0, abs(t)
    h = (b - a) / steps
    area = pdf(a) + pdf(b) + sum((4 if i % 2 else 2) * pdf(a + i * h) for i in range(1, steps))
    return max(0.0, 1 - 2 * area * h / 3)


def t_crit_95(df):
    lo, hi = 0.0, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if t_two_sided_p(mid, df, 4000) > 0.05 else (lo, mid)
    return (lo + hi) / 2


rng = random.Random(20261125)
E = {}
# 1. The dearest day in each logging period, with its own permutation test.
for label, months in (("patchy", PATCHY), ("same_day", SAMEDAY)):
    rows = [(n, a) for m, n, a in daily if m in months]
    vals = [a for _, a in rows]
    flags = [n == top_day for n, _ in rows]
    obs = st.mean(v for v, f in zip(vals, flags) if f) - st.mean(v for v, f in zip(vals, flags) if not f)
    kk, hits_p = sum(flags), 0
    for _ in range(5000):
        pick = set(rng.sample(range(len(vals)), kk))
        sub = [i in pick for i in range(len(vals))]
        hits_p += (st.mean(v for v, f in zip(vals, sub) if f) - st.mean(v for v, f in zip(vals, sub) if not f)) >= obs
    top_mean = st.mean(v for v, f in zip(vals, flags) if f)
    rest_mean = st.mean(v for v, f in zip(vals, flags) if not f)
    E[f"top_day_{label}"] = {"ratio": round(top_mean / rest_mean, 2), "p_value": round((hits_p + 1) / 5001, 4)}
# 2. Common-language effect size: chance a random top day costs more than a random other day (ties count half).
tops = [a for _, n, a in daily if n == top_day]
others_d = [a for _, n, a in daily if n != top_day]
wins = sum((x > y) + 0.5 * (x == y) for x in tops for y in others_d)
E["top_day_beats_other_day_prob"] = round(wins / (len(tops) * len(others_d)), 3)
# 3. Bootstrap range of the big-purchase share of spending (resample the purchases).
shares = []
for _ in range(10_000):
    s = [tickets[rng.randrange(len(tickets))] for _ in tickets]
    shares.append(100 * sum(x for x in s if x >= BIG) / sum(s))
shares.sort()
E["big_share_ci95"] = [round(shares[249], 1), round(shares[9749], 1)]
# 4. Food since May against its budget: 95% t-interval and a one-sample t-test (n = 6 months).
fr = [food_s[m] for m in SAMEDAY]
fm, fsd = st.mean(fr), st.stdev(fr)
tc = t_crit_95(len(fr) - 1)
E["food_recent"] = {"mean": round(fm, 2), "sd": round(fsd, 2), "ci95": [round(fm - tc * fsd / math.sqrt(len(fr)), 2), round(fm + tc * fsd / math.sqrt(len(fr)), 2)],
                    "p_vs_budget": round(t_two_sided_p((fm - food_inf) / (fsd / math.sqrt(len(fr))), len(fr) - 1), 3), "months": len(fr),
                    "by_month": [round(v, 2) for v in fr]}
# 5. Forecast: naive benchmark, bias, coverage of the typical range, and how often the winner beat each rival.
by_m = {}
for r_ in bt:
    by_m.setdefault(r_["method"], {})[r_["month"]] = float(r_["abs_error"])
signed = [float(r_["actual"]) - float(r_["predicted"]) for r_ in chosen]
best = chosen[0]["method"]
E["forecast"] = {
    "mean_signed_error": round(st.mean(signed), 2), "months_forecast_low": sum(e > 0 for e in signed), "test_months": len(signed),
    "held_within_typical_error": sum(abs(e) <= mae for e in signed),
    "wins_vs_rivals": {m: sum(by_m[best][k] < v[k] for k in v) for m, v in by_m.items() if m not in (best, BENCH)},
}
w = max(E["forecast"]["wins_vs_rivals"].values()) if E["forecast"]["wins_vs_rivals"] else 0
E["forecast"]["sign_test_p_best_rival"] = round(min(1.0, 2 * sum(math.comb(len(signed), i) for i in range(w, len(signed) + 1)) / 2 ** len(signed)), 3)
# 6. Purchases by size, before and after (three groups of the six bands).
GROUPS = {"Under S$10": (1, 2), "S$10 to S$45": (3, 4), "S$45 or more": (5, 6)}   # ticket_band_order
sz = q(f"SELECT d.logging_period, f.ticket_band_order, COUNT(*), SUM(f.amount) {J} WHERE {SPEND} GROUP BY 1, 2")
size = {}
for g, bands_ in GROUPS.items():
    row = {}
    for per, months in (("Patchy logging", PATCHY), ("Same-day logging", SAMEDAY)):
        n_ = sum(c for p_, b_, c, _ in sz if p_ == per and b_ in bands_)
        v_ = sum(v for p_, b_, _, v in sz if p_ == per and b_ in bands_)
        key = "before" if per.startswith("Patchy") else "after"
        row[f"purchases_a_month_{key}"] = round(n_ / len(months), 1)
        row[f"spend_a_month_{key}"] = round(v_ / len(months), 2)
        row[f"avg_purchase_{key}"] = round(v_ / n_, 2) if n_ else 0   # page 4: big buys cost more each (design pass)
    size[g] = row
E["size_groups"] = size
# 7. Food and subscriptions against the whole net rise.
A01 = A["A01_volume_vs_price"]
net_rise = round(A01["spend_same_day"] - A01["spend_patchy"], 2)
fs_rise = round(next(r_["change"] for r_ in shift if r_["category"] == "Food & Dining") + next(r_["change"] for r_ in shift if r_["category"] == "Subscriptions"), 2)
E["rise_split"] = {"net_rise": net_rise, "food_plus_subscriptions": fs_rise,
                   "net_rise_pct": round(100 * (A01["spend_same_day"] / A01["spend_patchy"] - 1), 1)}
# The simple-split logging share on the two halves, beside the first-3 vs last-3 figure (both superseded on 27 Nov 2026
# by EVIDENCE.logging_estimate below; page 8 still quotes the halves figure as the simple split).
ld_early, ld_recent = A["A05_data_quality"]["logged_days_early_avg"], A["A05_data_quality"]["logged_days_recent_avg"]
E["logging_share_halves_pct"] = round(100 * math.log(ld_recent / ld_early) / math.log(A01["spend_same_day"] / A01["spend_patchy"]), 1)
# Design pass (27 Nov 2026): what kind of days the extra logged days were. A month in each period: days with a buy of
# S$45 or more, and days whose buys were all smaller (page 1 says the extra days were small-buy days).
_kind = q(f"SELECT d.logging_period, f.day, MAX(f.amount >= {config.BIG_PURCHASE}) {J} WHERE {SPEND} GROUP BY 1, 2")
E["logged_days_by_kind"] = {
    key: {"big_buy_days_a_month": round(sum(1 for p_, _, b_ in _kind if p_ == per and b_) / len(months_), 2),
          "small_only_days_a_month": round(sum(1 for p_, _, b_ in _kind if p_ == per and not b_) / len(months_), 2)}
    for per, key, months_ in (("Patchy logging", "before", PATCHY), ("Same-day logging", "after", SAMEDAY))}
# Owner decision (27 Nov 2026): more days logged explain about half of the rise, given as a range (sql/09 does the same
# in SQL). The extra days with an entry were small-buy days (above), so each is valued at what a logged day held in buys
# under S$45: at the before-May rate for the low end; at the since-May rate, plus the extra big buys a month at the
# since-May average, for the high end (in case those were missed before too). The 39% and 71% splits (A09 and
# logging_share_halves_pct) treat the missed days as average days, big buys included.
def _logging_period(per, months_):
    amounts = [a for (a,) in q(f"SELECT f.amount {J} WHERE {SPEND} AND d.logging_period = ?", per)]
    days_ = sum(logged[m] for m in months_) / len(months_)
    big_ = [a for a in amounts if a >= BIG]
    return {"days": days_, "spend": sum(amounts) / len(months_), "big_buys": len(big_) / len(months_), "avg_big": sum(big_) / len(big_),
            "small_per_day": sum(a for a in amounts if a < BIG) / len(months_) / days_}


_lb, _la = _logging_period("Patchy logging", PATCHY), _logging_period("Same-day logging", SAMEDAY)
_extra, _xbig, _rise = _la["days"] - _lb["days"], _la["big_buys"] - _lb["big_buys"], _la["spend"] - _lb["spend"]
_low = _extra * _lb["small_per_day"]
_high = _extra * _la["small_per_day"] + _xbig * _la["avg_big"]
E["logging_estimate"] = {
    "method": ("extra days with an entry a month x spend on buys under S$45 per logged day; low end at the before rate, "
               "high end at the after rate plus the extra buys of S$45 or more a month at the after average"),
    "logged_days_before": round(_lb["days"], 2), "logged_days_after": round(_la["days"], 2),
    "extra_logged_days_a_month": round(_extra, 2),
    "small_spend_per_logged_day_before": round(_lb["small_per_day"], 2),
    "small_spend_per_logged_day_after": round(_la["small_per_day"], 2),
    "extra_big_buys_a_month": round(_xbig, 2),
    "avg_big_buy_before": round(_lb["avg_big"], 2), "avg_big_buy_after": round(_la["avg_big"], 2),
    "net_rise": round(_rise, 2), "low": round(_low, 2), "high": round(_high, 2),
    "low_pct": round(100 * _low / _rise, 1), "high_pct": round(100 * _high / _rise, 1),
    # The bar on page 1: more days logged (low), could be either (high - low), and the rest (rise - high).
    "either": round(_high - _low, 2), "rest": round(_rise - _high, 2),
    # The rest is mostly pricier big buys: the rise in the average big buy, at the before count.
    "rest_from_pricier_big_buys": round((_la["avg_big"] - _lb["avg_big"]) * _lb["big_buys"], 2),
    # Page 4's caveat: days with an entry kept rising inside the same-day months (a new routine, or logging still improving).
    "logged_days_by_month_after": [logged[m] for m in SAMEDAY],
}
# Allowing for chance (closing review, 27 Nov 2026): the two ends are two ways of counting, not a chance range. Resample
# the months in each period 10,000 times and recompute the low end. Its own fixed seed, so the other draws do not move.
_small_by_month = dict(q(f"SELECT d.month, COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND f.amount < ? GROUP BY d.month", BIG))
_rng_log, _lows = random.Random(20261127), []
for _ in range(10_000):
    _b = [PATCHY[_rng_log.randrange(len(PATCHY))] for _ in PATCHY]
    _a = [SAMEDAY[_rng_log.randrange(len(SAMEDAY))] for _ in SAMEDAY]
    _days_b = sum(logged[m] for m in _b)
    _lows.append((sum(logged[m] for m in _a) / len(_a) - _days_b / len(_b)) * sum(_small_by_month.get(m, 0) for m in _b) / _days_b)
_lows.sort()
E["logging_estimate"]["low_ci95"] = [round(_lows[249], 2), round(_lows[9749], 2)]
# How much of all spending falls on the dearest day, against an even spread.
E["top_day_share_pct"] = round(100 * sum(tops) / sum(amounts), 1)
# 8. The decision page: today's value of the number that tracks each change (May to Oct 2026).
NEW_FOOD, NEW_SUBS = config.NEW_FOOD_BUDGET, config.NEW_SUBSCRIPTIONS_BUDGET
DISC_IN = "f.category IN (" + ", ".join(f"'{c}'" for c in config.DISCRETIONARY) + ")"
RECENT_D = "d.logging_period = 'Same-day logging'"
subs_s = monthly("f.category = 'Subscriptions'")
recent_days = one("SELECT COUNT(*) FROM dim_date d WHERE d.full_month = 1 AND d.logging_period = 'Same-day logging'")
disc_spend = one(f"SELECT COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND {DISC_IN} AND f.amount >= {BIG} AND {RECENT_D}") / len(SAMEDAY)
ride_trips = one(f"SELECT COUNT(*) {J} WHERE {SPEND} AND f.is_ride_hailing = 1 AND {RECENT_D}")
trips_week = ride_trips / (recent_days / 7)
# Change 1's planned total: the budgets in force with food and subscriptions at their new values, same categories (C).
planned = sum({"Food & Dining": NEW_FOOD, "Subscriptions": NEW_SUBS}.get(r["category"], r["budget"]) for r in inf_rows)
E["decision"] = {
    "new_food_budget": NEW_FOOD, "new_subscriptions_budget": NEW_SUBS,
    "food_months_over_new_budget_last6": sum(food_s[m] > NEW_FOOD for m in FULL[-6:]),
    "food_months_over_old_budget_last6": sum(food_s[m] > food_inf for m in FULL[-6:]),
    "subscriptions_months_over_new_budget_last6": sum(subs_s[m] > NEW_SUBS for m in FULL[-6:]),
    # Change 1 is met only when both new budgets hold (MEMO, monthly_check.py): its starting point on page 7.
    "change1_months_over_either_last6": sum(food_s[m] > NEW_FOOD or subs_s[m] > NEW_SUBS for m in FULL[-6:]),
    "subscriptions_recent_a_month": round(sum(subs_s[m] for m in SAMEDAY) / len(SAMEDAY), 2),
    "planned_total": planned,
    # Change 2 (Q37, Q38): S$ a month on buys of S$45 or more in the four discretionary categories (subscriptions included).
    "discretionary_categories": config.DISCRETIONARY,
    "discretionary_big_spend_recent_a_month": round(disc_spend, 2),
    "discretionary_big_count_recent_a_month": round(one(f"SELECT COUNT(*) {J} WHERE {SPEND} AND {DISC_IN} AND f.amount >= {BIG} AND {RECENT_D}") / len(SAMEDAY), 1),
    "discretionary_big_spend_target": config.target_less_cut(disc_spend),
    "fast_food_recent_a_month": round(one(f"SELECT COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND f.is_fast_food = 1 AND {RECENT_D}") / len(SAMEDAY), 2),
    # Change 3 (Q36, Q39): ride-hailing only, one number, and a trips-a-week rule.
    "ride_hailing_recent_a_month": A["A10_what_if"]["ride_hailing_recent_per_month"],
    "ride_hailing_target": config.target_less_cut(A["A10_what_if"]["ride_hailing_recent_per_month"]),
    "ride_hailing_trips_recent": ride_trips, "ride_hailing_weeks_recent": round(recent_days / 7, 2),
    "ride_hailing_trips_a_week_recent": round(trips_week, 2),
    "ride_hailing_max_trips_a_week": config.trips_rule(trips_week),
}
# Q33: the part of the big buys a 24-hour pause can reach, as a share of all spending in the window.
disc_all = q(f"SELECT COUNT(*), COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND {DISC_IN} AND f.amount >= {BIG}")[0]
E["discretionary_big_count"] = disc_all[0]
E["discretionary_big_share_pct"] = round(100 * disc_all[1] / total, 1)
# Q30: big buys (S$45 or more) by category, counted before (Sep 2025 to Apr 2026) and after (May to Oct 2026).
bb = q(f"SELECT f.category, SUM(d.logging_period = 'Patchy logging'), SUM(d.logging_period = 'Same-day logging') {J} "
       f"WHERE {SPEND} AND f.amount >= {BIG} GROUP BY 1 ORDER BY 1")
# Only the order is written: several of these counts are 1 to 4 purchases.
E["big_buys_shifted_to"] = [c for c, b0, b1 in sorted(bb, key=lambda r: -(r[2] / len(SAMEDAY) - r[1] / len(PATCHY)))[:2]]
# Q18: one definition each for ride-hailing and fast food (flags from build_db.py); "Grab is mostly rides, not food".
ride_w = q(f"SELECT COUNT(*), COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND f.is_ride_hailing = 1")[0]
food_app = one(f"SELECT COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND f.is_ride_app_food = 1")
E["ride_hailing"] = {
    "definition": "Transportation entries for a ride-hailing app, any spelling (brand list: scripts/build_db.py)",
    "trips_window": ride_w[0], "per_month_window": round(ride_w[1] / N, 2),
    "per_month_recent": E["decision"]["ride_hailing_recent_a_month"], "trips_recent": ride_trips,
    "trips_a_week_recent": E["decision"]["ride_hailing_trips_a_week_recent"],
    "food_delivery_via_ride_app_per_month_window": round(food_app / N, 2),
}
ff = q(f"SELECT COUNT(*), COALESCE(SUM(f.amount), 0) {J} WHERE {SPEND} AND f.is_fast_food = 1")[0]
E["fast_food"] = {
    "definition": "Food & Dining entries at burger and fried-chicken chains (brand list: scripts/build_db.py)",
    "orders_window": ff[0], "total_window": round(ff[1], 2), "per_month_window": round(ff[1] / N, 2),
    "recent_a_month": E["decision"]["fast_food_recent_a_month"],
}
subs_first = one(f"SELECT MIN(f.day) {J} WHERE f.flow = 'spend' AND f.category = 'Subscriptions'")
gaming_s = monthly("f.category = 'Gaming'")
_m0 = subs_first[:7]
_m1 = FULL[FULL.index(_m0) + 1] if _m0 in FULL[:-1] else None
E["subscriptions_start"] = {
    "month": _m0, "next_month": _m1, "gaming_fell_next_month": bool(_m1) and gaming_s[_m1] < gaming_s[_m0],
}
# Page 6: would the forecast be under the plan without the biggest purchase in its 3 months? Written as yes or no.
E["forecast"]["over_plan_only_because_of_the_biggest_purchase"] = bool(
    BIGGEST[2] in FULL[-3:] and A["F08_forecast"]["forecast"] > planned > A["F08_forecast"]["forecast"] - BIGGEST[1] / 3)
A["EVIDENCE"] = E

# Fingerprint of the data these answers were computed from; build_pbip.py refuses to write titles from a stale file.
# entries, last_day and data_sha256 are what it checks against data/model/fact_entries.csv. No grand total: spending
# plus investing would give investing in S$ by subtraction.
questions = len(A)
A["_meta"] = {
    "entries": one("SELECT COUNT(*) FROM fact_entries"), "last_day": one("SELECT MAX(day) FROM fact_entries"),
    "data_sha256": config.data_fingerprint(), "full_months": N,
    "first_day": one("SELECT MIN(day) FROM fact_entries"), "last_full_day": META["last_full_day"],
    "window": [config.WINDOW_START, config.WINDOW_END], "backup": META["backup"], "backup_sha256": META["backup_sha256"],
    "pinned_backup": META["pinned"] == "1", "export_date": META["export_date"], "export_sgt": META["export_sgt"],
}
# Q2: this file is git-tracked, so no item name may appear in it (labels and flags only).
_text = json.dumps(A, ensure_ascii=False).lower()
_items = {i.strip().lower() for (i,) in q("SELECT DISTINCT item FROM fact_entries") if len(i.strip()) >= 4}
_labels = {l.lower() for (l,) in q("SELECT DISTINCT display_label FROM fact_entries UNION SELECT category FROM dim_category")}
_leaks = sorted(i for i in _items - _labels if f'"{i}"' in _text)
if _leaks:
    raise SystemExit(f"reference_answers.json would contain {len(_leaks)} item name(s) as values; use display labels instead.")

out = ROOT / "docs" / "reference_answers.json"
out.write_text(json.dumps(A, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")   # LF on every platform
print(f"{questions} questions -> {out.relative_to(ROOT)}")
