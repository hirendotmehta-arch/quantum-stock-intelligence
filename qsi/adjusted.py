"""Reported → Adjusted earnings bridge.

Three layers, each shown separately so nothing is silently changed:
  1. Reported PAT (attributable to shareholders), as filed.
  2. Adjusted PAT  = Reported PAT − after-tax exceptional / unusual items.
  3. Core PAT      = Adjusted PAT − after-tax other non-operating income (and optionally
                     treasury interest income). Shows what the operating business alone earns.
User-entered adjustments (from annual-report notes) are layered on top in the app and kept
on the device with their reason and source.

Sign convention (as Yahoo reports): unusual items > 0 are gains (we subtract them),
< 0 are charges (we add them back).
"""


def _tax_rate(is_, i):
    r = (is_.get("tax_rate_calc") or [None] * (i + 1))[i]
    if r is not None and 0 <= r <= 0.5:
        return r, "provider"
    pbt = (is_.get("pbt") or [None] * (i + 1))[i]
    tax = (is_.get("tax") or [None] * (i + 1))[i]
    if pbt and pbt > 0 and tax is not None:
        r = tax / pbt
        if 0 <= r <= 0.45:
            return r, "effective"
    return 0.25, "assumed 25%"


def _g(series, key, i):
    arr = series.get(key) or []
    return arr[i] if 0 <= i < len(arr) else None


def _shares(is_, i, pat, shares_out):
    """Pick a trustworthy share count. Yahoo's 'Diluted Average Shares' is occasionally off by
    orders of magnitude, so cross-check it against PAT / reported EPS and the current count."""
    dil = _g(is_, "shares_dil", i)
    eps = _g(is_, "eps_dil", i) or _g(is_, "eps_basic", i)
    implied = pat / eps if pat and eps else None

    def near(a, b, tol):
        return a and b and a > 0 and b > 0 and (1 / tol) <= a / b <= tol

    if near(dil, implied, 1.25) or near(dil, shares_out, 2.0):
        return dil
    if near(implied, shares_out, 2.0):
        return implied
    return shares_out or dil or implied


def bridge(company):
    a = company["annual"]
    is_ = a["is"]
    periods = a["periods"]
    profile = company["profile"]
    rows = []
    for i, p in enumerate(periods):
        pat = _g(is_, "pat", i)
        if pat is None:
            continue
        rate, rate_src = _tax_rate(is_, i)
        unusual = _g(is_, "unusual", i)
        if unusual is None:
            parts = [_g(is_, k, i) for k in ("special", "gain_sec", "gain_ppe", "writeoff", "impairment")]
            parts = [x for x in parts if x is not None]
            unusual = sum(parts) if parts else None
        tax_unusual = _g(is_, "tax_unusual", i)
        if unusual is not None:
            unusual_tax = tax_unusual if tax_unusual is not None else unusual * rate
            unusual_after = unusual - unusual_tax
        else:
            unusual_tax = unusual_after = None
        disc = _g(is_, "disc_ops", i)  # already after tax
        adjusted = pat - (unusual_after or 0) - (disc or 0)

        other = _g(is_, "other_nonop", i)
        int_inc = _g(is_, "interest_inc", i)
        other_after = other * (1 - rate) if other is not None else None
        int_after = int_inc * (1 - rate) if int_inc is not None else None
        core = adjusted - (other_after or 0)
        core_ex_treasury = core - (int_after or 0)

        shares = _shares(is_, i, pat, profile.get("shares_out"))
        cfo = _g(a["cf"], "cfo", i)
        rows.append({
            "period": p,
            "reported_pat": pat,
            "unusual_pretax": unusual, "unusual_tax": unusual_tax, "unusual_after_tax": unusual_after,
            "discontinued_ops": disc,
            "adjusted_pat": adjusted,
            "other_nonop_after_tax": other_after, "interest_income_after_tax": int_after,
            "core_pat": core, "core_pat_ex_treasury": core_ex_treasury,
            "provider_normalized": _g(is_, "normalized_income", i),
            "tax_rate": rate, "tax_rate_source": rate_src,
            "shares": shares,
            "reported_eps": pat / shares if shares else None,
            "adjusted_eps": adjusted / shares if shares else None,
            "core_eps": core / shares if shares else None,
            "cfo": cfo,
            "cfo_to_adjusted": cfo / adjusted if cfo is not None and adjusted and adjusted > 0 else None,
            "gap_pct": (adjusted - pat) / abs(pat) * 100 if pat else None,
        })
    latest = rows[-1] if rows else None
    price = profile.get("price")
    val = {}
    if latest and price:
        for k in ("reported_eps", "adjusted_eps", "core_eps"):
            e = latest.get(k)
            val[k.replace("_eps", "_pe")] = price / e if e and e > 0 else None
    notes = []
    if latest:
        if latest["gap_pct"] is not None and abs(latest["gap_pct"]) > 10:
            g = latest["gap_pct"]
            notes.append(f"Exceptional items {'inflated' if g < 0 else 'depressed'} latest-year reported profit by about "
                         f"{abs(g):.0f}% — read the exceptional-items note.")
        if latest["core_pat"] is not None and latest["adjusted_pat"] and latest["adjusted_pat"] > 0:
            share = 1 - latest["core_pat"] / latest["adjusted_pat"]
            if share > 0.25:
                notes.append(f"About {share:.0%} of adjusted profit comes from other non-operating income.")
        if latest["provider_normalized"] is not None and latest["adjusted_pat"]:
            diff = (latest["provider_normalized"] - latest["adjusted_pat"]) / abs(latest["adjusted_pat"]) * 100
            if abs(diff) > 15:
                notes.append(f"Yahoo's own 'Normalized Income' differs from our adjusted PAT by {diff:+.0f}% — definitions differ; check the source notes.")
    return {"rows": rows, "valuation": val, "notes": notes,
            "method": "Adjusted = Reported − after-tax unusual items − discontinued operations. Core = Adjusted − after-tax other non-operating income. "
                      "Tax on unusual items uses the provider's figure when available, otherwise the effective rate (fallback 25%)."}
