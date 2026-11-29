"""Forensic accounting engine.

Everything here is a transparent, documented calculation on the provider's statement data.
Each red flag carries: what triggered it (evidence), why it matters, and exactly what to
verify in the annual report. Flags are investigation prompts — never a finding of fraud.

Models
- Beneish M-Score (8-variable, 1999)      earnings-manipulation likelihood
- Piotroski F-Score (9 tests, 2000)       fundamental strength
- Altman Z''-Score, emerging-market form  balance-sheet distress (works for non-manufacturers)
- Montier C-Score (6 tests, 2008)         "cooking the books" pattern score
- Sloan accrual ratio, cash conversion, working-capital days, cash-yield test,
  other-income dependence, tax, depreciation-policy and debt-cost tests
"""

DAYS = 365.0


def _div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def _avg(a, b):
    if a is None and b is None:
        return None
    if a is None:
        return b
    if b is None:
        return a
    return (a + b) / 2


def _growth(cur, prev):
    if cur is None or prev is None or prev == 0:
        return None
    return (cur / prev - 1) * 100 if prev > 0 else None


class Book:
    """Convenience accessor for one company's aligned annual statements."""

    def __init__(self, annual):
        self.periods = annual.get("periods", [])
        self.n = len(self.periods)
        self.s = {**annual.get("is", {}), **annual.get("bs", {}), **annual.get("cf", {})}

    def g(self, key, i):
        arr = self.s.get(key) or []
        if i is None or i < 0 or i >= len(arr):
            return None
        return arr[i]

    def debt(self, i):
        d = self.g("total_debt", i)
        if d is not None:
            return d
        lt, st = self.g("lt_debt", i), self.g("st_debt", i)
        return None if lt is None and st is None else (lt or 0) + (st or 0)

    def dep(self, i):
        d = self.g("dep", i)
        if d is None:
            d = self.g("dep_cf", i)
        return abs(d) if d is not None else None

    def cogs(self, i):
        c = self.g("cogs", i)
        if c is None:
            r, gp = self.g("revenue", i), self.g("gross_profit", i)
            c = r - gp if r is not None and gp is not None else None
        return c

    def capex(self, i):
        c = self.g("capex", i)
        return abs(c) if c is not None else None

    def fcf(self, i):
        cfo, cap = self.g("cfo", i), self.capex(i)
        return cfo - cap if cfo is not None and cap is not None else self.g("fcf", i)

    def ebit(self, i):
        e = self.g("ebit", i)
        if e is None:
            e = self.g("operating_income", i)
        return e

    def interest(self, i):
        x = self.g("interest_exp", i)
        return abs(x) if x is not None else None

    def other_income(self, i):
        parts = [self.g("other_nonop", i), self.g("interest_inc", i)]
        parts = [p for p in parts if p is not None]
        return sum(parts) if parts else None

    def cash_like(self, i):
        c = self.g("cash_sti", i)
        if c is None:
            c0, s0 = self.g("cash", i), self.g("st_invest", i)
            c = None if c0 is None and s0 is None else (c0 or 0) + (s0 or 0)
        return c

    def latest(self):
        for i in range(self.n - 1, -1, -1):
            if self.g("revenue", i) is not None and self.g("total_assets", i) is not None:
                return i
        return self.n - 1 if self.n else None


# ----------------------------------------------------------------------------- per-year table

def yearly_metrics(b: Book):
    rows = []
    for i in range(b.n):
        rev, pat, cfo = b.g("revenue", i), b.g("pat", i), b.g("cfo", i)
        eq, ta = b.g("equity", i), b.g("total_assets", i)
        cogs = b.cogs(i)
        debt = b.debt(i)
        ebit = b.ebit(i)
        pbt = b.g("pbt", i)
        rec, inv, pay = b.g("receivables", i), b.g("inventory", i), b.g("payables", i)
        dso = _div(rec, rev) * DAYS if _div(rec, rev) is not None else None
        dio = _div(inv, cogs) * DAYS if _div(inv, cogs) is not None else None
        dpo = _div(pay, cogs) * DAYS if _div(pay, cogs) is not None else None
        ccc = None if dso is None else dso + (dio or 0) - (dpo or 0)
        cap_emp = None if eq is None else eq + (debt or 0)
        prev_ta = b.g("total_assets", i - 1) if i > 0 else None
        oi = b.other_income(i)
        cash_avg = _avg(b.cash_like(i), b.cash_like(i - 1) if i > 0 else None)
        rows.append({
            "period": b.periods[i],
            "revenue": rev, "pat": pat, "cfo": cfo, "fcf": b.fcf(i), "ebit": ebit,
            "rev_growth": _growth(rev, b.g("revenue", i - 1)) if i > 0 else None,
            "pat_growth": _growth(pat, b.g("pat", i - 1)) if i > 0 else None,
            "gross_margin": _div(rev - cogs, rev) * 100 if rev and cogs is not None else None,
            "ebit_margin": _div(ebit, rev) * 100 if _div(ebit, rev) is not None else None,
            "pat_margin": _div(pat, rev) * 100 if _div(pat, rev) is not None else None,
            "roe": _div(pat, eq) * 100 if eq and eq > 0 and pat is not None else None,
            "roce": _div(ebit, cap_emp) * 100 if cap_emp and cap_emp > 0 and ebit is not None else None,
            "cfo_pat": _div(cfo, pat) if pat and pat > 0 else None,
            "dso": dso, "dio": dio, "dpo": dpo, "ccc": ccc,
            "debt_equity": _div(debt, eq) if eq and eq > 0 else None,
            "interest_cover": _div(ebit, b.interest(i)) if b.interest(i) else None,
            "other_inc_pbt": _div(oi, pbt) * 100 if pbt and pbt > 0 and oi is not None else None,
            "etr": _div(b.g("tax", i), pbt) * 100 if pbt and pbt > 0 and b.g("tax", i) is not None else None,
            "accrual_ratio": _div(pat - cfo, _avg(ta, prev_ta)) * 100 if pat is not None and cfo is not None and ta else None,
            "cash_yield": _div(b.g("interest_inc", i), cash_avg) * 100 if cash_avg and cash_avg > 0 and b.g("interest_inc", i) is not None else None,
            "dep_rate": _div(b.dep(i), (b.g("ppe_gross", i) or ((b.g("ppe_net", i) or 0) + (b.dep(i) or 0)) or None)) * 100
                        if b.dep(i) and (b.g("ppe_gross", i) or b.g("ppe_net", i)) else None,
            "debt": debt, "equity": eq, "total_assets": ta,
        })
    return rows


