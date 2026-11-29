-- Q9. How much of the rise is more days logged? (owner decision, 27 Nov 2026: about half, given as a range)
-- Before = the patchy-logging months (Sep 2025 to Apr 2026), after = the same-day-logging months (May to Oct 2026),
-- full months only, a month in each period, as in 08. The extra days with an entry were small-buy days, so:
--   low end  = extra days with an entry a month x what a logged day held in buys under S$45 BEFORE May 2026
--   high end = the same days at the AFTER rate, plus the extra buys of S$45 or more a month at the after average
--              (in case those were missed before too)
-- Both ends assume the extra days with an entry were days missed before May 2026, not new shopping days, and they are
-- two ways of counting, not a chance range (reference_answers.py adds a months-resampled range for the low end).
-- A simple split (spend = days with an entry x spend per logged day) gives up to 71%: it treats the missed days as
-- average days, big buys included. S$45 is BIG_PURCHASE in scripts/config.py (scripts/test_reconcile.py checks it).
WITH per AS (
  SELECT logging_period, COUNT(DISTINCT month) AS months FROM dim_date WHERE full_month = 1 GROUP BY logging_period
),
days AS (   -- days with any entry, as on page 4 (spending, investing or income)
  SELECT d.logging_period, COUNT(DISTINCT f.day) AS logged_days
  FROM fact_entries f JOIN dim_date d USING (day) WHERE d.full_month = 1 GROUP BY d.logging_period
),
buys AS (
  SELECT d.logging_period,
         SUM(f.amount) AS spend,
         SUM(CASE WHEN f.amount < 45 THEN f.amount ELSE 0 END) AS small_spend,
         SUM(CASE WHEN f.amount >= 45 THEN f.amount ELSE 0 END) AS big_spend,
         SUM(CASE WHEN f.amount >= 45 THEN 1 ELSE 0 END) AS big_buys
  FROM fact_entries f JOIN dim_date d USING (day)
  WHERE f.flow = 'spend' AND d.full_month = 1 GROUP BY d.logging_period
),
m AS (      -- a month in each period
  SELECT p.logging_period,
         1.0 * k.logged_days / p.months AS days,
         b.spend / p.months AS spend,
         b.small_spend / k.logged_days AS small_per_day,
         1.0 * b.big_buys / p.months AS big_buys,
         b.big_spend / b.big_buys AS avg_big
  FROM per p JOIN days k USING (logging_period) JOIN buys b USING (logging_period)
),
x AS (
  SELECT b.days AS days_before, a.days AS days_after, b.small_per_day AS small_before, a.small_per_day AS small_after,
         a.big_buys - b.big_buys AS extra_big, a.avg_big AS avg_big_after, a.spend - b.spend AS rise,
         (a.days - b.days) * b.small_per_day AS low,
         (a.days - b.days) * a.small_per_day + (a.big_buys - b.big_buys) * a.avg_big AS high
  FROM m b JOIN m a ON b.logging_period = 'Patchy logging' AND a.logging_period = 'Same-day logging'
)
SELECT ROUND(days_before, 2) AS logged_days_before, ROUND(days_after, 2) AS logged_days_after,
       ROUND(days_after - days_before, 2) AS extra_logged_days,
       ROUND(small_before, 2) AS small_per_logged_day_before, ROUND(small_after, 2) AS small_per_logged_day_after,
       ROUND(extra_big, 2) AS extra_big_buys, ROUND(avg_big_after, 2) AS avg_big_buy_after,
       ROUND(rise, 2) AS rise, ROUND(low, 2) AS low, ROUND(high, 2) AS high,
       ROUND(100 * low / rise, 1) AS low_pct, ROUND(100 * high / rise, 1) AS high_pct
FROM x;
