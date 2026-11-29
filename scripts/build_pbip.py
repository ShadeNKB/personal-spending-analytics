"""Generate the Power BI Project (pbi/SpendTrack Analytics.pbip) from scratch.

Model: TMDL (tables load data/model/*.csv through a DataFolder parameter; measures carry all logic).
Report: PBIR (one folder per page and per visual). Schemas: visualContainer 2.10.0, page 2.1.0,
report 3.3.0, pagesMetadata 1.1.0, versionMetadata 1.0.0, definitionProperties 2.0.0 (report) / 1.0.0 (model).
The project holds no data: Power BI Desktop caches it in .pbi/cache.abf, which is gitignored.

Design (docs/DESIGN.md): one question per page, answered in the headline, with a blue bar beside it and a "So what"
line at the foot; number tiles only where they add a number (pages 1, 5, 6); charts whose titles state the finding
and whose marks show it; one accent colour for the point, grey for context.
Styling lives in docs/spendtrack-theme.json. Every number written into a title, subtitle or text box is read from
docs/reference_answers.json (computed independently by scripts/reference_answers.py); the build stops if that
file was computed from other data than data/model. Chart values and tile figures are model measures.

Run order: build_db.py -> forecast.py -> reference_answers.py -> test_reconcile.py -> build_pbip.py (or refresh.py)
Run: python scripts/build_pbip.py   (deterministic: the same inputs give byte-identical files)
"""

import csv
import json
import math
import re
import os
import shutil
import stat
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import config  # noqa: E402  (scripts/ is on sys.path when this file runs as a script)
MODEL_CSV = config.MODEL_DIR
OUT = ROOT / "pbi"
NAME = "SpendTrack Analytics"
OLD_NAME = "SpendTrack"   # the project's name before 26 Nov 2026; its folders are moved aside, never deleted
AUTHOR = "Ng Kee Boon"
NS = uuid.UUID("6f1c2a52-9a43-4c1e-9f0e-5b3d6a2f7e10")
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/"
V_VISUAL, V_PAGE, V_REPORT = "2.10.0", "2.1.0", "3.3.0"
THEME_FILE = "SpendTrackTheme.json"
DATA_FOLDER = r"C:\path\to\this-repo\data\model"   # what the tracked model says; set the real one in Desktop

# Colour roles (docs/DESIGN.md). One accent for the point of a chart, grey for context, red only for "over budget".
ACCENT, DARK, MID, LIGHT, GREY, RED = "#2a78d6", "#184f95", "#5598e7", "#86b6ef", "#c3c2b7", "#d03b3b"
INK, INK2 = "#0b0b0b", "#52514e"
MUTED = "#898781"    # darker grey for data marks that carry no label (Q63)
PALE = "#e1e0d9"     # the benchmark bar on page 6 (Q67)
PALETTE = [ACCENT, MUTED, DARK, LIGHT, INK2, MID, GREY]   # categorical colours, in this fixed order
# A true minus sign (U+2212), escaped as a literal, in the negative section of signed formats.
S0, S2, SIGNED = "\\S$#,0", "\\S$#,0.00", "+\\S$#,0;\\−\\S$#,0;\\S$0"


