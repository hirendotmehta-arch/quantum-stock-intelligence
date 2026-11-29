/* Quantum Stock Intelligence — PWA client */
"use strict";
const $ = (id) => document.getElementById(id);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const LS = {
  get(k, d) { try { const v = localStorage.getItem("qsi." + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("qsi." + k, JSON.stringify(v)); } catch (e) { pruneCache(); try { localStorage.setItem("qsi." + k, JSON.stringify(v)); } catch {} } },
  del(k) { try { localStorage.removeItem("qsi." + k); } catch {} },
};
const state = { sym: null, rep: null, tab: "overview", filings: null, chat: [], scan: null, health: null };

/* ---------------- formatting ---------------- */
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isNum = (v) => v !== null && v !== undefined && Number.isFinite(Number(v));
const nf = (v, d = 1) => isNum(v) ? Number(v).toLocaleString("en-IN", { maximumFractionDigits: d, minimumFractionDigits: 0 }) : "—";
const cr = (v, d = 0) => isNum(v) ? nf(v / 1e7, Math.abs(v / 1e7) < 100 ? 1 : d) : "—";
const pct = (v, d = 1) => isNum(v) ? `${nf(v, d)}%` : "—";
const x = (v, d = 2) => isNum(v) ? `${nf(v, d)}x` : "—";
const rupee = (v) => isNum(v) ? "₹" + nf(v, 2) : "—";
const signCls = (v) => !isNum(v) ? "" : v < 0 ? "neg" : "";
function toast(msg, ms = 2600) { const t = $("toast"); t.textContent = msg; t.classList.remove("hidden"); clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.add("hidden"), ms); }

/* ---------------- api ---------------- */
function headers() {
  const s = LS.get("settings", {});
  const h = { "Content-Type": "application/json" };
  if (s.pin) h["X-App-Pin"] = s.pin;
  if (s.key) { h["X-AI-Key"] = s.key; h["X-AI-Provider"] = s.provider || "gemini"; }
  if (s.model) h["X-AI-Model"] = s.model;
  if (s.base) h["X-AI-Base"] = s.base;
  return h;
}
async function api(path, opts = {}) {
  const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), path.startsWith("/api/ai") ? 120000 : 75000);
  let r;
  try { r = await fetch(path, { ...opts, signal: ctl.signal, headers: { ...headers(), ...(opts.headers || {}) } }); }
  catch (e) { throw new Error(e.name === "AbortError" ? "Server took too long (it may be waking up). Try again in a minute." : "Server not reachable — check internet."); }
  finally { clearTimeout(timer); }
  let d = {};
  try { d = await r.json(); } catch {}
  if (r.status === 401 && d.pin_required) { showPin(LS.get("settings", {}).pin ? "That PIN was not accepted. Try again." : ""); throw new Error("PIN required"); }
  if (!r.ok) throw new Error(d.error || `Request failed (${r.status})`);
  return d;
}

/* ---------------- navigation ---------------- */
const VIEWS = ["home", "report", "screener", "watch", "settings"];
function show(view) {
  VIEWS.forEach((v) => $("view-" + v).classList.toggle("hidden", v !== view));
  $$(".bottomnav button").forEach((b) => b.classList.toggle("on", b.dataset.go === view || (view === "report" && b.dataset.go === "home")));
  $("backBtn").classList.toggle("hidden", view !== "report");
  window.scrollTo(0, 0);
}
function go(view) { location.hash = view; }
function route() {
  const h = decodeURIComponent(location.hash.slice(1) || "home");
  if (h.startsWith("r/")) {
    const [, sym, tab] = h.split("/");
    show("report");
    if (sym !== state.sym || !state.rep) loadReport(sym, false, tab || "overview");
    else setTab(tab || "overview");
    return;
  }
  const v = VIEWS.includes(h) ? h : "home";
  show(v);
  if (v === "home") renderHome();
  if (v === "screener") loadScreener();
  if (v === "watch") renderWatch();
  if (v === "settings") renderSettings();
}
window.addEventListener("hashchange", route);
$$(".bottomnav button, [data-go]").forEach((b) => b.addEventListener("click", () => go(b.dataset.go)));
$("backBtn").onclick = () => (history.length > 1 ? history.back() : go("home"));
$("brand").onclick = () => go("home");
const openSym = (sym, tab = "overview") => { location.hash = `r/${encodeURIComponent(sym)}/${tab}`; };

/* ---------------- home & search ---------------- */
let searchTimer;
$("q").addEventListener("input", () => {
  clearTimeout(searchTimer);
  const q = $("q").value.trim();
  if (!q) { $("results").innerHTML = ""; return; }
  searchTimer = setTimeout(async () => {
    try {
      const d = await api(`/api/search?q=${encodeURIComponent(q)}`);
      $("results").innerHTML = d.results.length ? d.results.map((r) =>
        `<div class="res" data-sym="${esc(r.symbol)}"><div><b>${esc(r.name)}</b><small>${esc(r.symbol)} · ${esc(r.board || "NSE")}</small></div><span class="muted">›</span></div>`).join("")
        : `<div class="res"><div><b>No match</b><small>Try the NSE symbol, e.g. TCS or DEEPAKNTR</small></div></div>`;
      $$(".res[data-sym]").forEach((el) => el.onclick = () => { $("q").value = ""; $("results").innerHTML = ""; openSym(el.dataset.sym); });
    } catch (e) { $("results").innerHTML = `<div class="res"><small>${esc(e.message)}</small></div>`; }
  }, 220);
});
$("q").addEventListener("keydown", (e) => { if (e.key === "Enter") { const f = $(".res[data-sym]") || document.querySelector(".res[data-sym]"); if (f) f.click(); } });

function renderHome() {
  const rec = LS.get("recent", []);
  $("recent").innerHTML = rec.length ? rec.map((r) => `<button class="chip" data-sym="${esc(r.symbol)}">${esc(r.symbol)}${isNum(r.risk) ? ` · <span class="grade-${r.grade}">${r.risk}</span>` : ""}</button>`).join("") : `<span class="muted small">Search a company to begin.</span>`;
  $$("#recent [data-sym]").forEach((b) => b.onclick = () => openSym(b.dataset.sym));
  $("homeWatch").innerHTML = watchRows(LS.get("watch", []).slice(0, 5)) || `<p class="muted small">Tap ☆ on any report to add it here.</p>`;
  bindRows($("homeWatch"));
  if (state.health) $("universeInfo").textContent = `${nf(state.health.universe.count, 0)} NSE companies searchable (${state.health.universe.source})`;
}
function watchRows(list) {
  return list.map((w) => `<div class="srow" data-sym="${esc(w.symbol)}"><div><b>${esc(w.symbol)}</b><div class="muted small">${esc(w.name || "")}</div></div>
    <div class="score"><strong class="grade-${w.grade || ""}">${isNum(w.risk) ? w.risk : "—"}</strong><span class="muted small">${esc(w.grade || "risk")}</span></div></div>`).join("");
}
function bindRows(el) { $$("[data-sym]", el).forEach((r) => r.onclick = () => openSym(r.dataset.sym)); }
function renderWatch() { const w = LS.get("watch", []); $("watchList").innerHTML = watchRows(w) || `<p class="muted small">Empty. Tap ☆ on any company report.</p>`; bindRows($("watchList")); }

