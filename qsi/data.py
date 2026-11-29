"""Company data from Yahoo Finance (via yfinance), normalised into a provider-neutral shape.

Output shape (all money in the reporting currency's absolute units — INR for NSE stocks):
{
  "symbol", "yahoo", "profile": {...},
  "annual": {"periods": ["2021-03-31", ...ascending], "is": {field: [..]}, "bs": {...}, "cf": {...}},
  "quarterly": {"periods": [...], "is": {...}},
  "prices": [[iso_date, close], ...weekly, ~5y],
  "meta": {"retrieved_at", "missing": [...], "provider"}
}
Only exact row-name matches are used (never substring guesses), so a field is either the
provider's real figure or explicitly missing.
"""
import math
from datetime import datetime, timezone

from . import cache
from .config import CACHE_TTL_HOURS

IS_MAP = {
    "revenue": ["Total Revenue", "Operating Revenue"],
    "cogs": ["Cost Of Revenue", "Reconciled Cost Of Revenue"],
    "gross_profit": ["Gross Profit"],
    "sga": ["Selling General And Administration", "Selling And Marketing Expense", "General And Administrative Expense"],
    "opex": ["Operating Expense"],
    "operating_income": ["Operating Income", "Total Operating Income As Reported"],
    "ebit": ["EBIT"],
    "ebitda": ["EBITDA", "Normalized EBITDA"],
    "dep": ["Reconciled Depreciation", "Depreciation And Amortization In Income Statement",
            "Depreciation Amortization Depletion Income Statement", "Amortization"],
    "interest_exp": ["Interest Expense", "Interest Expense Non Operating"],
    "interest_inc": ["Interest Income", "Interest Income Non Operating"],
    "other_nonop": ["Other Non Operating Income Expenses", "Other Income Expense"],
    "pbt": ["Pretax Income"],
    "tax": ["Tax Provision"],
    "pat": ["Net Income Common Stockholders", "Net Income", "Net Income Including Noncontrolling Interests"],
    "pat_cont": ["Net Income Continuous Operations", "Net Income From Continuing Operation Net Minority Interest"],
    "minority": ["Minority Interests"],
    "equity_earnings": ["Earnings From Equity Interest Net Of Tax", "Earnings From Equity Interest"],
    "unusual": ["Total Unusual Items", "Total Unusual Items Excluding Goodwill"],
    "special": ["Special Income Charges"],
    "gain_sec": ["Gain On Sale Of Security"],
    "gain_ppe": ["Gain On Sale Of Ppe"],
    "writeoff": ["Write Off"],
    "impairment": ["Impairment Of Capital Assets"],
    "tax_unusual": ["Tax Effect Of Unusual Items"],
    "tax_rate_calc": ["Tax Rate For Calcs"],
    "normalized_income": ["Normalized Income"],
    "disc_ops": ["Net Income Discontinuous Operations", "Net Income From Discontinuous Operations"],
    "eps_basic": ["Basic EPS"],
    "eps_dil": ["Diluted EPS"],
    "shares_dil": ["Diluted Average Shares", "Basic Average Shares"],
}
BS_MAP = {
    "total_assets": ["Total Assets"],
    "current_assets": ["Current Assets"],
    "current_liab": ["Current Liabilities"],
    "total_liab": ["Total Liabilities Net Minority Interest"],
    "equity": ["Stockholders Equity", "Common Stock Equity"],
    "total_equity": ["Total Equity Gross Minority Interest"],
    "minority_bs": ["Minority Interest"],
    "retained": ["Retained Earnings"],
    "receivables": ["Accounts Receivable", "Receivables", "Gross Accounts Receivable"],
    "inventory": ["Inventory"],
    "other_ca": ["Other Current Assets"],
    "ppe_net": ["Net PPE"],
    "ppe_gross": ["Gross PPE"],
    "cwip": ["Construction In Progress"],
    "goodwill": ["Goodwill"],
    "intangibles": ["Other Intangible Assets"],
    "gw_intang": ["Goodwill And Other Intangible Assets"],
    "total_debt": ["Total Debt"],
    "lt_debt": ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"],
    "st_debt": ["Current Debt", "Current Debt And Capital Lease Obligation"],
    "cash": ["Cash And Cash Equivalents", "Cash Financial"],
    "cash_sti": ["Cash Cash Equivalents And Short Term Investments"],
    "st_invest": ["Other Short Term Investments", "Short Term Investments"],
    "lt_invest": ["Investments And Advances", "Long Term Equity Investment", "Investmentin Financial Assets"],
    "payables": ["Accounts Payable", "Payables"],
    "shares": ["Ordinary Shares Number", "Share Issued"],
    "working_capital": ["Working Capital"],
}
CF_MAP = {
    "cfo": ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"],
    "cfi": ["Investing Cash Flow", "Cash Flow From Continuing Investing Activities"],
    "cff": ["Financing Cash Flow", "Cash Flow From Continuing Financing Activities"],
    "capex": ["Capital Expenditure", "Purchase Of PPE", "Net PPE Purchase And Sale"],
    "fcf": ["Free Cash Flow"],
    "dep_cf": ["Depreciation And Amortization", "Depreciation Amortization Depletion", "Depreciation"],
    "chg_wc": ["Change In Working Capital"],
    "chg_rec": ["Change In Receivables", "Changes In Account Receivables"],
    "chg_inv": ["Change In Inventory"],
    "dividends": ["Cash Dividends Paid", "Common Stock Dividend Paid"],
    "debt_issued": ["Issuance Of Debt", "Long Term Debt Issuance"],
    "debt_repaid": ["Repayment Of Debt", "Long Term Debt Payments"],
    "interest_paid": ["Interest Paid Cfo", "Interest Paid Cff", "Interest Paid Supplemental Data"],
    "tax_paid": ["Taxes Refund Paid", "Income Tax Paid Supplemental Data"],
    "acquisitions": ["Purchase Of Business", "Net Business Purchase And Sale"],
    "share_issue": ["Issuance Of Capital Stock", "Common Stock Issuance"],
}

