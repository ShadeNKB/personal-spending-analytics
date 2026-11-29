-- Q3. Is spending rising? Month totals, change on the month before, and a 3-month rolling average.
WITH m AS (
  SELECT month, SUM(net_spend) AS spend, COUNT(*) AS entries, COUNT(DISTINCT day) AS logged_days
  FROM v_full GROUP BY month
)
SELECT month,
       ROUND(spend, 2)                                                             AS spend,
       ROUND(spend - LAG(spend) OVER (ORDER BY month), 2)                          AS change,
       ROUND(100.0 * (spend / LAG(spend) OVER (ORDER BY month) - 1), 1)            AS change_pct,
       ROUND(AVG(spend) OVER (ORDER BY month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) AS rolling_3m,
       entries,
       logged_days  -- a data-quality signal: early months have fewer days with any entry
FROM m ORDER BY month;
