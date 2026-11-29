# Data quality: backups of 18 and 26 Nov 2026

The table is the full audit of the 18 Nov 2026 backup; what the 26 Nov 2026 backup changed is listed at the end.

| Check | Result |
|---|---|
| Rows in the file / live after deletions | 780 / 780 (7 deleted IDs recorded, none among the rows) |
| Date range | 2025-08-11 to 2026-11-18 |
| Kinds | 780 expenses; 0 refunds; 0 income entries |
| Spend vs saving | 764 spend, 16 saving (Investment category) |
| Calendar day | 37 rows carry the app's `day` field; the rest are derived from the stored instant in Singapore time (390 are the app's 12:00 SGT instant `T04:00:00Z`, the others plain dates) |
| Amounts ≤ 0 / blank item names | 0 / 0 |
| Exact duplicates (day, item, amount) | 1 pair: two identical in-game charges in Oct 2026. Kept: confirmed by the owner as two separate charges (18 Nov) |
| Notes | 326 entries have a note; note text is never loaded, only `has_note` |
| Distinct item names | 438 (case-insensitive) |
| Budgets | 14 categories; "Bills & Utilities" has a placeholder budget of 1 (S$50 until 14 Nov 2026) and no spending, so it is left out of budget checks |

## Limits a reader must know
- **Logging coverage grew:** days with any entry rose from about 21 a month (Sep to Nov 2025) to about 28 (Aug to Oct 2026); about 21 a month before May 2026 and 27 since. About half of the rise in spending may be more complete logging: 42% to 55%, or S$181 to S$237 a month, if the extra days were missed before (they were small-buy days; the upper end also counts the 0.5 extra big buys a month). See `sql/09` and `docs/FINDINGS.md`. The months since May 2026, when 95% of entries were logged the same day, are the most reliable.
- One person, 14 full months: a small sample. Forecast errors are stated with each number.
- Item names are free text, so habit counts are a lower bound where one thing was typed several ways. Ride-hailing and fast food are matched from one local list of brands and spellings, so those two do not depend on one spelling.
- The report covers money logged in SpendTrack only: no bills and no income are logged.

## Backup of 26 Nov 2026 (the source of truth since 26 Nov 2026)
- Exported at 08:51 Singapore time on 26 Nov 2026, so 25 full days of November are complete; the November pace and "data to 25 Nov 2026" use those days only. The build pins this file by name and SHA-256 (`scripts/config.py`) and stops if it is missing or changed.
- Against the 18 Nov backup: 790 entries (10 more, all in November), and 5 entries inside the window moved from Other to Shopping, Subscriptions, Food & Dining (2) and Travel. The headline (+S$430 a month, +42%) is unchanged.
- **Budget history:** every budget in force on 31 Oct 2026 equals the 3 Oct 2026 pull (`data/budgets.csv`, data to 2 Oct 2026). Two changed after the window, on 14 Nov 2026: Subscriptions S$150 to S$500, and Bills & Utilities S$50 to S$1 (a placeholder). Budgets before the Jun to Aug 2026 updates are unknown, so every month is judged against the budgets in force on 31 Oct 2026.
- Left out of budget totals: Investment, because it is saving; Bills & Utilities (no entries at all) and Education (no spending in the 14 months), because they have no spending; and Entertainment, because it has had none since May 2026.
- Subscriptions has no entries before April 2026. Logged investing fell sharply from May 2026 (35.5% of money logged before May 2026, 4.4% since); the data cannot say why.