def tag(*parts):
    return str(uuid.uuid5(NS, "/".join(parts)))


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def write_json(path, obj):
    write(path, json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- reference answers (the only source of title numbers)

REF = json.loads((ROOT / "docs" / "reference_answers.json").read_text(encoding="utf-8"))


def check_reference_is_current():
    """Titles quote reference_answers.json, so it must describe the same data the model loads."""
    with open(MODEL_CSV / "fact_entries.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    meta = REF.get("_meta", {})
    seen = {"entries": len(rows), "last_day": max(r["day"] for r in rows)}
    seen["data_sha256"] = config.data_fingerprint()
    if any(meta.get(k) != v for k, v in seen.items()):
        raise SystemExit("docs/reference_answers.json was computed from other data: run scripts/reference_answers.py first.")


check_reference_is_current()   # before any guard below reads REF


def sd(x, dp=0):
    return f"S${x:,.{dp}f}"


MONTH_NAMES = "January February March April May June July August September October November December".split()


def mon(m, long=False):
    """'2026-08' -> 'Aug 2026' (or 'August 2026')."""
    y, mo = m.split("-")
    name = MONTH_NAMES[int(mo) - 1]
    return f"{name if long else name[:3]} {y}"


def period(months):
    a, b = mon(months[0]), mon(months[-1])
    return f"{a[:3]} to {b}" if a[-4:] == b[-4:] else f"{a} to {b}"


F01, F02, F04, F05 = (REF[k] for k in ("F01_typical_month", "F02_where_it_goes", "F04_mix_shift", "F05_weekdays"))
F06, F08, F09, F10 = (REF[k] for k in ("F06_biggest_purchase", "F08_forecast", "F09_investing", "F10_this_month"))
F11, A01, A02, A05 = (REF[k] for k in ("F11_habits", "A01_volume_vs_price", "A02_ticket_distribution", "A05_data_quality"))
A08 = REF["A08_forecast_accuracy"]
EV = REF["EVIDENCE"]
EARLY, RECENT = period(F04["patchy_months"]), period(F04["same_day_months"])
N_MONTHS = F01["months"]
N_RECENT = len(F04["same_day_months"])
# Q47: the evidence window is set once, in scripts/config.py; the reference file must have been computed on it.
if F01["window"].split(" to ") != [config.WINDOW_START, config.WINDOW_END]:
    raise SystemExit(f"reference_answers.json uses the window {F01['window']}, config.py {config.WINDOW_START} to {config.WINDOW_END}: "
                     "rerun scripts/reference_answers.py.")
WINDOW = period([config.WINDOW_START, config.WINDOW_END])
TOP_DAY = F05["top_day"]
TOP_DAY_LONG = {"Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday", "Fri": "Friday", "Sat": "Saturday", "Sun": "Sunday"}[TOP_DAY]
BIG = A02["big_purchases"]
if BIG["threshold"] != config.BIG_PURCHASE or config.BIG_PURCHASE != 45:
    raise SystemExit(f"reference_answers.json uses a big buy of S${BIG['threshold']}, config.py S${config.BIG_PURCHASE}. The S$45 edge is also in "
                     "build_db.TICKET_BANDS, reference_answers GROUPS, the Size and Bridge tables, SIZE_COLOURS, page 4's text and sql/09: "
                     "change them together, then run refresh.py.")
THIS_MONTH = mon(F10["month"], long=True).split()[0]

# ---- the data contract of the 26 Nov 2026 decisions
# Every key below is read from docs/reference_answers.json. A missing key does not crash the page code: it is
# collected, and the build stops at the end with the full list, so the data layer can be fixed in one pass.
MISSING = []


def need(path, default=0):
    node = REF
    for key in path.split("."):
        if not isinstance(node, dict) or key not in node:
            if path not in MISSING:
                MISSING.append(path)
            return default
        node = node[key]
    return node


# The last full day of data (the export was taken during the next day): the stamp on every page and the pace.
LAST_FULL_DAY = need("F10_this_month.last_full_day", f"{F10['month']}-{int(F10['days_elapsed']):02d}")
DATA_TO = f"{int(LAST_FULL_DAY[8:])} {mon(LAST_FULL_DAY[:7])}"
# Q22: categories left out of every budget total (no spending in the window, or placeholders).
BUDGET_EXCLUDED = need("F07_budgets.in_force.excluded", ["Investment", "Bills & Utilities", "Education", "Entertainment"])
HABIT_MIN = need("F11_habits.min_months", 6)
DISCRETIONARY = config.DISCRETIONARY   # Q37: subscription sign-ups count
FOOD_INF = need("F07_budgets.in_force.food_budget")                         # food's budget in force at the end of the window


def next_month(m):
    y, mo = int(m[:4]), int(m[5:])
    return f"{y + mo // 12}-{mo % 12 + 1:02d}"


# Period words in the page text are read from the reference file or config.py, never typed in (Q49).
SINCE = mon(F04["same_day_months"][0])                                      # "May 2026": the first same-day-logging month
SINCE_M = SINCE[:3]                                                         # "May"
RECENT_SHORT = f"{SINCE_M} to {mon(F04['same_day_months'][-1])[:3]}"        # "May to Oct" (one period style everywhere)
IN_FORCE_MON = mon(need("F07_budgets.in_force.as_of", f"{config.WINDOW_END}-01")[:7])   # "Oct 2026": budgets in force then
SAME_BEFORE = period(need("A05_data_quality.same_day_pct_months_before", [config.WINDOW_START, config.WINDOW_END]))
# Q11: Subscriptions' first entry, and gaming in that month and the next, stated as facts and checked here.
SUBS = need("EVIDENCE.subscriptions_start", {})
SUBS_SINCE = mon(SUBS.get("month") or config.WINDOW_START, long=True)                    # "April 2026"
if SUBS and not SUBS.get("gaming_fell_next_month"):
    raise SystemExit("'Gaming fell in <month>, the month after Subscriptions began' no longer holds: reword pages 2 and 8.")
GAMING_LINE = f"Gaming fell in {mon(SUBS.get('next_month') or config.WINDOW_END, long=True)}, the month after Subscriptions began"
# Q22: why each category is left out of budget totals, named per category from the data.
_WHY = {}
for _w in need("F07_budgets.in_force.excluded_why", []):
    _WHY.setdefault((_w["reason"], _w.get("since")), []).append(_w["category"])
_VERB = {"saving": ("is", "are", "saving"), "no spending": ("has", "have", "no spending"), "none since": ("has", "have", "none since")}
EXCLUDED_WHY = "; ".join(
    f"{' and '.join(cs)} {_VERB[r][len(cs) > 1]} {_VERB[r][2]}" + (f" {mon(since, long=True)}" if since else "") for (r, since), cs in _WHY.items())
# D, Q40: the trial of the page 7 changes and its decision date are decisions, kept in config.py.
TRIAL = period(config.TRIAL_MONTHS)                                                       # "Dec 2026 to Feb 2027"
DECIDE_ON = f"{int(config.DECISION_DATE[8:])} {mon(config.DECISION_DATE[:7])}"           # "7 Mar 2027"
V2 = mon(config.DECISION_DATE[:7], long=True)                                             # "March 2027"
TRIAL_FROM = mon(config.TRIAL_MONTHS[0], long=True).split()[0]                            # "December"
FIRST_CHECK = mon(next_month(config.TRIAL_MONTHS[0]), long=True)                          # "January 2027"


# ---------------------------------------------------------------- semantic model (TMDL)

M_TYPES = {"text": ("string", "type text"), "date": ("dateTime", "type date"), "money": ("decimal", "Currency.Type"), "int": ("int64", "Int64.Type")}
TABLES = {
    "fact_entries": {
        "id": "text", "day": "date", "kind": "text", "category": "text", "item": "text", "display_label": "text", "amount": "money",
        "has_note": "int", "flow": "text", "created_at": "text", "logged_day": "date", "lag_days": "int", "log_timing": "text",
        "log_timing_order": "int", "ticket_band": "text", "ticket_band_order": "int", "spend_decile": "int",
        "is_ride_hailing": "int", "is_fast_food": "int",
    },
    "dim_date": {
        "day": "date", "year": "int", "month": "text", "month_name": "text", "month_short": "text", "week_start": "date", "dow": "int",
        "dow_name": "text", "is_weekend": "int", "day_of_month": "int", "month_half": "text", "full_month": "int", "logging_period": "text",
    },
    "dim_category": {"category": "text", "monthly_budget": "money", "budget_in_force": "money"},
    "forecast": {"month": "text", "month_name": "text", "actual": "money", "forecast": "money", "low": "money", "high": "money", "method": "text"},
    "backtest": {"month": "text", "month_name": "text", "method": "text", "predicted": "money", "actual": "money", "abs_error": "money", "chosen": "int"},
}
SORT_BY = {("dim_date", "month_name"): "month", ("dim_date", "month_short"): "month", ("dim_date", "dow_name"): "dow",
           ("fact_entries", "log_timing"): "log_timing_order", ("fact_entries", "ticket_band"): "ticket_band_order",
           ("backtest", "month_name"): "month", ("forecast", "month_name"): "month"}
# item stays in the model only as the key that decides a repeat purchase (bought in 6+ months); pages show display_label.
HIDDEN = {("fact_entries", c) for c in ("id", "item", "habit_key", "created_at", "log_timing_order", "ticket_band_order", "log_group_order")} | {("dim_date", "dow")}
FORMATS = {"money": S2, "date": "dd mmm yyyy", "int": "0"}

PATCHY, SAMEDAY = '"Patchy logging"', '"Same-day logging"'
FULL = "KEEPFILTERS ( dim_date[full_month] = 1 )"
RECENT_FULL = f"dim_date[logging_period] = {SAMEDAY}, {FULL}"
CHOSEN = "backtest[chosen] = 1"
BENCH = A08.get("benchmark_method", "long-run average")

# Size bands in words (Q70), in band order, from the bands reference_answers.py reports.
BAND_WORDS = [b["band"] for b in A02["bands"]]   # already in words ("Under S$5", "S$45 to S$100", ...)
# Calculated columns, computed at refresh: (table, name, kind, sort by, DAX)
CALC_COLUMNS = [
    # The unit of a repeat purchase (Q3, Q18): a generic label groups all its spellings (Ride-hailing, Fast food, ...);
    # an item with only the fallback label "<category> item" stays its own unit. Hidden: it holds item text.
    ("fact_entries", "habit_key", "text", None,
     'IF ( fact_entries[display_label] = fact_entries[category] & " item", fact_entries[item], fact_entries[display_label] )'),
    ("fact_entries", "size_band", "text", "ticket_band_order",
     "SWITCH ( fact_entries[ticket_band_order],\n    " + ",\n    ".join(f'{i + 1}, "{w}"' for i, w in enumerate(BAND_WORDS)) + "\n)"),
    # Red is only ever "over budget", and always carries the ▲ marker in its axis label (Q23).
    ("dim_category", "category_flag", "text", None, (
        "VAR c = dim_category[category]\nVAR b = dim_category[budget_in_force]\n"
        f'VAR months = COUNTROWS ( SUMMARIZE ( FILTER ( dim_date, dim_date[logging_period] = {SAMEDAY} && dim_date[full_month] = 1 ), dim_date[month] ) )\n'
        "VAR spend =\n    SUMX (\n        FILTER ( fact_entries, fact_entries[category] = c && fact_entries[flow] = \"spend\"\n"
        f"            && RELATED ( dim_date[logging_period] ) = {SAMEDAY} && RELATED ( dim_date[full_month] ) = 1 ),\n"
        "        fact_entries[amount]\n    )\nRETURN\n    c & IF ( b > 0 && DIVIDE ( spend, months ) > b, \" ▲\" )")),
    ("dim_date", "food_month_flag", "text", "month", (
        "VAR m = dim_date[month]\n"
        'VAR b = LOOKUPVALUE ( dim_category[budget_in_force], dim_category[category], "Food & Dining" )\n'
        "VAR food =\n    SUMX (\n        FILTER ( fact_entries, fact_entries[category] = \"Food & Dining\" && fact_entries[flow] = \"spend\" && RELATED ( dim_date[month] ) = m ),\n"
        "        fact_entries[amount]\n    )\nRETURN\n    dim_date[month_short] & IF ( b > 0 && food > b, \" ▲\" )")),
    ("backtest", "month_short", "text", "month",
     'VAR d = DATE ( VALUE ( LEFT ( backtest[month], 4 ) ), VALUE ( RIGHT ( backtest[month], 2 ) ), 1 )\nRETURN\n    FORMAT ( d, "mmm" ) & " ’" & FORMAT ( d, "yy" )'),
    ("forecast", "month_short", "text", "month",
     'VAR d = DATE ( VALUE ( LEFT ( forecast[month], 4 ) ), VALUE ( RIGHT ( forecast[month], 2 ) ), 1 )\nRETURN\n    FORMAT ( d, "mmm" ) & " ’" & FORMAT ( d, "yy" )'),
    # Page 8 (design pass): three logging groups instead of five shades of blue. The order column comes first.
    ("fact_entries", "log_group_order", "int", None,
     'SWITCH ( fact_entries[log_timing], "Same day", 1, "Batch-entered", 3, 2 )'),
    ("fact_entries", "log_group", "text", "log_group_order",
     'SWITCH ( fact_entries[log_timing], "Same day", "Logged on the day", "Batch-entered", "Typed in later, in one batch", "Logged later" )'),
    # Q67: the benchmark is not one of the four methods, and says so.
    ("backtest", "method_label", "text", None, 'UPPER ( LEFT ( backtest[method], 1 ) ) & MID ( backtest[method], 2, 100 )'),
]


def money(expr, dp=0):
    return f'FORMAT ( {expr}, "{S0 if dp == 0 else S2}" )'


def first_or_last_3(measure, order):
    """Average of a measure over the first (ASC) or last (DESC) three full months, whatever the page shows."""
    return (
        "VAR months =\n    CALCULATETABLE ( VALUES ( dim_date[month] ), REMOVEFILTERS ( dim_date ), dim_date[full_month] = 1 )\n"
        f"VAR pick = TOPN ( 3, months, dim_date[month], {order} )\n"
        f"RETURN\n    AVERAGEX ( pick, CALCULATE ( {measure}, ALLEXCEPT ( dim_date, dim_date[month] ) ) )")


def colour(condition, yes, no):
    return f'IF ( {condition}, "{yes}", "{no}" )'


def in_list(column, values):
    return f"{column} IN {{ " + ", ".join(f'"{v}"' for v in values) + " }"


def bands(orders):
    return f"fact_entries[ticket_band_order] IN {{ {', '.join(str(o) for o in orders)} }}"


WEEKDAY_MEDIAN = f"CALCULATE ( MEDIANX ( VALUES ( dim_date[day] ), [Spend (0 if none)] ), {FULL} )"
BUDGETED = "FILTER ( VALUES ( dim_category[category] ), [Budget] > 0 )"
# A repeat purchase is an item bought in 6+ of the full months; rows show its generic display label (Q3).
HABIT_FILTER = f"KEEPFILTERS ( FILTER ( VALUES ( fact_entries[habit_key] ), [Months bought] >= {HABIT_MIN} ) )"
HABITS = ('FILTER (\n        SUMMARIZE ( FILTER ( fact_entries, fact_entries[flow] = "spend" ), fact_entries[habit_key], fact_entries[category] ),\n'
          f"        [Months bought] >= {HABIT_MIN}\n    )")
# Budget categories exclude saving and the placeholders (Q22); every month is judged on the budget in force at the window's end.
BUDGET_RULE = ("CALCULATE (\n    SUM ( dim_category[budget_in_force] ),\n    KEEPFILTERS ( dim_category[budget_in_force] > 0 ),\n"
               f"    KEEPFILTERS ( NOT {in_list('dim_category[category]', BUDGET_EXCLUDED)} )\n)")
DISC = in_list("fact_entries[category]", DISCRETIONARY)
GROUP_ORDERS = {1: (1, 2), 2: (3, 4), 3: (5, 6)}   # Under S$10, S$10 to S$45, S$45 or more (ticket_band_order)
LAST_DAY_DAX = f"DATE ( {LAST_FULL_DAY[:4]}, {int(LAST_FULL_DAY[5:7])}, {int(LAST_FULL_DAY[8:])} )"
DEC = EV["decision"]
FOOD_NEW, SUBS_NEW = DEC["new_food_budget"], DEC["new_subscriptions_budget"]
DISC_NOW = need("EVIDENCE.decision.discretionary_big_spend_recent_a_month")
RIDE_NOW = DEC["ride_hailing_recent_a_month"]
# The targets are reference keys; the D rule (recent average minus config.TARGET_CUT, rounded to S$10) must agree with them.
DISC_AIM = need("EVIDENCE.decision.discretionary_big_spend_target", config.target_less_cut(DISC_NOW))
RIDE_AIM = need("EVIDENCE.decision.ride_hailing_target", config.target_less_cut(RIDE_NOW))
if (DISC_AIM, RIDE_AIM) != (config.target_less_cut(DISC_NOW), config.target_less_cut(RIDE_NOW)):
    raise SystemExit(f"Targets in reference_answers.json ({DISC_AIM}, {RIDE_AIM}) do not follow rule D: rerun scripts/reference_answers.py.")


def group_rule(period, measure="[Purchases per month]"):
    return ('VAR o = SELECTEDVALUE ( Size[Order] )\nRETURN\n    CALCULATE (\n        ' + measure + ',\n'
            f"        {period},\n        {FULL},\n        SWITCH ( o, 1, {bands(GROUP_ORDERS[1])}, 2, {bands(GROUP_ORDERS[2])}, 3, {bands(GROUP_ORDERS[3])} )\n    )")


def months_over(measure_filter, limit):
    return (f"VAR n = CALCULATE ( COUNTROWS ( FILTER ( VALUES ( dim_date[month] ), [Spend] > {limit} ) ), {measure_filter}, {RECENT_FULL} )\n"
            f"VAR m = CALCULATE ( [Months], {RECENT_FULL} )\nRETURN\n    n + 0 & \" of \" & m")


MEASURES = [
    # (display folder, name, format, DAX)
    ("1 Core", "Spend", S2, 'CALCULATE ( SUM ( fact_entries[amount] ), fact_entries[flow] = "spend" )\n    - CALCULATE ( SUM ( fact_entries[amount] ), fact_entries[flow] = "refund" )'),
    ("1 Core", "Spend (0 if none)", S2, "[Spend] + 0"),
    ("1 Core", "Purchases", "#,0", 'CALCULATE ( COUNTROWS ( fact_entries ), fact_entries[flow] = "spend" )'),
    ("1 Core", "Invested", S2, 'CALCULATE ( SUM ( fact_entries[amount] ), fact_entries[flow] = "saving" )'),
    ("1 Core", "Months", "0", "COUNTROWS ( VALUES ( dim_date[month] ) )"),
    # Monthly averages always use full months only (Aug 2025 and the export month are partial), on any page.
    ("1 Core", "Avg monthly spend", S0, f"CALCULATE ( DIVIDE ( [Spend], [Months] ), {FULL} )"),
    ("1 Core", "Median month", S0, f"CALCULATE ( MEDIANX ( VALUES ( dim_date[month] ), [Spend (0 if none)] ), {FULL} )"),
    ("1 Core", "Lowest month", S0, f"CALCULATE ( MINX ( VALUES ( dim_date[month] ), [Spend (0 if none)] ), {FULL} )"),
    ("1 Core", "Highest month", S0, f"CALCULATE ( MAXX ( VALUES ( dim_date[month] ), [Spend (0 if none)] ), {FULL} )"),
    # Investing is only ever shown as a share of money logged, never in S$ (Q6, Q10, Q14).
    ("1 Core", "Invested share of money logged", "0%", f"CALCULATE ( DIVIDE ( [Invested], [Invested] + [Spend] ), {FULL} )"),
    ("1 Core", "Invested share, patchy logging", "0%", f"CALCULATE ( [Invested share of money logged], dim_date[logging_period] = {PATCHY} )"),
    ("1 Core", "Invested share, same-day logging", "0%", f"CALCULATE ( [Invested share of money logged], dim_date[logging_period] = {SAMEDAY} )"),
    ("1 Core", "Spend per calendar day", S2, "DIVIDE ( [Spend (0 if none)], COUNTROWS ( dim_date ) )"),
    ("1 Core", "Share of spend", "0.0%", "DIVIDE ( [Spend], CALCULATE ( [Spend], ALLSELECTED ( fact_entries ), ALLSELECTED ( dim_category ) ) )"),
    ("1 Core", "Share of purchases", "0.0%", "DIVIDE ( [Purchases], CALCULATE ( [Purchases], ALLSELECTED ( fact_entries ), ALLSELECTED ( dim_category ) ) )"),
    ("2 Trend", "First 3 months average", S0, first_or_last_3("[Spend (0 if none)]", "ASC")),
    ("2 Trend", "Last 3 months average", S0, first_or_last_3("[Spend (0 if none)]", "DESC")),
    ("2 Trend", "Logged days", "0", "DISTINCTCOUNT ( fact_entries[day] )"),
    ("2 Trend", "Logged days a month, patchy logging", "0", f"CALCULATE ( AVERAGEX ( VALUES ( dim_date[month] ), [Logged days] ), dim_date[logging_period] = {PATCHY}, {FULL} )"),
    ("2 Trend", "Logged days a month, same-day logging", "0", f"CALCULATE ( AVERAGEX ( VALUES ( dim_date[month] ), [Logged days] ), dim_date[logging_period] = {SAMEDAY}, {FULL} )"),
    ("2 Trend", f"Median {TOP_DAY_LONG}", S0, f'CALCULATE ( MEDIANX ( VALUES ( dim_date[day] ), [Spend (0 if none)] ), dim_date[dow_name] = "{TOP_DAY}", {FULL} )'),
    # Q42: this month counts full days only; the export day itself is incomplete.
    ("3 This month", "Last full day", "dd mmm yyyy", LAST_DAY_DAX),
    ("3 This month", "Spent this month so far", S0, (
        "VAR d = [Last full day]\nRETURN\n    CALCULATE ( [Spend], REMOVEFILTERS ( dim_date ), dim_date[day] >= DATE ( YEAR ( d ), MONTH ( d ), 1 ), dim_date[day] <= d )")),
    ("3 This month", "Run-rate this month", S0, "VAR d = [Last full day]\nRETURN\n    DIVIDE ( [Spent this month so far], DAY ( d ) ) * DAY ( EOMONTH ( d, 0 ) )"),
    ("3 This month", "Next-month forecast", S0, "MAX ( forecast[forecast] )"),
    ("3 This month", "Forecast range", "", f'{money("MAX ( forecast[low] )")} & " to " & {money("MAX ( forecast[high] )")}'),
    ("4 Drivers", "Purchases per month", "0.0", "DIVIDE ( [Purchases], [Months] )"),
    ("4 Drivers", "Avg ticket", S2, "DIVIDE ( [Spend], [Purchases] )"),
    ("4 Drivers", "Median ticket", S2, 'CALCULATE ( MEDIAN ( fact_entries[amount] ), fact_entries[flow] = "spend" )'),
    ("4 Drivers", "Spend per month, patchy logging", S0, f"CALCULATE ( [Avg monthly spend], dim_date[logging_period] = {PATCHY} )"),
    ("4 Drivers", "Spend per month, same-day logging", S0, f"CALCULATE ( [Avg monthly spend], dim_date[logging_period] = {SAMEDAY} )"),
    ("4 Drivers", "Change in monthly spend", SIGNED, "[Spend per month, same-day logging] - [Spend per month, patchy logging]"),
    ("4 Drivers", "Purchases per month, patchy logging", "0", f"CALCULATE ( [Purchases per month], dim_date[logging_period] = {PATCHY}, {FULL} )"),
    ("4 Drivers", "Purchases per month, same-day logging", "0", f"CALCULATE ( [Purchases per month], dim_date[logging_period] = {SAMEDAY}, {FULL} )"),
    ("4 Drivers", "Avg ticket, patchy logging", S2, "DIVIDE ( [Spend per month, patchy logging], [Purchases per month, patchy logging] )"),
    ("4 Drivers", "Avg ticket, same-day logging", S2, "DIVIDE ( [Spend per month, same-day logging], [Purchases per month, same-day logging] )"),
    # The bridge splits the rise by purchase size (band order, so the band wording can change freely).
    ("4 Drivers", "Bridge value", S0, (
        "VAR o = SELECTEDVALUE ( Bridge[Order] )\nVAR pick =\n    FILTER ( VALUES ( fact_entries[ticket_band_order] ), SWITCH ( o,\n"
        + ",\n".join(f"        {o}, {bands(GROUP_ORDERS[o])}" for o in GROUP_ORDERS) + " ) )\n"
        "RETURN\n    CALCULATE ( [Spend per month, same-day logging], pick ) - CALCULATE ( [Spend per month, patchy logging], pick )")),
    ("4 Drivers", "Big purchases", "#,0", f"CALCULATE ( [Purchases], fact_entries[amount] >= {BIG['threshold']} )"),
    ("4 Drivers", "Spend share of big purchases", "0%", f"DIVIDE ( CALCULATE ( [Spend], fact_entries[amount] >= {BIG['threshold']} ), [Spend] )"),
    ("5 Habits", "Months bought", "0", 'COUNTROWS ( SUMMARIZE ( FILTER ( fact_entries, fact_entries[flow] = "spend" ), dim_date[month] ) )'),
    ("5 Habits", "Habit: months bought", "0", f"VAR n = CALCULATE ( [Months bought], {HABIT_FILTER} )\nRETURN\n    IF ( n >= {HABIT_MIN}, n )"),
    ("5 Habits", "Habit: spend per month", S0, f"IF ( NOT ISBLANK ( [Habit: months bought] ), CALCULATE ( [Avg monthly spend], {HABIT_FILTER} ) )"),
    ("5 Habits", "Habit: share of spending", "0%", (
        f"IF ( NOT ISBLANK ( [Habit: months bought] ),\n    DIVIDE ( CALCULATE ( [Spend], {HABIT_FILTER}, {FULL} ), CALCULATE ( [Spend], REMOVEFILTERS ( fact_entries ), {FULL} ) ) )")),
    ("5 Habits", "Habit count", "0", f"CALCULATE ( COUNTROWS ( {HABITS} ), {FULL} )"),
    ("5 Habits", "Habit share of spend", "0%", f"CALCULATE (\n    VAR habits =\n        {HABITS}\n    RETURN\n        DIVIDE ( SUMX ( habits, [Spend] ), [Spend] ),\n    {FULL}\n)"),
    ("6 Budget", "Budget", S0, BUDGET_RULE),
    ("6 Budget", "Over budget", "0", "VAR b = [Budget]\nRETURN\n    IF ( b > 0 && [Spend] > b, 1 )"),
    # Budgets are judged on the same-day-logging months: they are the completely logged ones.
    ("6 Budget", "Recent minus budget", SIGNED, "IF ( [Budget] > 0, [Spend per month, same-day logging] - [Budget] )"),
    ("6 Budget", "Categories over budget, recent", "0", f"COUNTROWS ( FILTER ( {BUDGETED}, [Recent minus budget] > 0 ) )"),
    ("6 Budget", "Budgeted categories", "0", f"COUNTROWS ( {BUDGETED} )"),
    ("7 Forecast", "Backtest: actual", S0, "AVERAGE ( backtest[actual] )"),
    ("7 Forecast", "Backtest: forecast made beforehand", S0, f"CALCULATE ( AVERAGE ( backtest[predicted] ), {CHOSEN} )"),
    ("7 Forecast", "Typical error (MAE)", S0, "AVERAGE ( backtest[abs_error] )"),
    ("7 Forecast", "Typical error, chosen method", S0, f"CALCULATE ( AVERAGE ( backtest[abs_error] ), {CHOSEN} )"),
    ("7 Forecast", "Typical error as a share of the month", "0%", f"CALCULATE ( AVERAGEX ( backtest, DIVIDE ( backtest[abs_error], backtest[actual] ) ), {CHOSEN} )"),
    ("7 Forecast", "Worst miss", S0, f"CALCULATE ( MAX ( backtest[abs_error] ), {CHOSEN} )"),
    ("7 Forecast", "Test months", "0", f"CALCULATE ( DISTINCTCOUNT ( backtest[month] ), {CHOSEN} )"),
    ("8 Data quality", "Entries", "#,0", "VAR d = [Last full day]\nRETURN\n    CALCULATE ( COUNTROWS ( fact_entries ), KEEPFILTERS ( dim_date[day] <= d ) )"),
    ("8 Data quality", "Same-day share", "0%", 'DIVIDE ( CALCULATE ( [Entries], fact_entries[log_timing] = "Same day" ), [Entries] )'),
    ("8 Data quality", "Same-day share, same-day months", "0%", f"CALCULATE ( [Same-day share], dim_date[logging_period] = {SAMEDAY}, dim_date[full_month] = 1 )"),
    ("8 Data quality", "Same-day share, patchy months (excl. batch)", "0%", (
        f'CALCULATE ( [Same-day share], dim_date[logging_period] = {PATCHY}, dim_date[full_month] = 1, fact_entries[log_timing] <> "Batch-entered" )')),
    ("8 Data quality", "Batch-entered entries", "#,0", 'CALCULATE ( [Entries], fact_entries[log_timing] = "Batch-entered" )'),
    ("12 Evidence", "Purchases a month by size, before", "0.0", group_rule(f"dim_date[logging_period] = {PATCHY}")),
    ("12 Evidence", "Purchases a month by size, after", "0.0", group_rule(f"dim_date[logging_period] = {SAMEDAY}")),
    ("12 Evidence", "Top day share of spend", "0%", f'DIVIDE ( CALCULATE ( [Spend], dim_date[dow_name] = "{TOP_DAY}" ), [Spend] )'),
    ("12 Evidence", "Food a month, recent", S0, 'CALCULATE ( [Spend per month, same-day logging], dim_category[category] = "Food & Dining" )'),
    # Page 7 tracking numbers (Q36 to Q39): one number per change, the same-day-logging months as today's value.
    ("12 Evidence", "Food months over new budget", "", months_over('dim_category[category] = "Food & Dining"', FOOD_NEW)),
    ("12 Evidence", "Subscriptions months over new budget", "", months_over('dim_category[category] = "Subscriptions"', SUBS_NEW)),
    ("12 Evidence", "Discretionary big spend", S0, f"CALCULATE ( [Spend], {DISC}, fact_entries[amount] >= {BIG['threshold']} ) + 0"),
    ("12 Evidence", "Discretionary big spend a month, recent", S0, f"CALCULATE ( DIVIDE ( [Discretionary big spend], [Months] ), {RECENT_FULL} )"),
    ("12 Evidence", "Discretionary big spend a month, all months", S0, f"CALCULATE ( DIVIDE ( [Discretionary big spend], [Months] ), {FULL} )"),
    # Q18: one definition everywhere, as local flags (no item text in DAX).
    ("12 Evidence", "Ride-hailing", S0, "CALCULATE ( [Spend], fact_entries[is_ride_hailing] = 1 ) + 0"),
    ("12 Evidence", "Ride-hailing trips", "0", "CALCULATE ( [Purchases], fact_entries[is_ride_hailing] = 1 ) + 0"),
    ("12 Evidence", "Fast food", S0, "CALCULATE ( [Spend], fact_entries[is_fast_food] = 1 ) + 0"),
    ("12 Evidence", "Ride-hailing a month, recent", S0, f"CALCULATE ( DIVIDE ( [Ride-hailing], [Months] ), {RECENT_FULL} )"),
    ("12 Evidence", "Ride-hailing trips a week, recent", "0.0", f"CALCULATE ( DIVIDE ( [Ride-hailing trips], COUNTROWS ( dim_date ) / 7 ), {RECENT_FULL} )"),
    # Design pass (27 Nov 2026): each logging period is its own series, so the legend names the periods and each
    # period's average is drawn over its own months only (pages 1 and 4).
    ("13 Charts", "Spend, before", S0, f"CALCULATE ( [Spend], dim_date[logging_period] = {PATCHY} )"),
    ("13 Charts", "Spend, since", S0, f"CALCULATE ( [Spend], dim_date[logging_period] = {SAMEDAY} )"),
    # One series for both periods' averages, drawn as a step at May 2026 (pages 1 and 4).
    ("13 Charts", "Average month in each period", S0, (
        "SWITCH ( TRUE (),\n    NOT ISBLANK ( [Spend, before] ), CALCULATE ( [Spend per month, patchy logging], REMOVEFILTERS ( dim_date ) ),\n"
        "    NOT ISBLANK ( [Spend, since] ), CALCULATE ( [Spend per month, same-day logging], REMOVEFILTERS ( dim_date ) )\n)")),
    # Page 1 labels only three points: each period's average where its line starts, and the highest month.
    ("13 Charts", "Chart labels: page 1", S0, (
        "SWITCH ( SELECTEDVALUE ( dim_date[month] ),\n"
        f'    "{F04["patchy_months"][0]}", CALCULATE ( [Spend per month, patchy logging], REMOVEFILTERS ( dim_date ) ),\n'
        f'    "{F04["same_day_months"][0]}", CALCULATE ( [Spend per month, same-day logging], REMOVEFILTERS ( dim_date ) ),\n'
        f'    "{F01["highest_month"]}", [Spend]\n)')),
    # Before May 2026 a month can have no same-day entry at all (the batch months): show 0%, not a gap.
    ("13 Charts", "Same-day share, before", "0%", (
        f"IF ( NOT ISBLANK ( CALCULATE ( [Entries], dim_date[logging_period] = {PATCHY} ) ),\n"
        f"    CALCULATE ( [Same-day share], dim_date[logging_period] = {PATCHY} ) + 0 )")),
    ("13 Charts", "Same-day share, since", "0%", f"CALCULATE ( [Same-day share], dim_date[logging_period] = {SAMEDAY} )"),
    ("13 Charts", "Same-day share (0 if none)", "0%", "IF ( NOT ISBLANK ( [Entries] ), [Same-day share] + 0 )"),
    ("13 Charts", "Days with an entry, before", "0", f"CALCULATE ( [Logged days], dim_date[logging_period] = {PATCHY} )"),
    ("13 Charts", "Days with an entry, since", "0", f"CALCULATE ( [Logged days], dim_date[logging_period] = {SAMEDAY} )"),
    ("13 Charts", "Average days in each period", "0", (
        "SWITCH ( TRUE (),\n    NOT ISBLANK ( [Days with an entry, before] ), CALCULATE ( [Logged days a month, patchy logging], REMOVEFILTERS ( dim_date ) ),\n"
        "    NOT ISBLANK ( [Days with an entry, since] ), CALCULATE ( [Logged days a month, same-day logging], REMOVEFILTERS ( dim_date ) )\n)")),
    # Pages 3 and 4 use the same three sizes (Size table): the share of buys and of money in each, and money a month.
    ("13 Charts", "Share by size", "0%", (
        "VAR o = SELECTEDVALUE ( Size[Order] )\nVAR b = SELECTEDVALUE ( Basis[Order] )\nVAR part =\n    CALCULATE (\n"
        "        IF ( b = 1, [Purchases], [Spend] ),\n"
        f"        SWITCH ( o, 1, {bands(GROUP_ORDERS[1])}, 2, {bands(GROUP_ORDERS[2])}, 3, {bands(GROUP_ORDERS[3])} )\n    )\n"
        "RETURN\n    DIVIDE ( part, IF ( b = 1, [Purchases], [Spend] ) )")),
    ("13 Charts", "Spend a month by size, before", S0, group_rule(f"dim_date[logging_period] = {PATCHY}", "[Avg monthly spend]")),
    ("13 Charts", "Spend a month by size, since", S0, group_rule(f"dim_date[logging_period] = {SAMEDAY}", "[Avg monthly spend]")),
    ("13 Charts", "Extra buys a month by size", "+0.0;\\−0.0;0.0", "[Purchases a month by size, after] - [Purchases a month by size, before]"),
    ("13 Charts", "Extra spend a month by size", SIGNED, "[Spend a month by size, since] - [Spend a month by size, before]"),
    # Page 3: all spending split three ways, so the part a 24-hour pause can reach is drawn inside the big-buy share.
    ("13 Charts", "Spend share: discretionary big buys", "0%", f"DIVIDE ( CALCULATE ( [Spend], fact_entries[amount] >= {BIG['threshold']}, {DISC} ), [Spend] )"),
    ("13 Charts", "Spend share: other big buys", "0%",
     f"DIVIDE ( CALCULATE ( [Spend], fact_entries[amount] >= {BIG['threshold']}, NOT {DISC} ), [Spend] )"),
    ("13 Charts", "Spend share: everything else", "0%", f"DIVIDE ( CALCULATE ( [Spend], fact_entries[amount] < {BIG['threshold']} ), [Spend] )"),
    ("13 Charts", "Share of spend by weekday", "0%", "DIVIDE ( [Spend], CALCULATE ( [Spend], REMOVEFILTERS ( dim_date[dow_name], dim_date[dow] ) ) )"),
    # Page 1's bar (owner decision, 27 Nov 2026): the logging estimate computed in the model, term for term as sql/09, so the
    # chart is a check on docs/reference_answers.json, not a copy of it. The extra days with an entry are valued at the
    # small-buy spend per logged day (low end: before May; high end: since May, plus the extra big buys at the since-May average).
    ("13 Charts", "Logging: small spend a logged day, before", S2,
     f"CALCULATE ( DIVIDE ( CALCULATE ( [Spend], fact_entries[amount] < {BIG['threshold']} ), [Logged days] ), dim_date[logging_period] = {PATCHY}, {FULL} )"),
    ("13 Charts", "Logging: small spend a logged day, since", S2,
     f"CALCULATE ( DIVIDE ( CALCULATE ( [Spend], fact_entries[amount] < {BIG['threshold']} ), [Logged days] ), dim_date[logging_period] = {SAMEDAY}, {FULL} )"),
    ("13 Charts", "Logging: big buys a month, before", "0.00",
     f"CALCULATE ( DIVIDE ( CALCULATE ( [Purchases], fact_entries[amount] >= {BIG['threshold']} ), [Months] ), dim_date[logging_period] = {PATCHY}, {FULL} )"),
    ("13 Charts", "Logging: big buys a month, since", "0.00",
     f"CALCULATE ( DIVIDE ( CALCULATE ( [Purchases], fact_entries[amount] >= {BIG['threshold']} ), [Months] ), dim_date[logging_period] = {SAMEDAY}, {FULL} )"),
    ("13 Charts", "Logging: average big buy, since", S2,
     f"CALCULATE ( DIVIDE ( CALCULATE ( [Spend], fact_entries[amount] >= {BIG['threshold']} ), CALCULATE ( [Purchases], fact_entries[amount] >= {BIG['threshold']} ) ),\n"
     f"        dim_date[logging_period] = {SAMEDAY}, {FULL} )"),
    ("13 Charts", "Logging: low", S0,
     "( [Logged days a month, same-day logging] - [Logged days a month, patchy logging] ) * [Logging: small spend a logged day, before]"),
    ("13 Charts", "Logging: high", S0,
     "( [Logged days a month, same-day logging] - [Logged days a month, patchy logging] ) * [Logging: small spend a logged day, since]\n"
     "    + ( [Logging: big buys a month, since] - [Logging: big buys a month, before] ) * [Logging: average big buy, since]"),
    ("13 Charts", "Logging split", S0,
     "SWITCH ( SELECTEDVALUE ( LoggingSplit[PartOrder] ),\n    1, [Logging: low],\n    2, [Logging: high] - [Logging: low],\n"
     "    3, [Spend per month, same-day logging] - [Spend per month, patchy logging] - [Logging: high]\n)"),
    # Page 4 labels only its two averages, where each line starts (as page 1 does).
    ("13 Charts", "Chart labels: page 4", "0", (
        "SWITCH ( SELECTEDVALUE ( dim_date[month] ),\n"
        f'    "{F04["patchy_months"][0]}", CALCULATE ( [Logged days a month, patchy logging], REMOVEFILTERS ( dim_date ) ),\n'
        f'    "{F04["same_day_months"][0]}", CALCULATE ( [Logged days a month, same-day logging], REMOVEFILTERS ( dim_date ) )\n)')),
    # Page 6 labels only the months whose actual fell outside the forecast's typical range.
    ("13 Charts", "Forecast chart: outside its range", S0, (
        "VAR a = [Forecast chart: what I spent]\nVAR f = [Forecast chart: forecast]\nRETURN\n"
        "    IF ( NOT ISBLANK ( a ) && NOT ISBLANK ( f ) && ABS ( a - f ) > [Typical error, chosen method], a )")),
    # Page 5: food months over the budget in force, and page 7's one shared scale for its three charts.
    ("13 Charts", "Food months over budget in force", "", months_over('dim_category[category] = "Food & Dining"', FOOD_INF)),
    ("13 Charts", "Page 7 axis end", S0, (
        f"VAR months = CALCULATETABLE ( VALUES ( dim_date[month] ), REMOVEFILTERS ( dim_date ), {RECENT_FULL} )\n"
        "VAR peak =\n    MAXX (\n        months,\n        MAX (\n"
        '            MAX ( CALCULATE ( [Spend], REMOVEFILTERS ( dim_category ), dim_category[category] = "Food & Dining" ),\n'
        "                  CALCULATE ( [Discretionary big spend], REMOVEFILTERS ( dim_category ) ) ),\n"
        "            CALCULATE ( [Ride-hailing], REMOVEFILTERS ( dim_category ) )\n        )\n    )\n"
        "RETURN\n    peak * 1.05")),
    # Page 6: the backtest and next month on one axis; the band is the forecast plus or minus its typical miss.
    ("13 Charts", "Forecast chart: what I spent", S0, "SUM ( forecast[actual] )"),
    ("13 Charts", "Forecast chart: forecast", S0, (
        f"VAR m = SELECTEDVALUE ( forecast[month] )\nVAR bt = CALCULATE ( MAX ( backtest[predicted] ), {CHOSEN}, backtest[month] = m )\n"
        "RETURN\n    IF ( ISBLANK ( bt ), MAX ( forecast[forecast] ), bt )")),
    ("13 Charts", "Forecast chart: low", S0,
     "VAR f = [Forecast chart: forecast]\nRETURN\n    IF ( NOT ISBLANK ( f ), f - [Typical error, chosen method] )"),
    ("13 Charts", "Forecast chart: high", S0,
     "VAR f = [Forecast chart: forecast]\nRETURN\n    IF ( NOT ISBLANK ( f ), f + [Typical error, chosen method] )"),
    ("13 Charts", "Forecast chart: pace", S0, f'IF ( SELECTEDVALUE ( forecast[month] ) = "{F10["month"]}", [Run-rate this month] )'),
    # Colour rules: the accent goes to whatever the title is about, so emphasis can never disagree with the data.
    ("9 Colour rules", "Colour: top 3 categories", "", (
        "VAR r = RANKX ( ALLSELECTED ( dim_category[category] ), [Avg monthly spend],, DESC )\nRETURN\n    " + colour("r <= 3", ACCENT, GREY))),
    ("9 Colour rules", "Colour: dearest weekday", "", (
        "VAR best = MAXX ( ALLSELECTED ( dim_date[dow_name], dim_date[dow] ), [Spend per calendar day] )\nRETURN\n    "
        + colour("[Spend per calendar day] = best", ACCENT, GREY))),
    ("9 Colour rules", "Colour: against budget", "", colour("[Recent minus budget] > 0", RED, GREY)),
    ("9 Colour rules", "Colour: month over budget", "", colour("[Over budget] = 1", RED, GREY)),
    ("9 Colour rules", "Colour: chosen method", "", (
        f'SWITCH ( TRUE (),\n    MAX ( backtest[chosen] ) = 1, "{ACCENT}",\n    MAX ( backtest[method] ) = "{BENCH}", "{PALE}",\n    "{GREY}"\n)')),
    ("9 Colour rules", "Colour: same-day months", "", colour(f"MAX ( dim_date[logging_period] ) = {SAMEDAY}", ACCENT, GREY)),
    # Design pass: page 7's months over a proposed line are the point of each chart, so they take the accent (blue);
    # red stays for budgets in force (Q23).
    ("9 Colour rules", "Colour: food over new budget", "", colour(f"[Spend] > {FOOD_NEW}", ACCENT, GREY)),
    ("9 Colour rules", "Colour: discretionary over aim", "", colour(f"[Discretionary big spend] > {DISC_AIM}", ACCENT, GREY)),
    ("9 Colour rules", "Colour: ride-hailing over aim", "", colour(f"[Ride-hailing] > {RIDE_AIM}", ACCENT, GREY)),
    ("9 Colour rules", "Colour: big size", "", colour("SELECTEDVALUE ( Size[Order] ) = 3", ACCENT, GREY)),
    # Page 5's food labels sit at the foot of each bar: white on the red over-budget bars, ink on the grey ones.
    ("9 Colour rules", "Colour: label on month bar", "", colour("[Over budget] = 1", "#ffffff", INK)),
    ("9 Colour rules", "Colour: top 2 repeat purchases", "", (
        "VAR r = RANKX ( ALLSELECTED ( fact_entries[display_label] ), [Habit: share of spending],, DESC )\nRETURN\n    "
        + colour("r <= 2", ACCENT, GREY))),
    # One line of context under each number tile, built from live measures so it can never go stale.
    ("10 Tile notes", "Note: typical month", "", f'"median " & {money("[Median month]")} & " · range " & {money("[Lowest month]")} & " to " & {money("[Highest month]")}'),
    ("10 Tile notes", "Note: invested", "", f'FORMAT ( [Invested share, patchy logging], "0%" ) & " before {SINCE_M}  ·  of money logged"'),
    ("10 Tile notes", "Note: this month", "", f'"pace " & {money("[Run-rate this month]")} & " vs forecast " & {money("[Next-month forecast]")}'),
    ("10 Tile notes", "Top category spend", S0, "MAXX ( ALLSELECTED ( dim_category[category] ), [Avg monthly spend] )"),
    ("10 Tile notes", "Note: top category", "", (
        "VAR t = TOPN ( 1, ALLSELECTED ( dim_category[category] ), [Avg monthly spend], DESC )\nRETURN\n"
        '    CONCATENATEX ( t, dim_category[category], ", " ) & " · " & FORMAT ( DIVIDE ( [Top category spend], [Avg monthly spend] ), "0%" ) & " of spending"')),
    ("10 Tile notes", "Top 3 share of spend", "0%", (
        "VAR t = TOPN ( 3, ALLSELECTED ( dim_category[category] ), [Avg monthly spend], DESC )\nRETURN\n    DIVIDE ( SUMX ( t, [Avg monthly spend] ), [Avg monthly spend] )")),
    ("10 Tile notes", "Note: top 3", "", (
        "VAR t = TOPN ( 3, ALLSELECTED ( dim_category[category] ), [Avg monthly spend], DESC )\nRETURN\n"
        '    CONCATENATEX ( t, dim_category[category], ", ", [Avg monthly spend], DESC )')),
    ("10 Tile notes", "Note: habits", "", f'[Habit count] & " items bought in {HABIT_MIN} or more of the {N_MONTHS} months"'),
    ("10 Tile notes", f"Note: median {TOP_DAY_LONG}", "", (
        'VAR t =\n    ADDCOLUMNS (\n        FILTER ( ALL ( dim_date[dow_name] ), dim_date[dow_name] IN { "Mon", "Tue", "Wed", "Thu" } ),\n'
        f'        "@m", {WEEKDAY_MEDIAN}\n    )\nRETURN\n'
        f'    "Mon to Thu medians: " & {money("MINX ( t, [@m] )")} & " to " & {money("MAXX ( t, [@m] )")}')),
    ("10 Tile notes", "Note: big purchases", "", (
        f'[Big purchases] & " of " & FORMAT ( [Purchases], "#,0" ) & " purchases cost {sd(BIG["threshold"])} or more"')),
    ("10 Tile notes", "Note: average purchase", "", f'"median " & {money("[Median ticket]", 2)} & " · big buys pull the average up"'),
    ("10 Tile notes", "Note: spend before", "", (
        f'{money("[Spend per month, patchy logging]")} & " a month before {SINCE_M}  ·  +" & '
        'FORMAT ( DIVIDE ( [Change in monthly spend], [Spend per month, patchy logging] ), "0%" )')),
    ("10 Tile notes", "Note: purchases before", "", (
        f'FORMAT ( [Purchases per month, patchy logging], "0" ) & " a month before {SINCE_M}  ·  +" & '
        'FORMAT ( DIVIDE ( [Purchases per month, same-day logging], [Purchases per month, patchy logging] ) - 1, "0%" )')),
    ("10 Tile notes", "Note: ticket before", "", f'{money("[Avg ticket, patchy logging]", 2)} & " before · extra small buys pull it down"'),
    ("10 Tile notes", "Note: logged days", "", f'FORMAT ( [Logged days a month, patchy logging], "0" ) & " a month in {EARLY}"'),
    ("10 Tile notes", "Note: budget total", "", (
        '[Budgeted categories] & " categories  ·  spending is " & FORMAT ( DIVIDE ( [Spend per month, same-day logging], [Budget] ), "0%" ) & " of it"')),
    ("10 Tile notes", "Note: spend against budget", "", 'FORMAT ( DIVIDE ( [Spend per month, same-day logging], [Budget] ), "0%" ) & " of the budget total"'),
    ("10 Tile notes", "Note: categories over", "", f'CONCATENATEX ( FILTER ( {BUDGETED}, [Recent minus budget] > 0 ), dim_category[category], ", ", [Recent minus budget], DESC )'),
    ("10 Tile notes", "Note: forecast", "", (
        f'"range " & [Forecast range] & " · held in {EV["forecast"]["held_within_typical_error"]} of {EV["forecast"]["test_months"]} past months"')),
    ("10 Tile notes", "Note: typical error", "", (
        f'FORMAT ( [Typical error as a share of the month], "0%" ) & " of a month\'s spend on average  ·  worst " & {money("[Worst miss]")} & " in {mon(A08["worst_month"])}"')),
    ("10 Tile notes", "Note: worst miss", "", (
        f'VAR worst = [Worst miss]\nRETURN\n    CALCULATE ( MAX ( backtest[month_name] ), {CHOSEN}, backtest[abs_error] = worst ) & " · typical error without {mon(A08["worst_month"], long=True).split()[0]}: {sd(A08["mae_without_worst"])}"')),
    ("10 Tile notes", "Note: same-day before", "", f'FORMAT ( [Same-day share, patchy months (excl. batch)], "0%" ) & " in {SAME_BEFORE} · earlier months were typed in later"'),
    ("10 Tile notes", "Note: batch", "", f'"typed in during {mon(A05["batch_entered_on"][:7])}, for {period([A05["batch_first_day"][:7], A05["batch_last_day"][:7]])}"'),
    ("10 Tile notes", "Note: entries", "", f'FORMAT ( CALCULATE ( [Purchases], {FULL} ), "#,0" ) & " purchases in full months; the rest: investing, part months"'),
    ("10 Tile notes", "Note: top day share", "", '"of all spending · " & FORMAT ( DIVIDE ( 1, 7 ), "0%" ) & " if every day cost the same"'),
    ("10 Tile notes", "Note: food recent", "", f'"budget {sd(FOOD_INF)}  ·  " & {money(f"[Food a month, recent] - {FOOD_INF}")} & " a month over"'),
    ("10 Tile notes", "Note: food months over", "", (
        f'"every month since {SINCE_M}, against a {sd(FOOD_INF)} budget"'
        if need("F07_budgets.in_force.food_months_over_last6") == len(F04["same_day_months"])
        else f'"{need("F07_budgets.in_force.food_months_over_last6")} of {len(F04["same_day_months"])} months since {SINCE_M}, against a {sd(FOOD_INF)} budget"')),
    ("10 Tile notes", "Note: food over new budget", "", (
        f'"subscriptions over {sd(SUBS_NEW)}: " & [Subscriptions months over new budget] & " · food at {sd(FOOD_INF)}: {DEC["food_months_over_old_budget_last6"]} of {N_RECENT}"')),
    ("10 Tile notes", "Note: discretionary", "", f'"aim: under {sd(DISC_AIM)} a month · all {N_MONTHS} months " & {money("[Discretionary big spend a month, all months]")}'),
    ("10 Tile notes", "Note: ride-hailing", "", f'"aim: under {sd(RIDE_AIM)} a month · now " & FORMAT ( [Ride-hailing trips a week, recent], "0.0" ) & " trips a week"'),
]

CALC_TABLES = {
    # The rise, split by purchase size; the waterfall's total is the whole rise.
    "Bridge": ({"Step": "text", "Order": "int"}, {"Step": "Order"},
               'DATATABLE ( "Step", STRING, "Order", INTEGER, { { "Under S$10", 1 }, { "S$10 to S$45", 2 }, { "S$45 or more", 3 } } )'),
    "Size": ({"Group": "text", "Order": "int"}, {"Group": "Order"},
             'DATATABLE ( "Group", STRING, "Order", INTEGER, { { "Under S$10", 1 }, { "S$10 to S$45", 2 }, { "S$45 or more", 3 } } )'),
    # Page 3: the two things each size is a share of.
    "Basis": ({"Basis": "text", "Order": "int"}, {"Basis": "Order"},
              'DATATABLE ( "Basis", STRING, "Order", INTEGER, { { "Share of buys", 1 }, { "Share of money", 2 } } )'),
}


def q(name):
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else "'" + name.replace("'", "''") + "'"


def indent(text, tabs):
    return "\n".join("\t" * tabs + line for line in text.split("\n"))


def column_block(table, col, kind, calculated=False):
    dtype = M_TYPES[kind][0]
    lines = [f"\tcolumn {q(col)}", f"\t\tdataType: {dtype}"]
    if kind in FORMATS:
        lines.append(f"\t\tformatString: {FORMATS[kind]}")
    if (table, col) in HIDDEN or (calculated and col == "Order"):
        lines.append("\t\tisHidden")
    if table == "dim_date" and col == "day":
        lines.append("\t\tisKey")
    lines += [f"\t\tlineageTag: {tag(table, col)}", "\t\tsummarizeBy: none"]
    if calculated:
        lines += ["\t\tisNameInferred", f"\t\tsourceColumn: [{col}]"]
    else:
        lines.append(f"\t\tsourceColumn: {col}")
    sort = SORT_BY.get((table, col)) or (CALC_TABLES.get(table, (None, {}))[1].get(col) if calculated else None)
    if sort:
        lines.append(f"\t\tsortByColumn: {q(sort)}")
    lines += ["", "\t\tannotation SummarizationSetBy = Automatic"]
    return "\n".join(lines)


def csv_header(table):
    with open(MODEL_CSV / f"{table}.csv", encoding="utf-8", newline="") as fh:
        return next(csv.reader(fh))


def csv_partition(table, cols):
    """Load the CSV, keep the model's columns (in the model's order) and type them; extra CSV columns are dropped."""
    header = csv_header(table)
    missing = [c for c in cols if c not in header]
    if missing:
        raise SystemExit(f"data/model/{table}.csv has no column(s) {missing}: run scripts/build_db.py (or update TABLES).")
    keep = ", ".join(f'"{c}"' for c in cols)
    types =", ".join(f'{{"{c}", {M_TYPES[k][1]}}}' for c, k in cols.items())
    m = (
        "let\n"
        f'    Source = Csv.Document ( File.Contents ( DataFolder & "\\{table}.csv" ), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv] ),\n'
        "    Promoted = Table.PromoteHeaders ( Source, [PromoteAllScalars = true] ),\n"
        '    Blanks = Table.TransformColumns ( Promoted, {}, each if _ = "" then null else _ ),\n'
        f"    Kept = Table.SelectColumns ( Blanks, {{{keep}}} ),\n"
        f'    Typed = Table.TransformColumnTypes ( Kept, {{{types}}}, "en-US" )\n'
        "in\n    Typed"
    )
    return f"\tpartition {q(table)} = m\n\t\tmode: import\n\t\tsource =\n{indent(m, 4)}"


def table_tmdl(table, cols):
    parts = [f"table {q(table)}", f"\tlineageTag: {tag(table)}"]
    if table == "dim_date":
        parts.append("\tdataCategory: Time")
    parts.append("")
    if table == "fact_entries":
        for folder, name, fmt, dax in MEASURES:
            m = [f"\tmeasure {q(name)} =", indent(dax, 3)]
            if fmt:
                m.append(f"\t\tformatString: {fmt}")
            m += [f"\t\tdisplayFolder: {folder}", f"\t\tlineageTag: {tag('measure', name)}", ""]
            parts.append("\n".join(m))
    for col, kind in cols.items():
        parts += [column_block(table, col, kind), ""]
    for t, col, kind, sort, dax in CALC_COLUMNS:
        if t == table:
            lines = [f"\tcolumn {q(col)} =", indent(dax, 3), f"\t\tdataType: {M_TYPES[kind][0]}"]
            if (table, col) in HIDDEN:
                lines.append("\t\tisHidden")
            lines += [f"\t\tlineageTag: {tag(table, col)}", "\t\tsummarizeBy: none"]
            if sort:
                lines.append(f"\t\tsortByColumn: {q(sort)}")
            parts += ["\n".join(lines + ["", "\t\tannotation SummarizationSetBy = Automatic"]), ""]
    parts += [csv_partition(table, cols), "", "\tannotation PBI_ResultType = Table", ""]
    return "\n".join(parts)


def calc_table_tmdl(table, cols, dax):
    parts = [f"table {q(table)}", f"\tlineageTag: {tag(table)}", ""]
    for col, kind in cols.items():
        parts += [column_block(table, col, kind, calculated=True), ""]
    parts += [f"\tpartition {q(table)} = calculated\n\t\tmode: import\n\t\tsource =\n{indent(dax, 4)}", ""]
    return "\n".join(parts)


def build_model(base):
    d = base / "definition"
    write_json(base / "definition.pbism", {"$schema": SCHEMA + "item/semanticModel/definitionProperties/1.0.0/schema.json", "version": "4.0", "settings": {}})
    write(d / "database.tmdl", f"database {q(NAME)}\n\tcompatibilityLevel: 1600\n")
    refs = "\n".join(f"ref table {q(t)}" for t in [*TABLES, *CALC_TABLES])
    write(d / "model.tmdl", (
        "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\tdiscourageImplicitMeasures\n\tsourceQueryCulture: en-US\n"
        "\tdataAccessOptions\n\t\tlegacyRedirects\n\t\treturnErrorValuesAsNull\n\n"
        "annotation __PBI_TimeIntelligenceEnabled = 0\n\n" + refs + "\n"))
    folder = DATA_FOLDER.replace('"', '""')   # a placeholder: this file is tracked, and a real path says who and where
    write(d / "expressions.tmdl", (
        f'expression DataFolder = "{folder}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
        f"\tlineageTag: {tag('DataFolder')}\n\n\tannotation PBI_ResultType = Text\n"))
    rels = [("fact_entries", "day", "dim_date", "day"), ("fact_entries", "category", "dim_category", "category")]
    write(d / "relationships.tmdl", "\n".join(
        f"relationship {tag('rel', a, b)}\n\tfromColumn: {q(a)}.{q(b)}\n\ttoColumn: {q(c)}.{q(e)}\n" for a, b, c, e in rels))
    for t, cols in TABLES.items():
        write(d / "tables" / f"{t}.tmdl", table_tmdl(t, cols))
    for t, (cols, _, dax) in CALC_TABLES.items():
        write(d / "tables" / f"{t}.tmdl", calc_table_tmdl(t, cols, dax))


# ---------------------------------------------------------------- report (PBIR)

def lit(v):
    if isinstance(v, bool):
        s = "true" if v else "false"
    elif isinstance(v, int):
        s = f"{v}L"
    elif isinstance(v, float):
        s = f"{v}D"
    else:
        s = "'" + str(v).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": s}}}


def C(entity, prop):
    return {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def M(prop):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": "fact_entries"}}, "Property": prop}}


def ref_of(field):
    kind = "Column" if "Column" in field else "Measure"
    return f'{field[kind]["Expression"]["SourceRef"]["Entity"]}.{field[kind]["Property"]}'


def proj(field, active=None, name=None):
    out = {"field": field, "queryRef": ref_of(field), "nativeQueryRef": name or ref_of(field).split(".", 1)[1]}
    if name:
        out["displayName"] = name
    if active is not None:
        out["active"] = active
    return out


def sort_by(field, direction="Descending"):
    return {"sort": [{"field": field, "direction": direction}]}


def solid(hex_colour):
    return {"solid": {"color": lit(hex_colour)}}


def by_rule(measure):
    """A colour that a measure decides (the measure returns a hex code)."""
    return {"solid": {"color": {"expr": M(measure)}}}


def props(selector=None, **properties):
    out = {"properties": properties}
    if selector:
        out["selector"] = selector
    return out


EACH_POINT = {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}
DEFAULT = {"id": "default"}


def series(measure):
    return {"metadata": f"fact_entries.{measure}"}


def where(column, value):
    return {"data": [{"scopeId": {"Comparison": {"ComparisonKind": 0, "Left": column, "Right": {"Literal": {"Value": f"'{value}'"}}}}}]}


def visual(name, box, vtype, roles=None, sort=None, objects=None, title=None, subtitle=None, alt=None, container=None, filters=None):
    """One visual. A role's fields are query fields, or (field, display name) pairs."""
    x, y, w, h = box
    v = {"visualType": vtype}
    if roles:
        qs = {}
        for role, fields in roles.items():
            pairs = [f if isinstance(f, tuple) else (f, None) for f in fields]
            qs[role] = {"projections": [proj(f, True if role in ("Category", "Rows") and i == 0 else None, n) for i, (f, n) in enumerate(pairs)]}
        v["query"] = {"queryState": qs}
        if sort:
            v["query"]["sortDefinition"] = sort
    if objects:
        v["objects"] = objects
    vco = dict(container or {})
    if title:
        vco["title"] = [props(show=lit(True), text=lit(title))]
    if subtitle:
        vco["subTitle"] = [props(show=lit(True), text=lit(subtitle))]
    if alt:
        vco["general"] = [props(altText=lit(alt))]
    if vco:
        v["visualContainerObjects"] = vco
    # Titles are fixed text, so nothing may filter anything else (P03): no drill-through filtering, no cross-highlighting.
    v["drillFilterOtherVisuals"] = False
    out = {"$schema": SCHEMA + f"item/report/definition/visualContainer/{V_VISUAL}/schema.json", "name": name,
           "position": {"x": x, "y": y, "z": 0, "width": w, "height": h, "tabOrder": 0}, "visual": v}
    if filters:
        out["filterConfig"] = {"filters": filters}
    return out


def only(name, column, values):
    """A filter that keeps the listed values of one column (page level or visual level)."""
    ent, prop = column["Column"]["Expression"]["SourceRef"]["Entity"], column["Column"]["Property"]
    lits = [[{"Literal": {"Value": f"{v}L" if isinstance(v, int) else chr(39) + v + chr(39)}}] for v in values]
    return {"name": name, "field": column, "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": ent, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": prop}}], "Values": lits}}}]}}


FULL_MONTHS = {"filters": [only("full_months_only", C("dim_date", "full_month"), [1])]}
CATEGORY = C("dim_category", "category")
SEGOE, SEMIBOLD = "Segoe UI", "Segoe UI Semibold"
TEXT = {
    # Design pass (27 Nov 2026): one type scale for the whole report. Kicker 9 (page and stage in the accent),
    # headline 22, deck 12 in grey, chart titles 13 and subtitles 10 (theme), panel text 10, footer 10.5, source 9.
    "kicker": {"fontSize": "9pt", "fontFamily": SEMIBOLD, "color": ACCENT},
    "eyebrow": {"fontSize": "9pt", "fontFamily": SEGOE, "color": INK2},
    "question": {"fontSize": "22pt", "fontFamily": SEMIBOLD, "color": INK},
    "answer": {"fontSize": "12pt", "fontFamily": SEGOE, "color": INK2},
    "label": {"fontSize": "9pt", "fontFamily": SEMIBOLD, "color": INK2},
    "figure": {"fontSize": "18pt", "fontFamily": SEMIBOLD, "color": INK},
    "heading": {"fontSize": "12pt", "fontFamily": SEMIBOLD, "color": INK},
    "panel": {"fontSize": "10pt", "fontFamily": SEGOE, "color": INK},
    "term": {"fontSize": "10pt", "fontFamily": SEMIBOLD, "color": INK},
    "body": {"fontSize": "10.5pt", "fontFamily": SEGOE, "color": INK},
    "accent": {"fontSize": "10.5pt", "fontFamily": SEMIBOLD, "color": ACCENT},
    "small": {"fontSize": "9pt", "fontFamily": SEGOE, "color": INK2},
    "dot_blue": {"fontSize": "9pt", "fontFamily": SEGOE, "color": ACCENT},
    "dot_light": {"fontSize": "9pt", "fontFamily": SEGOE, "color": LIGHT},
    "dot_grey": {"fontSize": "9pt", "fontFamily": SEGOE, "color": GREY},
    "dot_red": {"fontSize": "9pt", "fontFamily": SEGOE, "color": RED},
    "source": {"fontSize": "9pt", "fontFamily": SEGOE, "color": INK2},
    # Delivery is screenshots and PDF: a page pointer is ink, so it never looks clickable (Q57).
    "link": {"fontSize": "10.5pt", "fontFamily": SEMIBOLD, "color": INK},
}
PANEL = {  # a text box drawn as a white card, like the charts (the theme leaves plain text boxes bare)
    "background": [props(show=lit(True), color=solid("#ffffff"), transparency=lit(0.0))],
    "border": [props(show=lit(True), color=solid("#e1e0d9"), radius=lit(8.0), width=lit(1.0))],
    "padding": [props(top=lit(12.0), bottom=lit(10.0), left=lit(14.0), right=lit(14.0))],
}


def text(name, box, paragraphs, panel=False, alt=None, align=None):
    """Paragraphs are (style, text) pairs, or lists of such pairs for mixed styles on one line."""
    paras = []
    for p in paragraphs:
        runs = p if isinstance(p, list) else [p]
        para = {"textRuns": [{"value": t, "textStyle": TEXT[style]} for style, t in runs]}
        if align:
            para["horizontalTextAlignment"] = align
        paras.append(para)
    return visual(name, box, "textbox", objects={"general": [props(paragraphs=paras)]}, container=PANEL if panel else None, alt=alt)


def accent_bar(name, box, alt="Decorative blue bar"):
    """The report's one signature: a short blue bar beside the author's claim (top) and action (bottom) on every page."""
    return visual(name, box, "shape", alt=alt, objects={
        "shape": [props(tileShape=lit("rectangle"))],
        "fill": [props(show=lit(True)), props(DEFAULT, fillColor=solid(ACCENT), transparency=lit(0.0))],
        "outline": [props(show=lit(False))],
    })


def tiles(name, tile_list, alt, box=(24, 108, 1232, 96)):
    """A row of number tiles: label above, value, and one live line of context under it."""
    ref = [props(DEFAULT, backgroundShow=lit(False))]
    ref_title = [props(DEFAULT, show=lit(False))]
    for label, measure, note in tile_list:
        fid = "field-" + tag(name, measure, "note")
        ref.append(props({"data": [{"dataViewWildcard": {"matchingOption": 0}}], "metadata": f"fact_entries.{measure}", "id": fid, "order": 0},
                         value={"expr": M(note)}))
        ref_title.append(props({"metadata": f"fact_entries.{measure}", "id": fid}, show=lit(False)))
    objects = {
        "layout": [props(orientation=lit(2.0), maxTiles=lit(len(tile_list)), cellPadding=lit(16))],
        "value": [props(DEFAULT, fontSize=lit(20.0), fontFamily=lit(f"'{SEMIBOLD}', wf_segoe-ui_semibold, helvetica, arial, sans-serif"),
                        fontColor=solid(INK), horizontalAlignment=lit("left"), labelDisplayUnits=lit(1.0))],
        "label": [props(DEFAULT, show=lit(True), position=lit("aboveValue"), fontSize=lit(10.0), fontColor=solid(INK2), horizontalAlignment=lit("left"))],
        "spacing": [props(DEFAULT, verticalSpacing=lit(2))],
        "padding": [props(DEFAULT, paddingSelection=lit("Custom"), topMargin=lit(12), bottomMargin=lit(2), leftMargin=lit(14), rightMargin=lit(10))],
        "divider": [props(DEFAULT, show=lit(False))],
        "accentBar": [props(DEFAULT, show=lit(False))],
        "referenceLabel": ref,
        "referenceLabelTitle": ref_title,
        "referenceLabelValue": [props(DEFAULT, valueFontSize=lit(9.0), valueFontColor=solid(INK2),
                                      valueFontFamily=lit(f"'{SEGOE}', wf_segoe-ui_normal, helvetica, arial, sans-serif"))],
        "referenceLabelLayout": [props(DEFAULT, position=lit("below"), horizontalAlignment=lit("left"), verticalAlignment=lit("top"))],
    }
    return visual(name, box, "cardVisual", {"Data": [(M(m), label) for label, m, _ in tile_list]}, objects=objects, alt=alt)


LABELS = [props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0))]
NO_VALUE_AXIS = [props(show=lit(False), gridlineShow=lit(False))]
NO_LEGEND = [props(show=lit(False))]
LEGEND_TOP = [props(show=lit(True), position=lit("Top"))]


def bars(colour_rule=None, **more):
    """Labelled bars with no value axis; one rule decides which bars take the accent colour."""
    o = {"labels": LABELS, "valueAxis": NO_VALUE_AXIS, "legend": NO_LEGEND,
         "categoryAxis": [props(innerPadding=lit(25), preferredCategoryWidth=lit(16.0))]}
    if colour_rule:
        o["dataPoint"] = [props(EACH_POINT, fill=by_rule(colour_rule))]
    o.update(more)
    return o


def table(name, box, columns, sort, title, subtitle, alt, wrap=False, row_padding=None):
    """columns: (field, header, width in px, alignment)."""
    objects = {
        **({"grid": [props(rowPadding=lit(float(row_padding)))]} if row_padding else {}),
        "total": [props(totals=lit(False))],
        "columnHeaders": [props(wordWrap=lit(True), autoSizeColumnWidth=lit(False))],
        **({"values": [props(wordWrap=lit(True))]} if wrap else {}),
        "columnWidth": [props({"metadata": ref_of(f)}, value=lit(float(w))) for f, _, w, _ in columns],
        "columnFormatting": [props({"metadata": ref_of(f)}, alignment=lit(a)) for f, _, _, a in columns if a != "Left"],
    }
    return visual(name, box, "tableEx", {"Values": [(f, h) for f, h, _, _ in columns]}, sort=sort, objects=objects, title=title, subtitle=subtitle, alt=alt)


FCE, SG, FR = EV["forecast"], EV["size_groups"], EV["food_recent"]
if not (FCE["mean_signed_error"] > 0 and 2 * FCE["months_forecast_low"] > FCE["test_months"]):
    raise SystemExit("Page 6 says the forecast ran low in most test months and too low on average; that no longer holds: reword fc_backtest.")
PAGES = ["Summary", "Where it goes", "What drives it", "Why it rose", "Budgets", "Forecast", "What I will change", "Data and definitions"]
STAGE = {"Summary": "OVERVIEW", "Where it goes": "DESCRIBE", "What drives it": "DESCRIBE", "Why it rose": "DIAGNOSE",
         "Budgets": "DIAGNOSE", "Forecast": "PREDICT", "What I will change": "PRESCRIBE", "Data and definitions": "APPENDIX"}
TOP = 220            # content under the header and a tile row (pages 1, 5 and 6): the same 16 px gap as everywhere
TOP0 = 108           # content under the header on pages without tiles
STRIP_Y = 676        # the footer row: "So what" on the left, the source line on the right
BOTTOM = STRIP_Y - 16   # page content ends here
MONTH_SHORT = C("dim_date", "month_short")   # one short month label, "Sep 25", on every chart (Q65)

# Page 2's change chart: blue for what its title names, lighter for a caveat (Q11, Q46, Q62): light blue for a category with
# no entries before the change, grey for the rest, as on every page.
_UP = sorted(F04["per_month_by_period"], key=lambda c: -c["change"])
_NAMED_UP = [c["category"] for c in _UP[:2]]
_FALL = min(F04["per_month_by_period"], key=lambda c: c["change"])
_CHANGE_ROOM = (_UP[0]["change"] - _FALL["change"]) / 3   # page 2: room for the labels beyond the longest bars
_NEW_LABEL = [c["category"] for c in F04["per_month_by_period"] if c["patchy"] < 0.05 * c["same_day"]]   # barely used before
MEASURES.append(("9 Colour rules", "Colour: change", "", (
    "VAR c = SELECTEDVALUE ( dim_category[category] )\nRETURN\n    SWITCH ( TRUE (),\n"
    f'        c IN {{ {", ".join(chr(34) + x + chr(34) for x in _NEW_LABEL + [_FALL["category"]])} }}, "{LIGHT}",\n'
    f'        c IN {{ {", ".join(chr(34) + x + chr(34) for x in [n for n in _NAMED_UP if n not in _NEW_LABEL])} }}, "{ACCENT}",\n'
    f'        "{GREY}"\n    )')))


def header(key, tab, question, claim, deck):
    """The signature: a blue bar beside the claim. Above the claim, the kicker (page and analytics stage in blue, then the
    page's question); under it, one line of support in grey."""
    n = PAGES.index(tab) + 1
    return [
        accent_bar(f"{key}_bar", (24, 9, 4, 58), alt="Decorative blue bar beside the page's headline"),
        text(f"{key}_header", (40, 6, 1216, 96), [
            [("kicker", f"{n} OF {len(PAGES)}  ·  {STAGE[tab]}"), ("eyebrow", f"     {question}")],
            ("question", claim),
            ("answer", deck),
        ], alt=f"Page {n} of {len(PAGES)}, {tab}: {claim}"),
        text(f"{key}_key", (556, 5, 700, 22), [COLOUR_KEY], align="right",
             alt="Colours: blue is what each chart's title is about; lighter blue is only partly that, or a range; grey is context; "
                 "red, with a triangle on the label, is over a budget in force."),
    ]


COLOUR_KEY = [("small", "Colours  "), ("dot_blue", "● "), ("small", "the title's subject   "), ("dot_light", "● "),
              ("small", "partly that, or a range   "), ("dot_grey", "● "), ("small", "context   "), ("dot_red", "● "),
              ("small", "over a budget in force ▲")]


def footer(key, so_what, link, label="So what", author=False, window=None):
    """The page's hand-off to action, marked with the same blue bar as the headline; the source line on the right."""
    window = window or f"{WINDOW}  ·  {A02['purchases']} purchases"
    src = ["SpendTrack Analytics"] + ([AUTHOR] if author else []) + [window, f"data to {DATA_TO}"]
    out = []
    if so_what:
        runs = [("accent", f"{label}: "), ("body", so_what)] + ([("link", f"  → {link}")] if link else [])
        out += [accent_bar(f"{key}_sobar", (24, STRIP_Y + 2, 4, 22), alt=f"Decorative blue bar beside the '{label}' line"),
                text(f"{key}_sowhat", (40, STRIP_Y, 680, 28), [runs], alt=f"{label}: {so_what}" + (f" See {link}." if link else ""))]
    out.append(text(f"{key}_source", (696, STRIP_Y + 1, 560, 20), [("source", "  ·  ".join(src))], align="right",
                    alt="Source: " + ", ".join(src) + "."))
    return out


CLEAR = {"background": [props(show=lit(False))], "border": [props(show=lit(False))]}   # a chart drawn on a shared panel


def panel(name, box):
    """An empty white card, drawn behind charts that share it (z order follows the visual list)."""
    return text(name, box, [("small", " ")], panel=True, alt="Background card behind the charts that share it")


def named_line(value, label, colour, style, pos="left", vpos="above", rid="1"):
    """A constant line named at its end, used only where no bar label can sit on the name."""
    out = refline(value, label, colour, style, pos, vpos, rid)
    out["properties"]["dataLabelShow"] = lit(True)
    return out


def carrier(measure, size=9.0, on_white=False, dot="#ffffff"):
    """Objects for an invisible line series that labels points (above them), with no line, marker or legend mark. Power BI still
    draws a dot at a point with no neighbour, so `dot` is the colour of whatever that point sits on."""
    extra = dict(enableBackground=lit(True), backgroundColor=solid("#ffffff"), backgroundTransparency=lit(0.0)) if on_white else {}
    return {"dataPoint": props(series(measure), fill=solid(dot)),
            # step: the same half-month padding at each end as a stepped average line, so stacked charts line up
            "lineStyles": props(series(measure), strokeWidth=lit(0.0), showMarker=lit(True), markerSize=lit(1.0), lineChartType=lit("step")),
            "labels": props(series(measure), showSeries=lit(True), labelPosition=lit("Above"), color=solid(INK), fontSize=lit(size),
                            minimumOffset=lit(4.0), **extra)}


BASE_LABELS = [props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0), labelPosition=lit("InsideBase"), color=solid(INK),
                     fontSize=lit(9.0))]
