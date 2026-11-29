# Findings

One person's logged spending, 14 full months (Sep 2025 to Oct 2026), 694 purchases, S$16,750. Investment (22% of money logged) is saving and is left out. The report covers money logged in SpendTrack only; no bills are logged. *(updated 26 Nov 2026: investing shown as a share, not in S$; scope line added.)* Most descriptive numbers come from `sql/`, the forecast from `scripts/forecast.py`, and the rest, with the statistical tests, from `scripts/reference_answers.py`, which recomputes the numbers in Python; `scripts/test_reconcile.py` checks the headline numbers the report prints against an SQL recomputation. An AI-assisted review, in the role of a sceptical analyst, then tried to break each finding; what changed is listed at the end. Numbers are from the backup of 26 Nov 2026, which recategorised 5 entries inside the window. *(updated 26 Nov 2026: new backup.)*

## 1. Spending didn't rise across the board: the mix shifted

| Category, per month | Sep 2025 to Apr 2026 | May to Oct 2026 | Change |
|---|---|---|---|
| Food & Dining | S$218 | S$428 | +S$210 |
| Subscriptions | S$7 | S$233 | +S$226 |
| Gaming | S$225 | S$110 | −S$115 |

(`sql/08_mix_shift.sql`. Food updated 26 Nov 2026: the new backup recategorised entries.)