/* ---------------- report ---------------- */
async function loadReport(sym, refresh = false, tab = "overview") {
  state.sym = sym; state.rep = null; state.filings = null; state.chat = [];
  $("repBody").classList.add("hidden"); $("repError").classList.add("hidden"); $("repLoading").classList.remove("hidden");
  try {
    const d = await api(`/api/company?s=${encodeURIComponent(sym)}${refresh ? "&refresh=1" : ""}`);
    state.rep = d;
    saveOffline(sym, d);
  } catch (e) {
    const off = LS.get("last." + sym, null);
    if (off) { state.rep = off; toast("Offline — showing last saved copy"); }
    else { $("repLoading").classList.add("hidden"); $("repError").textContent = e.message; $("repError").classList.remove("hidden"); return; }
  }
  $("repLoading").classList.add("hidden");
  renderReport(); setTab(tab);
}
function saveOffline(sym, d) {
  const keys = LS.get("offline_keys", []).filter((k) => k !== sym);
  keys.unshift(sym);
  while (keys.length > 6) LS.del("last." + keys.pop());
  LS.set("offline_keys", keys); LS.set("last." + sym, d);
}
function pruneCache() { const keys = LS.get("offline_keys", []); while (keys.length > 2) LS.del("last." + keys.pop()); try { localStorage.setItem("qsi.offline_keys", JSON.stringify(keys)); } catch {} }

