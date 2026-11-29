-- Scope used by every query: the 14 full months from Sep 2025 to Oct 2026.
-- These two months match WINDOW_START and WINDOW_END in scripts/config.py (scripts/test_reconcile.py checks it).
-- Aug 2025 (logging started on the 11th) and Nov 2026 (the export month) are part months.
-- "Spend" = consumption only. Money moved into investments is saving and is reported apart (01).
DROP VIEW IF EXISTS v_full;
CREATE VIEW v_full AS
SELECT * FROM v_spend WHERE month BETWEEN '2025-09' AND '2026-10';
