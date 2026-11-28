"""AI analyst layer.

Providers (both have free tiers; quotas and terms are set by the provider and can change):
  - gemini : Google AI Studio key  (https://aistudio.google.com/apikey)
  - openai : any OpenAI-compatible endpoint, default Groq (https://console.groq.com/keys)

The model only sees the computed numbers, flags and filing tags we pass in, and is told to
cite them and not invent figures. If no key is configured, a deterministic rules-based
narrative is returned so the app always works.
"""
import json

import requests

from . import config

SYSTEM = """You are a senior forensic accountant and equity analyst covering Indian listed companies (NSE/BSE).
You receive a JSON dossier computed from the company's published statements: yearly ratios, forensic model
scores (Beneish M, Piotroski F, Altman Z''-EM, Montier C), rule-based red flags with evidence, an earnings bridge
(reported -> adjusted -> core PAT), valuation inputs and tagged exchange announcements.

Rules:
- Use ONLY numbers present in the dossier. If something is missing, say it is missing. Never invent figures.
- Money values in the dossier are in INR crore unless stated.
- Red flags are investigation prompts. Never state or imply fraud or misconduct as fact.
- Be specific and Indian-context aware: Schedule III, CARO 2020, related-party (Ind AS 24), SEBI LODR, promoter pledges,
  auditor rotation, key audit matters, contingent liabilities, ECL provisioning, CWIP ageing.
- Write for an experienced investor on a phone: short paragraphs, tight bullets, no fluff.
"""

REPORT_PROMPT = """Write a forensic research note with these sections (use markdown headings ##):
## Verdict
One paragraph: overall earnings-quality and balance-sheet risk (Low / Moderate / Elevated / High) and the 2-3 reasons.
## Earnings quality
Cash conversion, accruals, other-income dependence, exceptional items. Reference the adjusted vs reported PAT bridge.
## Balance sheet & solvency
## Red flags ranked
Most important first, each with the evidence number and why it matters.
## What to verify in the annual report
A precise checklist of notes/schedules to read for THIS company (not generic).
## Adjusted earnings view
Which PAT figure best represents sustainable earnings and the resulting P/E.
## Valuation sanity check
Use the valuation block (P/E on reported/adjusted/core EPS, reverse-DCF implied growth if present).

DOSSIER:
"""


def _cr(v):
    return None if v is None else round(v / 1e7, 2)


def build_dossier(company, forensic, bridge, filings=None, valuation=None):
    p = company["profile"]
    years = []
    for y in forensic["years"][-5:]:
        years.append({k: (_cr(v) if k in ("revenue", "pat", "cfo", "fcf", "ebit", "debt", "equity", "total_assets") else
                          (round(v, 2) if isinstance(v, float) else v)) for k, v in y.items()})
    br = []
    for r in bridge["rows"][-4:]:
        br.append({"period": r["period"], "reported_pat_cr": _cr(r["reported_pat"]), "unusual_after_tax_cr": _cr(r["unusual_after_tax"]),
                   "adjusted_pat_cr": _cr(r["adjusted_pat"]), "core_pat_cr": _cr(r["core_pat"]),
                   "adjusted_eps": round(r["adjusted_eps"], 2) if r["adjusted_eps"] else None,
                   "cfo_to_adjusted": round(r["cfo_to_adjusted"], 2) if r["cfo_to_adjusted"] else None})
    d = {
        "company": p.get("name"), "symbol": company["symbol"], "sector": p.get("sector"), "industry": p.get("industry"),
        "is_financial_company": p.get("is_financial"),
        "price": p.get("price"), "market_cap_cr": _cr(p.get("market_cap")), "trailing_pe": p.get("trailing_pe"),
        "pb": p.get("pb"), "ev_ebitda": p.get("ev_ebitda"),
        "promoter_or_insider_holding_pct": round(p["insider_pct"] * 100, 1) if p.get("insider_pct") else None,
        "forensic_risk": forensic["risk"],
        "models": {k: {kk: vv for kk, vv in v.items() if kk in ("available", "score", "out_of", "zone", "label", "components", "elevated", "imputed", "confidence", "reason")}
                   for k, v in forensic["models"].items()},
        "red_flags": [{k: f[k] for k in ("level", "area", "title", "evidence", "verify")} for f in forensic["flags"]],
        "yearly": years, "earnings_bridge": br, "bridge_notes": bridge.get("notes"),
        "pe_on_eps": {k: (round(v, 1) if v else None) for k, v in bridge.get("valuation", {}).items()},
        "data_missing_fields": company["meta"].get("missing", [])[:25],
    }
    if valuation:
        d["valuation_client"] = valuation
    if filings:
        d["exchange_filings"] = {
            "summary": filings.get("summary"),
            "flagged": [{"date": a["date"], "subject": a["subject"][:160], "tags": [t["category"] for t in a["tags"]]}
                        for a in filings.get("announcements", []) if a["level"] in ("high", "medium")][:20],
            "pledge": filings.get("pledge"), "errors": filings.get("errors"),
        }
    return d


def _resolve(overrides):
    o = overrides or {}
    provider = (o.get("provider") or config.AI_PROVIDER or "gemini").lower()
    if provider == "openai":
        return provider, (o.get("key") or config.OPENAI_API_KEY), (o.get("model") or config.OPENAI_MODEL), (o.get("base_url") or config.OPENAI_BASE_URL)
    return "gemini", (o.get("key") or config.GEMINI_API_KEY), (o.get("model") or config.GEMINI_MODEL), None