SIZE_COLOURS = [("Under S$10", PALE), ("S$10 to S$45", GREY), ("S$45 or more", ACCENT)]


def month_list(first, last):
    """Months from first to last, inclusive ('2026-03', ... )."""
    out, m = [first], first
    while m != last:
        m = next_month(m)
        out.append(m)
    return out


def refline(value, label, colour, style, pos="left", vpos="above", rid="1"):
    """A constant line; its meaning goes in the subtitle, because line labels collide with bar labels."""
    return props({"id": rid}, show=lit(True), value=lit(float(value)), lineColor=solid(colour), style=lit(style), displayName=lit(label),
                 dataLabelShow=lit(False), dataLabelText=lit("Name"), dataLabelHorizontalPosition=lit(pos), dataLabelVerticalPosition=lit(vpos),
                 dataLabelColor=solid(INK2), position=lit("front"))


def p_phrase(p):
    """Reported at the 1% and 5% levels only (Q35: 0 of 10,000 reshuffles, times 7 days, is "p < 0.01")."""
    for limit in (0.01, 0.05):
        if p < limit:
            return f"p < {limit:g}"
    return f"p = {p:.2f}"


# Owner decision (27 Nov 2026): more days logged explain about half of the rise, as a range on the two halves (sql/09).
# The extra days with an entry were small-buy days: valued at the before-May small-buy rate (low end), or at the since-May
# rate plus the extra big buys a month (high end). Page 1 draws the rise as one bar: the low end, the part that could be
# either, and the rest. The simple splits (39% first v last 3 months, 71% the two halves) treat the missed days as average
# days; page 8 keeps them as the superseded figures.
LOG = need("EVIDENCE.logging_estimate", None)
if LOG is None:
    raise SystemExit("docs/reference_answers.json lacks EVIDENCE.logging_estimate: run scripts/reference_answers.py.")