# ----------------------------------------------------------------------------- models

def beneish(b: Book, t):
    if t is None or t < 1:
        return {"available": False, "reason": "Needs two consecutive annual periods."}
    p = t - 1
    if p < 0:
        return {"available": False, "reason": "Needs two consecutive annual periods."}
    imputed = []

    def need(*vals):
        return all(v is not None for v in vals)

    rev_t, rev_p = b.g("revenue", t), b.g("revenue", p)
    rec_t, rec_p = b.g("receivables", t), b.g("receivables", p)
    ta_t, ta_p = b.g("total_assets", t), b.g("total_assets", p)
    if not need(rev_t, rev_p, ta_t, ta_p) or rev_p == 0 or rev_t == 0 or not ta_t or not ta_p:
        return {"available": False, "reason": "Revenue or total assets missing for the comparison years."}

    # 1 DSRI
    if need(rec_t, rec_p) and rec_p > 0:
        dsri = (rec_t / rev_t) / (rec_p / rev_p)
    else:
        dsri, _ = 1.0, imputed.append("DSRI")
    # 2 GMI
    c_t, c_p = b.cogs(t), b.cogs(p)
    if need(c_t, c_p) and (rev_t - c_t) > 0:
        gmi = ((rev_p - c_p) / rev_p) / ((rev_t - c_t) / rev_t)
    else:
        gmi, _ = 1.0, imputed.append("GMI")
    # 3 AQI
    ca_t, ca_p = b.g("current_assets", t), b.g("current_assets", p)
    ppe_t, ppe_p = b.g("ppe_net", t), b.g("ppe_net", p)
    sec_t = (b.g("lt_invest", t) or 0)
    sec_p = (b.g("lt_invest", p) or 0)
    if need(ca_t, ca_p, ppe_t, ppe_p):
        aq_t = 1 - (ca_t + ppe_t + sec_t) / ta_t
        aq_p = 1 - (ca_p + ppe_p + sec_p) / ta_p
        aqi = aq_t / aq_p if aq_p and abs(aq_p) > 1e-6 else 1.0
        if not (aq_p and abs(aq_p) > 1e-6):
            imputed.append("AQI")
    else:
        aqi, _ = 1.0, imputed.append("AQI")
    # 4 SGI
    sgi = rev_t / rev_p
    # 5 DEPI
    d_t, d_p = b.dep(t), b.dep(p)
    if need(d_t, d_p, ppe_t, ppe_p) and (d_t + ppe_t) and (d_p + ppe_p) and d_t:
        depi = (d_p / (d_p + ppe_p)) / (d_t / (d_t + ppe_t))
    else:
        depi, _ = 1.0, imputed.append("DEPI")
    # 6 SGAI
    s_t, s_p = b.g("sga", t), b.g("sga", p)
    if need(s_t, s_p) and s_p:
        sgai = (s_t / rev_t) / (s_p / rev_p)
    else:
        sgai, _ = 1.0, imputed.append("SGAI")
    # 7 LVGI
    cl_t, cl_p = b.g("current_liab", t), b.g("current_liab", p)
    lt_t, lt_p = b.g("lt_debt", t) or 0, b.g("lt_debt", p) or 0
    if need(cl_t, cl_p):
        lvgi = ((cl_t + lt_t) / ta_t) / ((cl_p + lt_p) / ta_p) if (cl_p + lt_p) else 1.0
    else:
        lvgi, _ = 1.0, imputed.append("LVGI")
    # 8 TATA
    ni = b.g("pat_cont", t) if b.g("pat_cont", t) is not None else b.g("pat", t)
    cfo = b.g("cfo", t)
    if need(ni, cfo):
        tata = (ni - cfo) / ta_t
    else:
        tata, _ = 0.0, imputed.append("TATA")

    m = (-4.84 + 0.920 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi + 0.115 * depi
         - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi)
    if m > -1.78:
        zone, label = "high", "Likely manipulator zone (M > −1.78)"
    elif m > -2.22:
        zone, label = "grey", "Grey zone (−2.22 to −1.78)"
    else:
        zone, label = "low", "Unlikely manipulator (M < −2.22)"
    comps = {"DSRI": dsri, "GMI": gmi, "AQI": aqi, "SGI": sgi, "DEPI": depi, "SGAI": sgai, "LVGI": lvgi, "TATA": tata}
    watch = {"DSRI": 1.465, "GMI": 1.193, "AQI": 1.254, "SGI": 1.607, "DEPI": 1.077, "SGAI": 1.041, "LVGI": 1.111, "TATA": 0.031}
    return {
        "available": True, "score": round(m, 3), "zone": zone, "label": label,
        "components": {k: round(v, 3) for k, v in comps.items()},
        "manipulator_means": watch,
        "elevated": [k for k, v in comps.items() if v >= watch[k] and k not in imputed],
        "imputed": imputed,
        "confidence": "low" if len(imputed) >= 3 or "DSRI" in imputed or "TATA" in imputed else ("medium" if imputed else "high"),
        "year": b.periods[t],
        "note": "Imputed variables are set to the neutral value 1 (TATA to 0) because the provider did not supply the inputs.",
    }


