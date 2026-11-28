"""Offline tests: a fake yfinance Ticker with statement frames shaped exactly like yfinance's.
Run:  python -m pytest -q tests   (or: python tests/test_engine.py)
"""
import os
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["QSI_DATA_DIR"] = tempfile.mkdtemp()

from qsi import adjusted, data, forensic  # noqa: E402

COLS = pd.to_datetime(["2025-03-31", "2024-03-31", "2023-03-31", "2022-03-31", "2021-03-31"])  # newest first


def frame(rows):
    return pd.DataFrame({k: v for k, v in rows.items()}, index=COLS).T


CR = 1e7


def make_frames(manipulator=False):
    rev = np.array([1500, 1250, 1050, 900, 800]) * CR
    rec = np.array([600 if manipulator else 220, 260, 190, 160, 140]) * CR
    pat = np.array([180, 150, 120, 100, 85]) * CR
    cfo = np.array([30 if manipulator else 200, 40 if manipulator else 160, 130, 110, 90]) * CR
    inc = frame({
        "Total Revenue": rev, "Cost Of Revenue": rev * 0.6, "Gross Profit": rev * 0.4,
        "Selling General And Administration": rev * 0.1, "Operating Income": rev * 0.17, "EBIT": rev * 0.18,
        "EBITDA": rev * 0.22, "Reconciled Depreciation": np.array([40, 42, 38, 34, 30]) * CR,
        "Interest Expense": np.array([12, 11, 10, 9, 8]) * CR, "Interest Income": np.array([3, 3, 2, 2, 2]) * CR,
        "Other Non Operating Income Expenses": np.array([20, 10, 8, 6, 5]) * CR,
        "Pretax Income": pat / 0.75, "Tax Provision": pat / 0.75 * 0.25,
        "Net Income Common Stockholders": pat, "Net Income": pat, "Net Income Continuous Operations": pat,
        "Total Unusual Items": np.array([25, 0, -10, 0, 0]) * CR, "Tax Effect Of Unusual Items": np.array([6.25, 0, -2.5, 0, 0]) * CR,
        "Tax Rate For Calcs": [0.25] * 5, "Normalized Income": pat - np.array([18.75, 0, -7.5, 0, 0]) * CR,
        "Diluted EPS": pat / (10 * CR), "Diluted Average Shares": [10 * CR] * 5,
    })
    ta = np.array([2400, 1900, 1650, 1450, 1300]) * CR
    bal = frame({
        "Total Assets": ta, "Current Assets": ta * 0.5, "Current Liabilities": ta * 0.25,
        "Total Liabilities Net Minority Interest": ta * 0.45, "Stockholders Equity": ta * 0.55,
        "Retained Earnings": ta * 0.35, "Accounts Receivable": rec, "Inventory": rev * 0.15,
        "Net PPE": ta * 0.3, "Gross PPE": ta * 0.45, "Goodwill And Other Intangible Assets": ta * 0.05,
        "Total Debt": ta * 0.12, "Long Term Debt": ta * 0.08, "Cash And Cash Equivalents": ta * 0.06,
        "Accounts Payable": rev * 0.08, "Ordinary Shares Number": [10 * CR] * 5,
    })
    cf = frame({
        "Operating Cash Flow": cfo, "Capital Expenditure": -np.array([90, 80, 70, 60, 55]) * CR,
        "Free Cash Flow": cfo - np.array([90, 80, 70, 60, 55]) * CR,
        "Depreciation And Amortization": np.array([40, 42, 38, 34, 30]) * CR,
        "Taxes Refund Paid": -np.array([55, 48, 40, 33, 28]) * CR,
    })
    # yfinance often adds a hollow oldest column — simulate it
    bal.loc[:, COLS[-1]] = np.nan
    return inc, bal, cf


class FakeTicker:
    def __init__(self, sym, manipulator=False):
        self.income_stmt, self.balance_sheet, self.cashflow = make_frames(manipulator)
        self.quarterly_income_stmt = self.income_stmt.iloc[:, :4]

    def get_info(self):
        return {"longName": "Test Chemicals Ltd", "sector": "Basic Materials", "industry": "Specialty Chemicals",
                "currency": "INR", "currentPrice": 540.0, "marketCap": 5400 * CR, "sharesOutstanding": 10 * CR,
                "trailingPE": 30.0}

    def history(self, **kw):
        idx = pd.date_range("2021-01-01", periods=10, freq="W")
        return pd.DataFrame({"Close": np.linspace(300, 540, 10)}, index=idx)


def load(manip):
    import yfinance
    yfinance.Ticker = lambda s: FakeTicker(s, manip)
    return data._fetch_live("TEST.NS")


def test_clean_company():
    co = load(False)
    assert co["annual"]["periods"][-1] == "2025-03-31"
    assert len(co["annual"]["periods"]) == 5
    f = forensic.analyse(co)
    assert f["models"]["beneish"]["available"]
    assert f["models"]["beneish"]["zone"] in ("low", "grey")
    assert f["models"]["altman"]["available"]
    assert f["risk"]["score"] <= 40, f["risk"]
    br = adjusted.bridge(co)
    last = br["rows"][-1]
    # 25 Cr pre-tax gain, 6.25 tax → 18.75 after tax removed
    assert abs(last["adjusted_pat"] / CR - (180 - 18.75)) < 1e-6
    assert abs(last["adjusted_pat"] - last["provider_normalized"]) < 1e-3
    print("clean:", f["risk"], f["models"]["beneish"]["score"], [x["id"] for x in f["flags"]])


def test_manipulator_company():
    co = load(True)
    f = forensic.analyse(co)
    ids = [x["id"] for x in f["flags"]]
    assert "cash_conv" in ids and "rec_growth" in ids, ids
    assert f["models"]["beneish"]["zone"] == "high", f["models"]["beneish"]
    assert f["risk"]["score"] > 40, f["risk"]
    print("manip:", f["risk"], f["models"]["beneish"]["score"], ids)


def test_dossier_and_rules():
    from qsi import ai
    co = load(True)
    f, br = forensic.analyse(co), adjusted.bridge(co)
    d = ai.build_dossier(co, f, br, None)
    txt = ai.rules_narrative(d)
    assert "Forensic risk score" in txt
    import json
    json.dumps(d, default=str)


def test_scanner_summary():
    from qsi import scanner
    row = scanner.summarize(load(True))
    assert row["risk"] > 40 and row["m"] is not None


if __name__ == "__main__":
    test_clean_company()
    test_manipulator_company()
    test_dossier_and_rules()
    test_scanner_summary()
    print("ALL OK")
