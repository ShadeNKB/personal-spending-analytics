"""One place for the settings every script shares (Q47, Q48).

The evidence window is pinned: a newer backup adds days for the "so far" and monthly-check numbers, but the
14 months that every finding, average and test is computed on stay Sep 2025 to Oct 2026 until this file changes.
sql/00_scope.sql writes the same two months into its view (documented there as matching this file);
scripts/test_reconcile.py fails if the two ever disagree.

The build reads the pinned backup below and checks its SHA-256, so two runs write the same bytes.
Pass another backup path to build_db.py (or refresh.py --backup) to look at newer data without changing the pin.
"""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The evidence window: the full months every finding uses (first and last month, inclusive).
WINDOW_START = "2025-09"
WINDOW_END = "2026-10"

# Private data: the backups, the database, the model CSVs and the label file. It lives in data/ (gitignored) unless
# data-location.txt at the project root (also gitignored) names another folder, so the data can live outside the
# project folder.
_LOCATION = ROOT / "data-location.txt"
DATA_DIR = Path(_LOCATION.read_text(encoding="utf-8").strip()) if _LOCATION.is_file() else ROOT / "data"
DB_PATH = DATA_DIR / "spendtrack.db"
MODEL_DIR = DATA_DIR / "model"

# The pinned SpendTrack backup (Settings > Backup > Download JSON backup), kept in the data folder's raw/.
BACKUP_NAME = "spendtrack-backup-2026-11-26.json"
BACKUP_SHA256 = "49fdd200c0239fb7813b71320dd80f303edf41971f0cbd2e15bbaf86ef63e0cb"
RAW_DIR = DATA_DIR / "raw"
BACKUP_PATH = RAW_DIR / BACKUP_NAME

# The app stores calendar days in the owner's zone (Singapore, UTC+8, no daylight saving).
UTC_OFFSET_HOURS = 8

# Budgets in force at the end of the window (31 Oct 2026), pulled from the app on 3 Oct 2026, data to 2 Oct (Q19, Q20).
BUDGETS_IN_FORCE_CSV = ROOT / "data" / "budgets.csv"
# Left out of every budget total (Q22): Investment (saving), Bills & Utilities and Education (no spending in the window)
# and Entertainment (none since May 2026).
BUDGET_EXCLUDED = ["Investment", "Bills & Utilities", "Education", "Entertainment"]

# Exact item name -> generic label for repeat purchases (Q3). Local and gitignored: it holds item names.
DISPLAY_LABELS_JSON = DATA_DIR / "private" / "display_labels.json"
# Item names that are also ordinary words (a list of strings): the item-name checks skip them. Local and gitignored.
ALLOWED_WORDS_JSON = DATA_DIR / "private" / "allowed_words.json"


def allowed_words() -> set[str]:
    """The words an item name may share with ordinary prose, in lower case."""
    if not ALLOWED_WORDS_JSON.is_file():
        return set()
    return {w.strip().lower() for w in json.loads(ALLOWED_WORDS_JSON.read_text(encoding="utf-8"))}


def data_fingerprint() -> str:
    """SHA-256 of the entries table the model loads. It says whether two runs used the same data and gives away nothing else."""
    return hashlib.sha256((MODEL_DIR / "fact_entries.csv").read_bytes()).hexdigest()


# Definitions used by the findings and the page 7 changes (owner decisions of 26 Nov 2026).
BIG_PURCHASE = 45                     # "big" = S$45 or more
HABIT_MIN_MONTHS = 6                  # a repeat purchase is bought in at least 6 of the window's months
DISCRETIONARY = ["Shopping", "Gaming", "Entertainment", "Subscriptions"]   # change 2 (Q37: subscription sign-ups count)
NEW_FOOD_BUDGET = 420                 # change 1: the owner's written plan, a stretch target (B)
NEW_SUBSCRIPTIONS_BUDGET = 250        # change 1 (Q21)
TARGET_CUT = 50                       # changes 2 and 3: target = May-Oct average minus S$50, rounded to S$10 (Q38, Q36)

# The trial of the page 7 changes (D, Q40): keep a rule if its number meets the target in at least 2 of the 3 months;
# otherwise change or drop it. Missing any 2 months means 2 of 3 can no longer be met (monthly_check.py says so early).
TRIAL_MONTHS = ["2026-12", "2027-01", "2027-02"]
DECISION_DATE = "2027-03-07"


def target_less_cut(x: float) -> int:
    """A tracking target: the May-Oct average minus S$50, rounded to S$10."""
    return int(round((x - TARGET_CUT) / 10) * 10)


def trips_rule(trips_a_week: float) -> int:
    """Change 3's rule (Q39): at most K trips a week, K = trips a week rounded down, minus 1, at least 1."""
    return max(1, int(trips_a_week) - 1)