def piotroski(b: Book, t):
    if t is None or t < 1:
        return {"available": False, "reason": "Needs two consecutive annual periods."}
    p = t - 1
    if p < 0:
        return {"available": False, "reason": "Needs two consecutive annual periods."}
    tests = []

    def add(name, ok, detail):
        tests.append({"test": name, "pass": None if ok is None else bool(ok), "detail": detail})

    ta_t, ta_p, ta_pp = b.g("total_assets", t), b.g("total_assets", p), b.g("total_assets", p - 1) if p > 0 else None
    pat_t, pat_p = b.g("pat", t), b.g("pat", p)
    roa_t = _div(pat_t, ta_p)
    roa_p = _div(pat_p, ta_pp) if ta_pp else _div(pat_p, ta_p)
    cfo_t = b.g("cfo", t)
    add("Positive ROA", None if roa_t is None else roa_t > 0, "Net income / opening assets > 0")
    add("Positive operating cash flow", None if cfo_t is None else cfo_t > 0, "CFO > 0")
    add("Improving ROA", None if roa_t is None or roa_p is None else roa_t > roa_p, "ROA up year-on-year")
    add("Cash flow exceeds profit (quality)", None if cfo_t is None or pat_t is None else cfo_t > pat_t, "CFO > net income")
    lev_t = _div(b.g("lt_debt", t) or 0, _avg(ta_t, ta_p))
    lev_p = _div(b.g("lt_debt", p) or 0, _avg(ta_p, ta_pp) if ta_pp else ta_p)
    add("Lower long-term leverage", None if lev_t is None or lev_p is None else lev_t <= lev_p, "LT debt / avg assets fell")
    cr_t = _div(b.g("current_assets", t), b.g("current_liab", t))
    cr_p = _div(b.g("current_assets", p), b.g("current_liab", p))
    add("Higher current ratio", None if cr_t is None or cr_p is None else cr_t > cr_p, "Current ratio up")
    sh_t, sh_p = b.g("shares", t) or b.g("shares_dil", t), b.g("shares", p) or b.g("shares_dil", p)
    add("No equity dilution", None if not sh_t or not sh_p else sh_t <= sh_p * 1.01, "Share count not up > 1%")
    rev_t, rev_p = b.g("revenue", t), b.g("revenue", p)
    c_t, c_p = b.cogs(t), b.cogs(p)
    gm_t = _div(rev_t - c_t, rev_t) if rev_t and c_t is not None else None
    gm_p = _div(rev_p - c_p, rev_p) if rev_p and c_p is not None else None
    add("Higher gross margin", None if gm_t is None or gm_p is None else gm_t > gm_p, "Gross margin up")
    at_t = _div(rev_t, ta_p)
    at_p = _div(rev_p, ta_pp) if ta_pp else _div(rev_p, ta_p)
    add("Higher asset turnover", None if at_t is None or at_p is None else at_t > at_p, "Revenue / opening assets up")
    scored = [x for x in tests if x["pass"] is not None]
    score = sum(1 for x in scored if x["pass"])
    return {"available": len(scored) >= 6, "score": score, "out_of": len(scored), "tests": tests,
            "label": "Strong (8–9)" if score >= 8 else "Average (4–7)" if score >= 4 else "Weak (0–3)",
            "zone": "low" if score >= 7 else "grey" if score >= 4 else "high", "year": b.periods[t],
            "reason": None if len(scored) >= 6 else "Fewer than 6 of 9 tests had data."}


