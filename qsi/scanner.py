"""Full-universe forensic scan.

Runs every NSE stock through the same engine as the single-company report and writes a
compact table (data/scan_results.json) used by the Screener tab.

- On GitHub Actions (free): .github/workflows/nightly-scan.yml runs `python scan.py` nightly.
- On your PC: run `python scan.py` or press "Run scan" in Settings (local mode).
Resumable: already-scanned symbols from the same day are skipped.
"""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from . import adjusted, data, forensic, universe
from .config import SCAN_JSON

state = {"running": False, "done": 0, "total": 0, "errors": 0, "started": None, "current": ""}
_lock = threading.Lock()


def summarize(company):
    f = forensic.analyse(company)
    br = adjusted.bridge(company)
    p = company["profile"]
    last = f["years"][-1] if f["years"] else {}
    m = f["models"]
    b_last = br["rows"][-1] if br["rows"] else {}

    def r(v, n=2):
        return round(v, n) if isinstance(v, (int, float)) else None

    return {
        "symbol": company["symbol"], "name": p.get("name"), "sector": p.get("sector"), "industry": p.get("industry"),
        "fin": bool(p.get("is_financial")),
        "price": r(p.get("price")), "mcap_cr": r((p.get("market_cap") or 0) / 1e7, 0) if p.get("market_cap") else None,
        "pe": r(p.get("trailing_pe"), 1), "adj_pe": r(br["valuation"].get("adjusted_pe"), 1),
        "risk": f["risk"]["score"], "grade": f["risk"]["grade"], "coverage": f["risk"]["data_coverage"],
        "m": m["beneish"].get("score") if m["beneish"].get("available") else None,
        "m_conf": m["beneish"].get("confidence"),
        "f": m["piotroski"].get("score") if m["piotroski"].get("available") else None,
        "z": m["altman"].get("score") if m["altman"].get("available") else None,
        "c": m["montier"].get("score") if m["montier"].get("available") else None,
        "high": sum(1 for x in f["flags"] if x["level"] == "high"),
        "medium": sum(1 for x in f["flags"] if x["level"] == "medium"),
        "flags": [x["id"] for x in f["flags"] if x["level"] in ("high", "medium")],
        "rev_g": r(last.get("rev_growth"), 1), "pat_g": r(last.get("pat_growth"), 1),
        "roce": r(last.get("roce"), 1), "roe": r(last.get("roe"), 1), "cfo_pat": r(last.get("cfo_pat")),
        "de": r(last.get("debt_equity")), "adj_gap": r(b_last.get("gap_pct"), 1),
        "period": f["latest_period"],
    }


def _load_existing():
    if SCAN_JSON.exists():
        try:
            return json.loads(SCAN_JSON.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"rows": [], "generated_at": None}


def _save(rows, meta):
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(), "count": len(rows), **meta, "rows": rows}
    tmp = SCAN_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    tmp.replace(SCAN_JSON)


def run(limit=None, workers=3, pause=0.6, resume=True, symbols=None, log=print):
    rows_all = universe.load()
    syms = symbols or [r["symbol"] for r in rows_all if r.get("series", "EQ") in ("EQ", "BE", "SM", "ST", "BZ", "")]
    if limit:
        syms = syms[:limit]
    existing = _load_existing()
    today = datetime.now(timezone.utc).date().isoformat()
    keep = {}
    if resume and (existing.get("generated_at") or "")[:10] == today:
        keep = {r["symbol"]: r for r in existing.get("rows", [])}
    todo = [s for s in syms if s not in keep]
    with _lock:
        state.update(running=True, done=len(keep), total=len(syms), errors=0, started=time.time(), current="")
    results = dict(keep)
    errors = []

    def work(sym):
        time.sleep(pause)
        co = data.fetch_company(universe.yahoo_symbol(sym))
        return summarize(co)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(work, s): s for s in todo}
        for i, fut in enumerate(as_completed(futs), 1):
            s = futs[fut]
            try:
                results[s] = fut.result()
            except Exception as e:
                errors.append(s)
                state["errors"] += 1
                import traceback
                tb = traceback.extract_tb(e.__traceback__)
                where = f"{tb[-1].filename.rsplit('/', 1)[-1]}:{tb[-1].lineno}" if tb else "?"
                log(f"  ! {s}: {str(e)[:100]} @ {where}")
            state["done"] += 1
            state["current"] = s
            if i % 50 == 0:
                _save(list(results.values()), {"errors": len(errors)})
                log(f"  {state['done']}/{state['total']} scanned ({len(errors)} errors)")
    _save(list(results.values()), {"errors": len(errors), "failed": errors[:500]})
    state["running"] = False
    log(f"Scan complete: {len(results)} companies, {len(errors)} errors -> {SCAN_JSON}")
    return len(results)


def start_background(**kw):
    if state["running"]:
        return False
    threading.Thread(target=lambda: run(log=lambda *_: None, **kw), daemon=True).start()
    return True
