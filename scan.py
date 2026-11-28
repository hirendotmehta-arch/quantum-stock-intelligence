"""Command-line full-universe scan.

  python scan.py                  # scan every NSE stock (≈1–2 hours, resumable)
  python scan.py --limit 100      # quick test on the first 100
  python scan.py --refresh-universe --workers 4
"""
import argparse

from qsi import scanner, universe

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--pause", type=float, default=0.6, help="seconds between requests per worker")
    ap.add_argument("--no-resume", action="store_true")
    ap.add_argument("--refresh-universe", action="store_true")
    a = ap.parse_args()
    if a.refresh_universe:
        n = universe.refresh_from_nse()
        print(f"Universe refreshed: {n} symbols" if n else "Universe refresh failed; using existing list")
    print(f"Universe: {universe.size()}")
    scanner.run(limit=a.limit, workers=a.workers, pause=a.pause, resume=not a.no_resume)
