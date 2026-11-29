-- Q5. Habits or one-offs? A repeat purchase (habit) is bought in 6 or more of the window's full months.
-- Repeat purchases are grouped as in scripts/reference_answers.py (HABIT_KEY): the ride-hailing and fast-food flags
-- first, then the generic display label, and an item with only the fallback label "<category> item" on its own.
-- Each unit is also split by category, as in reference_answers.py.
WITH items AS (
  SELECT CASE WHEN is_ride_hailing = 1 THEN 'Ride-hailing'
              WHEN is_fast_food = 1 THEN 'Fast food'
              WHEN display_label = category || ' item' THEN 'item:' || LOWER(TRIM(item))
              ELSE display_label END                                 AS habit_key,
         category,
         COUNT(DISTINCT month) AS months_seen, COUNT(*) AS times, SUM(net_spend) AS total
  FROM v_full GROUP BY habit_key, category
)
SELECT CASE WHEN months_seen >= 6 THEN 'habit (6+ months)'
            WHEN times >= 2       THEN 'repeat (2+ buys)'
            ELSE 'one-off' END                                       AS pattern,
       COUNT(*)                                                      AS items,
       ROUND(SUM(total), 2)                                          AS total,
       ROUND(100.0 * SUM(total) / (SELECT SUM(total) FROM items), 1) AS pct_of_spend
FROM items GROUP BY pattern ORDER BY total DESC;