- **Food rose the most of the categories logged all along, through more, smaller entries.** (Subscriptions rose S$226 but has no entries before April 2026.) Food nearly doubled and went over its S$300 budget in 6 of the last 6 months. Food purchases went from about 13 to 35 a month while the average food ticket fell from S$16.48 to S$12.35, which is also what better logging would produce. Fast food (McDonald's and other burger and fried-chicken chains) is the single biggest food habit: 47 orders, S$737 (about S$53 a month). *(updated 26 Nov 2026: new backup; "partly more, smaller entries" added; fast food uses one brand list.)*
- **Gaming halved**, from S$225 to S$110 a month. *(updated 26 Nov 2026: "on its own" dropped, see the caveat.)*
- **Caveat:** Subscriptions has no entries before April 2026, and Gaming fell in May 2026, the month after Subscriptions began. Part of both changes may be relabelling rather than new or cut spending. *(updated 26 Nov 2026: states the facts only.)*
- **Next step:** reset the Food budget to S$420, a stretch target, and track months over budget. *(updated 26 Nov 2026: the owner's written plan.)*

## 2. Saturdays and big buys carry the spending

*(Heading updated 26 Nov 2026: "drive" became "carry", the report wording.)*

- **Saturdays:** a typical (median) Saturday costs S$36, about **2× a Monday to Thursday** (S$15 to S$17). Fridays and Sundays sit in between (S$30 and S$32). The mean Saturday is S$74.
  - This isn't one big day: without the top 3 Saturdays, the mean is still S$57.
  - A permutation test against all other days gives p < 0.01, allowing for Saturday being picked as the costliest of 7 days. *(updated 26 Nov 2026: the p-value now allows for that choice.)*
- **Big buys:** the **71 purchases of S$45 or more (about 5 a month) are 40% of all spending**. 36 of them are discretionary (Shopping, Gaming, Entertainment, Subscriptions), about 21% of all spending; the rest are travel, healthcare, transport, food and the like, which a spending rule won't change. *(updated 26 Nov 2026: was "70, over S$45"; the discretionary share replaces "about 29" non-discretionary buys.)*
  - Since May 2026 the big buys shifted to travel and subscriptions, and away from gaming, counting Sep 2025 to Apr 2026 (8 months) against May to Oct 2026 (6 months). *(updated 26 Nov 2026: new note, "shifted" rather than "cost more".)*
- **Surprising, verified:** **Grab is mostly rides, not food.** Ride-hailing (Transportation entries for Grab, Gojek and TADA, all spellings) is S$156 a month; Grab food delivery is only about S$15.50. *(updated 26 Nov 2026: one ride-hailing definition; was S$137 for Grab rides alone.)*
- **Next step:**
  - A 24-hour pause on discretionary buys of S$45 or more (Shopping, Gaming, Entertainment and Subscriptions sign-ups). *(updated 26 Nov 2026: Subscriptions sign-ups included.)*
  - At most 1 ride-hailing trip a week. *(updated 26 Nov 2026: replaces a look at Grab rides; the owner dropped the Saturday allowance.)*

## 3. Recorded spending rose 42%, and more days logged explain about half of the rise; the forecast is useful but rough

*(Heading updated 26 Nov 2026: was "doubled"; the report wording is +42%. Updated 27 Nov 2026: "about half", the owner's decision below.)*

- **The rise:** recorded spending went from S$1,012 a month (Sep 2025 to Apr 2026) to S$1,442 (May to Oct 2026), +S$430 (+42%), led by food and subscriptions. The 3-month average doubled, from S$823 (Sep to Nov 2025) to S$1,778 (Aug to Oct 2026), but its first months include entries typed in later. *(updated 26 Nov 2026: the halves lead, as in the report; "led by food and subscriptions": Subscriptions rose S$226 and Food S$210, and Food is the larger rise among categories logged all along.)*
- **The logging effect:** days with any entry went from 20.75 to 26.67 a month (Sep 2025 to Apr 2026 against May to Oct 2026), and the extra days were small-buy days: days with a buy of S$45 or more barely changed (4.50 to 4.83 a month), while days with only smaller buys rose from 16.12 to 21.83 (one day before May, 0.13 a month, had only an investing entry). If those extra days were missed before rather than new shopping days, **more days logged explain about half of the S$430 rise: 42% to 55%, or S$181 to S$237 a month** (`sql/09`). The low end values each of the 5.92 extra days at what a logged day held in buys under S$45 before May 2026 (S$30.53); the high end values them at the since-May rate (S$31.19) and adds the 0.46 extra big buys a month at the since-May average (S$114.42), in case those were missed before too. The two ends are two ways of counting, not a chance range: allowing for chance (resampling the months), the S$181 could be S$98 to S$262. The rest, about S$193 a month, is mostly pricier big buys (S$78 to S$114 each), which more days logged do not explain. Days with an entry also kept rising after May (23 to 30 a month) while same-day logging stayed at 89% to 100%, so part of the extra days may be a new routine (a lower share), or logging may still have been improving (a higher one). A simple split of spend into days with an entry × spend per logged day gives 39% (first against last 3 months) to 71% (the two halves), but it treats the missed days as average days, big buys included, while they were small-buy days. *(Was "up to about 40%"; on 26 Nov 2026 the owner chose to show both simple splits, 39% and 71%. On 27 Nov 2026, after the closing review, the owner narrowed it to about half, 42% to 55%; the review then added the assumption and the chance range.)*
- **Logged investing fell from May 2026:** about 35% of money logged went to investing before May 2026, about 4% since. Logged investing fell by about as much as spending rose, so spending plus logged investing was about flat. The data cannot say whether money moved from investing to spending or investing moved outside the app, and better logging (above) is part of the rise either way. *(updated 26 Nov 2026: new note.)*
- **Budgets are in the wrong places:** against the budgets in force in Oct 2026, the 10 budgeted categories (Other, S$25, has no spending in the window once the 26 Nov backup moved its entries; it stays in as the catch-all) had S$1,480 a month of budgets against S$1,442 spent a month since May. Food ran S$128 over its S$300, Subscriptions S$83 over its S$150 and Grooming S$4 over its S$30, while Shopping left S$121 unused. Subscriptions was raised to S$500 on 14 Nov 2026, after the window. Investment, Bills & Utilities, Education and Entertainment are left out of budget totals: Investment is saving, Bills & Utilities and Education have no spending, and Entertainment has had none since May 2026. *(updated 26 Nov 2026: was "S$1,940 of budgets; Subscriptions has S$500 for about S$233 of use", which judged the window against a budget set after it.)*
- **Forecast:** the 3-month average had the lowest typical error when tested on 8 past months (±S$290, 20%), so November 2026 = **S$1,778 ± S$290**. On the 25 full days to 25 Nov, November is pacing at about S$1,570, inside that range. *(updated 26 Nov 2026: pace uses full days only.)*
  - The win is narrow: it beat each rival in only 5 of 8 months, and one month (August, under by S$911) dominates the error.
  - Treat ±S$290 as a typical-error band, not a guarantee: the forecast stayed inside it in 5 of 8 tests, and ran low in 6 of 8 (S$156 too low on average), because a 3-month average lags a rising trend. No method is clearly better on 8 tests (sign test p = 0.73). *(updated 26 Nov 2026: bias and tie added.)*
  - No December forecast yet: November has not closed. Scoring it as test 9 means moving the window's end in `scripts/config.py` and `sql/00_scope.sql` (and the month counts `scripts/test_reconcile.py` checks), then rerunning `refresh.py`; every finding then moves to 15 months. *(updated 26 Nov 2026: new note; 27 Nov: how.)*
- **Next step:** set Food to S$420 and Subscriptions to S$250, so the category budgets match how money is actually spent (about S$1,700 in total). Re-score the forecast when the window moves. *(updated 26 Nov 2026: was "move budget from Subscriptions to Food".)*

## What the review changed
- Grab was first reported as food delivery (S$84 a month). It's mostly rides (S$137 a month under Transportation; S$156 for all ride-hailing since 26 Nov 2026). A query bug labelled each item with its alphabetically-first category; `05b` is fixed.
- "Gaming is the problem" became "Gaming is already falling; Food is the one rising".
- "The total budget never binds" was false (August 2026 was S$2,017), so it's dropped.
- The forecast's win over the other methods is now stated as narrow.
- The logging caveat is now quantified.

## What changed on 26 Nov 2026
- New backup: 10 more November entries, and 5 in-window entries moved from Other to other categories. The headline (+S$430 a month, +42%) is unchanged; food since May is S$428 and over S$300 in 6 of 6 months.
- Owner decisions: budgets judged against those in force in Oct 2026; one definition each for ride-hailing and fast food; investing as a share only; the report's wording (+42%, "carries"); a softer logging line; a Saturday p-value that allows for picking the costliest day; no Saturday allowance.

## What changed on 27 Nov 2026
- Owner decision: the logging share is now "about half" (42% to 55% of the rise, S$181 to S$237 a month), from what the extra logged days held, in place of the two simple splits (39% and 71%). New query `sql/09_logging_estimate.sql`, checked against `reference_answers.py` in `test_reconcile.py`.
- Wording: "dearest" became "costliest".
- Page 7 shows change 1 on both new budgets (food S$420 and subscriptions S$250), as the memo and the monthly check already judged it: 4 of the last 6 months were over either.
