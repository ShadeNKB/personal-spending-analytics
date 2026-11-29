"""Build the analysis database from a SpendTrack JSON backup.

Input:  the pinned backup named in scripts/config.py (data/raw/, checked against its SHA-256),
        or any SpendTrack JSON backup passed as a path (Settings > Backup > Download JSON backup).
Output: data/spendtrack.db (SQLite, for the SQL in sql/) and data/model/*.csv (for Power BI).
        Item names stay local: the database, the model CSVs, raw backups and the label file are gitignored;
        pages show generic labels (display_label).

Run:    python scripts/build_db.py [path/to/backup.json]
Uses only the Python standard library.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

ROOT = config.ROOT
RAW = config.RAW_DIR
DB = config.DB_PATH
MODEL = config.MODEL_DIR
SGT = dt.timezone(dt.timedelta(hours=config.UTC_OFFSET_HOURS))  # the app stores calendar days in the owner's zone
KINDS = {"expense", "income", "refund"}
# Money moved into investments is saving, not spending: kept apart from consumption everywhere.
SAVING_CATEGORIES = {"Investment"}

# One definition each, used on every page (Q18). Brands are matched here, locally; the model and the
# reference answers carry only the resulting flags and generic labels (Q2, Q3).
# Ride-hailing: Transportation entries for Grab, Gojek or TADA, any spelling ("grabs"). Food & Dining entries that
# mention a ride-hailing app are food delivery, not rides: they get their own flag (is_ride_app_food).
RIDE_HAILING = re.compile(r"\b(grab|gojek|go-jek|tada)", re.I)
# Fast food: the burger and fried-chicken chains (Food & Dining only).
FAST_FOOD = re.compile(r"mac ?donald|mc ?donald|burger king|\bkfc\b|popeyes|texas chicken|johnny rockets", re.I)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pick_backup(argv: list[str]) -> tuple[Path, bool]:
    """The pinned backup (hash-checked), or the path given on the command line. Returns (path, pinned)."""
    if len(argv) > 1:
        path = Path(argv[1])
        if not path.is_file():
            sys.exit(f"No such backup: {path}")
        return path, False
    path = config.BACKUP_PATH
    if not path.is_file():
        sys.exit(f"The pinned backup {config.BACKUP_NAME} is missing from {RAW}.\n"
                 "Restore it there (the build is pinned to it in scripts/config.py), or pass another backup's path.")
    got = sha256_of(path)
    if got != config.BACKUP_SHA256:
        sys.exit(f"{path.name} does not match its pinned SHA-256 (scripts/config.py):\n  expected {config.BACKUP_SHA256}\n  found    {got}\n"
                 "Restore the original file, or pass this one's path to build from it without the pin.")
    return path, True


def load_labels() -> dict[str, str]:
    """Exact item name (lower case, trimmed) -> generic label, from the gitignored local file."""
    path = config.DISPLAY_LABELS_JSON
    if not path.is_file():
        print(f"Note: {path} not found; repeat purchases fall back to '<category> item' labels.")
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k.strip().lower(): v for k, v in data.items() if not k.startswith("_")}


def label_of(item: str, category: str, labels: dict[str, str]) -> tuple[str, int, int, int]:
    """(display_label, is_ride_hailing, is_fast_food, is_ride_app_food) for one entry.

    The two brand flags win over any local override, so a flagged entry always carries the label that groups it
    (Q18: one definition everywhere; reference_answers.py, sql/05 and the model group repeat purchases by it)."""
    ride = int(category == "Transportation" and bool(RIDE_HAILING.search(item)))
    fast = int(category == "Food & Dining" and bool(FAST_FOOD.search(item)))
    ride_app_food = int(category == "Food & Dining" and bool(RIDE_HAILING.search(item)))   # food delivery through a ride app
    if ride:
        return "Ride-hailing", ride, fast, ride_app_food
    if fast:
        return "Fast food", ride, fast, ride_app_food
    key = item.strip().lower()
    if key in labels:
        return labels[key], ride, fast, ride_app_food
    return f"{category} item", ride, fast, ride_app_food


def budgets_in_force() -> dict[str, float]:
    """The budgets in force at the end of the window (data/budgets.csv), judged against every month (Q19, Q20)."""
    with open(config.BUDGETS_IN_FORCE_CSV, encoding="utf-8", newline="") as fh:
        return {r["key"]: float(r["value"]) for r in csv.DictReader(fh) if not (r.get("deleted_at") or "").strip()}


def day_of(entry: dict) -> str:
    """The entry's calendar day. v5 entries carry `day`; older ones only an instant or a plain date."""
    if entry.get("day"):
        return entry["day"]
    raw = entry["date"]
    if len(raw) == 10:
        return raw
    return dt.datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(SGT).date().isoformat()