function renderReport() {
  const { company: c, forensic: f } = state.rep, p = c.profile;
  $("rName").textContent = p.name;
  $("rMeta").textContent = [c.symbol, p.sector, p.industry].filter(Boolean).join(" · ");
  $("rPrice").textContent = rupee(p.price);
  const ch = isNum(p.price) && isNum(p.prev_close) ? (p.price / p.prev_close - 1) * 100 : null;
  $("rChg").innerHTML = isNum(ch) ? `<span class="${ch >= 0 ? "up" : "down"}">${ch >= 0 ? "▲" : "▼"} ${nf(Math.abs(ch), 2)}%</span>` : "";
  $("rCache").textContent = c.meta.from_cache ? `cached · ${new Date(c.meta.retrieved_at).toLocaleString("en-IN", { dateStyle: "short", timeStyle: "short" })}` : "live";
  if (c.meta.warning) toast(c.meta.warning, 4000);
  if (c.meta.fx_note) $("rCache").textContent += " · " + c.meta.fx_note.split(" (")[0];
  updateStar();
  // remember in recent + refresh watchlist score
  const entry = { symbol: c.symbol, name: p.name, risk: f.risk.score, grade: f.risk.grade, ts: Date.now() };
  LS.set("recent", [entry, ...LS.get("recent", []).filter((r) => r.symbol !== c.symbol)].slice(0, 12));
  LS.set("watch", LS.get("watch", []).map((w) => w.symbol === c.symbol ? entry : w));
  ["overview", "forensic", "adjusted", "valuation", "financials", "ai"].forEach((t) => $("tab-" + t).dataset.rendered = "");
  $("tab-filings").dataset.rendered = "";
  $("repBody").classList.remove("hidden");
}
function setTab(tab) {
  state.tab = tab;
  $$("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  $$(".tab").forEach((t) => t.classList.toggle("hidden", t.id !== "tab-" + tab));
  const el = $("tab-" + tab);
  if (!el.dataset.rendered) { el.dataset.rendered = "1"; RENDER[tab](el); }
  const btn = document.querySelector(`#tabs button[data-tab="${tab}"]`); if (btn) btn.scrollIntoView({ inline: "center", block: "nearest" });
}
$$("#tabs button").forEach((b) => b.onclick = () => history.replaceState(null, "", `#r/${encodeURIComponent(state.sym)}/${b.dataset.tab}`) || setTab(b.dataset.tab));
$("refreshBtn").onclick = () => loadReport(state.sym, true, state.tab);
$("starBtn").onclick = () => {
  const w = LS.get("watch", []), c = state.rep.company, f = state.rep.forensic;
  const i = w.findIndex((e) => e.symbol === c.symbol);
  if (i >= 0) { w.splice(i, 1); toast("Removed from watchlist"); } else { w.unshift({ symbol: c.symbol, name: c.profile.name, risk: f.risk.score, grade: f.risk.grade }); toast("Added to watchlist"); }
  LS.set("watch", w); updateStar();
};
function updateStar() { const on = LS.get("watch", []).some((w) => w.symbol === state.sym); $("starBtn").textContent = on ? "★" : "☆"; $("starBtn").style.color = on ? "var(--amber)" : ""; }

/* ---------------- charts (pure SVG) ---------------- */
function gauge(score, grade) {
  const a = Math.PI * (1 - Math.min(100, Math.max(0, score)) / 100);
  const cx = 65, cy = 64, r = 52, xx = cx + r * Math.cos(a), yy = cy - r * Math.sin(a);
  const col = { Low: "var(--green)", Moderate: "var(--blue)", Elevated: "var(--amber)", High: "var(--red)" }[grade] || "var(--muted)";
  return `<svg viewBox="0 0 130 80" width="130" height="80" role="img" aria-label="Risk ${score}">
    <path d="M13 64 A52 52 0 0 1 117 64" fill="none" stroke="var(--line)" stroke-width="11" stroke-linecap="round"/>
    <path d="M13 64 A52 52 0 0 1 ${xx.toFixed(1)} ${yy.toFixed(1)}" fill="none" stroke="${col}" stroke-width="11" stroke-linecap="round"/>
    <text x="65" y="60" text-anchor="middle" font-size="26" font-weight="800" fill="${col}">${score}</text>
    <text x="65" y="76" text-anchor="middle" font-size="10" fill="var(--muted)">of 100</text></svg>`;
}
function bars(labels, series, opts = {}) {
  const W = 340, H = opts.h || 170, P = { l: 38, r: 6, t: 10, b: 22 };
  const vals = series.flatMap((s) => s.values.filter(isNum));
  if (!vals.length) return `<p class="muted small">No data</p>`;
  let max = Math.max(0, ...vals), min = Math.min(0, ...vals); if (max === min) max = min + 1;
  const y = (v) => P.t + (max - v) / (max - min) * (H - P.t - P.b);
  const gw = (W - P.l - P.r) / labels.length, bw = Math.min(18, (gw - 8) / series.length);
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img">`;
  [max, (max + min) / 2, min].forEach((t) => { s += `<line x1="${P.l}" x2="${W - P.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)" stroke-dasharray="${t === 0 ? "" : "3 3"}"/><text x="${P.l - 4}" y="${y(t) + 3}" font-size="9" text-anchor="end" fill="var(--muted)">${nf(t, 0)}</text>`; });
  s += `<line x1="${P.l}" x2="${W - P.r}" y1="${y(0)}" y2="${y(0)}" stroke="var(--muted)"/>`;
  labels.forEach((lb, i) => {
    const gx = P.l + i * gw + (gw - bw * series.length) / 2;
    series.forEach((se, j) => { const v = se.values[i]; if (!isNum(v)) return; const y0 = y(Math.max(0, v)), h = Math.abs(y(v) - y(0)); s += `<rect x="${gx + j * bw}" y="${y0}" width="${bw - 2}" height="${Math.max(1, h)}" rx="2" fill="${se.color}"><title>${se.name} ${lb}: ${nf(v, 1)}</title></rect>`; });
    s += `<text x="${P.l + i * gw + gw / 2}" y="${H - 6}" font-size="9.5" text-anchor="middle" fill="var(--muted)">${esc(lb)}</text>`;
  });
  s += `</svg><div class="bar-legend">${series.map((se) => `<span><i style="background:${se.color}"></i>${esc(se.name)}</span>`).join("")}</div>`;
  return s;
}
function line(points) {
  if (!points || points.length < 2) return "";
  const W = 340, H = 110, P = 4, vs = points.map((p) => p[1]), mx = Math.max(...vs), mn = Math.min(...vs);
  const X = (i) => P + i / (points.length - 1) * (W - 2 * P), Y = (v) => P + (mx - v) / ((mx - mn) || 1) * (H - 2 * P - 12);
  const d = points.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join("");
  const up = vs[vs.length - 1] >= vs[0], col = up ? "var(--green)" : "var(--red)";
  return `<svg viewBox="0 0 ${W} ${H}" width="100%"><path d="${d} L${X(points.length - 1)} ${H - 12} L${P} ${H - 12}Z" fill="${col}" opacity=".08"/><path d="${d}" fill="none" stroke="${col}" stroke-width="1.8"/>
    <text x="${P}" y="${H - 1}" font-size="9" fill="var(--muted)">${points[0][0].slice(0, 7)}</text><text x="${W - P}" y="${H - 1}" font-size="9" text-anchor="end" fill="var(--muted)">${points[points.length - 1][0].slice(0, 7)} · H ${nf(mx, 0)} L ${nf(mn, 0)}</text></svg>`;
}
function waterfall(steps) {
  const W = 340, H = 190, P = { l: 6, r: 6, t: 16, b: 34 };
  let run = 0; const pts = steps.map((s) => { if (s.total) { const o = { ...s, a: 0, b: s.value }; run = s.value; return o; } const o = { ...s, a: run, b: run + s.value }; run += s.value; return o; });
  const all = pts.flatMap((p) => [p.a, p.b]); let mx = Math.max(0, ...all), mn = Math.min(0, ...all); if (mx === mn) mx += 1;
  const y = (v) => P.t + (mx - v) / (mx - mn) * (H - P.t - P.b), bw = (W - P.l - P.r) / pts.length;
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%">`;
  pts.forEach((p, i) => {
    const top = y(Math.max(p.a, p.b)), h = Math.max(1, Math.abs(y(p.a) - y(p.b)));
    const col = p.total ? "var(--accent)" : p.value < 0 ? "var(--red)" : "var(--green)";
    s += `<rect x="${P.l + i * bw + 6}" y="${top}" width="${bw - 12}" height="${h}" rx="3" fill="${col}" opacity="${p.total ? 1 : .85}"/>`;
    s += `<text x="${P.l + i * bw + bw / 2}" y="${top - 4}" font-size="9.5" text-anchor="middle" fill="var(--text)">${(p.value > 0 && !p.total ? "+" : "") + nf(p.value, 1)}</text>`;
    s += `<text x="${P.l + i * bw + bw / 2}" y="${H - 18}" font-size="9" text-anchor="middle" fill="var(--muted)">${esc(p.label.split(" ")[0])}</text><text x="${P.l + i * bw + bw / 2}" y="${H - 7}" font-size="9" text-anchor="middle" fill="var(--muted)">${esc(p.label.split(" ").slice(1).join(" "))}</text>`;
  });
  return s + `<line x1="0" x2="${W}" y1="${y(0)}" y2="${y(0)}" stroke="var(--muted)" stroke-width=".6"/></svg>`;
}
const yr = (p) => p ? "FY" + String(Number(p.slice(0, 4)) + (Number(p.slice(5, 7)) > 3 ? 1 : 0)).slice(2) : "";

/* ---------------- tab renderers ---------------- */
const RENDER = {};

RENDER.overview = (el) => {
  const { company: c, forensic: f, bridge: br } = state.rep, p = c.profile, ys = f.years, last = ys[ys.length - 1] || {}, bl = br.rows[br.rows.length - 1] || {};
  const m = [
    ["Market cap", p.market_cap ? `₹${cr(p.market_cap)} Cr` : "—"], ["P/E TTM (Yahoo)", x(p.trailing_pe, 1)],
    ["P/E (adjusted)", x(br.valuation.adjusted_pe, 1)], ["P/B", x(p.pb, 1)],
    ["ROCE", pct(last.roce)], ["ROE", pct(last.roe)], ["Revenue growth", pct(last.rev_growth)], ["CFO / PAT", x(last.cfo_pat)],
    ["Debt / equity", x(last.debt_equity)], ["Interest cover", x(last.interest_cover, 1)],
    ["Promoter/insider", p.insider_pct ? pct(p.insider_pct * 100) : "—"], ["52w range", isNum(p.low_52w) ? `${nf(p.low_52w, 0)}–${nf(p.high_52w, 0)}` : "—"],
  ];
  const labels = ys.map((y) => yr(y.period));
  el.innerHTML = `
  <div class="card riskcard"><div class="gauge">${gauge(f.risk.score, f.risk.grade)}</div>
    <div><div class="muted small">Forensic risk</div><h2 class="grade-${f.risk.grade}">${f.risk.grade}</h2>
    <div class="small">${f.flags.filter((x) => x.level === "high").length} high · ${f.flags.filter((x) => x.level === "medium").length} medium flags · coverage ${f.risk.data_coverage}%</div>
    ${f.risk.caution ? `<div class="small zone-grey">${esc(f.risk.caution)}</div>` : ""}
    <button class="link" onclick="setTab('forensic')">Open forensic report ›</button></div></div>
  <div class="card"><div class="grid">${m.map(([a, b]) => `<div class="metric"><span>${a}</span><strong>${b}</strong></div>`).join("")}</div></div>
  <div class="card"><h3>Revenue, PAT & operating cash flow (₹ Cr)</h3>${bars(labels, [
      { name: "Revenue", color: "var(--blue)", values: ys.map((y) => isNum(y.revenue) ? y.revenue / 1e7 : null) },
      { name: "PAT", color: "var(--accent)", values: ys.map((y) => isNum(y.pat) ? y.pat / 1e7 : null) },
      { name: "CFO", color: "var(--amber)", values: ys.map((y) => isNum(y.cfo) ? y.cfo / 1e7 : null) }])}</div>
  <div class="card"><h3>Reported vs adjusted PAT (₹ Cr)</h3>${bars(br.rows.map((r) => yr(r.period)), [
      { name: "Reported", color: "var(--muted)", values: br.rows.map((r) => r.reported_pat / 1e7) },
      { name: "Adjusted", color: "var(--accent)", values: br.rows.map((r) => r.adjusted_pat / 1e7) },
      { name: "Core", color: "var(--green)", values: br.rows.map((r) => isNum(r.core_pat) ? r.core_pat / 1e7 : null) }], { h: 150 })}
      ${br.notes.map((n) => `<div class="callout warn">${esc(n)}</div>`).join("")}</div>
  <div class="card"><h3>Price · 5 years (weekly)</h3>${line(c.prices) || '<p class="muted small">No price history</p>'}</div>
  ${p.summary ? `<div class="card"><h3>Business</h3><p class="small">${esc(p.summary)}</p></div>` : ""}
  <div class="card small"><h3>Data quality</h3>
    <div class="kv"><span>Provider</span><b>${esc(c.meta.provider)}</b></div>
    <div class="kv"><span>Annual periods</span><b>${c.meta.annual_periods}</b></div>
    <div class="kv"><span>Latest fiscal year</span><b>${esc(f.latest_period || "—")}</b></div>
    <div class="kv"><span>Fields missing</span><b>${c.meta.missing.length}</b></div>
    ${c.meta.missing.length ? `<details><summary class="muted">Show missing fields</summary><p class="muted">${esc(c.meta.missing.join(", "))}</p></details>` : ""}
    <div class="row gap"><a href="https://www.nseindia.com/get-quotes/equity?symbol=${encodeURIComponent(c.symbol)}" target="_blank" rel="noopener">NSE page ↗</a>
    <a href="https://www.screener.in/company/${encodeURIComponent(c.symbol)}/consolidated/" target="_blank" rel="noopener">Screener.in ↗</a>
    <a href="https://finance.yahoo.com/quote/${encodeURIComponent(c.yahoo)}/financials" target="_blank" rel="noopener">Yahoo ↗</a></div></div>`;
};

RENDER.forensic = (el) => {
  const f = state.rep.forensic, M = f.models;
  const mcard = (title, mm, body, sub) => `<div class="model"><div class="muted small">${title}</div>${mm.available
    ? `<div class="big zone-${mm.zone}">${mm.score}${mm.out_of ? `<span class="muted small"> / ${mm.out_of}</span>` : ""}</div><div class="small zone-${mm.zone}">${esc(mm.label)}</div>${sub || ""}${body}`
    : `<div class="big muted">n/a</div><div class="small muted">${esc(mm.reason || "Insufficient data")}</div>`}</div>`;
  const ben = M.beneish.available ? `<ul>${Object.entries(M.beneish.components).map(([k, v]) => `<li class="${M.beneish.elevated.includes(k) ? "hot" : ""}"><span>${k}${M.beneish.imputed.includes(k) ? " <i class='muted'>(imputed)</i>" : ""}</span><b>${nf(v, 3)}</b></li>`).join("")}</ul>
     <p class="muted small">Amber = at/above the average of known manipulators. Confidence: <b>${M.beneish.confidence}</b>. ${M.beneish.imputed.length ? esc(M.beneish.note) : ""}</p>` : "";
  const pio = M.piotroski.tests ? `<ul>${M.piotroski.tests.map((t) => `<li><span>${esc(t.test)}</span><b>${t.pass === null ? "<span class='muted'>n/a</span>" : t.pass ? "<span class='zone-low'>✓</span>" : "<span class='zone-high'>✗</span>"}</b></li>`).join("")}</ul>` : "";
  const alt = M.altman.available ? `<ul>${Object.entries(M.altman.components).map(([k, v]) => `<li><span>${k}</span><b>${nf(v, 3)}</b></li>`).join("")}</ul><p class="muted small">${esc(M.altman.note)}</p>` : "";
  const mon = M.montier.tests ? `<ul>${M.montier.tests.map((t) => `<li class="${t.flag ? "hot" : ""}"><span>${esc(t.test)}</span><b>${t.flag === null ? "<span class='muted'>n/a</span>" : t.flag ? "⚠" : "—"}</b></li>`).join("")}</ul>` : "";
  const real = f.flags;
  const ys = f.years;
  const rows = [["Revenue growth %", "rev_growth", pct], ["Gross margin %", "gross_margin", pct], ["EBIT margin %", "ebit_margin", pct], ["PAT margin %", "pat_margin", pct],
    ["ROCE %", "roce", pct], ["ROE %", "roe", pct], ["CFO / PAT", "cfo_pat", x], ["Accruals % assets", "accrual_ratio", pct], ["Receivable days", "dso", (v) => nf(v, 0)],
    ["Inventory days", "dio", (v) => nf(v, 0)], ["Payable days", "dpo", (v) => nf(v, 0)], ["Cash conv. cycle", "ccc", (v) => nf(v, 0)], ["Debt / equity", "debt_equity", x],
    ["Interest cover", "interest_cover", (v) => x(v, 1)], ["Other inc. % PBT", "other_inc_pbt", pct], ["Eff. tax rate %", "etr", pct], ["Cash yield %", "cash_yield", pct], ["Dep. rate %", "dep_rate", pct]];
  el.innerHTML = `
  <div class="card riskcard"><div class="gauge">${gauge(f.risk.score, f.risk.grade)}</div><div>
    <h2 class="grade-${f.risk.grade}">${f.risk.grade} risk</h2>
    <p class="small">${f.risk.model_reasons.length ? esc(f.risk.model_reasons.join(" · ")) : "No model in its danger zone."}</p>
    <p class="muted small">Score = weighted red flags + model signals, capped at 100. Data coverage ${f.risk.data_coverage}%.</p></div></div>
  <div class="card"><h3>Forensic models · ${esc(yr(f.latest_period))}</h3><div class="models">
    ${mcard("Beneish M-Score · manipulation", M.beneish, ben)}
    ${mcard("Piotroski F-Score · strength", M.piotroski, pio)}
    ${mcard("Altman Z''-EM · distress", M.altman, alt)}
    ${mcard("Montier C-Score · book-cooking", M.montier, mon)}</div></div>
  <div class="card"><h3>Red flags (${real.filter((r) => r.level !== "info").length})</h3>
    ${real.length ? real.map((r) => `<div class="flag ${r.level}"><span class="pill ${r.level}">${r.level.toUpperCase()}</span> <span class="muted small">${esc(r.area)}</span>
      <h4>${esc(r.title)}</h4><p>${esc(r.detail)}</p><div class="ev">${esc(r.evidence)}</div>
      <details><summary>What to verify in the annual report</summary><p class="small">${esc(r.verify)}</p></details></div>`).join("")
      : `<div class="callout">No automatic rule triggered on the available fields. This is <b>not</b> a clean bill of health — audit opinion, related-party transactions and contingent liabilities are not in standard data. Check the Filings tab.</div>`}
  </div>
  <div class="card"><h3>Forensic ratio history</h3><div class="tablewrap"><table><thead><tr><th>Metric</th>${ys.map((y) => `<th>${yr(y.period)}</th>`).join("")}</tr></thead>
  <tbody>${rows.map(([lb, k, fm]) => `<tr><td>${lb}</td>${ys.map((y) => `<td class="${signCls(y[k])}">${isNum(y[k]) ? fm(y[k]) : "—"}</td>`).join("")}</tr>`).join("")}</tbody></table></div></div>
  <div class="card small note"><b>Always read regardless of score</b><p>Auditor's report (opinion, KAMs, CARO 2020) · Related-party transactions (Ind AS 24) · Contingent liabilities & guarantees · Promoter pledge · Changes in accounting policies · Subsidiary / associate losses.</p></div>`;
};

/* ---- adjusted earnings ---- */
RENDER.adjusted = (el) => {
  const { bridge: br, company: c } = state.rep, rows = br.rows;
  if (!rows.length) { el.innerHTML = `<div class="card">No profit data available.</div>`; return; }
  const L = rows[rows.length - 1];
  const steps = [{ label: "Reported PAT", value: L.reported_pat / 1e7, total: true }];
  if (isNum(L.unusual_after_tax) && L.unusual_after_tax) steps.push({ label: "Less one-offs", value: -L.unusual_after_tax / 1e7 });
  if (isNum(L.discontinued_ops) && L.discontinued_ops) steps.push({ label: "Less disc. ops", value: -L.discontinued_ops / 1e7 });
  steps.push({ label: "Adjusted PAT", value: L.adjusted_pat / 1e7, total: true });
  if (isNum(L.other_nonop_after_tax) && L.other_nonop_after_tax) steps.push({ label: "Less other inc.", value: -L.other_nonop_after_tax / 1e7 });
  steps.push({ label: "Core PAT", value: L.core_pat / 1e7, total: true });
  const line = (lb, k, fm = cr, cls = "") => `<tr class="${cls}"><td>${lb}</td>${rows.map((r) => `<td class="${signCls(r[k])}">${fm(r[k])}</td>`).join("")}</tr>`;
  el.innerHTML = `
  <div class="card"><h3>Earnings bridge · ${yr(L.period)} (₹ Cr)</h3>${waterfall(steps)}
    ${br.notes.map((n) => `<div class="callout warn">${esc(n)}</div>`).join("")}
    <p class="muted small">${esc(br.method)}</p></div>
  <div class="card"><h3>Year by year (₹ Cr)</h3><div class="tablewrap"><table><thead><tr><th></th>${rows.map((r) => `<th>${yr(r.period)}</th>`).join("")}</tr></thead><tbody>
    ${line("Reported PAT", "reported_pat")}${line("Unusual items (pre-tax)", "unusual_pretax")}${line("Tax on unusual", "unusual_tax")}
    ${rows.some((r) => r.discontinued_ops) ? line("Discontinued ops (post-tax)", "discontinued_ops") : ""}${line("Adjusted PAT", "adjusted_pat", cr, "total")}${line("Other non-op inc. (post-tax)", "other_nonop_after_tax")}${line("Core PAT", "core_pat", cr, "total")}
    ${line("Core ex-treasury interest", "core_pat_ex_treasury")}${line("Yahoo 'Normalized'", "provider_normalized")}
    ${line("Reported EPS ₹", "reported_eps", (v) => nf(v, 2))}${line("Adjusted EPS ₹", "adjusted_eps", (v) => nf(v, 2), "total")}${line("Core EPS ₹", "core_eps", (v) => nf(v, 2))}
    ${line("CFO / adjusted PAT", "cfo_to_adjusted", (v) => x(v))}${line("Tax rate used", "tax_rate", (v) => pct(v * 100, 0))}
  </tbody></table></div>
  <div class="grid" style="margin-top:10px">
    <div class="metric"><span>P/E reported</span><strong>${x(br.valuation.reported_pe, 1)}</strong></div>
    <div class="metric"><span>P/E adjusted</span><strong>${x(br.valuation.adjusted_pe, 1)}</strong></div>
    <div class="metric"><span>P/E core</span><strong>${x(br.valuation.core_pe, 1)}</strong></div>
    <div class="metric"><span>Price</span><strong>${rupee(c.profile.price)}</strong></div></div></div>
  <div class="card"><h3>Your adjustments from the annual report</h3>
    <p class="muted small">Add items you find in the notes (e.g. provisions written back, MTM gains, one-time legal cost, capitalised interest, related-party income). Enter in ₹ Cr: <b>positive adds</b> to profit, <b>negative removes</b>. Saved on this phone.</p>
    <div id="adjRows"></div>
    <div class="row gap"><button class="btn" id="adjAdd">+ Add adjustment</button><button class="btn" id="adjQuick">Quick-add common items</button></div>
    <div id="adjResult"></div></div>`;
  $("adjAdd").onclick = () => { const a = getAdj(); a.push({ name: "", amount: "", pretax: true, reason: "", source: "" }); setAdj(a); drawAdj(); };
  $("adjQuick").onclick = () => {
    const a = getAdj();
    [["Provisions written back", "Non-recurring credit in other income"], ["MTM / fair-value gain on investments", "Treasury, not operating"], ["One-time legal / settlement cost", "Non-recurring"], ["Interest capitalised to CWIP", "Add back as an expense: enter negative"]]
      .forEach(([n, r]) => a.push({ name: n, amount: "", pretax: true, reason: r, source: "AR FY__ note __" }));
    setAdj(a); drawAdj();
  };
  drawAdj();
};
const getAdj = () => LS.get("adj." + state.sym, []);
const setAdj = (a) => LS.set("adj." + state.sym, a);
function drawAdj() {
  const a = getAdj(), host = $("adjRows"); if (!host) return;
  host.innerHTML = a.map((r, i) => `<div class="adjrow" data-i="${i}">
    <input class="full" data-k="name" placeholder="Item (e.g. Profit on sale of land)" value="${esc(r.name)}">
    <input data-k="amount" type="number" step="any" inputmode="decimal" placeholder="₹ Cr (+/−)" value="${esc(r.amount)}">
    <select data-k="pretax"><option value="1" ${r.pretax ? "selected" : ""}>Pre-tax (apply tax)</option><option value="0" ${!r.pretax ? "selected" : ""}>Post-tax</option></select>
    <input class="full" data-k="reason" placeholder="Reason" value="${esc(r.reason)}">
    <input class="full" data-k="source" placeholder="Source: AR FY25 note 28, p.142" value="${esc(r.source)}">
    <button class="btn small x" data-del="${i}">Remove</button></div>`).join("");
  $$("input,select", host).forEach((inp) => inp.addEventListener("input", () => {
    const i = +inp.closest(".adjrow").dataset.i, arr = getAdj(), k = inp.dataset.k;
    arr[i][k] = k === "pretax" ? inp.value === "1" : inp.value; setAdj(arr); calcAdj();
  }));
  $$("[data-del]", host).forEach((b) => b.onclick = () => { const arr = getAdj(); arr.splice(+b.dataset.del, 1); setAdj(arr); drawAdj(); });
  calcAdj();
}
function calcAdj() {
  const { bridge: br, company: c } = state.rep, L = br.rows[br.rows.length - 1]; if (!L || !$("adjResult")) return;
  let tot = 0; const used = [];
  getAdj().forEach((r) => { const v = parseFloat(r.amount); if (!isFinite(v)) return; const post = r.pretax ? v * (1 - L.tax_rate) : v; tot += post; used.push({ ...r, post }); });
  const base = L.adjusted_pat / 1e7, fin = base + tot, eps = L.shares ? fin * 1e7 / L.shares : null, pe = eps > 0 && c.profile.price ? c.profile.price / eps : null;
  $("adjResult").innerHTML = used.length ? `<div class="callout"><div class="kv"><span>Engine adjusted PAT</span><b>₹${nf(base, 1)} Cr</b></div>
    ${used.map((u) => `<div class="kv"><span>${esc(u.name || "Adjustment")}${u.pretax ? " (after tax)" : ""}</span><b class="${u.post < 0 ? "zone-high" : "zone-low"}">${u.post > 0 ? "+" : ""}${nf(u.post, 1)}</b></div>`).join("")}
    <div class="kv"><span><b>Your adjusted PAT</b></span><b style="color:var(--accent)">₹${nf(fin, 1)} Cr</b></div>
    <div class="kv"><span>Your adjusted EPS</span><b>${rupee(eps)}</b></div><div class="kv"><span>Your adjusted P/E</span><b>${x(pe, 1)}</b></div></div>` : "";
  state.userAdj = { base_cr: base, final_cr: fin, eps, pe, items: used.map((u) => ({ name: u.name, post_tax_cr: +u.post.toFixed(2), reason: u.reason, source: u.source })) };
}

/* ---- filings ---- */
RENDER.filings = async (el) => {
  el.innerHTML = `<div class="loading"><div class="spinner"></div><p>Checking NSE announcements & pledges…</p></div>`;
  try { state.filings = await api(`/api/filings?s=${encodeURIComponent(state.sym)}`); }
  catch (e) { el.innerHTML = `<div class="error">${esc(e.message)}</div>`; return; }
  const d = state.filings, sm = d.summary || {}, sym = encodeURIComponent(state.sym);
  const links = `<div class="row gap small"><a target="_blank" rel="noopener" href="https://www.nseindia.com/get-quotes/equity?symbol=${sym}">NSE announcements ↗</a>
     <a target="_blank" rel="noopener" href="https://www.nseindia.com/companies-listing/corporate-filings-annual-reports?symbol=${sym}">Annual reports ↗</a>
     <a target="_blank" rel="noopener" href="https://www.bseindia.com/corporates/ann.html">BSE filings ↗</a>
     <a target="_blank" rel="noopener" href="https://www.sebi.gov.in/enforcement/orders.html">SEBI orders ↗</a></div>`;
  const ann = d.announcements || [];
  el.innerHTML = `
  ${d.errors && d.errors.length ? `<div class="card callout warn small">${d.errors.map(esc).join("<br>")}</div>` : ""}
  <div class="card"><h3>Filing surveillance</h3>
    <div class="grid"><div class="metric"><span>Announcements scanned</span><strong>${sm.total ?? 0}</strong></div>
    <div class="metric"><span>High-severity</span><strong class="zone-high">${sm.high ?? 0}</strong></div>
    <div class="metric"><span>Medium</span><strong class="zone-grey">${sm.medium ?? 0}</strong></div>
    <div class="metric"><span>Pledge data</span><strong>${d.pledge ? "Found" : "—"}</strong></div></div>
    ${(() => { const base = state.rep.forensic.risk.score, add = Math.min(30, (sm.high || 0) * 12 + (sm.medium || 0) * 4), tot = Math.min(100, base + add);
      return add ? `<div class="callout warn" style="margin-top:8px">Filing-adjusted risk: <b>${base} → ${tot}</b> (+${add} from ${sm.high || 0} high / ${sm.medium || 0} medium filing flags). Statement models cannot see these events — read each flagged filing.</div>` : ""; })()}
    <div class="chips" style="margin-top:8px">${Object.entries(sm.flag_counts || {}).map(([k, v]) => `<span class="chip">${esc(k)} · ${v}</span>`).join("")}</div>
    ${links}</div>
  ${d.pledge ? `<div class="card"><h3>Promoter pledge / encumbrance (latest)</h3>${Object.entries(d.pledge.latest).slice(0, 12).map(([k, v]) => `<div class="kv"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("")}</div>` : ""}
  <div class="card"><div class="cardhead"><h3>Announcements</h3><label class="small muted"><input type="checkbox" id="onlyFlag" checked> flagged only</label></div><div id="annList"></div></div>`;
  const draw = () => {
    const only = $("onlyFlag").checked, list = ann.filter((a) => !only || ["high", "medium", "low"].includes(a.level));
    $("annList").innerHTML = list.length ? list.slice(0, 80).map((a) => `<div class="flag ${a.level}">
      <div class="muted small">${esc(a.date)} ${a.tags.map((t) => `<span class="pill ${t.level}">${esc(t.category)}</span>`).join(" ")}</div>
      <h4>${esc(a.subject)}</h4>${a.text ? `<p class="small muted">${esc(a.text.slice(0, 260))}</p>` : ""}
      ${a.link ? `<a class="small" target="_blank" rel="noopener" href="${esc(a.link)}">Open filing ↗</a>` : ""}</div>`).join("") : `<p class="muted small">${ann.length ? "No flagged announcements. Untick to see all." : "No announcements retrieved."}</p>`;
  };
  $("onlyFlag").onchange = draw; draw();
};

/* ---- AI ---- */
function md(s) {
  const lines = esc(s || "").split(/\r?\n/); let out = "", inList = false;
  const inline = (t) => t.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|\W)\*(?!\s)(.+?)\*(?=\W|$)/g, "$1<i>$2</i>").replace(/`(.+?)`/g, "<code>$1</code>");
  for (const ln of lines) {
    const l = ln.trim();
    if (/^[-*•]\s+/.test(l) || /^\d+\.\s+/.test(l)) { if (!inList) { out += "<ul>"; inList = true; } out += `<li>${inline(l.replace(/^([-*•]|\d+\.)\s+/, ""))}</li>`; continue; }
    if (inList) { out += "</ul>"; inList = false; }
    if (/^#{1,2}\s/.test(l)) out += `<h2>${inline(l.replace(/^#+\s/, ""))}</h2>`;
    else if (/^#{3,}\s/.test(l)) out += `<h3>${inline(l.replace(/^#+\s/, ""))}</h3>`;
    else if (/^&gt;\s?/.test(l)) out += `<blockquote>${inline(l.replace(/^&gt;\s?/, ""))}</blockquote>`;
    else if (l) out += `<p>${inline(l)}</p>`;
  }
  return out + (inList ? "</ul>" : "");
}
RENDER.ai = (el) => {
  const saved = LS.get("ai." + state.sym, null), s = LS.get("settings", {});
  const keyInfo = s.key ? `Using your ${s.provider === "openai" ? "Groq/OpenAI-compatible" : "Gemini"} key` : state.health && state.health.ai_server_key ? "Using the server's AI key" : "No AI key — built-in rules engine (add a free key in Settings)";
  el.innerHTML = `<div class="card"><h3>AI forensic analyst</h3><p class="muted small">${esc(keyInfo)}. The AI sees only the computed numbers, flags, earnings bridge, your adjustments and filing tags — and is instructed not to invent figures.</p>
    <label class="small muted"><input type="checkbox" id="aiFilings" checked> include exchange filings</label>
    <button class="btn primary wide" style="margin:10px 0 0;width:100%" id="aiGo">${saved ? "Regenerate note" : "Generate research note"}</button></div>
    <div class="card md" id="aiOut">${saved ? md(saved.text) + `<p class="muted small">${esc(saved.engine)} · ${new Date(saved.ts).toLocaleString("en-IN")}</p>` : `<p class="muted small">No note yet.</p>`}</div>
    <div class="card"><h3>Ask a follow-up</h3><div class="chatlog" id="chatLog"></div>
    <div class="chips" style="margin:6px 0">${["Is the cash flow genuine?", "What drives the adjusted vs reported gap?", "Biggest risk to my investment?", "Compare margins over 5 years"].map((q) => `<button class="chip" data-q="${esc(q)}">${esc(q)}</button>`).join("")}</div>
    <div class="chatbox"><input id="chatQ" placeholder="Ask about this company…"><button class="btn primary" id="chatSend">Ask</button></div></div>`;
  $("aiGo").onclick = async () => {
    const b = $("aiGo"); b.disabled = true; b.textContent = "Analysing… (20–60 s)";
    try {
      const d = await api("/api/ai/report", { method: "POST", body: JSON.stringify({ symbol: state.sym, include_filings: $("aiFilings").checked, valuation: state.valuation || null, user_adjustments: state.userAdj ? [state.userAdj] : null }) });
      LS.set("ai." + state.sym, { ...d, ts: Date.now() });
      $("aiOut").innerHTML = md(d.text) + `<p class="muted small">${esc(d.engine)}</p>`;
    } catch (e) { $("aiOut").innerHTML = `<div class="error">${esc(e.message)}</div>`; }
    b.disabled = false; b.textContent = "Regenerate note";
  };
  const send = async (q) => {
    q = (q || $("chatQ").value).trim(); if (!q) return; $("chatQ").value = "";
    state.chat.push({ role: "user", content: q }); drawChat(true);
    try { const d = await api("/api/ai/chat", { method: "POST", body: JSON.stringify({ symbol: state.sym, question: q, history: state.chat.slice(0, -1), valuation: state.valuation || null }) }); state.chat.push({ role: "assistant", content: d.text }); }
    catch (e) { state.chat.push({ role: "assistant", content: "⚠ " + e.message }); }
    drawChat();
  };
  $("chatSend").onclick = () => send(); $("chatQ").addEventListener("keydown", (e) => e.key === "Enter" && send());
  $$("[data-q]", el).forEach((c) => c.onclick = () => send(c.dataset.q));
  drawChat();
};
function drawChat(thinking) { const l = $("chatLog"); if (!l) return; l.innerHTML = state.chat.map((m) => `<div class="msg ${m.role} ${m.role === "assistant" ? "md" : ""}">${m.role === "assistant" ? md(m.content) : esc(m.content)}</div>`).join("") + (thinking ? `<div class="msg assistant muted">Thinking…</div>` : ""); }

/* ---- valuation ---- */
function pvSeries(base, g, r, tg, n) {
  let pv = 0, cf = base;
  for (let i = 1; i <= n; i++) { cf *= 1 + g; pv += cf / Math.pow(1 + r, i); }
  const tv = r > tg ? cf * (1 + tg) / (r - tg) : NaN;
  return pv + tv / Math.pow(1 + r, n);
}
function impliedGrowth(target, base, r, tg, n) {
  if (!(base > 0) || !(target > 0)) return null;
  let lo = -0.5, hi = 1.5;
  if (pvSeries(base, hi, r, tg, n) < target) return hi;
  if (pvSeries(base, lo, r, tg, n) > target) return lo;
  for (let i = 0; i < 80; i++) { const mid = (lo + hi) / 2; pvSeries(base, mid, r, tg, n) > target ? (hi = mid) : (lo = mid); }
  return (lo + hi) / 2;
}
RENDER.valuation = (el) => {
  const { company: c, forensic: f, bridge: br } = state.rep, p = c.profile, ys = f.years, L = ys[ys.length - 1] || {}, B = br.rows[br.rows.length - 1] || {};
  const fcfs = ys.slice(-3).map((y) => y.fcf).filter(isNum);
  const bases = {
    fcf3: fcfs.length ? fcfs.reduce((a, b) => a + b, 0) / fcfs.length : null, fcf: L.fcf,
    adj: B.adjusted_pat, core: B.core_pat, rep: B.reported_pat,
  };
  const netDebt = (L.debt || 0) - ((c.annual.bs.cash_sti || [])[ys.length - 1] ?? (c.annual.bs.cash || [])[ys.length - 1] ?? 0);
  const shares = p.shares_out || B.shares;
  const defBase = bases.fcf3 > 0 ? "fcf3" : "adj";
  el.innerHTML = `<div class="card"><h3>Reverse DCF — what growth is the price assuming?</h3>
    <label class="field">Cash-flow base
      <select id="vBase">
        <option value="fcf3">Avg 3-yr free cash flow (₹${cr(bases.fcf3)} Cr)</option><option value="fcf">Latest FCF (₹${cr(bases.fcf)} Cr)</option>
        <option value="adj">Adjusted PAT (₹${cr(bases.adj)} Cr)</option><option value="core">Core PAT (₹${cr(bases.core)} Cr)</option><option value="rep">Reported PAT (₹${cr(bases.rep)} Cr)</option></select></label>
    <div class="grid">
      <label class="field">Discount rate %<input id="vR" type="number" step="0.5" value="12"></label>
      <label class="field">Terminal growth %<input id="vTG" type="number" step="0.5" value="5"></label>
      <label class="field">Years<input id="vN" type="number" value="10"></label>
      <label class="field">Your growth %<input id="vG" type="number" step="1" value="${isNum(L.rev_growth) ? Math.round(Math.min(25, Math.max(0, L.rev_growth))) : 10}"></label></div>
    <div id="vOut"></div>
    <p class="muted small">FCF-based bases value the firm (EV = market cap + net debt); PAT-based bases value equity directly (market cap). Market cap ₹${cr(p.market_cap)} Cr · net debt ₹${cr(netDebt)} Cr.</p></div>
  <div class="card"><h3>Multiples</h3>
    <div class="kv"><span>P/E reported / adjusted / core</span><b>${x(br.valuation.reported_pe, 1)} / ${x(br.valuation.adjusted_pe, 1)} / ${x(br.valuation.core_pe, 1)}</b></div>
    <div class="kv"><span>EV / EBITDA (Yahoo)</span><b>${x(p.ev_ebitda, 1)}</b></div><div class="kv"><span>P/B</span><b>${x(p.pb, 1)}</b></div>
    <div class="kv"><span>Earnings yield (adjusted)</span><b>${br.valuation.adjusted_pe ? pct(100 / br.valuation.adjusted_pe) : "—"}</b></div>
    <div class="kv"><span>FCF yield (3-yr avg)</span><b>${bases.fcf3 && p.market_cap ? pct(bases.fcf3 / p.market_cap * 100) : "—"}</b></div></div>`;
  $("vBase").value = defBase;
  const calc = () => {
    const k = $("vBase").value, base = bases[k], r = +$("vR").value / 100, tg = +$("vTG").value / 100, n = Math.max(3, Math.min(20, +$("vN").value || 10)), g = +$("vG").value / 100;
    const firm = k.startsWith("fcf"), target = firm ? (p.market_cap || 0) + netDebt : p.market_cap;
    if (!(base > 0)) { $("vOut").innerHTML = `<div class="callout warn">Chosen base is zero or negative — reverse DCF is not meaningful. Pick another base.</div>`; return; }
    if (r <= tg) { $("vOut").innerHTML = `<div class="callout warn">Discount rate must exceed terminal growth.</div>`; return; }
    const ig = impliedGrowth(target, base, r, tg, n);
    const val = pvSeries(base, g, r, tg, n), eq = firm ? val - netDebt : val, ps = shares ? eq / shares : null;
    const up = ps && p.price ? (ps / p.price - 1) * 100 : null;
    state.valuation = { base: k, base_cr: +(base / 1e7).toFixed(1), discount: r, terminal: tg, years: n, implied_growth_pct: ig !== null ? +(ig * 100).toFixed(1) : null, your_growth_pct: g * 100, fair_value_per_share: ps ? +ps.toFixed(1) : null };
    $("vOut").innerHTML = `<div class="grid" style="margin-top:6px">
      <div class="metric"><span>Implied ${n}-yr growth</span><strong class="${ig > 0.2 ? "zone-high" : ig > 0.12 ? "zone-grey" : "zone-low"}">${ig === null ? "—" : pct(ig * 100)}</strong></div>
      <div class="metric"><span>Historic revenue growth</span><strong>${pct(L.rev_growth)}</strong></div>
      <div class="metric"><span>Fair value @ ${nf(g * 100, 0)}%</span><strong>${rupee(ps)}</strong></div>
      <div class="metric"><span>vs price</span><strong class="${up >= 0 ? "zone-low" : "zone-high"}">${isNum(up) ? (up > 0 ? "+" : "") + nf(up, 0) + "%" : "—"}</strong></div></div>`;
  };
  $$("#vBase,#vR,#vTG,#vN,#vG").forEach((i) => i.addEventListener("input", calc)); calc();
};

/* ---- financial statements ---- */
RENDER.financials = (el) => {
  const c = state.rep.company, a = c.annual, q = c.quarterly;
  const tbl = (title, grp, src, periods, rows) => `<div class="card"><h3>${title}</h3><div class="tablewrap"><table><thead><tr><th>₹ Cr</th>${periods.map((p) => `<th>${grp === "q" ? p.slice(0, 7) : yr(p)}</th>`).join("")}</tr></thead><tbody>
    ${rows.filter(([, k]) => (src[k] || []).some(isNum)).map(([lb, k, f]) => `<tr><td>${lb}</td>${periods.map((_, i) => { const v = (src[k] || [])[i]; return `<td class="${signCls(v)}">${f ? f(v) : cr(v)}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div></div>`;
  el.innerHTML =
    tbl("Profit & loss", "a", a.is, a.periods, [["Revenue", "revenue"], ["Cost of revenue", "cogs"], ["Gross profit", "gross_profit"], ["SG&A", "sga"], ["EBITDA", "ebitda"], ["Depreciation", "dep"], ["EBIT", "ebit"], ["Interest expense", "interest_exp"], ["Interest income", "interest_inc"], ["Other non-op income", "other_nonop"], ["Unusual items", "unusual"], ["PBT", "pbt"], ["Tax", "tax"], ["Minority interest", "minority"], ["PAT (attributable)", "pat"], ["Diluted EPS ₹", "eps_dil", (v) => nf(v, 2)]]) +
    tbl("Balance sheet", "a", a.bs, a.periods, [["Total assets", "total_assets"], ["Current assets", "current_assets"], ["Cash & equivalents", "cash"], ["Short-term investments", "st_invest"], ["Receivables", "receivables"], ["Inventory", "inventory"], ["Net block (PPE)", "ppe_net"], ["CWIP", "cwip"], ["Goodwill + intangibles", "gw_intang"], ["Investments", "lt_invest"], ["Current liabilities", "current_liab"], ["Payables", "payables"], ["Total debt", "total_debt"], ["Total liabilities", "total_liab"], ["Shareholders' equity", "equity"], ["Retained / other equity", "retained"]]) +
    tbl("Cash flow", "a", a.cf, a.periods, [["Operating cash flow", "cfo"], ["Change in working capital", "chg_wc"], ["Capex", "capex"], ["Free cash flow", "fcf"], ["Investing cash flow", "cfi"], ["Acquisitions", "acquisitions"], ["Financing cash flow", "cff"], ["Debt raised", "debt_issued"], ["Debt repaid", "debt_repaid"], ["Dividends paid", "dividends"], ["Tax paid", "tax_paid"]]) +
    (q.periods.length ? tbl("Quarterly P&L", "q", q.is, q.periods, [["Revenue", "revenue"], ["EBIT", "ebit"], ["Other non-op income", "other_nonop"], ["Unusual items", "unusual"], ["PBT", "pbt"], ["PAT", "pat"], ["EPS ₹", "eps_dil", (v) => nf(v, 2)]]) : "") +
    `<div class="card small muted">Figures as supplied by ${esc(c.meta.provider)} (consolidated where available). Fiscal years end in March for most Indian companies.</div>`;
};
window.setTab = setTab;

/* ---------------- screener ---------------- */
const PRESETS = {
  redflag: (r) => r.risk >= 45, manip: (r) => r.m !== null && r.m > -1.78 && r.m_conf !== "low",
  quality: (r) => r.f !== null && r.f >= 7 && r.risk <= 25, clean: (r) => (r.rev_g ?? 0) >= 15 && (r.cfo_pat ?? 0) >= 0.8 && r.risk <= 20 && (r.roce ?? 0) >= 15,
  distress: (r) => r.z !== null && r.z < 4.35, oneoff: (r) => r.adj_gap !== null && Math.abs(r.adj_gap) >= 15,
};
let preset = null;
async function loadScreener() {
  if (!state.scan) {
    $("scrList").innerHTML = `<div class="loading"><div class="spinner"></div><p>Loading nightly scan…</p></div>`;
    try { state.scan = await api("/api/screener"); } catch (e) { $("scrList").innerHTML = `<div class="error">${esc(e.message)}</div>`; return; }
  }
  const s = state.scan;
  $("scanStamp").textContent = s.generated_at ? `scan ${new Date(s.generated_at).toLocaleDateString("en-IN")} · ${nf(s.rows.length, 0)} cos` : "";
  if (!s.rows.length) { $("scrList").innerHTML = `<div class="card callout">${esc(s.message || "No scan available yet.")}</div>`; return; }
  drawScreener();
}
function drawScreener() {
  const t = $("fText").value.trim().toLowerCase(), noFin = $("fNoFin").checked, minM = +$("fMcap").value || 0;
  let rows = state.scan.rows.filter((r) => (!noFin || !r.fin) && (!minM || (r.mcap_cr || 0) >= minM) && (!t || `${r.symbol} ${r.name} ${r.sector} ${r.industry}`.toLowerCase().includes(t)) && (!preset || PRESETS[preset](r)));
  const [k, dir] = $("fSort").value.split("_"), key = { risk: "risk", m: "m", f: "f", mcap: "mcap_cr", roce: "roce", revg: "rev_g" }[k];
  rows.sort((a, b) => ((b[key] ?? -1e9) - (a[key] ?? -1e9)) * (dir === "a" ? -1 : 1));
  $("scrCount").textContent = `${nf(rows.length, 0)} matches`;
  $("scrList").innerHTML = rows.slice(0, 300).map((r) => `<div class="srow" data-sym="${esc(r.symbol)}"><div><b>${esc(r.symbol)}</b> <span class="muted small">${r.mcap_cr ? "₹" + nf(r.mcap_cr, 0) + " Cr" : ""}</span>
    <div class="muted small">${esc(r.name || "")}</div>
    <div class="tags small"><span class="pill info">M ${r.m ?? "—"}</span><span class="pill info">F ${r.f ?? "—"}</span><span class="pill info">Z ${r.z ?? "—"}</span>${r.high ? `<span class="pill high">${r.high} high</span>` : ""}${r.medium ? `<span class="pill medium">${r.medium} med</span>` : ""}${isNum(r.adj_pe) ? `<span class="pill info">adj P/E ${nf(r.adj_pe, 0)}</span>` : ""}</div></div>
    <div class="score"><strong class="grade-${r.grade}">${r.risk}</strong><span class="muted small">${r.grade}</span></div></div>`).join("") + (rows.length > 300 ? `<p class="muted small pad">Showing first 300 — refine filters.</p>` : "");
  bindRows($("scrList"));
}
$$("#presets button").forEach((b) => b.onclick = () => { preset = preset === b.dataset.preset ? null : b.dataset.preset; $$("#presets button").forEach((x) => x.classList.toggle("on", x.dataset.preset === preset)); state.scan && drawScreener(); });
["fText", "fSort", "fNoFin", "fMcap"].forEach((id) => $(id).addEventListener("input", () => state.scan && state.scan.rows.length && drawScreener()));

/* ---------------- settings ---------------- */
function renderSettings() {
  const s = LS.get("settings", {});
  $("sProvider").value = s.provider || "gemini"; $("sKey").value = s.key || ""; $("sModel").value = s.model || ""; $("sBase").value = s.base || ""; $("sPin").value = s.pin || "";
  const h = state.health;
  $("aiServer").textContent = h ? (h.ai_server_key ? `Server has its own ${h.ai_provider} key configured.` : "Server has no AI key configured.") : "";
  $("dataInfo").textContent = h ? `Universe: ${nf(h.universe.count, 0)} companies (${h.universe.source}) · server v${h.version}` : "Server not reachable.";
}
$("saveSettings").onclick = () => {
  LS.set("settings", { provider: $("sProvider").value, key: $("sKey").value.trim(), model: $("sModel").value.trim(), base: $("sBase").value.trim(), pin: $("sPin").value.trim() });
  toast("Saved on this device"); ping();
};
$("refreshUniverse").onclick = async () => { try { const d = await api("/api/universe/refresh", { method: "POST" }); toast(d.saved ? `Loaded ${d.saved} NSE symbols` : d.message, 4000); ping(); } catch (e) { toast(e.message); } };
$("startScan").onclick = async () => {
  if (!confirm("Scan every NSE company on this server? Takes 1–2 hours. Best on your PC — on Render the nightly GitHub scan is used instead.")) return;
  try { await api("/api/scan/start", { method: "POST", body: "{}" }); pollScan(); } catch (e) { toast(e.message); }
};
async function pollScan() {
  try { const s = await api("/api/scan/status"); $("scanStatus").textContent = s.running ? `Scanning… ${s.done}/${s.total} (${s.errors} errors) · ${s.current}` : s.total ? `Last scan: ${s.done}/${s.total} done` : ""; if (s.running) setTimeout(pollScan, 4000); else state.scan = null; } catch {}
}
$("clearLocal").onclick = () => { if (confirm("Delete watchlist, adjustments, saved reports and settings on this device?")) { Object.keys(localStorage).filter((k) => k.startsWith("qsi.")).forEach((k) => localStorage.removeItem(k)); toast("Cleared"); renderSettings(); } };
// Settings dialog uses confirm() deliberately — simple and native on mobile.

/* ---------------- boot ---------------- */
function showPin(msg) { $("pinErr").textContent = msg || ""; $("pinModal").classList.remove("hidden"); setTimeout(() => $("pinInput").focus(), 50); }
async function tryPin() {
  const pin = $("pinInput").value.trim(); if (!pin) { $("pinErr").textContent = "Enter the PIN"; return; }
  $("pinGo").disabled = true; $("pinGo").textContent = "Checking…";
  try {
    const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), 25000);
    $("pinErr").textContent = "If the server was asleep this can take up to 60 seconds…";
    let r = await fetch("/api/auth/check", { headers: { "X-App-Pin": pin }, signal: ctl.signal, cache: "no-store" });
    if (r.status === 404) r = await fetch("/api/health", { cache: "no-store", signal: ctl.signal });  // older server build
    clearTimeout(timer);
    if (r.status === 401) { $("pinErr").textContent = "Wrong PIN — use the APP_PIN value from Render."; }
    else if (!r.ok) { $("pinErr").textContent = `Server is starting up (${r.status}). Wait a minute and tap Unlock again.`; }
    else { LS.set("settings", { ...LS.get("settings", {}), pin }); $("pinModal").classList.add("hidden"); $("pinInput").value = ""; toast("Unlocked — PIN saved on this phone"); route(); }
  } catch (e) { $("pinErr").textContent = e.name === "AbortError" ? "Server is waking up or redeploying. Wait 1 minute, then tap Unlock again." : "Server not reachable — check internet and try again."; }
  $("pinGo").disabled = false; $("pinGo").textContent = "Unlock";
}
$("pinGo").onclick = tryPin;
$("pinInput").addEventListener("keydown", (e) => e.key === "Enter" && tryPin());
async function ping() {
  try { state.health = await (await fetch("/api/health")).json(); $("netDot").className = "dot ok"; }
  catch { $("netDot").className = "dot bad"; }
  if (state.health && state.health.pin_required && !LS.get("settings", {}).pin) showPin("");
  if (!$("view-home").classList.contains("hidden")) renderHome();
}
let deferredPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferredPrompt = e; $("installBtn").classList.remove("hidden"); });
$("installBtn").onclick = async () => { if (!deferredPrompt) return; deferredPrompt.prompt(); await deferredPrompt.userChoice; deferredPrompt = null; $("installBtn").classList.add("hidden"); };
window.addEventListener("online", ping); window.addEventListener("offline", () => ($("netDot").className = "dot bad"));
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
ping(); route();
