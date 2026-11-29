# Personal Spending Analytics

**Where does my money go, why did it rise, and can I forecast next month well enough to set a budget?**

An end-to-end analysis of 14 months of my own spending, from raw app export to a decision I am now testing on myself. SQL and Python for the analysis, Power BI (built as code) for the report.

[![CI](https://github.com/ShadeNKB/personal-spending-analytics/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ShadeNKB/personal-spending-analytics/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B%20·%20standard%20library-3776ab)
![SQLite](https://img.shields.io/badge/SQL-SQLite-0f5b8d)
![Power BI](https://img.shields.io/badge/Power%20BI-PBIP%20as%20code-f2c811)
[![License](https://img.shields.io/badge/license-MIT%20(code)-0e7490)](LICENSE)

[**Read the 2-page brief**](docs/brief.pdf) · [8-page report](docs/report.pdf) · [Findings](docs/FINDINGS.md) · [Run it on sample data](#run-it-in-two-minutes) · [How it was checked](#how-it-was-checked)

![Page 1 of the report: spending rose S$430 a month, and more days logged explain about half of it](docs/screenshots/1-summary.jpg)

## The answer in 30 seconds

| Question | Answer | How sure |
| --- | --- | --- |
| **Did spending rise?** | Recorded spending went from S$1,012 to S$1,442 a month (+42%). | The rise is recorded, not all real: see the next row. |
| **Is the rise real?** | About half of it. I logged 27 days a month instead of 21. If those extra days were days I used to miss, they explain 42% to 55% of the rise. | Two ways of counting, on one assumption. Allowing for chance, the low end (S$181) could be S$98 to S$262 |
| **What carries the total?** | One purchase in 10 is 40% of the money, and Saturday is the costliest day. | Saturday: p < 0.01 over all days, allowing for picking the top day of 7, and the same direction in each logging period |
| **Do my budgets fit?** | Food went over its S$300 budget in 6 of 6 months since May. Shopping has room. | Over even at the low end of the range |
| **Can I forecast it well enough to set a budget?** | For a monthly total, roughly: a 3-month average misses by S$290 (20%). For a category, no. | A close call. The 8 test months also chose the method, and it won 5 of 8 against its nearest rival, which could be luck (p = 0.73) |
| **So what?** | Three rules, on trial from December 2026 to February 2027 (below). | Targets and the decision date were fixed first, so I cannot move the goalposts |

### The three rules on trial

| Rule | Measured each month | May to Oct 2026 | Target |
| --- | --- | --- | --- |
| **Budgets that match spending:** food S$420, subscriptions S$250 | Months over either | 4 of 6 | At or under both |
| **24-hour pause** before any discretionary buy of S$45 or more | S$ a month in those buys | S$325 | Under S$270 |
| **At most one ride-hailing trip a week** | S$ a month on ride-hailing | S$178 | Under S$130 |

A rule stays if it meets its target in at least 2 of the 3 months. Decision on 7 March 2027.

**The finding I am proudest of is the one that shrank.** My first version said spending had doubled. Checking *when* each entry was typed showed that I had simply become better at logging, so I measured how much of the rise that could explain and put it in the headline.

## Look inside

| | |
| --- | --- |
| ![Where it goes](docs/screenshots/2-where-it-goes.jpg) | ![What drives it](docs/screenshots/3-what-drives-it.jpg) |
| ![Why it rose](docs/screenshots/4-why-it-rose.jpg) | ![Budgets](docs/screenshots/5-budgets.jpg) |
| ![Forecast](docs/screenshots/6-forecast.jpg) | ![What I will change](docs/screenshots/7-what-i-will-change.jpg) |

Every title is the finding, every number has a comparison, and red means one thing only: over a budget in force. The last page says [how far each finding can be trusted](docs/screenshots/8-data-and-definitions.jpg). Design record: [docs/DESIGN.md](docs/DESIGN.md).

## How it works

```mermaid
flowchart LR
  A["App backup<br/>(JSON, private)"] --> B["build_db.py<br/>clean, label, date table"]
  B --> C[("SQLite<br/>star schema")]
  C --> D["sql/<br/>10 queries, one scope view"]
  C --> E["forecast.py<br/>walk-forward backtest"]
  C --> F["reference_answers.py<br/>the published numbers"]
  D --> G{"test_reconcile.py<br/>do the two passes agree?"}
  F --> G
  F --> H["build_pbip.py<br/>writes the Power BI report"]
  G -->|all checks pass| H
  H --> I["8-page report"]
```

| Skill | Where to look |
| --- | --- |
| **SQL:** window functions, CTEs, a date table, rolling averages, deciles | [`sql/`](sql), for example the [logging estimate](sql/09_logging_estimate.sql) |
| **Data modelling:** star schema, grain, one definition per term | [`build_db.py`](scripts/build_db.py), [data dictionary](docs/DATA_DICTIONARY.md) |
| **Statistics:** permutation test, bootstrap ranges, backtesting without leakage | [`reference_answers.py`](scripts/reference_answers.py), [`forecast.py`](scripts/forecast.py) |
| **Power BI as code:** TMDL model, DAX measures, PBIR pages from a script | [`build_pbip.py`](scripts/build_pbip.py), [`pbi/`](pbi) |
| **Data quality:** what is missing, what was typed late, what that does to a trend | [docs/DATA_QUALITY.md](docs/DATA_QUALITY.md) |
| **Writing for a decision:** one page, three actions, one owner | [docs/MEMO.md](docs/MEMO.md) |

<details>
<summary><b>A query worth reading: how much of the rise is better logging?</b></summary>

Two ways of counting give a range rather than a single number. The low end prices the extra logged days at the old small-purchase rate. The high end uses the new rate and adds the extra big purchases, in case those were missed before too.

```sql
SELECT (a.days - b.days) * b.small_per_day                                                   AS low,
       (a.days - b.days) * a.small_per_day + (a.big_buys - b.big_buys) * a.avg_big           AS high,
       a.spend - b.spend                                                                     AS rise
FROM m b JOIN m a ON b.logging_period = 'Patchy logging' AND a.logging_period = 'Same-day logging';
```

Result: S$181 to S$237 of a S$430 rise. A simple split of the two halves gives 71%, which is wrong for a reason the query's comments explain: it treats the missed days as average days. Full query: [`sql/09_logging_estimate.sql`](sql/09_logging_estimate.sql).
</details>

## Run it in two minutes

My data is private, so the repository carries a generator of **invented** spending with the same shape. It needs Python 3.11 or newer and nothing else.

```bash
git clone https://github.com/ShadeNKB/personal-spending-analytics.git
cd personal-spending-analytics
python scripts/make_sample_data.py                          # about 670 invented entries, the same on every machine
python scripts/build_db.py sample/spendtrack-sample.json    # SQLite database and the CSVs the model loads
python scripts/run_sql.py                                   # every query, printed
python scripts/forecast.py                                  # the backtest and next month's forecast
python -m unittest discover -s tests                        # the checks CI runs
```

Have a [SpendTrack](https://github.com/ShadeNKB/spending-budgeting-tracker) backup of your own? Pass its path to `build_db.py` instead. [Reproducing the analysis](docs/REPRODUCE.md) has every step, option and setting.

## How it was checked

- **Computed twice.** The queries in [`sql/`](sql) and [`reference_answers.py`](scripts/reference_answers.py) (its own SQL, plus Python for the statistics) work out the headline numbers separately, and [`test_reconcile.py`](scripts/test_reconcile.py) compares them. With its checks of the window, the trial rule, the file format and the privacy rules, 186 checks pass on the pinned data. `refresh.py` stops before the report if one fails.
- **Pinned input.** The analysis names one backup by file name and SHA-256. Run twice on it, the scripts write the same bytes, and those are the bytes published here.
- **Words checked too.** The generator stops if the data no longer supports a claim written in a page title.
- **Adversarial review.** AI reviewers, in roles such as a sceptical analyst, tried to break each finding. What changed is listed at the end of [FINDINGS.md](docs/FINDINGS.md).
- **In public.** CI runs the pipeline on the sample data on three Python versions, and tests that the backtest never looks ahead, that no entry is lost or counted twice, that the report refuses data its titles do not fit, and that no data file or single purchase is published.

## Privacy by design

This is my real spending, so the repository is built to show the work and not the life. **Totals and charts only:** no data file, no item names, and no amount of a single purchase. Item text becomes generic labels on my machine, and investing appears only as a share of money logged. The build searches the report and the docs for every item name and stops on a match, and each release starts from a clean snapshot.

## Limits

- One person, 14 months, logged by hand. No bills are logged.
- Logging improved in May 2026, so early-to-recent trends mix spending with record-keeping. The report says which.
- Subscriptions has no entries before April 2026. Part of its rise, and of gaming's fall, may be a change of label.
- The forecast is a useful range and a weak point estimate.

## What happens next

| When | What |
| --- | --- |
| Dec 2026 to Feb 2027 | The three rules run. `monthly_check.py` prints each month's three numbers against their targets. |
| 7 Mar 2027 | A rule stays if it met its target in at least 2 of 3 months. Otherwise it changes or goes. |
| March 2027 | Version 2: the results, whatever they are. |

## Who did what

I set the questions, the definitions, the rules and every decision, and checked the numbers against [`reference_answers.json`](docs/reference_answers.json). The code was written with AI assistance to my specification, and the Power BI report is generated by a script. The design and analysis reviews were AI role reviews, not reviews by real people. SpendTrack, the app the data comes from, is one I specify, test and use daily: [spending-budgeting-tracker](https://github.com/ShadeNKB/spending-budgeting-tracker).

## Repository

```text
scripts/   pipeline, forecast, reconciliation, the Power BI generator, sample data
sql/       00 sets the scope, 01 to 09 each answer one question
pbi/       the report and the semantic model, as text (TMDL and PBIR)
docs/      findings, memo, design record, data quality, reproduction, screenshots, PDFs
tests/     what CI runs, on invented data
data/      budget amounts only; everything else stays on the author's machine
```

Documentation: [index](docs/README.md) · [contributing](CONTRIBUTING.md) · [changelog](CHANGELOG.md) · [security and privacy](SECURITY.md)

## Licence

Code (`scripts/`, `sql/`, `tests/`, the report definitions and the theme) is [MIT](LICENSE). The docs, findings, screenshots and PDFs are all rights reserved. © 2026 Ng Kee Boon
