# Changelog

## 1.1.0

A quality pass on the report, as it stood on 13 Dec 2026 (report version 1.4). No number or word in the findings changed.

- Colours that pass contrast checks: a darker blue for blue text, a context grey and a palest step that meet their contrast floors, and solid reference lines. The palette was checked for colour-blind separation.
- A cleaner, documented model: the 54 measures no page used are removed, and every measure and visible column has a description (`scripts/model_docs.py`); the build stops if one is missing. Helper measures and the fact table's keys are hidden.
- Keyboard and screen-reader order follows the reading order of each page.
- `reference_answers.json` names the categories behind the unusual month without their amounts, and `docs/REPRODUCE.md` says exactly which totals are left out.

## 1.0.0

First public release: the analysis of Sep 2025 to Oct 2026, as it stood on 28 Nov 2026 (report version 1.3.2).

- 8-page report and 2-page brief, with the findings, memo, data-quality notes and design record behind them.
- The full pipeline: build, 10 queries on one scope view, backtested forecast, reconciliation, the Power BI generator and the monthly check.
- New for the public version: a generator of invented data, a test suite and CI that run the pipeline on it, a data dictionary and a guide to reproducing the work.
- Left out on purpose: every data file, item names, the amount of any single purchase, and investing in S$.

Next: version 2 in March 2027, with the results of the three-month trial.
