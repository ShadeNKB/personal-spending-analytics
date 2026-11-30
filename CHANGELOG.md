# Changelog

## Unreleased

- `reference_answers.json` names the categories behind the unusual month without their amounts.
- `docs/REPRODUCE.md` says exactly which totals are left out.

## 1.0.0

First public release: the analysis of Sep 2025 to Oct 2026, as it stood on 28 Nov 2026 (report version 1.3.2).

- 8-page report and 2-page brief, with the findings, memo, data-quality notes and design record behind them.
- The full pipeline: build, 10 queries on one scope view, backtested forecast, reconciliation, the Power BI generator and the monthly check.
- New for the public version: a generator of invented data, a test suite and CI that run the pipeline on it, a data dictionary and a guide to reproducing the work.
- Left out on purpose: every data file, item names, the amount of any single purchase, and investing in S$.

Next: version 2 in March 2027, with the results of the three-month trial.
