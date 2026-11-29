-- Q7. Is spending many small buys or a few big ones? Share of spend from the biggest 10% of entries.
WITH r AS (
  SELECT net_spend, NTILE(10) OVER (ORDER BY net_spend DESC) AS decile FROM v_full
)
SELECT decile, COUNT(*) AS entries, ROUND(MIN(net_spend), 2) AS from_amt, ROUND(MAX(net_spend), 2) AS to_amt,
       ROUND(100.0 * SUM(net_spend) / (SELECT SUM(net_spend) FROM r), 1) AS pct_of_spend
FROM r GROUP BY decile ORDER BY decile;
