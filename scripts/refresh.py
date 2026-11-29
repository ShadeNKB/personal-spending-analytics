"""One command for the whole pipeline and the monthly check (Q50).

    python scripts/refresh.py                     build from the pinned backup, regenerate pbi/, print the check
    python scripts/refresh.py --backup FILE.json  the data, answers and monthly check from a newer backup; the report
                                                   is not rebuilt (it stays on the pinned backup and window)
    python scripts/refresh.py --no-pbip           everything except regenerating the Power BI project
    python scripts/refresh.py --check [YYYY-MM]   only the monthly check, on the database as it is

Steps: build_db -> forecast -> reference_answers -> test_reconcile -> build_pbip -> monthly_check.
It stops at the first step that fails. After build_pbip, open pbi/ in Power BI Desktop and press Refresh.
After a --backup run the model CSVs hold the newer data: run refresh.py without --backup before refreshing the report.
"""

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def step(script, *args):
    print(f"\n== {script} {' '.join(args)}".rstrip(), flush=True)
    done = subprocess.run([sys.executable, str(HERE / script), *args], cwd=HERE.parent)
    if done.returncode:
        sys.exit(f"{script} failed (exit code {done.returncode}); stopped.")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--backup", help="a SpendTrack JSON backup to build from instead of the pinned one (scripts/config.py)")
    ap.add_argument("--no-pbip", action="store_true", help="do not regenerate pbi/")
    ap.add_argument("--check", nargs="?", const="", metavar="YYYY-MM", help="only print the monthly check (default: latest full month)")
    a = ap.parse_args()
    if a.check is not None:
        step("monthly_check.py", *([a.check] if a.check else []))
        return
    step("build_db.py", *([str(Path(a.backup).resolve())] if a.backup else []))
    step("forecast.py")
    step("reference_answers.py")
    step("test_reconcile.py")
    if a.backup:
        print("\n== build_pbip.py skipped: the report stays on the pinned backup (page 6 compares the pinned forecast month "
              "with its pace so far). Run refresh.py without --backup before refreshing the report in Desktop.")
    elif not a.no_pbip:
        step("build_pbip.py")
    step("monthly_check.py")
    # Power BI writes its data cache (every entry, item text included) beside the model when the project is saved
    # from Desktop. git ignores it; say so loudly all the same.
    caches = sorted((HERE.parent / "pbi").rglob("cache.abf"))
    if caches:
        print(f"\nWARNING: Power BI's data cache is in the project folder ({caches[0].relative_to(HERE.parent)}). It holds "
              "the model's data, item text included: delete it, and close Desktop "
              "without saving.")


if __name__ == "__main__":
    main()
