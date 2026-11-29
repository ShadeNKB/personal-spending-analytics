-- Q5b. The repeat purchases behind the money (up to ten), costliest per month first, under their generic labels.
-- Grouped by the same key as 05 (scripts/reference_answers.py HABIT_KEY) and by category, so a ride-hailing app's
-- rides (Transportation) and its food deliveries (Food & Dining) stay apart. Rows show labels, never item names.
-- Per month = total over the window's full months, counted from dim_date.
WITH n AS (
  SELECT COUNT(DISTINCT month) AS months FROM dim_date WHERE full_month = 1
),
units AS (
  SELECT CASE WHEN is_ride_hailing = 1 THEN 'Ride-hailing'
              WHEN is_fast_food = 1 THEN 'Fast food'
              WHEN display_label = category || ' item' THEN 'item:' || LOWER(TRIM(item))
              ELSE display_label END AS habit_key,
         display_label, category, month, net_spend
  FROM v_full
)
SELECT MIN(u.display_label) AS label, u.category,
       COUNT(DISTINCT u.month) AS months_seen, COUNT(*) AS times,
       ROUND(SUM(u.net_spend), 2) AS total, ROUND(SUM(u.net_spend) / MIN(n.months), 2) AS per_month
FROM units u CROSS JOIN n
GROUP BY u.habit_key, u.category
HAVING COUNT(DISTINCT u.month) >= 6
ORDER BY total DESC LIMIT 10;
