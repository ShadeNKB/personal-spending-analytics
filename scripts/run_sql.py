"""Run every sql/*.sql against the database (data/spendtrack.db by default) in order and print each result."""
import sqlite3
import sys
from pathlib import Path

import config  # noqa: E402  (scripts/ is on sys.path when this file runs as a script)

ROOT = config.ROOT
if not config.DB_PATH.is_file():
    sys.exit(f"{config.DB_PATH} is missing: run scripts/build_db.py first.")
con = sqlite3.connect(config.DB_PATH)
for f in sorted((ROOT / "sql").glob("*.sql")):
    sql = f.read_text(encoding="utf-8")
    title = next((l[3:] for l in sql.splitlines() if l.startswith("-- ")), f.name)
    cur = None
    for stmt in [s for s in sql.split(";") if s.strip() and not all(l.startswith("--") or not l.strip() for l in s.splitlines())]:
        cur = con.execute(stmt)
    if cur is None or cur.description is None:
        continue
    cols = [d[0] for d in cur.description]
    rows = [[("" if v is None else str(v)) for v in r] for r in cur.fetchall()]
    w = [max(len(c), *(len(r[i]) for r in rows)) if rows else len(c) for i, c in enumerate(cols)]
    print(f"\n## {f.stem}: {title}")
    print("  ".join(c.ljust(w[i]) for i, c in enumerate(cols)))
    for r in rows:
        print("  ".join(v.ljust(w[i]) for i, v in enumerate(r)))