def kind_of(entry: dict) -> str:
    kind = (entry.get("ext") or {}).get("kind") or "expense"
    return kind if kind in KINDS else "expense"


def flow_of(kind: str, category: str) -> str:
    """spend (consumption), saving (invested), refund (money back) or income."""
    if kind != "expense":
        return kind
    return "saving" if category in SAVING_CATEGORIES else "spend"


def load(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data.get("expenses"), list):
        sys.exit(f"{path.name} is not a SpendTrack JSON backup (no 'expenses' list).")
    deleted = set(data.get("deletedIds") or [])
    rows = []
    for e in data["expenses"]:
        if e.get("id") in deleted:
            continue
        rows.append(
            {
                "id": e["id"],
                "day": day_of(e),
                "kind": kind_of(e),
                "category": e.get("category") or "Uncategorised",
                "item": (e.get("itemName") or "").strip(),
                "amount": round(float(e["amount"]), 2),
                "has_note": int(bool((e.get("notes") or "").strip())),
                "flow": flow_of(kind_of(e), e.get("category") or ""),
                "created_at": e.get("createdAt") or "",
            }
        )
    return {
        "rows": rows,
        "categories": list(data.get("categories") or []),
        "budgets": dict(data.get("budgets") or {}),
        "budget_updated_at": dict(data.get("budgetUpdatedAt") or {}),
        "export_date": data.get("exportDate", ""),
        "version": data.get("version", ""),
        "skipped_deleted": len(data["expenses"]) - len(rows),
    }


# Size bands in words (Q70), the same wording as the page text.
TICKET_BANDS = [(5, "Under S$5"), (10, "S$5 to S$10"), (20, "S$10 to S$20"), (45, "S$20 to S$45"), (100, "S$45 to S$100"),
                (float("inf"), "S$100 or more")]
if TICKET_BANDS[3][0] != config.BIG_PURCHASE:
    sys.exit(f"TICKET_BANDS puts the big-buy edge at S${TICKET_BANDS[3][0]}, config.py at S${config.BIG_PURCHASE}: change them together.")
LOG_TIMINGS = ["Same day", "Next day", "Within a week", "Later", "Batch-entered", "Unknown"]


def enrich(rows: list[dict], labels: dict[str, str]) -> None:
    """Add when each entry was logged (vs the day it is for), its price band, and its generic label and flags."""
    created = {}
    for r in rows:
        r["display_label"], r["is_ride_hailing"], r["is_fast_food"], r["is_ride_app_food"] = label_of(r["item"], r["category"], labels)
        logged = dt.datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).astimezone(SGT).date() if r["created_at"] else None
        r["logged_day"] = logged.isoformat() if logged else ""
        r["lag_days"] = (logged - dt.date.fromisoformat(r["day"])).days if logged else None
        created.setdefault(r["logged_day"], []).append(r)
    # A day on which 20+ older entries were typed in at once is a batch entry (back-fill or import), not a logging lag.
    batch_days = {d for d, rs in created.items() if sum((x["lag_days"] or 0) >= 2 for x in rs) >= 20}
    for r in rows:
        lag = r["lag_days"]
        if r["logged_day"] in batch_days and (lag or 0) >= 2:
            r["log_timing"] = "Batch-entered"
        elif lag is None:
            r["log_timing"] = "Unknown"
        elif lag <= 0:
            r["log_timing"] = "Same day"
        elif lag == 1:
            r["log_timing"] = "Next day"
        elif lag <= 7:
            r["log_timing"] = "Within a week"
        else:
            r["log_timing"] = "Later"
        r["log_timing_order"] = LOG_TIMINGS.index(r["log_timing"]) + 1
        band = next(i for i, (top, _) in enumerate(TICKET_BANDS) if r["amount"] < top)
        r["ticket_band"], r["ticket_band_order"] = TICKET_BANDS[band][1], band + 1


