"""Offline demo server with synthetic data — for UI testing without internet.
python tests/dev_server.py  → http://127.0.0.1:5056
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["QSI_DATA_DIR"] = tempfile.mkdtemp()
import yfinance  # noqa: E402

from tests.test_engine import FakeTicker  # noqa: E402

yfinance.Ticker = lambda s: FakeTicker(s, manipulator=s.startswith("TCS") is False)

from qsi import config, filings, scanner, data  # noqa: E402

filings.fetch = lambda sym: {"symbol": sym, "errors": [], "pledge": {"latest": {"Promoter pledged %": "12.4", "Date": "30-Sep-2026"}, "history_points": 4},
                             "announcements": [
                                 {"date": "12-Nov-2026", "subject": "Resignation of Statutory Auditor", "text": "M/s ABC & Co. have resigned citing non-receipt of information.", "link": "", "tags": filings.classify("resignation of statutory auditor"), "level": "high"},
                                 {"date": "02-Oct-2026", "subject": "Disclosure of encumbrance of shares by promoter", "text": "", "link": "", "tags": filings.classify("encumbrance pledge"), "level": "medium"},
                                 {"date": "14-Aug-2026", "subject": "Outcome of Board Meeting - Financial Results", "text": "", "link": "", "tags": filings.classify("financial results"), "level": "info"}],
                             "summary": {"flag_counts": {"Auditor exit": 1, "Pledge / encumbrance": 1}, "high": 1, "medium": 1, "total": 3}}
rows = []
for i, s in enumerate(["DEEPAKNTR", "TCS", "SRF", "AARTIIND", "ATUL", "PIIND"]):
    r = scanner.summarize(data._fetch_live(s + ".NS"))
    r["symbol"] = s
    r["name"] = s.title() + " Ltd"
    r["risk"] = [62, 7, 28, 45, 15, 33][i]
    r["grade"] = ["High", "Low", "Moderate", "Elevated", "Low", "Moderate"][i]
    rows.append(r)
config.SCAN_JSON.write_text(json.dumps({"generated_at": "2026-11-28T00:00:00Z", "rows": rows}))

import app as appmod  # noqa: E402

appmod.app.run(port=5056)
