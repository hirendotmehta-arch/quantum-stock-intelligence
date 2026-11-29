"""Refresh data/universe.csv from NSE and log additions / removals.

Used by .github/workflows/refresh-universe.yml; also safe to run on your PC:
    python scripts/refresh_universe.py
"""
import csv
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from qsi import universe  # noqa: E402
from qsi.config import DATA_DIR, UNIVERSE_CSV  # noqa: E402

LOG = DATA_DIR / "universe_changes.log"
SUMMARY = "/tmp/universe_summary.txt"


def read(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return {r["symbol"]: r.get("name", "") for r in csv.DictReader(f) if r.get("symbol")}


def main():
    old = read(UNIVERSE_CSV)
    n = universe.refresh_from_nse()
    if not n:
        print("NSE list could not be downloaded; keeping the existing list.")
        open(SUMMARY, "w").write("download failed")
        return 1
    new = read(UNIVERSE_CSV)
    added = sorted(set(new) - set(old)) if old else []
    removed = sorted(set(old) - set(new)) if old else []
    ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    summary = f"{len(new)} symbols, +{len(added)} added, -{len(removed)} removed"
    if added:
        summary += " | added: " + ", ".join(added[:15]) + (" …" if len(added) > 15 else "")
    if removed:
        summary += " | removed: " + ", ".join(removed[:15]) + (" …" if len(removed) > 15 else "")
    print(summary)
    open(SUMMARY, "w").write(summary)
    if added or removed or not LOG.exists():
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"\n== {ist:%Y-%m-%d %H:%M} IST · {len(new)} symbols ==\n")
            for s in added:
                f.write(f"+ {s}  {new[s]}\n")
            for s in removed:
                f.write(f"- {s}  {old[s]}\n")
            if not old:
                f.write("Initial list created.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