def altman(b: Book, t):
    ta = b.g("total_assets", t)
    ca, cl = b.g("current_assets", t), b.g("current_liab", t)
    wc = b.g("working_capital", t)
    if wc is None and ca is not None and cl is not None:
        wc = ca - cl
    re, ebit = b.g("retained", t), b.ebit(t)
    eq, tl = b.g("equity", t), b.g("total_liab", t)
    if None in (ta, wc, ebit, eq, tl) or not ta or not tl:
        return {"available": False, "reason": "Working capital, EBIT, equity or liabilities missing."}
    x1, x2, x3, x4 = wc / ta, (re or 0) / ta, ebit / ta, eq / tl
    z = 3.25 + 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4
    zone = "low" if z > 5.85 else "grey" if z >= 4.35 else "high"
    return {"available": True, "score": round(z, 2), "zone": zone,
            "label": {"low": "Safe zone (> 5.85)", "grey": "Grey zone (4.35–5.85)", "high": "Distress zone (< 4.35)"}[zone],
            "components": {"WC/TA": round(x1, 3), "RE/TA": round(x2, 3), "EBIT/TA": round(x3, 3), "Equity/Liabilities": round(x4, 3)},
            "retained_imputed": re is None, "year": b.periods[t],
            "note": "Altman Z''-EM (emerging-market version, constant 3.25). Indian 'Retained Earnings' on Yahoo usually maps to Other Equity."}


def montier(b: Book, t):
    if t is None or t < 1:
        return {"available": False, "reason": "Needs two consecutive annual periods."}
    p = t - 1
    if p < 0:
        return {"available": False, "reason": "Needs two consecutive annual periods."}
    tests = []

    def add(name, flag, detail):
        tests.append({"test": name, "flag": None if flag is None else bool(flag), "detail": detail})

    def gap(i):
        pat, cfo = b.g("pat", i), b.g("cfo", i)
        return None if pat is None or cfo is None else pat - cfo
    g_t, g_p = gap(t), gap(p)
    add("Profit–cash gap widening", None if g_t is None or g_p is None else g_t > g_p, "(PAT − CFO) increased")

    def dso(i):
        r = _div(b.g("receivables", i), b.g("revenue", i))
        return r * DAYS if r is not None else None
    add("Receivable days rising", None if dso(t) is None or dso(p) is None else dso(t) > dso(p), "DSO up")

    def dio(i):
        r = _div(b.g("inventory", i), b.cogs(i))
        return r * DAYS if r is not None else None
    add("Inventory days rising", None if dio(t) is None or dio(p) is None else dio(t) > dio(p), "DIO up")

    def oca(i):
        ca = b.g("current_assets", i)
        if ca is None or not b.g("revenue", i):
            return None
        rest = ca - (b.cash_like(i) or 0) - (b.g("receivables", i) or 0) - (b.g("inventory", i) or 0)
        return rest / b.g("revenue", i)
    add("Other current assets / revenue rising", None if oca(t) is None or oca(p) is None else oca(t) > oca(p), "Unexplained current assets up")

    def deprate(i):
        g = b.g("ppe_gross", i) or ((b.g("ppe_net", i) or 0) + (b.dep(i) or 0)) or None
        return _div(b.dep(i), g)
    add("Depreciation rate falling", None if deprate(t) is None or deprate(p) is None else deprate(t) < deprate(p), "Dep / gross PPE down")
    ag = _growth(b.g("total_assets", t), b.g("total_assets", p))
    add("Total assets growing > 10%", None if ag is None else ag > 10, "Asset growth (acquisitions / capitalisation)")
    scored = [x for x in tests if x["flag"] is not None]
    score = sum(1 for x in scored if x["flag"])
    return {"available": len(scored) >= 4, "score": score, "out_of": len(scored), "tests": tests,
            "zone": "high" if score >= 4 else "grey" if score >= 3 else "low",
            "label": f"{score} of {len(scored)} warning signs", "year": b.periods[t]}


# ----------------------------------------------------------------------------- red flags

