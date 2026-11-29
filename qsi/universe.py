"""Stock universe: every NSE-listed equity (main board + SME).

The full list comes from NSE's official master file (EQUITY_L.csv / SME_EQUITY_L.csv).
It is refreshed automatically once a week on the server and by the nightly GitHub
Action. A small seed list ships with the app so search still works offline on first run.
"""
import csv
import os
import io
import threading
import time

import requests

from .config import UNIVERSE_CSV, USER_AGENT

NSE_MAIN = ["https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv",
            "https://archives.nseindia.com/content/equities/EQUITY_L.csv"]
NSE_SME = ["https://nsearchives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv",
           "https://archives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv"]
# Last-resort copy: the universe.csv committed to the GitHub repo by the nightly Action.
GITHUB_COPY = os.environ.get("UNIVERSE_URL", "https://raw.githubusercontent.com/hirendotmehta-arch/"
                             "quantum-stock-intelligence/main/data/universe.csv")
YAHOO_SEARCH = "https://query2.finance.yahoo.com/v1/finance/search"

SEED = [
    ("RELIANCE", "Reliance Industries Ltd"), ("TCS", "Tata Consultancy Services Ltd"),
    ("HDFCBANK", "HDFC Bank Ltd"), ("ICICIBANK", "ICICI Bank Ltd"), ("INFY", "Infosys Ltd"),
    ("BHARTIARTL", "Bharti Airtel Ltd"), ("SBIN", "State Bank of India"),
    ("ITC", "ITC Ltd"), ("HINDUNILVR", "Hindustan Unilever Ltd"), ("LT", "Larsen & Toubro Ltd"),
    ("KOTAKBANK", "Kotak Mahindra Bank Ltd"), ("AXISBANK", "Axis Bank Ltd"),
    ("BAJFINANCE", "Bajaj Finance Ltd"), ("ASIANPAINT", "Asian Paints Ltd"),
    ("MARUTI", "Maruti Suzuki India Ltd"), ("SUNPHARMA", "Sun Pharmaceutical Industries Ltd"),
    ("TITAN", "Titan Company Ltd"), ("ULTRACEMCO", "UltraTech Cement Ltd"),
    ("NESTLEIND", "Nestle India Ltd"), ("WIPRO", "Wipro Ltd"), ("HCLTECH", "HCL Technologies Ltd"),
    ("TECHM", "Tech Mahindra Ltd"), ("POWERGRID", "Power Grid Corporation of India Ltd"),
    ("NTPC", "NTPC Ltd"), ("ONGC", "Oil & Natural Gas Corporation Ltd"),
    ("TATAMOTORS", "Tata Motors Ltd"), ("TATASTEEL", "Tata Steel Ltd"), ("JSWSTEEL", "JSW Steel Ltd"),
    ("ADANIENT", "Adani Enterprises Ltd"), ("ADANIPORTS", "Adani Ports and SEZ Ltd"),
    ("COALINDIA", "Coal India Ltd"), ("M&M", "Mahindra & Mahindra Ltd"),
    ("BAJAJ-AUTO", "Bajaj Auto Ltd"), ("HEROMOTOCO", "Hero MotoCorp Ltd"), ("EICHERMOT", "Eicher Motors Ltd"),
    ("DRREDDY", "Dr. Reddy's Laboratories Ltd"), ("CIPLA", "Cipla Ltd"), ("DIVISLAB", "Divi's Laboratories Ltd"),
    ("BRITANNIA", "Britannia Industries Ltd"), ("DABUR", "Dabur India Ltd"), ("MARICO", "Marico Ltd"),
    ("PIDILITIND", "Pidilite Industries Ltd"), ("DMART", "Avenue Supermarts Ltd"),
    ("GRASIM", "Grasim Industries Ltd"), ("HINDALCO", "Hindalco Industries Ltd"),
    ("VEDL", "Vedanta Ltd"), ("BPCL", "Bharat Petroleum Corporation Ltd"), ("IOC", "Indian Oil Corporation Ltd"),
    ("GAIL", "GAIL (India) Ltd"), ("DEEPAKNTR", "Deepak Nitrite Ltd"), ("SRF", "SRF Ltd"),
    ("AARTIIND", "Aarti Industries Ltd"), ("PIIND", "PI Industries Ltd"), ("UPL", "UPL Ltd"),
    ("TATACHEM", "Tata Chemicals Ltd"), ("NAVINFLUOR", "Navin Fluorine International Ltd"),
    ("ATUL", "Atul Ltd"), ("BALAMINES", "Balaji Amines Ltd"), ("GNFC", "Gujarat Narmada Valley Fert. & Chem. Ltd"),
    ("GSFC", "Gujarat State Fertilizers & Chemicals Ltd"), ("ALKYLAMINE", "Alkyl Amines Chemicals Ltd"),
    ("JUBLINGREA", "Jubilant Ingrevia Ltd"), ("HONAUT", "Honeywell Automation India Ltd"),
    ("HONASA", "Honasa Consumer Ltd"), ("ZOMATO", "Zomato Ltd"), ("PAYTM", "One 97 Communications Ltd"),
    ("NYKAA", "FSN E-Commerce Ventures Ltd"), ("IRCTC", "Indian Railway Catering & Tourism Corp Ltd"),
    ("HAL", "Hindustan Aeronautics Ltd"), ("BEL", "Bharat Electronics Ltd"), ("BHEL", "Bharat Heavy Electricals Ltd"),
    ("DLF", "DLF Ltd"), ("GODREJCP", "Godrej Consumer Products Ltd"), ("HAVELLS", "Havells India Ltd"),
    ("POLYCAB", "Polycab India Ltd"), ("TRENT", "Trent Ltd"), ("VBL", "Varun Beverages Ltd"),
    ("SIEMENS", "Siemens Ltd"), ("ABB", "ABB India Ltd"), ("CUMMINSIND", "Cummins India Ltd"),
    ("LUPIN", "Lupin Ltd"), ("AUROPHARMA", "Aurobindo Pharma Ltd"), ("APOLLOHOSP", "Apollo Hospitals Enterprise Ltd"),
    ("INDIGO", "InterGlobe Aviation Ltd"), ("PERSISTENT", "Persistent Systems Ltd"), ("LTIM", "LTIMindtree Ltd"),
    ("COFORGE", "Coforge Ltd"), ("MPHASIS", "Mphasis Ltd"), ("YESBANK", "Yes Bank Ltd"),
    ("IDEA", "Vodafone Idea Ltd"), ("SUZLON", "Suzlon Energy Ltd"), ("IREDA", "Indian Renewable Energy Dev. Agency Ltd"),
]