FINANCIAL_HINTS = ("bank", "credit services", "insurance", "capital markets", "asset management",
                   "financial conglomerates", "mortgage", "financial data")


def _num(v):
    try:
        n = float(v)
        return n if math.isfinite(n) else None
    except Exception:
        return None


def _period_label(col):
    try:
        return col.date().isoformat()
    except Exception:
        return str(col)[:10]


def normalise_frame(df, mapping):
    """df: yfinance statement (rows = line items, columns = periods, newest first)."""
    if df is None or getattr(df, "empty", True):
        return [], {k: [] for k in mapping}
    cols = list(df.columns)
    # drop columns that are almost entirely empty (yfinance often adds a hollow oldest year)
    good = [c for c in cols if df[c].notna().sum() >= max(3, 0.15 * len(df.index))]
    good = sorted(good, key=lambda c: _period_label(c))  # ascending
    index_lookup = {str(i).strip(): i for i in df.index}
    out = {}
    for key, names in mapping.items():
        row = None
        for n in names:
            if n in index_lookup:
                row = df.loc[index_lookup[n]]
                if hasattr(row, "ndim") and row.ndim > 1:
                    row = row.iloc[0]
                if row[good].notna().any():
                    break
                row = None
        out[key] = [_num(row[c]) if row is not None else None for c in good]
    return [_period_label(c) for c in good], out


def _is_financial(profile):
    text = f"{profile.get('sector', '')} {profile.get('industry', '')}".lower()
    return any(h in text for h in FINANCIAL_HINTS)


def fetch_company(yahoo_symbol, force=False):
    key = f"co:{yahoo_symbol}"
    if not force:
        hit = cache.get(key, CACHE_TTL_HOURS)
        if hit:
            hit["meta"]["from_cache"] = True
            return hit
    try:
        data = _fetch_live(yahoo_symbol)
    except Exception as e:
        stale, age = cache.get_stale(key)
        if stale:
            stale["meta"]["from_cache"] = True
            stale["meta"]["stale_hours"] = round(age, 1)
            stale["meta"]["warning"] = f"Live refresh failed ({e}); showing cached data."
            return stale
        raise
    cache.put(key, data)
    data["meta"]["from_cache"] = False
    return data


def _fx_rate(yf, src, dst):
    try:
        h = yf.Ticker(f"{src}{dst}=X").history(period="5d")
        v = float(h["Close"].dropna().iloc[-1])
        return v if v > 0 else None
    except Exception:
        return None