def red_flags(b: Book, t, years, profile):
    flags = []

    def flag(fid, level, area, title, detail, evidence, verify):
        flags.append({"id": fid, "level": level, "area": area, "title": title, "detail": detail,
                      "evidence": evidence, "verify": verify})

    if t is None:
        return flags
    rng = range(max(0, t - 4), t + 1)
    pats = [b.g("pat", i) for i in rng]
    cfos = [b.g("cfo", i) for i in rng]
    pairs = [(p, c) for p, c in zip(pats, cfos) if p is not None and c is not None]

    # 1. Cumulative cash conversion
    if len(pairs) >= 3:
        sp, sc = sum(p for p, _ in pairs), sum(c for _, c in pairs)
        if sp > 0:
            ratio = sc / sp
            if ratio < 0.5:
                flag("cash_conv", "high", "Earnings quality", "Profits are not turning into cash",
                     f"Over {len(pairs)} years, cumulative operating cash flow is only {ratio:.0%} of cumulative reported profit.",
                     f"Σ CFO / Σ PAT = {ratio:.2f}x ({len(pairs)} yrs)",
                     "Cash-flow statement vs P&L; trade receivables ageing note; unbilled revenue / contract assets; revenue-recognition policy.")
            elif ratio < 0.75:
                flag("cash_conv", "medium", "Earnings quality", "Weak multi-year cash conversion",
                     f"Cumulative CFO is {ratio:.0%} of cumulative PAT — below the ~80–100% typical of good-quality earners.",
                     f"Σ CFO / Σ PAT = {ratio:.2f}x ({len(pairs)} yrs)",
                     "Working-capital movement in cash-flow statement; receivables and inventory notes.")
        neg = sum(1 for p, c in pairs[-3:] if p > 0 and c < 0)
        if neg >= 2:
            flag("neg_cfo", "high", "Earnings quality", "Negative operating cash flow while reporting profits",
                 f"In {neg} of the last 3 years the company reported a profit but burned operating cash.",
                 f"{neg}/3 years PAT > 0 and CFO < 0",
                 "Cash-flow statement; how growth is being funded (debt / equity raises); receivables from related parties.")

    # 2. Accruals
    last = years[t]
    if last.get("accrual_ratio") is not None and last["accrual_ratio"] > 10:
        flag("accruals", "medium" if last["accrual_ratio"] < 20 else "high", "Earnings quality", "High accruals",
             "A large share of profit is accounting accruals rather than cash. High-accrual companies historically underperform and restate more often.",
             f"(PAT − CFO) / avg assets = {last['accrual_ratio']:.1f}%",
             "Changes in working capital; provisions written back; other income; capitalised costs.")

    # 3. Receivables / inventory vs revenue
    if t >= 1:
        rg = _growth(b.g("revenue", t), b.g("revenue", t - 1))
        recg = _growth(b.g("receivables", t), b.g("receivables", t - 1))
        invg = _growth(b.g("inventory", t), b.g("inventory", t - 1))
        if rg is not None and recg is not None and recg > rg + 20 and b.g("receivables", t) > 0.05 * (b.g("revenue", t) or 1):
            flag("rec_growth", "medium", "Revenue quality", "Receivables growing much faster than sales",
                 "Could indicate channel stuffing, aggressive recognition or collection problems.",
                 f"Receivables +{recg:.0f}% vs revenue {rg:+.0f}%",
                 "Receivables ageing (> 6 months bucket), expected-credit-loss provision, top-customer concentration, related-party receivables.")
        if rg is not None and invg is not None and invg > rg + 20 and b.g("inventory", t) > 0.05 * (b.g("revenue", t) or 1):
            flag("inv_growth", "medium", "Asset quality", "Inventory building faster than sales",
                 "Risk of obsolete stock, demand slowdown or inflated closing stock (which inflates profit).",
                 f"Inventory +{invg:.0f}% vs revenue {rg:+.0f}%",
                 "Inventory note (raw material / WIP / finished goods split), write-downs, physical verification remarks in CARO report.")
    dsos = [y["dso"] for y in years[max(0, t - 3):t] if y.get("dso") is not None]
    if last.get("dso") and dsos:
        base = sum(dsos) / len(dsos)
        if base > 0 and last["dso"] > base * 1.25 and last["dso"] > 45:
            flag("dso_trend", "medium", "Revenue quality", "Collection period stretching",
                 "Customers are taking materially longer to pay than the company's own recent history.",
                 f"DSO {last['dso']:.0f} days vs {base:.0f}-day prior average",
                 "Receivables ageing; any change in credit terms; disputes / litigation with customers.")

    # 4. Other income dependence
    if last.get("other_inc_pbt") is not None and last["other_inc_pbt"] > 30:
        flag("other_income", "medium" if last["other_inc_pbt"] < 50 else "high", "Earnings quality", "Profit leans on other income",
             "A big slice of pre-tax profit comes from non-operating sources (treasury, interest, one-off gains), not the core business.",
             f"Other + interest income = {last['other_inc_pbt']:.0f}% of PBT",
             "'Other income' note — split of interest, dividends, MTM gains, provisions written back, profit on sale of assets.")

    # 5. Cash yield test (Satyam-type)
    cash = b.cash_like(t)
    ta = b.g("total_assets", t)
    if cash and ta and cash > 0.15 * ta and last.get("cash_yield") is not None and last["cash_yield"] < 3:
        flag("cash_yield", "high", "Cash verification", "Large cash pile earning very little",
             "Reported cash and investments are large but interest income on them is unusually low. This pattern preceded several Indian frauds where cash did not exist or was encumbered.",
             f"Cash & ST investments = {cash / ta:.0%} of assets; implied yield {last['cash_yield']:.1f}%",
             "Bank balance confirmations in auditor report; fixed deposits under lien; cash held with group companies; auditor's comment on balance confirmations.")

    # 6. Tax
    if last.get("etr") is not None:
        if last["etr"] < 12:
            flag("low_tax", "low", "Tax", "Unusually low effective tax rate",
                 "Could be legitimate (SEZ, carry-forward losses, new-regime credit) but also inflates reported profit vs cash taxes.",
                 f"Effective tax rate {last['etr']:.1f}%",
                 "Tax reconciliation note; deferred tax asset recognition; MAT credit; pending tax disputes in contingent liabilities.")
        elif last["etr"] > 40:
            flag("high_tax", "low", "Tax", "Effective tax rate above 40%",
                 "Often signals non-deductible losses, write-offs or tax disputes.",
                 f"Effective tax rate {last['etr']:.1f}%",
                 "Tax reconciliation; unrecognised deferred tax on subsidiary losses.")
    tp, tx = b.g("tax_paid", t), b.g("tax", t)
    if tp is not None and tx and tx > 0 and abs(tp) < 0.5 * tx and (b.g("pbt", t) or 0) > 0:
        flag("cash_tax", "medium", "Tax", "Cash taxes far below book tax",
             "Book profit is being taxed at a much lower cash rate — accrued profit may not be fully real, or tax is being deferred.",
             f"Tax paid {abs(tp) / tx:.0%} of P&L tax charge",
             "Deferred tax movement; tax disputes; refunds received.")

    # 7. Depreciation policy
    if t >= 1 and years[t].get("dep_rate") and years[t - 1].get("dep_rate"):
        d0, d1 = years[t - 1]["dep_rate"], years[t]["dep_rate"]
        if d1 < d0 * 0.8:
            flag("dep_policy", "medium", "Accounting policy", "Depreciation rate dropped sharply",
                 "A fall in depreciation relative to the asset base boosts profit. Check for useful-life extensions or policy changes.",
                 f"Dep / gross block {d0:.1f}% → {d1:.1f}%",
                 "Significant accounting policies — change in estimates of useful life / residual value; auditor emphasis of matter.")

    # 8. Debt
    debt, eq = b.debt(t), b.g("equity", t)
    ic = last.get("interest_cover")
    if ic is not None and ic < 1.5 and (b.interest(t) or 0) > 0:
        flag("int_cover", "high", "Solvency", "Interest barely covered by operating profit",
             "EBIT covers interest less than 1.5×. Any downturn can push the company into stress or default.",
             f"EBIT / interest = {ic:.2f}x",
             "Debt maturity profile; covenant breaches; credit-rating rationale (CRISIL/ICRA/CARE); any delays in servicing.")
    elif ic is not None and ic < 3 and (b.interest(t) or 0) > 0:
        flag("int_cover", "medium", "Solvency", "Thin interest coverage", "EBIT covers interest less than 3×.",
             f"EBIT / interest = {ic:.2f}x", "Borrowings note; credit-rating reports.")
    if debt and eq and eq > 0 and debt / eq > 1.5 and not profile.get("is_financial"):
        flag("leverage", "medium", "Solvency", "High debt to equity",
             "Balance sheet is highly leveraged for a non-financial company.", f"Debt / equity = {debt / eq:.2f}x",
             "Borrowings note; promoter pledge; guarantees given for group companies (contingent liabilities).")
    if t >= 1:
        avg_debt = _avg(debt, b.debt(t - 1))
        if avg_debt and avg_debt > 0.05 * (ta or 1) and b.interest(t):
            rate = b.interest(t) / avg_debt * 100
            if rate < 4:
                flag("debt_cost_low", "medium", "Solvency", "Implied borrowing cost is suspiciously low",
                     "Interest charged to P&L is very low relative to debt. Interest may be capitalised into assets (boosting profit) or debt may be understated during the year.",
                     f"Interest / avg debt = {rate:.1f}%",
                     "Borrowing-cost capitalisation in CWIP / PPE note; intra-year peak borrowings; related-party loans at nil interest.")
            elif rate > 16:
                flag("debt_cost_high", "medium", "Solvency", "Very expensive borrowing",
                     "Implied interest rate suggests reliance on costly lenders — a stress signal.",
                     f"Interest / avg debt = {rate:.1f}%", "Lender list; NBFC / ICD borrowings; credit rating.")
        dg = _growth(debt, b.debt(t - 1))
        rg = _growth(b.g("revenue", t), b.g("revenue", t - 1))
        if dg is not None and rg is not None and dg > 40 and dg > rg + 25 and debt and debt > 0.1 * (ta or 1):
            flag("debt_growth", "low", "Solvency", "Debt rising much faster than revenue",
                 "Borrowings are growing far ahead of the business.", f"Debt {dg:+.0f}% vs revenue {rg:+.0f}%",
                 "End-use of borrowings; capex plans; loans to related parties.")

    # 9. Intangibles / capitalisation
    gw = b.g("gw_intang", t)
    if gw is None and (b.g("goodwill", t) is not None or b.g("intangibles", t) is not None):
        gw = (b.g("goodwill", t) or 0) + (b.g("intangibles", t) or 0)
    if gw and ta and gw / ta > 0.25:
        flag("goodwill", "low", "Asset quality", "Goodwill & intangibles are a large share of assets",
             "Value depends on acquisition assumptions and impairment tests; capitalised development costs can hide expenses.",
             f"Goodwill + intangibles = {gw / ta:.0%} of assets",
             "Impairment-testing note (discount rate, growth assumptions); intangibles under development; R&D capitalisation policy.")
    if t >= 1:
        gw_p = b.g("gw_intang", t - 1)
        if gw_p is None and (b.g("goodwill", t - 1) is not None or b.g("intangibles", t - 1) is not None):
            gw_p = (b.g("goodwill", t - 1) or 0) + (b.g("intangibles", t - 1) or 0)
        ig, rg = _growth(gw, gw_p), _growth(b.g("revenue", t), b.g("revenue", t - 1))
        if ig is not None and rg is not None and ig > rg + 30 and gw and ta and gw / ta > 0.05 and not b.g("acquisitions", t):
            flag("capitalisation", "medium", "Accounting policy", "Intangibles growing fast without acquisitions",
                 "Possible capitalisation of operating costs (development, software, brand spend), which shifts expenses off the P&L.",
                 f"Intangibles {ig:+.0f}% vs revenue {rg:+.0f}%", "Intangible assets note; additions during the year; capitalisation policy.")

    # 10. CWIP / capex
    cwip, ppe = b.g("cwip", t), b.g("ppe_net", t)
    if cwip and ppe and cwip > 0.5 * ppe and cwip > 0.1 * (ta or 1):
        flag("cwip", "low", "Asset quality", "Large capital work-in-progress",
             "Big CWIP balances can park costs (and capitalised interest) that should be expensed; check ageing.",
             f"CWIP = {cwip / ppe:.0%} of net block", "CWIP ageing schedule (Schedule III); projects delayed > 1 year; capitalised borrowing cost.")
    caps = [b.capex(i) for i in rng]
    deps = [b.dep(i) for i in rng]
    cp = [(c, d) for c, d in zip(caps, deps) if c is not None and d]
    if len(cp) >= 3:
        r = sum(c for c, _ in cp) / sum(d for _, d in cp)
        fcfs = [b.fcf(i) for i in rng if b.fcf(i) is not None]
        if r > 3 and fcfs and sum(fcfs) < 0:
            flag("capex_heavy", "low", "Cash flow", "Persistent heavy capex with negative free cash flow",
                 "Capex has run far above depreciation for years and free cash flow is negative in aggregate.",
                 f"Σ capex / Σ depreciation = {r:.1f}x; Σ FCF negative", "Capex plan, funding mix and returns on new capacity.")

    # 11. Dilution
    if t >= 1:
        s1 = b.g("shares", t) or b.g("shares_dil", t)
        s0 = b.g("shares", t - 1) or b.g("shares_dil", t - 1)
        sg = _growth(s1, s0)
        if sg is not None and sg > 5:
            flag("dilution", "low", "Shareholders", "Equity dilution", "Share count rose meaningfully.",
                 f"Shares {sg:+.1f}% YoY", "Preferential allotments / warrants to promoters; QIP pricing; ESOP expense.")

    # 12. Recurring "one-offs"
    unus = [b.g("unusual", i) for i in rng]
    nz = [u for u in unus if u is not None and abs(u) > 0.05 * abs(b.g("pat", t) or 1)]
    if len(nz) >= 3:
        flag("recurring_oneoffs", "medium", "Earnings quality", "\"One-off\" items recur almost every year",
             "Exceptional / unusual items that appear year after year are arguably part of normal business; treat adjusted profit with caution.",
             f"Material unusual items in {len(nz)} of {len(unus)} years", "Exceptional items note each year — nature, recurrence, whether gains or losses.")

    # 13. Margin vs receivables (revenue pushed)
    if t >= 1 and years[t].get("gross_margin") is not None and years[t - 1].get("gross_margin") is not None:
        if years[t]["gross_margin"] - years[t - 1]["gross_margin"] > 8 and (years[t].get("dso") or 0) > (years[t - 1].get("dso") or 1e9):
            flag("margin_jump", "low", "Revenue quality", "Gross margin jumped while collections slowed",
                 "A sudden margin expansion together with rising receivable days deserves explanation.",
                 f"GM {years[t - 1]['gross_margin']:.1f}% → {years[t]['gross_margin']:.1f}%", "Segment results; product mix; pricing disclosures in MD&A.")

    # 14. Governance proxies from Yahoo (ISS scores, 1 = low risk, 10 = high)
    ar = profile.get("auditor_risk")
    if ar is not None and ar >= 8:
        flag("iss_audit", "low", "Governance", "High audit-risk governance score",
             "Third-party governance score (ISS QualityScore) rates audit risk as high.", f"Audit risk score {int(ar)}/10",
             "Auditor tenure, non-audit fees, auditor changes, qualifications in the audit report.")
    return flags


