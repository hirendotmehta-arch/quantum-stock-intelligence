"""Quantum Stock Intelligence — Flask server + PWA host.

Local:   python app.py            (or double-click START_HERE.bat on Windows)
Render:  gunicorn app:app         (see render.yaml)
"""
import os
import re
import time
from functools import wraps

import requests
from flask import Flask, jsonify, request, send_from_directory

from qsi import adjusted, ai, cache, config, data, filings, forensic, scanner, universe

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.json.sort_keys = False
SYMBOL_RX = re.compile(r"^[A-Z0-9&\-\.]{1,25}$")
APP_VERSION = "2.0.0"


def require_pin(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if config.APP_PIN and request.headers.get("X-App-Pin", "") != config.APP_PIN:
            return jsonify({"error": "PIN required", "pin_required": True}), 401
        return fn(*a, **kw)
    return wrapper


def _symbol():
    s = (request.args.get("s") or (request.get_json(silent=True) or {}).get("symbol") or "").strip().upper()
    if s.endswith(".NS"):
        s = s[:-3]
    if not SYMBOL_RX.match(s):
        return None
    return s


def _ai_overrides():
    h = request.headers
    o = {"provider": h.get("X-AI-Provider"), "key": h.get("X-AI-Key"), "model": h.get("X-AI-Model"),
         "base_url": h.get("X-AI-Base")}
    return {k: v for k, v in o.items() if v}


def _yahoo(sym):
    return sym if sym.endswith(".BO") else universe.yahoo_symbol(sym)


def _full(sym, force=False):
    co = data.fetch_company(_yahoo(sym), force=force)
    return co, forensic.analyse(co), adjusted.bridge(co)


# ----------------------------------------------------------------------------- pages

@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/sw.js")
def sw():
    resp = send_from_directory("static", "sw.js", mimetype="application/javascript")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


@app.get("/manifest.webmanifest")
def manifest():
    return send_from_directory("static", "manifest.webmanifest", mimetype="application/manifest+json")


# ----------------------------------------------------------------------------- api

@app.get("/api/health")
def health():
    return jsonify({"ok": True, "version": APP_VERSION, "universe": universe.size(),
                    "ai_server_key": ai.available(), "ai_provider": config.AI_PROVIDER,
                    "pin_required": bool(config.APP_PIN), "scan_running": scanner.state["running"]})


@app.get("/api/auth/check")
@require_pin
def api_auth_check():
    return jsonify({"ok": True})


@app.get("/api/search")
@require_pin
def api_search():
    q = request.args.get("q", "")[:60]
    return jsonify({"results": universe.search(q)})


@app.get("/api/company")
@require_pin
def api_company():
    sym = _symbol()
    if not sym:
        return jsonify({"error": "Invalid symbol"}), 400
    try:
        co, f, br = _full(sym, force=request.args.get("refresh") == "1")
    except Exception as e:
        return jsonify({"error": f"Could not load {sym}: {str(e)[:200]}"}), 502
    return jsonify({"company": co, "forensic": f, "bridge": br})


@app.get("/api/filings")
@require_pin
def api_filings():
    sym = _symbol()
    if not sym:
        return jsonify({"error": "Invalid symbol"}), 400
    return jsonify(filings.fetch(sym))


@app.post("/api/ai/report")
@require_pin
def api_ai_report():
    sym = _symbol()
    if not sym:
        return jsonify({"error": "Invalid symbol"}), 400
    body = request.get_json(silent=True) or {}
    try:
        co, f, br = _full(sym)
    except Exception as e:
        return jsonify({"error": str(e)[:200]}), 502
    fl = filings.fetch(sym) if body.get("include_filings", True) else None
    dossier = ai.build_dossier(co, f, br, fl, body.get("valuation"))
    if body.get("user_adjustments"):
        dossier["user_adjustments_from_annual_report"] = body["user_adjustments"][:30]
    return jsonify(ai.report(dossier, _ai_overrides()))


@app.post("/api/ai/chat")
@require_pin
def api_ai_chat():
    sym = _symbol()
    body = request.get_json(silent=True) or {}
    if not sym or not body.get("question"):
        return jsonify({"error": "symbol and question required"}), 400
    co, f, br = _full(sym)
    fl = cache.get(f"filings:{sym}")
    dossier = ai.build_dossier(co, f, br, fl, body.get("valuation"))
    return jsonify(ai.chat(dossier, body.get("history"), body["question"], _ai_overrides()))


_scan_remote = {"ts": 0, "payload": None}


@app.get("/api/screener")
@require_pin
def api_screener():
    if config.SCAN_URL:
        if time.time() - _scan_remote["ts"] > 3600 or _scan_remote["payload"] is None:
            try:
                r = requests.get(config.SCAN_URL, timeout=30)
                r.raise_for_status()
                _scan_remote.update(ts=time.time(), payload=r.json())
            except Exception:
                pass
        if _scan_remote["payload"]:
            return jsonify({**_scan_remote["payload"], "source": "nightly scan (remote)"})
    if config.SCAN_JSON.exists():
        import json
        return app.response_class(config.SCAN_JSON.read_text(encoding="utf-8"), mimetype="application/json")
    return jsonify({"rows": [], "generated_at": None,
                    "message": "No scan yet. Run 'python scan.py' on your PC or enable the nightly GitHub Action."})


@app.post("/api/scan/start")
@require_pin
def api_scan_start():
    body = request.get_json(silent=True) or {}
    lim = body.get("limit")
    ok = scanner.start_background(limit=int(lim) if lim else None, workers=int(body.get("workers", 3)))
    return jsonify({"started": ok, "state": scanner.state})


@app.get("/api/scan/status")
@require_pin
def api_scan_status():
    return jsonify(scanner.state)


@app.post("/api/universe/refresh")
@require_pin
def api_universe_refresh():
    n = universe.refresh_from_nse()
    return jsonify({"saved": n, "universe": universe.size(),
                    "message": None if n else "NSE master file not reachable from this server; keeping the current list."})


universe.maybe_refresh_in_background()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5055))
    print(f"\n  Quantum Stock Intelligence v{APP_VERSION}")
    print(f"  Open on this PC:   http://127.0.0.1:{port}")
    print(f"  Open on phone:     http://<this-PC-IP>:{port}  (same Wi-Fi)\n")
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