def _fetch_live(yahoo_symbol):
    import yfinance as yf  # imported lazily so the app starts fast

    t = yf.Ticker(yahoo_symbol)
    info = {}
    try:
        info = t.get_info() or {}
    except Exception:
        info = {}

    def safe(attr):
        try:
            return getattr(t, attr)
        except Exception:
            return None

    a_periods, a_is = normalise_frame(safe("income_stmt"), IS_MAP)
    b_periods, a_bs = normalise_frame(safe("balance_sheet"), BS_MAP)
    c_periods, a_cf = normalise_frame(safe("cashflow"), CF_MAP)
    q_periods, q_is = normalise_frame(safe("quarterly_income_stmt"), IS_MAP)

    if not a_periods and not info.get("regularMarketPrice") and not info.get("currentPrice"):
        raise ValueError(f"No data returned for {yahoo_symbol}. Check the symbol or try again later.")

    # Align balance sheet & cash flow to the income statement periods (by fiscal year-end label).
    periods = sorted(set(a_periods) | set(b_periods) | set(c_periods))
    periods = periods[-5:]

    def align(src_periods, series):
        idx = {p: i for i, p in enumerate(src_periods)}
        return {k: [v[idx[p]] if p in idx else None for p in periods] for k, v in series.items()}

    prices = []
    try:
        h = t.history(period="5y", interval="1wk", auto_adjust=True)
        if h is not None and not h.empty:
            prices = [[i.date().isoformat(), round(float(c), 2)] for i, c in h["Close"].dropna().items()]
    except Exception:
        pass

    profile = {
        "name": info.get("longName") or info.get("shortName") or yahoo_symbol,
        "sector": info.get("sector") or "", "industry": info.get("industry") or "",
        "currency": info.get("financialCurrency") or info.get("currency") or "INR",
        "price_currency": info.get("currency") or "INR",
        "price": _num(info.get("currentPrice") or info.get("regularMarketPrice")),
        "prev_close": _num(info.get("previousClose") or info.get("regularMarketPreviousClose")),
        "market_cap": _num(info.get("marketCap")),
        "enterprise_value": _num(info.get("enterpriseValue")),
        "shares_out": _num(info.get("sharesOutstanding") or info.get("impliedSharesOutstanding")),
        "trailing_pe": _num(info.get("trailingPE")), "forward_pe": _num(info.get("forwardPE")),
        "pb": _num(info.get("priceToBook")), "ev_ebitda": _num(info.get("enterpriseToEbitda")),
        "dividend_yield": _num(info.get("dividendYield")), "beta": _num(info.get("beta")),
        "high_52w": _num(info.get("fiftyTwoWeekHigh")), "low_52w": _num(info.get("fiftyTwoWeekLow")),
        "insider_pct": _num(info.get("heldPercentInsiders")), "institution_pct": _num(info.get("heldPercentInstitutions")),
        "auditor_risk": _num(info.get("auditRisk")), "board_risk": _num(info.get("boardRisk")),
        "website": info.get("website") or "", "summary": (info.get("longBusinessSummary") or "")[:1200],
        "employees": info.get("fullTimeEmployees"),
    }
    profile["is_financial"] = _is_financial(profile)

    annual = {"periods": periods, "is": align(a_periods, a_is), "bs": align(b_periods, a_bs), "cf": align(c_periods, a_cf)}
    quarterly = {"periods": q_periods[-8:], "is": {k: v[-8:] for k, v in q_is.items()}}

    # Some Indian companies (e.g. Infosys) file on Yahoo in USD while the share trades in INR.
    # Convert statements to the trading currency so every ratio, EPS and P/E is consistent.
    fx_note = None
    fin_cur, px_cur = profile["currency"], profile["price_currency"]
    if fin_cur and px_cur and fin_cur != px_cur:
        rate = _fx_rate(yf, fin_cur, px_cur)
        if rate:
            NOT_MONEY = {"tax_rate_calc", "shares_dil", "shares"}
            for block in (annual["is"], annual["bs"], annual["cf"], quarterly["is"]):
                for k, arr in block.items():
                    if k not in NOT_MONEY:
                        block[k] = [None if v is None else v * rate for v in arr]
            fx_note = f"Statements converted from {fin_cur} to {px_cur} at {rate:.4f} (latest rate)."
            profile["currency"] = px_cur
        else:
            fx_note = f"Statements are in {fin_cur} but price is in {px_cur}; FX rate unavailable, P/E may be wrong."
    missing = [f"{grp}.{k}" for grp in ("is", "bs", "cf") for k, v in annual[grp].items() if not any(x is not None for x in v)]
    return {
        "symbol": yahoo_symbol.rsplit(".", 1)[0], "yahoo": yahoo_symbol, "profile": profile,
        "annual": annual, "quarterly": quarterly,
        "prices": prices,
        "meta": {"retrieved_at": datetime.now(timezone.utc).isoformat(), "provider": "Yahoo Finance (yfinance)",
                 "missing": missing, "annual_periods": len(periods), "fx_note": fx_note},
    }