# ----------------------------------------------------------------------------- bank / NBFC mode

def financial_company(b: Book, t, years):
    flags = []
    if t is None:
        return flags
    ta, eq, pat = b.g("total_assets", t), b.g("equity", t), b.g("pat", t)
    lev = _div(ta, eq)
    if lev and lev > 14:
        flags.append({"id": "fin_lev", "level": "medium", "area": "Solvency", "title": "High balance-sheet leverage",
                      "detail": "Assets are more than 14× equity — thin loss-absorbing capital.", "evidence": f"Assets / equity = {lev:.1f}x",
                      "verify": "Capital adequacy (CRAR / Tier-1) in annual report and quarterly investor presentation."})
    if t >= 1:
        ag = _growth(ta, b.g("total_assets", t - 1))
        if ag is not None and ag > 35:
            flags.append({"id": "fin_growth", "level": "medium", "area": "Asset quality", "title": "Very rapid balance-sheet growth",
                          "detail": "Fast loan-book growth often precedes asset-quality problems.", "evidence": f"Total assets {ag:+.0f}% YoY",
                          "verify": "GNPA / NNPA trend, stage-2 & stage-3 assets, restructured book, provision coverage ratio."})
    roa = _div(pat, ta)
    if roa is not None and roa < 0.005:
        flags.append({"id": "fin_roa", "level": "low", "area": "Profitability", "title": "Very low return on assets",
                      "detail": "ROA under 0.5%.", "evidence": f"ROA = {roa * 100:.2f}%", "verify": "Credit cost, NIM and cost-to-income trends."})
    return flags