LOG_HI = round(EV["logging_share_halves_pct"])   # the superseded simple split on the same halves, quoted on page 8
HALF_LO, HALF_HI = round(LOG["low_pct"]), round(LOG["high_pct"])
if not 40 <= LOG["low_pct"] <= 50 <= LOG["high_pct"] <= 60:
    raise SystemExit(f"Pages 1, 4 and 8 say more days logged explain about half of the rise; the range is now {LOG['low_pct']}% to "
                     f"{LOG['high_pct']}%: reword them.")
if not LOG["rest_from_pricier_big_buys"] > LOG["rest"] / 2:
    raise SystemExit("Page 1 says the rest of the rise is mostly pricier big buys; that no longer holds.")
if not LOG["low_ci95"][0] < LOG["low"] < LOG["low_ci95"][1]:
    raise SystemExit("Page 8's chance range for the low end no longer brackets it: rerun scripts/reference_answers.py.")
_AFTER_DAYS = LOG["logged_days_by_month_after"]
if not _AFTER_DAYS[-1] - _AFTER_DAYS[0] >= 3:
    raise SystemExit("Page 4 says days with an entry kept rising after May; that no longer holds: reword wy_logged.")
RISE = round(EV["rise_split"]["net_rise"])
# The bar's three parts are labels only: the model measure "Logging split" computes each value (no number is typed in).
LOG_METHODS = ["The rise"]
LOG_PARTS = [("More days logged", ACCENT), ("Could be either", LIGHT), ("Other: mostly pricier big buys", GREY)]
CALC_TABLES["LoggingSplit"] = (
    {"Method": "text", "MethodOrder": "int", "Part": "text", "PartOrder": "int"}, {"Method": "MethodOrder", "Part": "PartOrder"},
    'DATATABLE ( "Method", STRING, "MethodOrder", INTEGER, "Part", STRING, "PartOrder", INTEGER, { '
    + ", ".join(f'{{ "{m}", {i + 1}, "{p}", {j + 1} }}' for i, m in enumerate(LOG_METHODS) for j, (p, _) in enumerate(LOG_PARTS)) + " } )")
