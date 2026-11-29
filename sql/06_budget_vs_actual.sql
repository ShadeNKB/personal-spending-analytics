-- Q6. Do the budgets hold? Each category counted in budget totals (dim_category.in_budget_total = 1) is judged every
-- month against the budget in force at the end of the window (budget_in_force): months over in the whole window,
-- and months over in the same-day-logging months, the completely logged ones.
WITH cm AS (
  SELECT d.month, d.logging_period, k.category, k.budget_in_force AS budget,
         COALESCE((SELECT SUM(net_spend) FROM v_full v WHERE v.month = d.month AND v.category = k.category), 0) AS spend
  FROM (SELECT DISTINCT month, logging_period FROM dim_date WHERE full_month = 1) d
  CROSS JOIN dim_category k
  WHERE k.in_budget_total = 1
)
SELECT category, budget,
       ROUND(AVG(spend), 2)                                        AS avg_spend,
       SUM(spend > budget)                                         AS months_over,
       SUM(spend > budget AND logging_period = 'Same-day logging') AS months_over_recent,
       ROUND(MAX(spend), 2)                                        AS worst_month
FROM cm GROUP BY category, budget ORDER BY months_over DESC, avg_spend DESC;