# ----------------------------------------------------------------------------- composite

LEVEL_POINTS = {"high": 14, "medium": 7, "low": 3}


def composite(flags, models, coverage):
    score = sum(LEVEL_POINTS.get(f["level"], 0) for f in flags)
    reasons = []
    m = models.get("beneish", {})
    if m.get("available"):
        if m["zone"] == "high":
            score += 16 if m["confidence"] != "low" else 8
            reasons.append(f"Beneish M {m['score']} in manipulator zone")
        elif m["zone"] == "grey":
            score += 6
            reasons.append(f"Beneish M {m['score']} in grey zone")
    z = models.get("altman", {})
    if z.get("available") and z["zone"] == "high":
        score += 10
        reasons.append(f"Altman Z'' {z['score']} in distress zone")
    p = models.get("piotroski", {})
    if p.get("available") and p["score"] <= 3:
        score += 8
        reasons.append(f"Piotroski F {p['score']}/{p['out_of']} weak")
    c = models.get("montier", {})
    if c.get("available") and c["score"] >= 4:
        score += 8
        reasons.append(f"Montier C {c['score']}/{c['out_of']}")
    score = min(100, score)
    grade = "Low" if score <= 20 else "Moderate" if score <= 40 else "Elevated" if score <= 60 else "High"
    return {"score": score, "grade": grade, "model_reasons": reasons, "data_coverage": coverage,
            "caution": "Low data coverage — a low score is weak evidence." if coverage < 60 else None}


