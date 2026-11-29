import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from qsi import data, adjusted
for s in sys.argv[1:]:
    co = data._fetch_live(s + ".NS")
    i = co["annual"]["is"]
    print("==", s, co["annual"]["periods"], "price", co["profile"]["price"], "shares", co["profile"]["shares_out"])
    for k in ("pat","pbt","tax","unusual","special","tax_unusual","tax_rate_calc","normalized_income","other_nonop","interest_inc","shares_dil","eps_dil"):
        print(f"  {k:18}", [None if v is None else round(v/1e7,1) if abs(v) > 1e5 else round(v,4) for v in i.get(k, [])])
    for r in adjusted.bridge(co)["rows"][-2:]:
        print("  bridge", r["period"], {k: (round(v/1e7,1) if isinstance(v,(int,float)) and abs(v)>1e5 else (round(v,3) if isinstance(v,float) else v)) for k,v in r.items() if k in ("reported_pat","unusual_pretax","unusual_tax","unusual_after_tax","adjusted_pat","core_pat","shares","adjusted_eps","tax_rate")})