def date_dim(first: str, last: str, last_full_day: str) -> list[dict]:
    d, end = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
    out = []
    while d <= end:
        out.append(
            {
                "day": d.isoformat(),
                "year": d.year,
                "month": d.strftime("%Y-%m"),
                "month_name": d.strftime("%b %Y"),
                "month_short": d.strftime("%b ’%y"),   # one short label on every chart, "Sep ’25" (Q65); the apostrophe keeps it from reading as a date
                "month_sort": d.year * 100 + d.month,     # its sort key (202509)
                "week_start": (d - dt.timedelta(days=d.weekday())).isoformat(),
                "dow": d.isoweekday(),  # 1 = Monday
                "dow_name": d.strftime("%a"),
                "is_weekend": int(d.isoweekday() >= 6),
                "day_of_month": d.day,
                "month_half": "1st-15th" if d.day <= 15 else "16th-end",
            }
        )
        d += dt.timedelta(days=1)
    # A month is complete when the data covers it from its 1st to its last day, and that last day had ended when
    # the backup was exported. full_month = a complete month inside the pinned evidence window (scripts/config.py),
    # so a newer backup adds days without changing any average, finding or test.
    covered = {}
    for r in out:
        covered.setdefault(r["month"], []).append(r["day"])
    for r in out:
        days = covered[r["month"]]
        first = dt.date.fromisoformat(days[0])
        nxt = (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        complete = first.day == 1 and len(days) == (nxt - first).days and (nxt - dt.timedelta(days=1)).isoformat() <= last_full_day
        r["month_complete"] = int(complete)
        r["in_window"] = int(config.WINDOW_START <= r["month"] <= config.WINDOW_END)
        r["full_month"] = int(complete and r["in_window"])
    return out


def last_full_day_of(export_date: str, rows: list[dict]) -> str:
    """The last calendar day (SGT) that had ended when the backup was exported (Q42, Q54)."""
    if export_date:
        at = dt.datetime.fromisoformat(export_date.replace("Z", "+00:00")).astimezone(SGT)
        return (at.date() - dt.timedelta(days=1)).isoformat()
    return max(r["day"] for r in rows)


def write_db(b: dict, meta: dict) -> None:
    rows = b["rows"]
    days = sorted(r["day"] for r in rows)
    cats = sorted(set(b["categories"]) | {r["category"] for r in rows})
    dates = date_dim(days[0], max(days[-1], meta["last_full_day"]), meta["last_full_day"])
    enrich(rows, load_labels())
    # Logging regime per month, measured: "Same-day logging" when at least half its entries were logged on the day.
    by_month = {}
    for r in rows:
        by_month.setdefault(r["day"][:7], []).append(r["log_timing"] == "Same day")
    for d in dates:
        flags = by_month.get(d["month"], [])
        d["logging_period"] = "Same-day logging" if flags and sum(flags) / len(flags) >= 0.5 else "Patchy logging"
    # Spend decile within the full months (1 = the biggest 10% of purchases); blank outside them.
    full = {d["day"] for d in dates if d["full_month"]}
    ranked = sorted((r for r in rows if r["flow"] == "spend" and r["day"] in full), key=lambda r: (-r["amount"], r["id"]))
    for r in rows:
        r["spend_decile"] = None
    for i, r in enumerate(ranked):
        r["spend_decile"] = i * 10 // len(ranked) + 1
    in_force = budgets_in_force()
    fact_cols = ["id", "day", "kind", "category", "item", "display_label", "amount", "has_note", "flow", "created_at", "logged_day",
                 "lag_days", "log_timing", "log_timing_order", "ticket_band", "ticket_band_order", "spend_decile",
                 "is_ride_hailing", "is_fast_food", "is_ride_app_food"]
    tables = {
        "fact_entries": [{c: r[c] for c in fact_cols} for r in rows],
        "dim_date": dates,
        # monthly_budget = the app's budget at export; budget_in_force = the one in force on the window's last day (Q19).
        # in_budget_total = counted in budget totals (a budget in force, and not saving or a placeholder, Q22).
        "dim_category": [{"category": c, "monthly_budget": b["budgets"].get(c), "budget_in_force": in_force.get(c),
                          "in_budget_total": int((in_force.get(c) or 0) > 0 and c not in config.BUDGET_EXCLUDED),
                          "budget_updated_on": (b["budget_updated_at"].get(c) or "")[:10]} for c in cats],
        "meta": [{"key": k, "value": str(v)} for k, v in meta.items()],
    }
    DB.parent.mkdir(parents=True, exist_ok=True)
    DB.unlink(missing_ok=True)
    con = sqlite3.connect(DB)
    for name, data in tables.items():
        cols = list(data[0].keys())
        con.execute(f"CREATE TABLE {name} ({', '.join(cols)})")
        con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(cols))})", [tuple(r[c] for c in cols) for r in data])
    # Net spend per entry: an expense counts, a refund takes back, income is not spending.
    con.execute(
        """CREATE VIEW v_spend AS
           SELECT f.*, d.month, d.week_start, d.dow, d.dow_name, d.is_weekend,
                  CASE f.flow WHEN 'spend' THEN f.amount WHEN 'refund' THEN -f.amount ELSE 0 END AS net_spend
           FROM fact_entries f JOIN dim_date d USING (day)
           WHERE f.flow IN ('spend', 'refund')"""
    )
    con.commit()
    con.close()

    MODEL.mkdir(parents=True, exist_ok=True)
    for name, data in tables.items():
        if name == "meta":
            continue  # build facts for the scripts (export time, backup hash, window); the model does not load them
        with open(MODEL / f"{name}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(data[0].keys()), lineterminator="\n")   # LF, like every file the build writes
            w.writeheader()
            w.writerows(data)


def main() -> None:
    path, pinned = pick_backup(sys.argv)
    b = load(path)
    if not b["rows"]:
        sys.exit("The backup has no entries.")
    meta = {
        "backup": path.name, "backup_sha256": sha256_of(path), "pinned": int(pinned), "export_date": b["export_date"],
        "export_sgt": dt.datetime.fromisoformat(b["export_date"].replace("Z", "+00:00")).astimezone(SGT).isoformat(timespec="minutes")
        if b["export_date"] else "",
        "last_full_day": last_full_day_of(b["export_date"], b["rows"]),
        "window_start": config.WINDOW_START, "window_end": config.WINDOW_END,
    }
    write_db(b, meta)
    kinds = {k: sum(r["flow"] == k for r in b["rows"]) for k in ("spend", "saving", "refund", "income")}
    days = sorted(r["day"] for r in b["rows"])
    print(f"Backup:   {path.name} (app {b['version']}, exported {b['export_date']}, {'pinned, SHA-256 checked' if pinned else 'NOT the pinned backup'})")
    print(f"Window:   {config.WINDOW_START} to {config.WINDOW_END} (scripts/config.py); last full day {meta['last_full_day']}")
    print(f"Entries:  {len(b['rows'])} {kinds}, {b['skipped_deleted']} deleted skipped")
    print(f"Days:     {days[0]} to {days[-1]}")
    print(f"Wrote:    {DB} and {MODEL / '*.csv'}")


if __name__ == "__main__":
    main()