def analyse(company):
    b = Book(company["annual"])
    profile = company["profile"]
    t = b.latest()
    years = yearly_metrics(b)
    core_fields = ["revenue", "cogs", "pat", "cfo", "total_assets", "current_assets", "current_liab", "equity",
                   "receivables", "inventory", "ppe_net", "dep", "capex", "pbt", "tax", "ebit", "total_debt", "payables"]
    have = sum(1 for k in core_fields if t is not None and (b.g(k, t) is not None or (k == "dep" and b.dep(t) is not None)
                                                            or (k == "ebit" and b.ebit(t) is not None)
                                                            or (k == "total_debt" and b.debt(t) is not None)))
    coverage = round(100 * have / len(core_fields))
    if profile.get("is_financial"):
        models = {
            "beneish": {"available": False, "reason": "Not applicable to banks / NBFCs / insurers."},
            "altman": {"available": False, "reason": "Not applicable to lenders (deposits & borrowings are their raw material)."},
            "piotroski": piotroski(b, t) if t is not None else {"available": False},
            "montier": {"available": False, "reason": "Not applicable to financial companies."},
        }
        flags = financial_company(b, t, years)
        flags.append({"id": "fin_scope", "level": "info", "area": "Scope", "title": "Financial-company mode",
                      "detail": "Industrial forensic models do not apply to lenders. Asset quality needs data not in standard statements.",
                      "evidence": f"Sector: {profile.get('sector')} / {profile.get('industry')}",
                      "verify": "GNPA, NNPA, PCR, CRAR, restructured & SMA-2 book, ALM gaps, RBI inspection observations, divergence disclosures."})
    else:
        models = {"beneish": beneish(b, t), "piotroski": piotroski(b, t) if t is not None else {"available": False},
                  "altman": altman(b, t) if t is not None else {"available": False}, "montier": montier(b, t)}
        flags = red_flags(b, t, years, profile)
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    flags.sort(key=lambda f: order.get(f["level"], 9))
    return {"latest_period": b.periods[t] if t is not None else None, "years": years, "models": models,
            "flags": flags, "risk": composite(flags, models, coverage)}