_lock = threading.Lock()
_rows = None  # list of dicts: symbol, name, isin, series, board


def _parse_nse_csv(text, board):
    out = []
    reader = csv.DictReader(io.StringIO(text))
    for r in reader:
        r = {str(k).strip().upper(): (v or "").strip() for k, v in r.items() if k}
        sym = r.get("SYMBOL")
        if not sym:
            continue
        out.append({"symbol": sym, "name": r.get("NAME OF COMPANY", sym),
                    "isin": r.get("ISIN NUMBER", ""), "series": r.get("SERIES", ""), "board": board})
    return out


def _get_csv(s, urls, timeout):
    for url in urls:
        try:
            r = s.get(url, timeout=timeout)
            r.raise_for_status()
            if "SYMBOL" in r.text[:200].upper():
                return r.text
        except Exception:
            continue
    return None


def refresh_from_nse(timeout=20):
    """Download the official NSE master lists (with mirrors), falling back to the copy kept
    in the GitHub repo. Returns number of symbols saved (0 = nothing usable found)."""
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept": "text/csv,*/*", "Referer": "https://www.nseindia.com/"})
    try:
        s.get("https://www.nseindia.com/", timeout=10)  # cookies help with NSE's bot filter
    except Exception:
        pass
    rows = []
    main = _get_csv(s, NSE_MAIN, timeout)
    if main:
        rows.extend(_parse_nse_csv(main, "MAIN"))
        sme = _get_csv(s, NSE_SME, timeout)
        if sme:
            rows.extend(_parse_nse_csv(sme, "SME"))
    if len(rows) < 500 and GITHUB_COPY:
        try:
            r = requests.get(GITHUB_COPY, timeout=timeout)
            r.raise_for_status()
            rows = [dict(x) for x in csv.DictReader(io.StringIO(r.text)) if x.get("symbol")]
        except Exception:
            rows = []
    if len(rows) < 500:  # sanity check — refuse to overwrite a good list with a partial one
        return 0
    seen, uniq = set(), []
    for r in rows:
        if r["symbol"] not in seen:
            seen.add(r["symbol"])
            uniq.append({k: r.get(k, "") for k in ("symbol", "name", "isin", "series", "board")})
    with open(UNIVERSE_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["symbol", "name", "isin", "series", "board"])
        w.writeheader()
        w.writerows(uniq)
    global _rows
    with _lock:
        _rows = uniq
    return len(uniq)


def load():
    global _rows
    with _lock:
        if _rows is not None:
            return _rows
        rows = []
        if UNIVERSE_CSV.exists():
            with open(UNIVERSE_CSV, encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        if not rows:
            rows = [{"symbol": s, "name": n, "isin": "", "series": "EQ", "board": "SEED"} for s, n in SEED]
        _rows = rows
        return rows


def maybe_refresh_in_background(max_age_days=7):
    """Called at server start: refresh the master list if missing/stale, retrying for ~1 hour."""
    def run():
        for wait in (0, 30, 60, 120, 300, 600, 900, 1800):
            time.sleep(wait)
            try:
                if refresh_from_nse():
                    return
            except Exception:
                pass
    stale = (not UNIVERSE_CSV.exists()) or (time.time() - UNIVERSE_CSV.stat().st_mtime > max_age_days * 86400)
    if stale:
        threading.Thread(target=run, daemon=True).start()


def yahoo_symbol(nse_symbol, board=None):
    s = nse_symbol.upper().strip()
    if s.endswith(".NS") or s.endswith(".BO"):
        return s
    return s + ".NS"


def search(query, limit=15):
    q = query.strip().upper()
    if not q:
        return []
    rows = load()
    exact, starts, contains = [], [], []
    for r in rows:
        sym, name = r["symbol"].upper(), r["name"].upper()
        if sym == q:
            exact.append(r)
        elif sym.startswith(q) or name.startswith(q):
            starts.append(r)
        elif q in sym or q in name:
            contains.append(r)
    hits = (exact + sorted(starts, key=lambda r: len(r["symbol"])) + contains)[:limit]
    results = [{"symbol": r["symbol"], "yahoo": yahoo_symbol(r["symbol"]), "name": r["name"],
                "board": r.get("board", ""), "source": "NSE master"} for r in hits]
    if len(results) < 3:
        results += _yahoo_search(query, limit - len(results), {r["yahoo"] for r in results})
    return results


def _yahoo_search(query, limit, skip):
    try:
        r = requests.get(YAHOO_SEARCH, params={"q": query, "quotesCount": 10, "newsCount": 0},
                         headers={"User-Agent": USER_AGENT}, timeout=10)
        r.raise_for_status()
        out = []
        for q in r.json().get("quotes", []):
            sym = q.get("symbol", "")
            if q.get("quoteType") != "EQUITY" or not (sym.endswith(".NS") or sym.endswith(".BO")) or sym in skip:
                continue
            out.append({"symbol": sym.rsplit(".", 1)[0], "yahoo": sym,
                        "name": q.get("longname") or q.get("shortname") or sym,
                        "board": "BSE" if sym.endswith(".BO") else "NSE", "source": "Yahoo search"})
        return out[:max(limit, 0)]
    except Exception:
        return []


def size():
    rows = load()
    return {"count": len(rows), "source": "seed list" if rows and rows[0].get("board") == "SEED" else "NSE master file"}
