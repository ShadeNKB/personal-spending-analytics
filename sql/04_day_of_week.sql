-- Q4. Which days cost the most? Average spend per calendar weekday (days with no spending count as 0).
WITH per_day AS (
  SELECT d.day, d.dow, d.dow_name, COALESCE(SUM(v.net_spend), 0) AS spend
  FROM dim_date d LEFT JOIN v_full v USING (day)
  WHERE d.full_month = 1
  GROUP BY d.day
)
SELECT dow_name,
       COUNT(*)              AS days,
       ROUND(AVG(spend), 2)  AS avg_spend,
       ROUND(100.0 * SUM(spend) / (SELECT SUM(spend) FROM per_day), 1) AS pct_of_spend
FROM per_day GROUP BY dow ORDER BY dow;
