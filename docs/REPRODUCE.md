# Reproducing the analysis

Two ways in. **With the sample data** anyone can run steps 2 to 4 and the tests: see the [README](../README.md#run-it-in-two-minutes). **With the author's pinned backup** every step runs, and two runs write the same bytes. The steps below are the full pipeline.

| Step | Command | Output |
|---|---|---|
| 1. Export | SpendTrack: Settings › Backup › Download JSON backup, save in the data folder's `raw/` (`data/raw/` unless `data-location.txt` names another folder) | the raw backup (private, gitignored) |
| 2. Build | `python scripts/build_db.py [backup.json]` | `data/spendtrack.db` (SQLite) + `data/model/*.csv` for Power BI. With no path it uses the pinned backup and checks its SHA-256 |
| 3. Analyse | `python scripts/run_sql.py` | runs the queries in `sql/` in order and prints each table |
| 4. Forecast | `python scripts/forecast.py` | walk-forward backtest of 4 methods and a long-run-average benchmark on the last 8 full months; `data/model/forecast.csv` and `backtest.csv` |
| 5. Answers | `python scripts/reference_answers.py` | `docs/reference_answers.json`: the numbers the report and docs quote. No single purchase is written, and no total that has investing in it, and it stops if an item name appears as a value |
| 6. Check | `python scripts/test_reconcile.py` | runs the SQL in `sql/`, recomputes the headline numbers the report prints and checks them against `docs/reference_answers.json`; also checks the window, the trial rule's expected outcomes, the file format and the privacy rules, and searches the file for item names. Exit code 1 on any mismatch |
| 7. Report | `python scripts/build_pbip.py` | the PBIP report; it refuses to run if the answers were computed from other data, stops before writing anything if the data no longer fit a claim in words, and checks that every visual has alt text and that no item name reached `pbi/`. Then open it in Power BI Desktop and press Refresh. Set the `DataFolder` parameter first (below). Close Desktop without saving ("Don't save"): saving writes the model's data, item text included, to `.pbi/cache.abf` beside it |
| 8. Monthly check | `python scripts/monthly_check.py [YYYY-MM]` | the three page 7 tracking numbers for the latest full month (or the month given), against their targets |
| All | `python scripts/refresh.py` | steps 2, 4, 5, 6, 7 and 8 in that order; it stops at the first step that fails |

- **`refresh.py` options:** `--backup FILE.json` rebuilds the data, answers and monthly check from a newer backup (the evidence window stays pinned) but not the report, which stays on the pinned backup; run `refresh.py` without `--backup` before refreshing the report in Desktop, since the model CSVs then hold the newer data. `--no-pbip` skips the report step, and `--check [YYYY-MM]` prints only the monthly check, on the database as it is.
- **Where the private data lives:** in `data/` by default (gitignored): `raw/` (backups), `private/` (the label file), `model/` and `spendtrack.db`. If a file `data-location.txt` at the project root (also gitignored) names another folder, every script uses that one instead.
- **One place for the settings:** `scripts/config.py` holds the evidence window (Sep 2025 to Oct 2026), the pinned backup (file name and SHA-256), the budget file and the categories left out of budget totals, the shared definitions (big purchase, discretionary categories, the 6-month habit rule) and the page 7 trial months and decision date. `build_db.py`, `forecast.py`, `reference_answers.py`, `test_reconcile.py`, `build_pbip.py` and `monthly_check.py` read it; the S$45 big-buy edge also sets the size bands, and the build stops if they disagree. `sql/00_scope.sql` writes the same two months, and `test_reconcile.py` fails if they ever disagree. `build_db.py` stops with a clear message if the pinned backup is missing or its hash differs, unless you pass another path. A newer backup moves only the "so far" figures and the monthly check, unless entries inside the window were edited, added late or deleted (the 26 Nov backup recategorised 5); every finding stays on the 14 months.
- **Opening the report:** the semantic model reads its CSVs through a model parameter, `DataFolder`. The tracked file holds a placeholder, so no one's folder names are published; point it at your own `data/model/` folder (Transform data › Edit parameters) each time the report is regenerated. The CSVs are not in the repo, so a reviewer can read the model and report definitions but cannot refresh them without the private data.
- **Words that are also item names:** the item-name checks skip the words in `private/allowed_words.json` (a JSON list, gitignored). Without it every item name of four letters or more counts.

Standard library only (Python 3.11 or later). The optional schema check (`scripts/validate_pbir.cjs`) needs Node and ajv 6.

## With your own SpendTrack backup

Set the window in `scripts/config.py` and `sql/00_scope.sql`, and your budgets in `data/budgets.csv`. Then `build_db.py`, `run_sql.py`, `forecast.py` and `reference_answers.py` run on any backup with two logging periods.

`test_reconcile.py` also runs, but a few of its checks assume what holds in the author's data: no refunds, and the 3-month average winning the backtest. On the sample data, which has a refund and another winner, about a dozen differ, and it says which. `build_pbip.py` is different on purpose: its page titles make claims about the author's data, so on other data it stops before writing anything and says which claim no longer holds. CI checks that it does.
