-- Q2. Where does the money go? Each category's share of spend and its monthly average vs its budget.
-- The budget is the one in force at the end of the window (dim_category.budget_in_force), shown only for the
-- categories counted in budget totals (in_budget_total = 1). The rest (saving, placeholders, no spending) show none.
-- Months = the full months of the window, counted from dim_date, not typed in.
WITH n AS (
  SELECT COUNT(DISTINCT month) AS months FROM dim_date WHERE full_month = 1
),
c AS (
  SELECT category, COUNT(*) AS entries, SUM(net_spend) AS total
  FROM v_full GROUP BY category
)
SELECT c.category,
       c.entries,
       ROUND(c.total, 2)                                            AS total,
       ROUND(100.0 * c.total / (SELECT SUM(total) FROM c), 1)       AS pct_of_spend,
       ROUND(c.total / n.months, 2)                                 AS avg_per_month,
       k.budget_in_force                                            AS budget,
       ROUND(c.total / n.months / NULLIF(k.budget_in_force, 0) * 100) AS pct_of_budget
FROM c CROSS JOIN n
LEFT JOIN dim_category k ON k.category = c.category AND k.in_budget_total = 1
ORDER BY c.total DESC;
