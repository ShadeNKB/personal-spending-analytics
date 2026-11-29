-- Q1. How much do I spend in a typical month, and how much do I put away?
WITH m AS (
  SELECT d.month,
         SUM(CASE WHEN f.flow = 'spend'  THEN f.amount ELSE 0 END) AS spend,
         SUM(CASE WHEN f.flow = 'saving' THEN f.amount ELSE 0 END) AS saved
  FROM dim_date d LEFT JOIN fact_entries f USING (day)
  WHERE d.full_month = 1
  GROUP BY d.month
)
SELECT COUNT(*)                         AS months,
       ROUND(SUM(spend), 2)             AS total_spend,
       ROUND(AVG(spend), 2)             AS avg_monthly_spend,
       ROUND(MIN(spend), 2)             AS lowest_month,
       ROUND(MAX(spend), 2)             AS highest_month,
       ROUND(SUM(saved), 2)             AS total_invested,
       ROUND(AVG(saved), 2)             AS avg_monthly_invested
FROM m;
