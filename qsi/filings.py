"""Exchange-filing surveillance (best effort, free sources).

Pulls the latest corporate announcements and promoter-pledge data from NSE's public
website API and classifies every announcement against a forensic keyword library
(auditor exits, qualified opinions, SEBI orders, defaults, forensic audits, KMP
resignations, pledges, related-party approvals, etc.).

NSE blocks many cloud/data-centre IP ranges. If this fails on Render it still works
when the server runs on your home PC. Failures are reported, never hidden.
"""
import re
import time

import requests

from . import cache
from .config import FILINGS_TTL_HOURS, USER_AGENT

NSE_HOME = "https://www.nseindia.com"
ANN_API = "https://www.nseindia.com/api/corporate-announcements"
PLEDGE_API = "https://www.nseindia.com/api/corporate-pledgedata"

RULES = [
    ("high", "Auditor exit", r"resignation of (the )?(statutory )?auditor|auditor[s]? (has |have )?resign|casual vacancy.*auditor"),
    ("high", "Audit opinion modified", r"qualified opinion|adverse opinion|disclaimer of opinion|modified opinion|emphasis of matter|statement on impact of audit qualification"),
    ("high", "Regulator action", r"\bsebi\b.*(order|notice|show.?cause|adjudicat|penalt|settlement)|show.?cause notice|adjudication order|\bsfio\b|enforcement directorate|\bcbi\b"),
    ("high", "Default / debt stress", r"\bdefault\b|delay in (payment|servicing)|non.?payment of (interest|principal)|one.?time settlement|restructuring of (debt|loan)"),
    ("high", "Rating downgrade", r"downgrad|rating.*(watch with negative|issuer not cooperating|\bINC\b)|credit rating.*(revis|withdraw)"),
    ("high", "Forensic / fraud", r"forensic audit|\bfraud\b|misappropriat|whistle.?blower|siphon"),
    ("high", "Insolvency", r"\bnclt\b|insolvency|\bibc\b|corporate insolvency resolution|winding up"),
    ("high", "Search / raid", r"search (and|&) seizure|income.?tax (search|survey)|\bsurvey\b.*income tax|\braid\b"),
    ("medium", "KMP / director exit", r"resignation of (the )?(chief financial officer|cfo|company secretary|managing director|independent director|whole.?time director|ceo)|cessation of .*(cfo|director)"),
    ("medium", "Pledge / encumbrance", r"pledg|encumbr|invocation"),
    ("medium", "Related-party", r"related party|material modification.*rpt|\brpt\b"),
    ("medium", "Late / delayed results", r"delay in (submission|filing|declaration)|non.?submission|postpone.*(board meeting|results)"),
    ("medium", "Litigation", r"litigation|arbitration award|claim against|court order|tribunal"),
    ("low", "Preferential issue / warrants", r"preferential (issue|allotment)|convertible warrants|allotment of warrants"),
    ("low", "Auditor appointment / change", r"appointment of (the )?(statutory )?auditor|change in auditor"),
    ("info", "Results", r"financial results|outcome of board meeting"),
]
COMPILED = [(lvl, cat, re.compile(rx, re.I)) for lvl, cat, rx in RULES]


def _session():
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*",
                      "Accept-Language": "en-US,en;q=0.9", "Referer": NSE_HOME + "/"})
    s.get(NSE_HOME, timeout=12)  # sets the cookies NSE's API requires
    return s


def classify(text):
    hits = []
    for lvl, cat, rx in COMPILED:
        if rx.search(text or ""):
            hits.append({"level": lvl, "category": cat})
    return hits


def _first(d, *keys):
    for k in keys:
        if d.get(k):
            return d[k]
    return ""


def fetch(symbol):
    symbol = symbol.upper()
    key = f"filings:{symbol}"
    hit = cache.get(key, FILINGS_TTL_HOURS)
    if hit:
        return hit
    result = {"symbol": symbol, "announcements": [], "pledge": None, "summary": {}, "errors": [],
              "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        s = _session()
    except Exception as e:
        result["errors"].append(f"NSE website not reachable from this server ({type(e).__name__}). "
                                "Run the app on your home PC for filings, or open the NSE link below.")
        return result
    try:
        r = s.get(ANN_API, params={"index": "equities", "symbol": symbol}, timeout=15)
        r.raise_for_status()
        raw = r.json()
        items = raw if isinstance(raw, list) else raw.get("data", [])
        for it in items[:150]:
            subject = _first(it, "desc", "subject")
            body = _first(it, "attchmntText", "details")
            when = _first(it, "an_dt", "sort_date", "dt", "exchdisstime")
            link = _first(it, "attchmntFile", "pdfLink")
            tags = classify(f"{subject} {body}")
            result["announcements"].append({"date": when, "subject": subject, "text": body[:600], "link": link,
                                            "tags": tags, "level": tags[0]["level"] if tags else "none"})
    except Exception as e:
        result["errors"].append(f"Announcements unavailable: {type(e).__name__}: {str(e)[:120]}")
    try:
        r = s.get(PLEDGE_API, params={"index": "equities", "symbol": symbol}, timeout=15)
        r.raise_for_status()
        raw = r.json()
        rows = raw.get("data", raw) if isinstance(raw, dict) else raw
        if isinstance(rows, list) and rows:
            latest = rows[0]
            pick = {}
            for k, v in latest.items():
                kl = k.lower()
                if any(x in kl for x in ("per", "pct", "percent", "date", "shp", "qtr", "pledg", "encumb", "promoter")):
                    pick[k] = v
            result["pledge"] = {"latest": pick or latest, "history_points": len(rows)}
    except Exception as e:
        result["errors"].append(f"Pledge data unavailable: {type(e).__name__}")

    counts = {}
    for a in result["announcements"]:
        for t in a["tags"]:
            if t["level"] in ("high", "medium"):
                counts[t["category"]] = counts.get(t["category"], 0) + 1
    result["summary"] = {"flag_counts": counts,
                         "high": sum(1 for a in result["announcements"] if a["level"] == "high"),
                         "medium": sum(1 for a in result["announcements"] if a["level"] == "medium"),
                         "total": len(result["announcements"])}
    if result["announcements"] or result["pledge"]:
        cache.put(key, result)
    return result