HIDDEN |= {("LoggingSplit", "MethodOrder"), ("LoggingSplit", "PartOrder")}
# Why the extra days are valued as small-buy days: days with a big buy barely changed, days of small buys only rose.
BIG_DAYS = need("EVIDENCE.logged_days_by_kind", {})
if BIG_DAYS and not (abs(BIG_DAYS["after"]["big_buy_days_a_month"] - BIG_DAYS["before"]["big_buy_days_a_month"]) < 1
                     and BIG_DAYS["after"]["small_only_days_a_month"] - BIG_DAYS["before"]["small_only_days_a_month"] > 3):
    raise SystemExit("Page 1 says the extra logged days were small-buy days (days with a big buy held steady); that no longer holds.")
P_SAT = p_phrase(need("F05_weekdays.permutation_test.p_value_allowing_for_7_days", min(1.0, 7 * F05["permutation_test"]["p_value"])))
_TP, _TS = EV["top_day_patchy"]["ratio"], EV["top_day_same_day"]["ratio"]
_FOOD_INF = need("F07_budgets.in_force.food_budget")
_FOOD6 = need("F07_budgets.in_force.food_months_over_last6")
if not F09["money_logged_change_pct"] < 0:
    raise SystemExit("Page 8 says spending plus investing logged fell; that no longer holds: reword the investing verdict.")
VERDICTS = [
    (f"{TOP_DAY_LONG} is the costliest day", "Holds",
     f"Costliest in both logging periods ({_TP:.1f}× and {_TS:.1f}× other days); {P_SAT}, allowing for 7 days."),
    (f"1 in {round(100 / BIG['share_of_purchases_pct'])} buys, {BIG['share_of_spend_pct']:.0f}% of the money", "Holds",
     f"Allowing for chance (a resampling check), the {BIG['share_of_spend_pct']:.0f}% could be anywhere from {EV['big_share_ci95'][0]:.0f}% "
     f"to {EV['big_share_ci95'][1]:.0f}%."),
    (f"Food over its {sd(_FOOD_INF)} budget", "Holds",
     f"Over in {_FOOD6} of {len(F04['same_day_months'])} months; allowing for chance, the {sd(FR['mean'])} average could be "
     f"{sd(FR['ci95'][0])} to {sd(FR['ci95'][1])}."),
    (f"Spending rose {sd(RISE)} a month", "About half logging",
     f"{HALF_LO}% to {HALF_HI}% ({sd(LOG['low'])} to {sd(LOG['high'])}), without and with the {LOG['extra_big_buys_a_month']:.1f} extra big "
     f"buys a month, if the extra days were missed before. Allowing for chance, the {sd(LOG['low'])} could be {sd(LOG['low_ci95'][0])} "
     f"to {sd(LOG['low_ci95'][1])}. A simple split of these halves gave {LOG_HI}%."),
    ("Logged investing fell as spending rose", "Unclear",   # guarded below: money logged fell
     f"Spending plus investing logged fell {abs(F09['money_logged_change_pct']):.0f}%: money may have moved from investing to spending, "
     "or investing moved outside the app."),
    ("Subscriptions up, gaming down", "Partly a new label",
     f"Subscriptions has no entries before {SUBS_SINCE}; {GAMING_LINE[0].lower() + GAMING_LINE[1:]}."),
    (f"Forecast {sd(F08['forecast'])}", "Close call",
     f"Smallest typical miss, but it beat each rival in only {max(FCE['wins_vs_rivals'].values())} of {FCE['test_months']} months "
     f"(p = {FCE['sign_test_p_best_rival']:.2f}); every method is re-scored when the window moves to include {THIS_MONTH}."),
]
assert not any('"' in x for row in VERDICTS for x in row)
CALC_TABLES["Verdicts"] = ({"Finding": "text", "Verdict": "text", "Evidence": "text", "Order": "int"}, {"Finding": "Order"},
                           'DATATABLE ( "Finding", STRING, "Verdict", STRING, "Evidence", STRING, "Order", INTEGER, {\n    '
                           + ",\n    ".join(f'{{ "{f}", "{v}", "{e}", {i + 1} }}' for i, (f, v, e) in enumerate(VERDICTS)) + "\n} )")