def available(overrides=None):
    _, key, _, _ = _resolve(overrides)
    return bool(key)


_model_cache = {}


def _discover_gemini_model(key):
    if key in _model_cache:
        return _model_cache[key]
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": key},
                         params={"pageSize": 200}, timeout=20)
        names = [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])]
        bad = ("image", "tts", "live", "audio", "embed", "preview", "exp", "lite")
        flash = [n for n in names if "flash" in n and not any(b in n for b in bad)]
        pick = sorted(flash, reverse=True)[0] if flash else (names[0] if names else None)
        _model_cache[key] = pick
        return pick
    except Exception:
        return None


def _call(messages, overrides=None, max_tokens=3000):
    provider, key, model, base = _resolve(overrides)
    if not key:
        raise RuntimeError("No AI key configured")
    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                    for m in messages if m["role"] != "system"]
        body = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents,
                "generationConfig": {"temperature": 0.25, "maxOutputTokens": max_tokens}}
        r = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=90)
        if r.status_code == 404:  # model retired/renamed: discover a current Flash model and retry once
            alt = _discover_gemini_model(key)
            if alt and alt != model:
                model = alt
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                r = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=90)
        if r.status_code >= 400:
            raise RuntimeError(f"Gemini error {r.status_code}: {r.text[:300]}")
        j = r.json()
        try:
            return "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"]), f"Gemini · {model}"
        except Exception:
            raise RuntimeError(f"Gemini returned no text: {json.dumps(j)[:300]}")
    url = base.rstrip("/") + "/chat/completions"
    body = {"model": model, "temperature": 0.25, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": SYSTEM}] + [m for m in messages if m["role"] != "system"]}
    r = requests.post(url, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=90)
    if r.status_code >= 400:
        raise RuntimeError(f"AI provider error {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"], f"{model}"


def report(dossier, overrides=None):
    if not available(overrides):
        return {"text": rules_narrative(dossier), "engine": "Built-in rules engine (add a free AI key in Settings for a full AI note)"}
    try:
        text, engine = _call([{"role": "user", "content": REPORT_PROMPT + json.dumps(dossier, default=str)}], overrides)
        return {"text": text, "engine": engine}
    except Exception as e:
        return {"text": rules_narrative(dossier) + f"\n\n> AI provider failed: {e}", "engine": "Built-in rules engine (AI fallback)"}


def chat(dossier, history, question, overrides=None):
    if not available(overrides):
        return {"text": "Add a free Gemini or Groq API key in Settings to ask follow-up questions.", "engine": "none"}
    msgs = [{"role": "user", "content": "Company dossier for this conversation:\n" + json.dumps(dossier, default=str)},
            {"role": "assistant", "content": "Understood. I will answer only from this dossier."}]
    for h in (history or [])[-8:]:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            msgs.append({"role": h["role"], "content": str(h["content"])[:4000]})
    msgs.append({"role": "user", "content": question[:2000]})
    try:
        text, engine = _call(msgs, overrides, max_tokens=1500)
        return {"text": text, "engine": engine}
    except Exception as e:
        return {"text": f"AI provider failed: {e}", "engine": "error"}


def rules_narrative(d):
    risk = d.get("forensic_risk", {})
    flags = d.get("red_flags", [])
    m = d.get("models", {})
    out = [f"## Verdict",
           f"Forensic risk score **{risk.get('score')} / 100 ({risk.get('grade')})** for {d.get('company')} based on {risk.get('data_coverage')}% data coverage."]
    if risk.get("model_reasons"):
        out.append("Model signals: " + "; ".join(risk["model_reasons"]) + ".")
    out.append("\n## Models")
    for k, label in (("beneish", "Beneish M"), ("piotroski", "Piotroski F"), ("altman", "Altman Z''"), ("montier", "Montier C")):
        v = m.get(k, {})
        out.append(f"- **{label}:** " + (f"{v.get('score')} — {v.get('label')}" if v.get("available") else f"n/a ({v.get('reason', 'insufficient data')})"))
    br = d.get("earnings_bridge") or []
    if br:
        last = br[-1]
        out.append("\n## Earnings bridge (latest year)")
        out.append(f"Reported PAT ₹{last['reported_pat_cr']} Cr → Adjusted ₹{last['adjusted_pat_cr']} Cr → Core ₹{last['core_pat_cr']} Cr.")
    real = [f for f in flags if f["level"] in ("high", "medium", "low")]
    out.append("\n## Red flags ranked")
    if real:
        for f in real:
            out.append(f"- **[{f['level'].upper()}] {f['title']}** — {f['evidence']}. Verify: {f['verify']}")
    else:
        out.append("- No rule triggered on available data. This is not a clean bill of health.")
    fl = (d.get("exchange_filings") or {}).get("flagged") or []
    if fl:
        out.append("\n## Exchange filings flagged")
        for a in fl[:8]:
            out.append(f"- {a['date']}: {a['subject']} ({', '.join(a['tags'])})")
    out.append("\n## Always check")
    out.append("- Auditor's report: opinion, Key Audit Matters, CARO 2020 remarks\n- Related-party transactions note (Ind AS 24)\n"
               "- Contingent liabilities & guarantees for group companies\n- Promoter pledge and shareholding changes")
    return "\n".join(out)
