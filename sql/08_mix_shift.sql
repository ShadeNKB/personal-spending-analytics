-- Q8. Did everything rise, or did the mix shift? Monthly average per category, patchy-logging months (Sep 2025 to Apr 2026)
-- against same-day-logging months (May to Oct 2026). Periods and month counts come from dim_date, not typed in.
WITH per AS (
  SELECT logging_period, COUNT(DISTINCT month) AS months FROM dim_date WHERE full_month = 1 GROUP BY logging_period
),
s AS (
  SELECT v.category, d.logging_period, SUM(v.net_spend) AS spend
  FROM v_full v JOIN (SELECT DISTINCT month, logging_period FROM dim_date WHERE full_month = 1) d USING (month)
  GROUP BY v.category, d.logging_period
),
p AS (
  SELECT s.category,
         SUM(CASE WHEN s.logging_period = 'Patchy logging'   THEN s.spend / per.months ELSE 0 END) AS sep_apr,
         SUM(CASE WHEN s.logging_period = 'Same-day logging' THEN s.spend / per.months ELSE 0 END) AS may_oct
  FROM s JOIN per USING (logging_period) GROUP BY s.category
)
SELECT category, ROUND(sep_apr) AS per_month_sep_apr, ROUND(may_oct) AS per_month_may_oct,
       ROUND(may_oct - sep_apr) AS change
FROM p ORDER BY change DESC;