def pages():
    P = []
    cats = {c["category"]: c for c in F02["categories"]}
    shift = {c["category"]: c for c in F04["per_month_by_period"]}
    top3 = [c["category"] for c in F02["categories"][:3]]
    food, gaming = shift["Food & Dining"], shift["Gaming"]
    short = {"Food & Dining": "food", "Social & Leisure": "social"}
    lower = lambda c: short.get(c, c.lower())
    names = lambda cs: ", ".join(lower(c) for c in cs[:-1]) + " and " + lower(cs[-1])
    rise = EV["rise_split"]
    one_in = round(100 / BIG["share_of_purchases_pct"])
    big_g = SG["S$45 or more"]
    small = SG["Under S$10"]

    # Data-layer numbers added on 26 Nov 2026 (see MISSING / need()).
    food_n0, food_n1 = need("A01_volume_vs_price.food_purchases_patchy"), need("A01_volume_vs_price.food_purchases_same_day")
    disc_share = need("EVIDENCE.discretionary_big_share_pct")
    inf_total, inf_n = need("F07_budgets.in_force.budget_total"), need("F07_budgets.in_force.categories")
    inf_rec = need("F07_budgets.in_force.recent", {})
    inf_by = {r["category"]: r for r in inf_rec.get("by_category", [])}
    inf_over = inf_rec.get("over", [])
    inf_spend = inf_rec.get("spend_total", A01["spend_same_day"])
    unused = inf_rec.get("most_unused", {"category": "Shopping", "unused": 0})
    months_total_over = need("F07_budgets.in_force.months_total_over", [])
    food_over6 = need("F07_budgets.in_force.food_months_over_last6")
    raised = need("F07_budgets.in_force.changed_after_window", [])
    planned = need("EVIDENCE.decision.planned_total")
    trips = need("EVIDENCE.decision.ride_hailing_trips_a_week_recent")
    first_day = need("_meta.first_day", "2025-08-01")
    # Change 3's rule (Q39): at most K trips a week, K = today's trips a week rounded down, minus 1, at least 1.
    k_trips = need("EVIDENCE.decision.ride_hailing_max_trips_a_week", max(1, int(trips) - 1))
    if k_trips != config.trips_rule(trips):
        raise SystemExit(f"ride_hailing_max_trips_a_week ({k_trips}) does not follow the Q39 rule: rerun scripts/reference_answers.py.")
    # Q28 (corrected): the two biggest rises lead; a category with no entries before April 2026 goes second, because its
    # rise is partly a new label. Food is the larger rise among categories logged all along.
    led_by = [c for c in _NAMED_UP if c not in _NEW_LABEL] + [c for c in _NAMED_UP if c in _NEW_LABEL]
    led_words = " and ".join(lower(c) + (" (partly a new label)" if c in _NEW_LABEL else "") for c in led_by)
    if "Food & Dining" not in led_by or not (food_n0 and food_n1 and food_n1 > food_n0
                                              and food["same_day"] / food_n1 < food["patchy"] / food_n0):
        raise SystemExit("Page 1 says food led the rise through more, smaller buys; that no longer holds: reword sm_f1.")
    # Page 6 compares this month's pace with the forecast for the same month (the window is pinned; a newer backup moves
    # the "so far" month, so refresh.py --backup does not rebuild the report).
    if F10["month"] != F08["month"]:
        raise SystemExit(f"Page 6 would compare {F10['month']}'s pace with the forecast for {F08['month']}: build pbi/ from the pinned backup.")
    if A08["chosen_method"] != "3-month average":
        raise SystemExit(f"Page 6 names the 3-month average as the chosen method; forecast.py now picks {A08['chosen_method']}: reword page 6.")
    if not (F01["highest_month"] == A08["worst_month"] == F06["month"] and F06["category"] == "Travel"):
        raise SystemExit("Pages 1 and 6 say the highest month, and the forecast's worst miss, held the biggest purchase, a trip; that no longer holds.")
    if set(need("EVIDENCE.big_buys_shifted_to", [])) != {"Travel", "Subscriptions"}:
        raise SystemExit("Page 4 says big buys shifted to travel and subscriptions; that no longer holds: reword wy_money.")
    _extra = {g: v["purchases_a_month_after"] - v["purchases_a_month_before"] for g, v in SG.items()}
    if not (sum(_extra.values()) > 0 and (_extra["Under S$10"] + _extra["S$10 to S$45"]) / sum(_extra.values()) >= 0.9
            and _extra["Under S$10"] > sum(_extra.values()) / 2):
        raise SystemExit("Page 4 says the extra buys were small; that no longer holds: reword wy_buys.")
    # Ratio words in titles are checked, not assumed.
    r_food, r_gaming = food["same_day"] / food["patchy"], gaming["same_day"] / gaming["patchy"]
    if not (1.8 <= r_food < 2.0 and 0.4 <= r_gaming <= 0.6):
        raise SystemExit(f"'food nearly doubled' / 'gaming halved' no longer hold (x{r_food:.2f}, x{r_gaming:.2f}): reword page 2.")

    def b_in(cat):
        return inf_by.get(cat, {"budget": 0, "recent_avg": 0, "recent_minus_budget": 0})

    rfood, rsubs = b_in("Food & Dining"), b_in("Subscriptions")
    subs_raise = next((x for x in raised if x["category"] == "Subscriptions"), None)
    subs_now = subs_raise["to"] if subs_raise else None
    subs_on = f"{int(subs_raise['on'][8:])} {mon(subs_raise['on'][:7])[:3]}" if subs_raise else ""
    big_rise = big_g["spend_a_month_after"] - big_g["spend_a_month_before"]
    big_rise_pct = round(100 * big_rise / rise["net_rise"])
    # Page 4 says big buys held steady in number but cost more each, and brought most of the extra money.
    big_each_0 = need("EVIDENCE.size_groups.S$45 or more.avg_purchase_before")
    big_each_1 = need("EVIDENCE.size_groups.S$45 or more.avg_purchase_after")
    if not (big_rise_pct > 50 and abs(big_g["purchases_a_month_after"] - big_g["purchases_a_month_before"]) < 1 and big_each_1 > big_each_0):
        raise SystemExit("Page 4 says big buys held steady in number, cost more each and brought most of the extra money; that no longer holds.")
    under45 = (small["spend_a_month_after"] - small["spend_a_month_before"]
               + SG["S$10 to S$45"]["spend_a_month_after"] - SG["S$10 to S$45"]["spend_a_month_before"])
    over_names = [mon(m)[:3] for m in months_total_over]
    room = ("and no month went over" if not over_names else f"though {over_names[0]} went over" if len(over_names) == 1
            else f"though {', '.join(over_names[:-1])} and {over_names[-1]} went over")
    p8_window = f"{period([first_day[:7], LAST_FULL_DAY[:7]])}  ·  {A05['entries_to_data_date']} entries"
    sat_share = EV["top_day_share_pct"]
    if not 1.7 <= sat_share / (100 / 7) < 2.0:
        raise SystemExit(f"Page 3 says {TOP_DAY_LONG} carries almost twice its one-in-seven share; it is now x{sat_share / (100 / 7):.2f}.")

    # 1 Summary: the rise, drawn with its caveat (design pass, 27 Nov 2026)
    P.append(("summary", "Summary", True, [
        *header("sm", "Summary", f"What do {N_MONTHS} months of my spending show?",
                f"Spending rose {sd(rise['net_rise'])} a month (+{rise['net_rise_pct']:.0f}%); more days logged explain about half of it",
                f"My own spending, logged by hand in SpendTrack, an app I specify and test. From {SINCE} almost every purchase was logged "
                f"on the day; before, many were typed in later."),
        tiles("sm_tiles", [
            (f"Spend a month, {RECENT}", "Spend per month, same-day logging", "Note: spend before"),
            (f"Purchases a month, {RECENT}", "Purchases per month, same-day logging", "Note: purchases before"),
            (f"Invested share, {RECENT}", "Invested share, same-day logging", "Note: invested"),
        ], f"Three number tiles: spend and purchases a month since {SINCE}, each against the months before, and the share of money logged that was invested.",
            box=(24, 108, 776, 96)),
        panel("sm_panel", (24, TOP, 776, BOTTOM - TOP)),
        # Blue means the logging change all over page 1: the months logged on the day, their share, and its part of the rise.
        visual("sm_trend", (24, TOP, 776, 296), "lineStackedColumnComboChart",
               {"Category": [MONTH_SHORT], "Y": [(M("Spend, before"), EARLY), (M("Spend, since"), f"{RECENT}, logged on the day")],
                "Y2": [(M("Average month in each period"), "Average month in each period"), (M("Chart labels: page 1"), " ")]},
               sort=sort_by(MONTH_SHORT, "Ascending"),
               objects={"valueAxis": [props(show=lit(False), gridlineShow=lit(False), secShow=lit(False), start=lit(0.0),
                                             end=lit(float(math.ceil(F01["highest"] * 1.12 / 100) * 100)))],
                        "legend": [props(show=lit(True), position=lit("Top"), legendMarkerRendering=lit("lineAndMarker"))],
                        "categoryAxis": [props(innerPadding=lit(25), preferredCategoryWidth=lit(16.0))],
                        "dataPoint": [props(series("Spend, before"), fill=solid(GREY)), props(series("Spend, since"), fill=solid(ACCENT)),
                                      props(series("Average month in each period"), fill=solid(INK2)),
                                      props(series("Chart labels: page 1"), fill=solid("#ffffff"))],
                        "lineStyles": [props(series("Average month in each period"), strokeWidth=lit(2.0), lineStyle=lit("dashed"),
                                             showMarker=lit(False), lineChartType=lit("step")),
                                       props(series("Chart labels: page 1"), strokeWidth=lit(0.0), showMarker=lit(True), markerSize=lit(1.0))],
                        "labels": [props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0)),
                                   props(series("Spend, before"), showSeries=lit(False)), props(series("Spend, since"), showSeries=lit(False)),
                                   props(series("Average month in each period"), showSeries=lit(False)),
                                   props(series("Chart labels: page 1"), showSeries=lit(True), labelPosition=lit("Above"), color=solid(INK),
                                         fontSize=lit(11.0), fontFamily=lit(f"'{SEMIBOLD}', wf_segoe-ui_semibold, helvetica, arial, sans-serif"))]},
               title=f"{sd(A01['spend_patchy'])} a month before {SINCE}, {sd(A01['spend_same_day'])} after",
               subtitle=(f"Spend in each month; dashed: each period's average. "
                         f"{mon(F01['highest_month'], long=True).split()[0]} includes a big trip."),
               container=CLEAR,
               alt=(f"Column chart of monthly spend from {WINDOW}: about {sd(A01['spend_patchy'])} a month before {SINCE} in grey and "
                    f"{sd(A01['spend_same_day'])} after in blue, with each period's average as a dashed line.")),
        visual("sm_logged", (24, TOP + 296, 776, BOTTOM - TOP - 296), "lineStackedColumnComboChart",
               {"Category": [MONTH_SHORT], "Y": [(M("Same-day share, before"), EARLY), (M("Same-day share, since"), RECENT)],
                "Y2": [(M("Same-day share (0 if none)"), " ")]},
               sort=sort_by(MONTH_SHORT, "Ascending"),
               objects={"valueAxis": [props(show=lit(False), gridlineShow=lit(False), secShow=lit(False), start=lit(0.0), end=lit(1.3))],
                        "legend": NO_LEGEND,
                        # The month labels are drawn in white: a visible axis gives the same end padding as the chart above.
                        "categoryAxis": [props(show=lit(True), innerPadding=lit(25), preferredCategoryWidth=lit(16.0), labelColor=solid("#ffffff"))],
                        "dataPoint": [props(series("Same-day share, before"), fill=solid(GREY)), props(series("Same-day share, since"), fill=solid(ACCENT)),
                                      carrier("Same-day share (0 if none)")["dataPoint"]],
                        "lineStyles": [carrier("Same-day share (0 if none)")["lineStyles"]],
                        "labels": [props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0)),
                                   props(series("Same-day share, before"), showSeries=lit(False)), props(series("Same-day share, since"), showSeries=lit(False)),
                                   carrier("Same-day share (0 if none)")["labels"]]},
               container={**CLEAR, "title": [props(show=lit(True), text=lit("Why the months differ: few entries were logged on the day before May, almost all since"),
                                                   fontSize=lit(11.0))]},
               alt=f"Column chart under the spend chart, on the same months: the share of entries logged on the day, low before {SINCE} and about "
                   f"{A05['same_day_pct_may_oct26']:.0f}% after."),
        # One bar of the rise a month: more days logged (the low end), the part that could be either (up to the high end),
        # and the rest. Light blue is "partly that, or a range" in the colour key.
        visual("sm_split", (816, 108, 440, 252), "barChart",
               {"Category": [C("LoggingSplit", "Method")], "Series": [C("LoggingSplit", "Part")], "Y": [(M("Logging split"), "S$ a month of the rise")]},
               sort=sort_by(C("LoggingSplit", "Method"), "Ascending"),
               objects={"valueAxis": [props(show=lit(False), gridlineShow=lit(False), start=lit(0.0), end=lit(float(LOG["net_rise"])))],
                        "legend": LEGEND_TOP,
                        # A lone bar stays thin unless its band has a minimum width (the axis itself is hidden).
                        "categoryAxis": [props(show=lit(False), innerPadding=lit(33), preferredCategoryWidth=lit(60.0))],
                        "dataPoint": [props(where(C("LoggingSplit", "Part"), p), fill=solid(c)) for p, c in LOG_PARTS],
                        "labels": [props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0), color=solid(INK), fontSize=lit(10.0))]},
               title=f"Is the rise real? About half is more days logged: {sd(LOG['low'])} to {sd(LOG['high'])} of the {sd(RISE)}",
               subtitle=(f"Assumes the {LOG['extra_logged_days_a_month']:.0f} extra days logged a month were missed before; the upper end adds "
                         f"the {LOG['extra_big_buys_a_month']:.1f} extra big buys a month (page 8)."),
               alt=(f"One bar splitting the {sd(RISE)} rise: {sd(LOG['low'])} from more days logged, {sd(LOG['either'])} that could be "
                    f"either, and {sd(LOG['rest'])} not explained by more days logged, mostly pricier big buys.")),
        text("sm_f1", (816, 376, 440, 134), [
            ("label", "WHERE IT GOES  ·  PAGE 2"),
            ("figure", f"Food: {sd(food['patchy'])} → {sd(food['same_day'])} a month"),
            ("panel", f"{led_words[0].upper() + led_words[1:]} led the rise. Food's rise came from more, smaller buys ({food_n0:.0f} to "
                      f"{food_n1:.0f} a month), part of them better logging."),
        ], panel=True, alt=f"Finding: food spending a month before and after {SINCE}, from more, smaller buys."),
        text("sm_f2", (816, 526, 440, 134), [
            ("label", "WHERE THE TOTAL COMES FROM  ·  PAGE 3"),
            ("figure", f"1 in {one_in} buys, {BIG['share_of_spend_pct']:.0f}% of the money"),
            ("panel", f"The {BIG['count']} purchases of {sd(BIG['threshold'])} or more, about {BIG['per_month']:.0f} a month. {TOP_DAY_LONG} is the costliest day."),
        ], panel=True, alt=f"Finding: one purchase in {one_in} carries {BIG['share_of_spend_pct']:.0f}% of the money."),
        *footer("sm", "pages 2 to 6 explain each part; page 7 turns them into three changes.", None, label="Next", author=True),
    ]))

    # 2 Where it goes
    habit_top2 = F11["top"][:2]
    P.append(("where", "Where it goes", True, [
        *header("wh", "Where it goes", "Where does the money go?",
                f"{names(top3).capitalize()} take {F02['top3_share_pct']:.0f}%; since {SINCE_M}, food nearly doubled and gaming halved",
                f"Average spend a month over {N_MONTHS} full months. Subscriptions has no entries before {SUBS_SINCE}, so part of its rise, "
                f"and of gaming's fall, may be a change of label."),
        visual("wh_category", (24, TOP0, 400, BOTTOM - TOP0), "clusteredBarChart", {"Category": [CATEGORY], "Y": [(M("Avg monthly spend"), "Average a month")]},
               sort=sort_by(M("Avg monthly spend")), objects=bars("Colour: top 3 categories"),
               title=f"Three categories take {F02['top3_share_pct']:.0f}% of spending",
               subtitle=(f"Average spend a month by category, {N_MONTHS} full months. Food: {sd(food['patchy'])} a month before {SINCE_M} "
                         f"({food_n0:.0f} buys a month), {sd(food['same_day'])} after ({food_n1:.0f})."),
               alt=f"Bar chart of average monthly spend by category, largest first; {top3[0]} leads at {sd(cats[top3[0]]['per_month'])}."),
        visual("wh_change", (440, TOP0, 400, BOTTOM - TOP0), "clusteredBarChart", {"Category": [CATEGORY], "Y": [(M("Change in monthly spend"), "Change a month")]},
               sort=sort_by(M("Change in monthly spend")),
               # Room beyond both ends, a third of the data range each, so every label sits clear of its bar (gaming's fell
               # inside its bar with the automatic axis, and against it with half its value as room).
               objects=bars("Colour: change",
                            valueAxis=[props(show=lit(False), gridlineShow=lit(False),
                                             start=lit(-float(math.ceil((-_FALL["change"] + _CHANGE_ROOM) / 50) * 50)),
                                             end=lit(float(math.ceil((_UP[0]["change"] + _CHANGE_ROOM) / 50) * 50)))],
                            labels=[props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0), labelPosition=lit("OutsideEnd"))]),
               title=(f"{' and '.join(lower(c) for c in _NAMED_UP).capitalize()} each grew by over "
                      f"{sd(min(shift[c]['change'] for c in _NAMED_UP) // 100 * 100)} a month; {lower(_FALL['category'])} fell by {sd(-_FALL['change'])}"),
               subtitle=f"Change a month: {RECENT} minus {EARLY}. Blue: named above; lighter: may be partly a new label.",
               alt=(f"Bar chart of the change in monthly spend by category: " + ", ".join(
                   f"{c['category']} {'up' if c['change'] >= 0 else 'down'} {sd(abs(c['change']))}" for c in (_UP[:2] + [_FALL])) + ".")),
        visual("wh_habits", (856, TOP0, 400, BOTTOM - TOP0), "clusteredBarChart",
               {"Category": [(C("fact_entries", "display_label"), "Repeat purchase")], "Y": [(M("Habit: share of spending"), "Share of spending")]},
               sort=sort_by(M("Habit: share of spending")),
               objects=bars("Colour: top 2 repeat purchases", categoryAxis=[props(innerPadding=lit(25), maxMarginFactor=lit(45))]),
               title=(f"{' and '.join(h['label'] for h in habit_top2).capitalize()} alone are "
                      f"{sum(h['share_pct'] for h in habit_top2):.0f}% of spending"),
               subtitle=(f"Share of spending, {N_MONTHS} full months. The {F11['habit_count']} repeat purchases (bought in at least {HABIT_MIN} "
                         f"of the {N_MONTHS} months) are {F11['habit_share_pct']:.0f}% in all."),
               alt=(f"Bar chart of the {F11['habit_count']} repeat purchases by share of spending, under generic labels; "
                    f"{habit_top2[0]['label']} leads at {habit_top2[0]['share_pct']:.0f}%.")),
        *footer("wh", "budget for food; part of gaming's fall may be a new label.", "Change 1, page 7"),
    ]))

    # 3 What drives it: one purchase in ten, and the part a pause can reach; Saturday beside it
    P.append(("drives", "What drives it", True, [
        *header("dv", "What drives it", "Where does the total come from?",
                f"One purchase in {one_in} carries {BIG['share_of_spend_pct']:.0f}% of the money; {TOP_DAY_LONG} is the costliest day",
                f"A big buy is one of {sd(BIG['threshold'])} or more, about {BIG['per_month']:.0f} a month. Shares are of the {A02['purchases']} purchases "
                f"in the {N_MONTHS} full months, by number or by money."),
        visual("dv_bands", (24, TOP0, 608, BOTTOM - TOP0), "columnChart",
               {"Category": [C("Basis", "Basis")], "Series": [C("Size", "Group")], "Y": [(M("Share by size"), "Share")]},
               sort=sort_by(C("Basis", "Basis"), "Ascending"),
               objects={"valueAxis": NO_VALUE_AXIS, "legend": LEGEND_TOP,
                        "categoryAxis": [props(innerPadding=lit(40))],
                        "dataPoint": [props(where(C("Size", "Group"), g), fill=solid(c)) for g, c in SIZE_COLOURS],
                        "labels": [props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0), color=solid(INK), fontSize=lit(11.0))]},
               title=f"Buys of {sd(BIG['threshold'])} or more are {BIG['share_of_purchases_pct']:.0f}% of purchases but {BIG['share_of_spend_pct']:.0f}% of the money",
               subtitle=(f"Each column is 100%, split into three sizes. Allowing for chance, the {BIG['share_of_spend_pct']:.0f}% could be "
                         f"anywhere from {EV['big_share_ci95'][0]:.0f}% to {EV['big_share_ci95'][1]:.0f}%."),
               alt=(f"Two stacked columns, share of purchases and share of money, split into three sizes: purchases of {sd(BIG['threshold'])} or more are "
                    f"{BIG['share_of_purchases_pct']:.0f}% of purchases and {BIG['share_of_spend_pct']:.0f}% of the money.")),
        visual("dv_pause", (648, TOP0, 608, 200), "barChart",
               {"Y": [(M("Spend share: discretionary big buys"), "Discretionary big buys"),
                      (M("Spend share: other big buys"), "Other big buys"), (M("Spend share: everything else"), f"Under {sd(BIG['threshold'])}")]},
               objects={"valueAxis": [props(show=lit(False), gridlineShow=lit(False), start=lit(0.0), end=lit(1.0))], "legend": LEGEND_TOP,
                        "categoryAxis": [props(show=lit(False), innerPadding=lit(8))],
                        "dataPoint": [props(series("Spend share: discretionary big buys"), fill=solid(ACCENT)),
                                      props(series("Spend share: other big buys"), fill=solid(LIGHT)),
                                      props(series("Spend share: everything else"), fill=solid(GREY))],
                        "labels": [props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0), color=solid(INK))]},
               title=f"Discretionary big buys are {disc_share:.0f}% of all spending",
               subtitle=(f"Shopping, gaming, entertainment and subscriptions, {sd(BIG['threshold'])} or more: the part a 24-hour pause "
                         "(waiting a day before buying) can reach."),
               alt=f"One bar of all spending: discretionary big buys {disc_share:.0f}%, other big buys, and buys under {sd(BIG['threshold'])}."),
        visual("dv_weekday", (648, TOP0 + 216, 608, BOTTOM - TOP0 - 216), "columnChart",
               {"Category": [C("dim_date", "dow_name")], "Y": [(M("Share of spend by weekday"), "Share of spending")]},
               sort=sort_by(C("dim_date", "dow_name"), "Ascending"),
               objects={**bars("Colour: dearest weekday", labels=BASE_LABELS),
                        "y1AxisReferenceLine": [props({"id": "1"}, show=lit(True), value=lit(1 / 7), lineColor=solid(INK2), style=lit("dashed"),
                                                      displayName=lit("One in seven"), dataLabelShow=lit(True), dataLabelText=lit("Name"),
                                                      dataLabelHorizontalPosition=lit("right"), dataLabelVerticalPosition=lit("above"),
                                                      dataLabelColor=solid(INK2), position=lit("front"))]},
               title=f"{TOP_DAY_LONG} carries {sat_share:.0f}% of spending, almost twice its one-in-seven share",
               subtitle=(f"Share of spending by day of the week. Unlikely to be chance: a {TOP_DAY_LONG} cost {_TP:.1f} times an average other "
                         f"day before {SINCE}, and {_TS:.1f} times after."),
               alt=f"Column chart of each weekday's share of spending, with a line at one in seven; {TOP_DAY_LONG} is highest at {sat_share:.0f}%."),
        *footer("dv", f"a 24-hour pause can reach the {disc_share:.0f}% of spending in discretionary big buys.", "Change 2, page 7"),
    ]))

    # 4 Why it rose: the same three sizes, read across one row
    P.append(("why", "Why it rose", True, [
        *header("wy", "Why it rose", "Why did recorded spending rise?",
                f"{A01['purchases_patchy']:.0f} buys a month became {A01['purchases_same_day']:.0f}: more small buys, and pricier big ones",
                f"{EARLY} against {RECENT}. Big buys held at about {big_g['purchases_a_month_after']:.0f} a month but cost "
                f"{sd(big_each_1)} each, up from {sd(big_each_0)}; more days logged explain about half of the rise."),
        visual("wy_buys", (24, TOP0, 400, BOTTOM - TOP0), "clusteredBarChart",
               {"Category": [C("Size", "Group")], "Y": [(M("Extra buys a month by size"), "Extra buys a month")]},
               sort=sort_by(C("Size", "Group"), "Ascending"),
               objects=bars("Colour: big size", categoryAxis=[props(innerPadding=lit(40))],
                            labels=[props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(1))]),
               title=f"Big buys held at about {big_g['purchases_a_month_after']:.0f} a month; the extra buys were small",
               subtitle=(f"Change in purchases a month by size: under S$10 went from {small['purchases_a_month_before']:.0f} to "
                         f"{small['purchases_a_month_after']:.0f} a month."),
               alt=f"Bar chart of the change in purchases a month by size: most of the extra purchases are under S$10; big buys barely change."),
        visual("wy_money", (440, TOP0, 400, BOTTOM - TOP0), "clusteredBarChart",
               {"Category": [C("Size", "Group")], "Y": [(M("Extra spend a month by size"), "Extra S$ a month")]},
               sort=sort_by(C("Size", "Group"), "Ascending"), objects=bars("Colour: big size", categoryAxis=[props(innerPadding=lit(40))]),
               title=f"The extra money came mostly from big buys: +{sd(big_rise)} a month, {big_rise_pct}% of the rise",
               subtitle=f"Change in spend a month by size; buys under S$45 added {sd(under45)}. Big buys shifted to travel and subscriptions.",
               alt=f"Bar chart of the change in spend a month by size: big buys of {sd(BIG['threshold'])} or more added the most, {sd(big_rise)}."),
        visual("wy_logged", (856, TOP0, 400, BOTTOM - TOP0), "lineStackedColumnComboChart",
               {"Category": [MONTH_SHORT], "Y": [(M("Days with an entry, before"), f"Before {SINCE}"), (M("Days with an entry, since"), RECENT)],
                "Y2": [(M("Average days in each period"), "Average"), (M("Chart labels: page 4"), " ")]},
               sort=sort_by(MONTH_SHORT, "Ascending"),
               objects={"valueAxis": [props(show=lit(False), gridlineShow=lit(False), secShow=lit(False), start=lit(0.0), end=lit(35.0))],
                        "legend": [props(show=lit(True), position=lit("Top"), legendMarkerRendering=lit("lineAndMarker"))],
                        "categoryAxis": [props(innerPadding=lit(25), preferredCategoryWidth=lit(16.0), fontSize=lit(8.0))],
                        "dataPoint": [props(series("Days with an entry, before"), fill=solid(GREY)), props(series("Days with an entry, since"), fill=solid(ACCENT)),
                                      props(series("Average days in each period"), fill=solid(INK2)), carrier("Chart labels: page 4", 10.0)["dataPoint"]],
                        "lineStyles": [props(series("Average days in each period"), strokeWidth=lit(2.0), lineStyle=lit("dashed"),
                                             showMarker=lit(False), lineChartType=lit("step")), carrier("Chart labels: page 4", 10.0)["lineStyles"]],
                        # Only the two averages are labelled, where each line starts (month values do not fit 14 narrow bars).
                        "labels": [props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0)),
                                   props(series("Days with an entry, before"), showSeries=lit(False)),
                                   props(series("Days with an entry, since"), showSeries=lit(False)),
                                   props(series("Average days in each period"), showSeries=lit(False)),
                                   carrier("Chart labels: page 4", 10.0)["labels"]]},
               title=f"Days with an entry rose from about {A05['logged_days_early_avg']:.0f} to {A05['logged_days_recent_avg']:.0f} a month: mostly better logging",
               subtitle=(f"Dashed: each period's average. Still rising after {SINCE_M} ({_AFTER_DAYS[0]} to {_AFTER_DAYS[-1]}): a new routine, "
                         f"or logging still improving."),
               alt=f"Column chart of days with at least one entry in each month, grey before {SINCE} and blue after, with each period's average."),
        *footer("wy", f"trust {RECENT} most; compare months within one logging period.", "Starting points, page 7"),
    ]))

    # 5 Budgets (Q19 to Q26, Q29): every month judged against the budgets in force at the end of the window
    over_txt = " and ".join(f"{lower(o['category'])} {sd(o['recent_minus_budget'])}" for o in inf_over[:2])
    if not (rfood["recent_minus_budget"] > 0 and rsubs["recent_minus_budget"] > 0 and unused.get("unused", 0) > 0 and inf_spend < inf_total):
        raise SystemExit("Page 5 says food and subscriptions run over, one budget has room unused and the total has room; "
                         "that no longer holds: reword the bd header.")
    P.append(("budget", "Budgets", True, [
        *header("bd", "Budgets", "Do my budgets fit my spending?",
                f"Food runs {sd(rfood['recent_minus_budget'])} a month over budget and subscriptions {sd(rsubs['recent_minus_budget'])}; "
                f"{lower(unused['category'])} has {sd(unused['unused'])} unused",
                f"{RECENT}, against the budgets in force in {IN_FORCE_MON}. In total there is room ({sd(inf_spend)} of {sd(inf_total)} a month), {room}."),
        tiles("bd_tiles_a", [
            ("Budgets in total, a month", "Budget", "Note: budget total"),
            (f"Categories over budget, of {inf_n}", "Categories over budget, recent", "Note: categories over"),
        ], "Two number tiles: the budget total in force, with the share spent, and the categories over budget.", box=(24, 108, 520, 96)),
        tiles("bd_tiles_b", [
            (f"Food a month, {RECENT}", "Food a month, recent", "Note: food recent"),
            (f"Food months over {sd(FOOD_INF)}, {RECENT_SHORT}", "Food months over budget in force", "Note: food months over"),
        ], f"Two number tiles: food a month since {SINCE_M} against its budget, and the months it went over.", box=(560, 108, 696, 96)),
        visual("bd_gap", (24, TOP, 520, BOTTOM - TOP), "clusteredBarChart",
               {"Category": [(C("dim_category", "category_flag"), "Category")], "Y": [(M("Recent minus budget"), "Over (+) or unused (-)")]},
               sort=sort_by(M("Recent minus budget")),
               # Room on both sides of zero, so every label sits outside its bar.
               objects=bars("Colour: against budget",
                            valueAxis=[props(show=lit(False), gridlineShow=lit(False),
                                             start=lit(-float(math.ceil(unused["unused"] * 1.5 / 50) * 50)),
                                             end=lit(float(math.ceil(max(o["recent_minus_budget"] for o in inf_over) * 1.5 / 50) * 50)))],
                            labels=[props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0), labelPosition=lit("OutsideEnd"))]),
               title=f"Against the {IN_FORCE_MON[:3]} budgets, {over_txt} a month over",
               subtitle=(f"Average a month in {RECENT} minus the budget in force in {IN_FORCE_MON}; red bars, marked ▲, are over."
                         + (f" Subscriptions went to {sd(subs_now)} on {subs_on}." if subs_now else "")),
               alt=(f"Bar chart of recent monthly spend minus the budget in force, by category: {', '.join(o['category'] for o in inf_over)} are over, "
                    f"marked with a triangle; {unused['category']} leaves {sd(unused['unused'])} unused.")),
        visual("bd_food", (560, TOP, 696, BOTTOM - TOP), "columnChart", {"Category": [(C("dim_date", "food_month_flag"), "Month")], "Y": [(M("Spend"), "Food & Dining")]},
               sort=sort_by(C("dim_date", "food_month_flag"), "Ascending"),
               # Labels at the foot of each bar, clear of the budget line: white on red, ink on grey.
               # Month labels at 8.5 pt: at 9 pt "May ’26" (41.7 px) is just wider than its band allows (about 41.2 px), so May
               # wrapped after the month while every other month over budget wrapped before the triangle.
               objects={**bars("Colour: month over budget",
                               categoryAxis=[props(innerPadding=lit(6), preferredCategoryWidth=lit(16.0), fontSize=lit(8.5))],
                               labels=[props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0), labelPosition=lit("InsideBase"),
                                             fontSize=lit(9.0)),
                                       props(EACH_POINT, color=by_rule("Colour: label on month bar"))]),
                        "y1AxisReferenceLine": [refline(rfood["budget"], f"Budget {sd(rfood['budget'])}", INK2, "dashed", "left", "under")]},
               filters=[only("food_only", CATEGORY, ["Food & Dining"])],
               title=(f"Food went over its {sd(rfood['budget'])} budget every month since {SINCE}" if food_over6 == N_RECENT
                      else f"Food went over its {sd(rfood['budget'])} budget in {food_over6} of the last {N_RECENT} months"),
               subtitle=(f"Food & Dining by month; dashed: the {sd(rfood['budget'])} budget; red bars, marked ▲, are over. Allowing for chance, "
                         f"the {sd(FR['mean'])} average could be {sd(FR['ci95'][0])} to {sd(FR['ci95'][1])}: over budget even at the low end."),
               alt=f"Column chart of Food & Dining spend by month with a line at the {sd(rfood['budget'])} budget; months over it are red with a triangle."),
        *footer("bd", f"budget food at {sd(FOOD_NEW)} and subscriptions at {sd(SUBS_NEW)}: {sd(planned)} in all.", "Change 1, page 7"),
    ]))

    # 6 Forecast: the backtest and November on one axis, each forecast with its typical range
    pace = F10["run_rate"]
    where_pace = ("below the range" if pace < F08["low"] else "above the range" if pace > F08["high"] else "inside the range")
    fc_months = month_list(A08["first_test_month"], F08["month"])
    # The labelled misses sit above their range (labels go Above), and there are as many as the title implies.
    with open(MODEL_CSV / "backtest.csv", encoding="utf-8", newline="") as fh:
        chosen_rows = [r for r in csv.DictReader(fh) if r["chosen"] == "1"]
    misses = [r for r in chosen_rows if abs(float(r["actual"]) - float(r["predicted"])) > A08["mae"]]
    if len(misses) != FCE["test_months"] - FCE["held_within_typical_error"] or any(float(r["actual"]) < float(r["predicted"]) for r in misses):
        raise SystemExit("Page 6 labels the months outside the forecast's range above their points; the misses no longer match that.")
    # Page 6's 'So what': the forecast tops the plan only because of the trip in its 3 months; checked, not assumed.
    trip_mon = mon(F06["month"], long=True).split()[0]
    if not need("EVIDENCE.forecast.over_plan_only_because_of_the_biggest_purchase", False):
        raise SystemExit("Page 6's 'So what' says the forecast tops the plan only because of the trip; that no longer holds.")
    if FCE["sign_test_p_best_rival"] < 0.2:
        raise SystemExit("Page 6 says the 3-month average's edge 'could easily be luck'; the sign test no longer supports that.")
    P.append(("forecast", "Forecast", True, [
        *header("fc", "Forecast", "What will next month cost?",
                f"{THIS_MONTH} is on pace for {sd(pace)}, {where_pace} around the {sd(F08['forecast'])} forecast",
                f"The forecast is the average of the last 3 months. Tested on {A08['test_months']} past months, it missed by {sd(A08['mae'])} on average "
                f"and came in too low in {FCE['months_forecast_low']}, while spending was rising."),
        tiles("fc_tiles_a", [
            (f"Forecast for {mon(F08['month'], long=True)}", "Next-month forecast", "Note: forecast"),
            (f"{THIS_MONTH} so far, to {DATA_TO[:-5]}", "Spent this month so far", "Note: this month"),
        ], "Two number tiles: the forecast with its range, and this month so far with its pace.", box=(24, 108, 720, 96)),
        tiles("fc_tiles_b", [
            (f"Typical miss, {A08['test_months']} past months", "Typical error, chosen method", "Note: typical error"),
        ], "Number tile: the forecast's typical miss and its worst miss.", box=(760, 108, 496, 96)),
        visual("fc_band", (24, TOP, 720, BOTTOM - TOP), "lineChart",
               {"Category": [C("forecast", "month_short")],
                # Drawn in this order, so what I spent sits on top of the forecast dots.
                "Y": [(M("Forecast chart: forecast"), "Forecast, with its typical range"), (M("Forecast chart: pace"), f"{THIS_MONTH} at its pace so far"),
                      (M("Forecast chart: what I spent"), "What I spent"), (M("Forecast chart: outside its range"), " ")]},
               sort=sort_by(C("forecast", "month_short"), "Ascending"),
               filters=[only("forecast_months", C("forecast", "month"), fc_months)],
               objects={"valueAxis": [props(start=lit(0.0), end=lit(float(math.ceil(F01["highest"] * 1.15 / 250) * 250)), labelDisplayUnits=lit(1.0))],
                        "legend": LEGEND_TOP,
                        "dataPoint": [props(series("Forecast chart: what I spent"), fill=solid(INK)),
                                      props(series("Forecast chart: forecast"), fill=solid(ACCENT)),
                                      props(series("Forecast chart: pace"), fill=solid(INK2)),
                                      props(series("Forecast chart: outside its range"), fill=solid("#ffffff"))],
                        "lineStyles": [props(series("Forecast chart: what I spent"), strokeWidth=lit(2.0), showMarker=lit(True), markerSize=lit(5.0)),
                                       props(series("Forecast chart: forecast"), strokeWidth=lit(0.0), showMarker=lit(True), markerShape=lit("circle"),
                                             markerSize=lit(7.0)),
                                       props(series("Forecast chart: pace"), strokeWidth=lit(0.0), showMarker=lit(True), markerShape=lit("diamond"),
                                             markerSize=lit(6.0)),
                                       props(series("Forecast chart: outside its range"), strokeWidth=lit(0.0), showMarker=lit(True), markerSize=lit(1.0))],
                        "error": [props(series("Forecast chart: forecast"), enabled=lit(True), barShow=lit(True), barMatchSeriesColor=lit(False),
                                        barColor=solid(LIGHT),
                                        barBorderSize=lit(0), shadeShow=lit(False), tooltipShow=lit(False), markerShape=lit("none")),
                                  {"properties": {"errorRange": {"kind": "ErrorRange", "explicit": {
                                      "isRelative": lit(False), "upperBound": {"expr": M("Forecast chart: high")}, "lowerBound": {"expr": M("Forecast chart: low")}}}},
                                   "selector": {"data": [{"dataViewWildcard": {"matchingOption": 0}}], "metadata": "fact_entries.Forecast chart: forecast",
                                                "highlightMatching": 1}}],
                        # Only the months outside their range are labelled; November's pace is labelled under its marker.
                        "labels": [props(show=lit(True), labelDisplayUnits=lit(1.0), labelPrecision=lit(0)),
                                   props(series("Forecast chart: forecast"), showSeries=lit(False)),
                                   props(series("Forecast chart: what I spent"), showSeries=lit(False)),
                                   props(series("Forecast chart: pace"), showSeries=lit(True), labelPosition=lit("Under"), color=solid(INK2)),
                                   props(series("Forecast chart: outside its range"), showSeries=lit(True), labelPosition=lit("Above"), color=solid(INK))]},
               title=(f"What I spent fell inside the forecast's typical range in {FCE['held_within_typical_error']} of {FCE['test_months']} past months; "
                      f"{THIS_MONTH} is pacing {where_pace.replace('the range', 'it')}"),
               subtitle=(f"Blue: each forecast, made from earlier months only; lines: ± its typical miss of {sd(A08['mae'])}; labelled: the "
                         f"{FCE['test_months'] - FCE['held_within_typical_error']} months outside it. "
                         f"{mon(A08['worst_month'], long=True).split()[0]} included a trip."),
               alt=(f"Line chart of actual monthly spend against each month's forecast and its typical range over {A08['test_months']} test months, "
                    f"then {THIS_MONTH}'s forecast with its pace so far {where_pace.replace('the range', 'its range')}.")),
        visual("fc_methods", (760, TOP, 496, BOTTOM - TOP), "clusteredBarChart",
               {"Category": [(C("backtest", "method_label"), "Method")], "Y": [(M("Typical error (MAE)"), "Typical miss")]},
               sort=sort_by(M("Typical error (MAE)"), "Ascending"), objects=bars("Colour: chosen method"),
               title="Why a 3-month average: the smallest typical miss, though not by much",
               subtitle=(f"Typical miss over {FCE['test_months']} past months; palest bar: a plain long-run average. It beat each rival in only "
                         f"{max(FCE['wins_vs_rivals'].values())} of {FCE['test_months']} months, which could easily be luck."),
               alt="Bar chart of the typical miss of four forecasting methods and a palest-grey benchmark bar (a plain long-run average); "
                   "the 3-month average is lowest."),
        *footer("fc", f"the forecast tops the {sd(planned)} plan only because of {trip_mon}'s big trip.",
                "Change 1, page 7"),
    ]))

    # 7 What I will change (D, E, Q36 to Q41): one column per change, its rule and starting point, then its chart
    col = lambda i: 24 + i * 416
    # One scale for the three charts (a measure: the highest month of the three, plus 5%), so equal heights mean equal money.
    P7_AXIS = [props(show=lit(False), gridlineShow=lit(False), start=lit(0.0), end={"expr": M("Page 7 axis end")})]
    chart_y = TOP0 + 168
    chart_h = BOTTOM - chart_y
    cols = [
        ("ch1", "1", "Budget what it costs",
         f"Food {sd(rfood['budget'])} → {sd(FOOD_NEW)} a month; subscriptions to {sd(SUBS_NEW)} ({sd(rsubs['budget'])} in {IN_FORCE_MON[:3]}"
         + (f", {sd(subs_now)} since {subs_on}" if subs_now else "") + f"). Planned total {sd(planned)}.",
         f"{DEC['change1_months_over_either_last6']} of {N_RECENT}", f"months over either new budget, {RECENT_SHORT}  ·  page 5",
         "food and subscriptions at or under the new budgets each month",
         visual("ch1_chart", (col(0), chart_y, 400, chart_h), "columnChart", {"Category": [MONTH_SHORT], "Y": [(M("Spend"), "Food & Dining")]},
                sort=sort_by(MONTH_SHORT, "Ascending"),
                objects={**bars("Colour: food over new budget", labels=BASE_LABELS, categoryAxis=[props(innerPadding=lit(15))], valueAxis=P7_AXIS),
                         "y1AxisReferenceLine": [named_line(FOOD_NEW, f"New {sd(FOOD_NEW)}", INK2, "solid", "left", "above", "1")]},
                filters=[only("food_only", CATEGORY, ["Food & Dining"]), only("recent_only", C("dim_date", "logging_period"), ["Same-day logging"])],
                title=f"At {sd(FOOD_NEW)}, food would still have gone over in {DEC['food_months_over_new_budget_last6']} of the last {N_RECENT} months",
                subtitle=(f"Food & Dining, {RECENT}; blue = over the planned budget. Subscriptions went over {sd(SUBS_NEW)} in "
                          f"{DEC['subscriptions_months_over_new_budget_last6']} of the {N_RECENT} months."),
                alt=f"Column chart of food spending in each month from {RECENT} against the proposed {sd(FOOD_NEW)} budget.")),
        ("ch2", "2", "24-hour pause",
         f"Wait a day before any buy of {sd(BIG['threshold'])} or more on shopping, gaming, entertainment or subscriptions.",
         sd(DISC_NOW), f"discretionary big buys a month, {RECENT_SHORT}  ·  page 3", f"under {sd(DISC_AIM)} a month",
         visual("ch2_chart", (col(1), chart_y, 400, chart_h), "columnChart", {"Category": [MONTH_SHORT], "Y": [(M("Discretionary big spend"), "S$ in big discretionary buys")]},
                sort=sort_by(MONTH_SHORT, "Ascending"),
                objects={**bars("Colour: discretionary over aim", labels=[props(show=lit(False))], categoryAxis=[props(innerPadding=lit(15))], valueAxis=P7_AXIS),
                         "y1AxisReferenceLine": [named_line(DISC_AIM, f"Aim {sd(DISC_AIM)}", INK2, "solid", "left", "above")]},
                filters=[only("recent_only", C("dim_date", "logging_period"), ["Same-day logging"])],
                title=f"Discretionary big buys ran {sd(DISC_NOW)} a month since {SINCE_M}; the aim is under {sd(DISC_AIM)}",
                subtitle=f"Buys of {sd(BIG['threshold'])} or more on shopping, gaming, entertainment and subscriptions; blue = over the aim.",
                alt=f"Column chart of discretionary purchases of {sd(BIG['threshold'])} or more in each month, in S$, against the aim.")),
        ("ch3", "3", "Fewer ride-hailing trips",
         f"At most {k_trips} trip{'s' if k_trips > 1 else ''} a week, down from {trips:.1f}. Ride-hailing here means Grab, Gojek and TADA rides.",
         sd(RIDE_NOW), f"ride-hailing a month, {RECENT_SHORT}  ·  page 2", f"under {sd(RIDE_AIM)} a month",
         visual("ch3_chart", (col(2), chart_y, 400, chart_h), "columnChart", {"Category": [MONTH_SHORT], "Y": [(M("Ride-hailing"), "Ride-hailing")]},
                sort=sort_by(MONTH_SHORT, "Ascending"),
                objects={**bars("Colour: ride-hailing over aim", labels=BASE_LABELS, categoryAxis=[props(innerPadding=lit(15))], valueAxis=P7_AXIS),
                         "y1AxisReferenceLine": [refline(RIDE_AIM, f"Aim {sd(RIDE_AIM)}", INK2, "solid")]},
                filters=[only("recent_only", C("dim_date", "logging_period"), ["Same-day logging"])],
                title=f"Ride-hailing cost {sd(RIDE_NOW)} a month since {SINCE_M}; the aim is under {sd(RIDE_AIM)}",
                subtitle=f"Grab, Gojek and TADA trips, {RECENT}. Line: the {sd(RIDE_AIM)} aim; blue = over it.",
                alt="Column chart of ride-hailing spending by month, with a line at the monthly aim.")),
    ]
    vis = [*header("ch", "What I will change", "What will I do about it?",
                   f"Three changes from {TRIAL_FROM}, each with one rule I check every month",
                   f"Trial {TRIAL}, decision on {DECIDE_ON}: a rule stays if it is met in at least 2 of the 3 months; "
                   f"otherwise it changes or goes.")]
    for i, (key, n, action, rule, figure, caption, aim, chart) in enumerate(cols):
        vis.append(text(f"{key}_action", (col(i), TOP0, 400, 152), [
            [("kicker", f"CHANGE {n}  "), ("heading", action)],
            ("panel", rule),
            ("figure", figure),
            ("small", f"Starting point: {caption}"),
            ("small", f"Aim: {aim}"),
        ], panel=True, alt=f"Change {n}: {action}. {rule} Starting point: {figure}, {caption}. Aim: {aim}."))
        vis.append(chart)
    vis += footer("ch", f"a monthly check from early {FIRST_CHECK}; results will be added in {V2} (version 2).", None, label="Next")
    P.append(("change", "What I will change", True, vis))

    # 8 Data and definitions (all months to the data date, so the part months show too)
    groups = [("Logged on the day", ACCENT), ("Logged later", GREY), ("Typed in later, in one batch", PALE)]
    CW = 560            # the left column (the chart over the definitions); the verdicts take the right column
    CH = 252            # the chart's height (the definitions below need the rest)
    RX, RW = 24 + CW + 16, 1256 - (24 + CW + 16)
    P.append(("quality", "Data and definitions", False, [
        *header("dq", "Data and definitions", "How far can this data be trusted?",
                f"{A05['same_day_pct_may_oct26']:.0f}% of entries since {SINCE} were logged on the day; earlier months are under-recorded",
                f"So recent months are solid, and part of every early-to-recent trend is a logging effect. The data cannot say why logging changed in {SINCE}."),
        visual("dq_timing", (24, TOP0, CW, CH), "columnChart",
               {"Category": [MONTH_SHORT], "Series": [C("fact_entries", "log_group")], "Y": [(M("Entries"), "Entries")]},
               sort=sort_by(MONTH_SHORT, "Ascending"),
               objects={"legend": LEGEND_TOP, "categoryAxis": [props(innerPadding=lit(25))],
                        "dataPoint": [props(where(C("fact_entries", "log_group"), v), fill=solid(c)) for v, c in groups]},
               title=f"Since {SINCE} nearly every entry is logged on the day",
               subtitle=(f"All {A05['entries_to_data_date']} entries by when they were logged: the {A02['purchases']} purchases plus investing and the part "
                         f"months. {A05['batch_entered']} were typed in during {mon(A05['batch_entered_on'][:7])} for "
                         f"{period([A05['batch_first_day'][:7], A05['batch_last_day'][:7]])}."),
               alt=f"Stacked column chart of entries per month by when they were logged; from {SINCE} almost all are logged on the day."),
        text("dq_defs", (24, TOP0 + CH + 16, CW, BOTTOM - TOP0 - CH - 16), [
            ("heading", "What the words mean"),
            [("term", "Scope  "), ("panel", f"money I logged by hand in SpendTrack, the app I use daily (I specify it and test every release); in S$; no bills.")],
            [("term", "Before and after  "), ("panel", f"{EARLY} against {RECENT}, when almost every entry was logged on the day.")],
            [("term", "Full months  "), ("panel", f"{WINDOW}; part months are left out of every average.")],
            [("term", "Big buy  "), ("panel", f"{sd(BIG['threshold'])} or more.  "), ("term", "Repeat purchase  "),
             ("panel", f"bought in at least {HABIT_MIN} of the {N_MONTHS} months.")],
            [("term", "Invested  "), ("panel", "money put into investments: saving, not spending, and shown only as a share.")],
            [("term", "Budgets  "), ("panel", f"those in force in {IN_FORCE_MON}. Left out of totals: {EXCLUDED_WHY}; Other stays in as the catch-all.")],
            [("term", "Colours  "), ("panel", "blue is what each chart's title is about (lighter: only partly that, or a range); grey is context; "
                                              "red, marked ▲ on the label, is over a budget in force. Page 7's planned budgets and aims are not in force.")],
        ], panel=True, alt="Definitions of the words used in the report."),
        table("dq_verdicts", (RX, TOP0, RW, BOTTOM - TOP0), [
            (C("Verdicts", "Finding"), "Finding", 176, "Left"), (C("Verdicts", "Verdict"), "Verdict", 104, "Left"),
            (C("Verdicts", "Evidence"), "Evidence", RW - 176 - 104 - 44, "Left"),
        ], None,
              "How sure is each finding?",
              f"One person, {N_MONTHS} full months; headline numbers are checked in both SQL and Python.",
              ("Table of the main findings, each with a verdict (" + ", ".join(dict.fromkeys(v[1] for v in VERDICTS)) + ") and its evidence."),
              wrap=True, row_padding=6),
        *footer("dq", None, None, author=True, window=p8_window),
    ]))
    if MISSING:
        raise SystemExit("docs/reference_answers.json lacks keys the 26 Nov 2026 pages need (run the updated reference_answers.py):\n  "
                         + "\n  ".join(MISSING))
    return P

