"""Forecast next month's spend, choosing the method by a walk-forward backtest.

Each method predicts each of the last 8 full months using only the months before it.
The method with the lowest mean absolute error (MAE) makes the forecast. Writes data/model/forecast.csv and
data/model/backtest.csv.
"""
import calendar
import csv
import sqlite3
import sys
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

ROOT = config.ROOT
if not config.DB_PATH.is_file():
    sys.exit(f"{config.DB_PATH} is missing: run scripts/build_db.py first.")
con = sqlite3.connect(config.DB_PATH)
# The pinned evidence window (scripts/config.py): a newer backup never changes the backtest or the forecast base.
rows = con.execute(
    "SELECT month, SUM(net_spend) FROM v_spend WHERE month BETWEEN ? AND ? GROUP BY month ORDER BY month",
    (config.WINDOW_START, config.WINDOW_END),
).fetchall()
months = [m for m, _ in rows]
y = [s for _, s in rows]


def next_month(m):
    y_, mo = map(int, m.split("-"))
    return f"{y_ + mo // 12}-{mo % 12 + 1:02d}"


def label(m):
    """'2026-03' -> 'Mar 2026', the same wording as dim_date.month_name, so the dashboard never shows a code."""
    y_, mo = m.split("-")
    return f"{'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[int(mo) - 1]} {y_}"


def trend(h, n=6):
    """Least-squares line through the last n months, extended one month."""
    h = h[-n:]
    xs = range(len(h))
    xb, yb = mean(xs), mean(h)
    slope = sum((x - xb) * (v - yb) for x, v in zip(xs, h)) / sum((x - xb) ** 2 for x in xs)
    return yb + slope * (len(h) - xb)


METHODS = {
    "last month": lambda h: h[-1],
    "3-month average": lambda h: mean(h[-3:]),
    "6-month average": lambda h: mean(h[-6:]),
    "6-month trend line": trend,
    # A naive benchmark, not a candidate: any method worth using should beat the mean of every earlier month.
    "long-run average": lambda h: mean(h),
}
BENCHMARK = "long-run average"
TEST = 8
results = {}
for name, f in METHODS.items():
    errs = [abs(f(y[:i]) - y[i]) for i in range(len(y) - TEST, len(y))]
    pct = [abs(f(y[:i]) - y[i]) / y[i] for i in range(len(y) - TEST, len(y))]
    results[name] = (mean(errs), 100 * mean(pct), f(y))

print(f"Backtest: predict each of {months[-TEST]} to {months[-1]} from the months before it\n")
print(f"{'method':<20}{'MAE ($)':>10}{'MAPE':>8}{'next month':>13}")
for name, (mae, mape, nxt) in sorted(results.items(), key=lambda kv: kv[1][0]):
    print(f"{name:<20}{mae:>10.0f}{mape:>7.0f}%{nxt:>13.0f}")
best = min((k for k in results if k != BENCHMARK), key=lambda k: results[k][0])
mae, mape, nxt = results[best]
print(f"\nChosen: {best}. Forecast for {label(next_month(months[-1]))}: ${nxt:,.0f}, typical error about +/- ${mae:,.0f} ({mape:.0f}%).")

# The month so far, on full days only (Q42): the export was taken during its last day, which is left out.
last_full = dict(con.execute("SELECT key, value FROM meta").fetchall())["last_full_day"]
cur, done = last_full[:7], int(last_full[8:])
days_in = calendar.monthrange(int(cur[:4]), int(cur[5:]))[1]
so_far = con.execute("SELECT COALESCE(SUM(net_spend), 0) FROM v_spend WHERE month = ? AND day <= ?", (cur, last_full)).fetchone()[0]
print(f"Check: {label(cur)} so far is ${so_far:,.2f} up to {last_full} ({done} of {days_in} full days, pace ${so_far / done * days_in:,.0f}).")

out = config.MODEL_DIR / "forecast.csv"
with open(out, "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh, lineterminator="\n")   # LF, like every file the build writes
    w.writerow(["month", "month_name", "actual", "forecast", "low", "high", "method"])
    for m, v in zip(months, y):
        w.writerow([m, label(m), round(v, 2), "", "", "", ""])
    nm = next_month(months[-1])
    w.writerow([nm, label(nm), "", round(nxt, 2), round(nxt - mae, 2), round(nxt + mae, 2), best])

# Every method's prediction for every test month, so the dashboard can show the backtest itself.
with open(config.MODEL_DIR / "backtest.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh, lineterminator="\n")
    w.writerow(["month", "month_name", "method", "predicted", "actual", "abs_error", "chosen"])
    for name, f in METHODS.items():
        for i in range(len(y) - TEST, len(y)):
            pred = f(y[:i])
            w.writerow([months[i], label(months[i]), name, round(pred, 2), round(y[i], 2), round(abs(pred - y[i]), 2), int(name == best)])