def build_report(base, P):
    d = base / "definition"
    write_json(base / "definition.pbir", {"$schema": SCHEMA + "item/report/definitionProperties/2.0.0/schema.json", "version": "4.0",
                                          "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
    write_json(d / "version.json", {"$schema": SCHEMA + "item/report/definition/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    write_json(d / "report.json", {
        "$schema": SCHEMA + f"item/report/definition/report/{V_REPORT}/schema.json",
        "themeCollection": {"customTheme": {"name": THEME_FILE, "reportVersionAtImport": {"visual": V_VISUAL, "report": V_REPORT, "page": V_PAGE},
                                            "type": "RegisteredResources"}},
        "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources",
                              "items": [{"name": THEME_FILE, "path": THEME_FILE, "type": "CustomTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "exportDataMode": "AllowSummarized", "defaultDrillFilterOtherVisuals": False,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True, "useDefaultAggregateDisplayName": True},
    })
    theme = json.loads((ROOT / "docs" / "spendtrack-theme.json").read_text(encoding="utf-8"))
    # Q72: the report palette only (blue ramp, greys, ink), so a new visual cannot pick up a second red, or a green.
    # Red stays out of the categorical list: it is set by the over-budget rule only, always with the ▲ marker.
    theme["dataColors"] = PALETTE
    theme.update({"good": ACCENT, "neutral": GREY, "bad": RED, "maximum": DARK, "center": MID, "minimum": "#cde2fb"})
    write_json(base / "StaticResources" / "RegisteredResources" / THEME_FILE, theme)
    order = []
    for pname, display, full_only, visuals in P:
        order.append(pname)
        page = {"$schema": SCHEMA + f"item/report/definition/page/{V_PAGE}/schema.json", "name": pname, "displayName": display,
                "displayOption": "FitToPage", "height": 720, "width": 1280}
        if full_only:
            page["filterConfig"] = FULL_MONTHS
        # Clicking a data point changes nothing else on the page (Q56): every pair of data visuals is set to NoFilter.
        data = [v["name"] for v in visuals if v["visual"]["visualType"] not in ("textbox", "shape")]
        page["visualInteractions"] = [{"source": a, "target": b, "type": "NoFilter"} for a in data for b in data if a != b]
        write_json(d / "pages" / pname / "page.json", page)
        for i, v in enumerate(visuals):
            v["position"]["z"] = i * 1000
            v["position"]["tabOrder"] = i * 1000
            write_json(d / "pages" / pname / "visuals" / v["name"] / "visual.json", v)
    write_json(d / "pages" / "pages.json", {"$schema": SCHEMA + "item/report/definition/pagesMetadata/1.1.0/schema.json",
                                            "pageOrder": order, "activePageName": order[0]})


OLD_DIR = OUT / "_old"   # gitignored (pbi/.gitignore)


def move_old_project():
    """Q53 renamed the project. Move the old pbi/SpendTrack.* folders and .pbip aside into pbi/_old/ (never deleted),
    so no old project sits next to the new one. A second move of the same name gets a numbered folder."""
    for old in sorted(OUT.glob(f"{OLD_NAME}.*")):
        if not (old.name.startswith(f"{OLD_NAME}.Report") or old.name.startswith(f"{OLD_NAME}.SemanticModel") or old.name == f"{OLD_NAME}.pbip"):
            continue
        dest, n = OLD_DIR / old.name, 1
        while dest.exists():
            n += 1
            dest = OLD_DIR / f"{old.name}.{n}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        old.rename(dest)
        print(f"Moved aside {old.relative_to(ROOT)} -> {dest.relative_to(ROOT)}")


def check_alt_text(P):
    """Every visual carries alt text, decorative shapes included (the owner's rule)."""
    bare = [f"{pname}/{v['name']}" for pname, _, _, vs in P for v in vs if '"altText"' not in json.dumps(v)]
    if bare:
        raise SystemExit("Visuals without alt text: " + ", ".join(bare))


def check_no_item_names():
    """Privacy (Q2): no item name anywhere in the report definition or the docs (generic labels, categories and the words in
    config.ALLOWED_WORDS_JSON excepted). Prints counts only, never the names."""
    with open(MODEL_CSV / "fact_entries.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    allowed = {r[k].strip().lower() for r in rows for k in ("display_label", "category")} | config.allowed_words()
    items = {r["item"].strip().lower() for r in rows if len(r["item"].strip()) >= 4} - allowed
    written = [p for p in OUT.rglob("*") if p.is_file() and ".pbi" not in p.parts and OLD_DIR not in p.parents
               and p.suffix in (".json", ".tmdl", ".pbir", ".pbism", ".pbip")]
    written += [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), ROOT / "docs" / "reference_answers.json", *(ROOT / "sql").glob("*.sql")]
    hits = {}
    for p in written:
        text = p.read_text(encoding="utf-8").lower()
        n = sum(1 for i in items if re.search(r"(?<![a-z])" + re.escape(i) + r"(?![a-z])", text))
        if n:
            hits[p.relative_to(ROOT).as_posix()] = n
    if hits:
        raise SystemExit(f"Item-name matches (file: how many): {hits}. The report and the docs must hold no item names.")


def _writable_then_retry(func, path, _exc):
    """A cloud drive can mark the folders it syncs read-only, and Windows will not remove a read-only folder (WinError 5):
    clear the flag and try again."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def remove_generated(path, tries=5):
    """Delete a generated file or folder in a project folder that may sync to a cloud drive: clear read-only flags, and
    retry briefly while the sync engine still holds something."""
    for i in range(tries):
        try:
            if path.is_dir():
                shutil.rmtree(path, onexc=_writable_then_retry)
            else:
                os.chmod(path, stat.S_IWRITE)
                path.unlink()
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.5 * (i + 1))


def main():
    P = pages()            # every guard on the page text runs before any file is touched
    check_alt_text(P)
    move_old_project()
    for sub in (f"{NAME}.Report", f"{NAME}.SemanticModel"):
        target = OUT / sub
        if target.exists():
            # Keep Desktop's local cache and settings (.pbi), replace every definition file.
            for child in target.iterdir():
                if child.name != ".pbi":
                    remove_generated(child)
    build_model(OUT / f"{NAME}.SemanticModel")
    build_report(OUT / f"{NAME}.Report", P)
    write_json(OUT / f"{NAME}.pbip", {"$schema": SCHEMA + "pbip/pbipProperties/1.0.0/schema.json", "version": "1.0",
                                      "artifacts": [{"report": {"path": f"{NAME}.Report"}}], "settings": {"enableAutoRecovery": True}})
    write(OUT / ".gitignore", "**/.pbi/localSettings.json\n**/.pbi/cache.abf\n_old/\n")
    check_no_item_names()
    files = [p for p in OUT.rglob("*") if p.is_file() and ".pbi" not in p.parts and OLD_DIR not in p.parents]
    print(f"Wrote {len(files)} files to {OUT.relative_to(ROOT)} ({len(P)} pages, {len(MEASURES)} measures)")
    print(f"In Power BI Desktop: Transform data > Edit parameters > DataFolder = {MODEL_CSV}")


if __name__ == "__main__":
    main()
