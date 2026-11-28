# Quantum Stock Intelligence v2.0

A forensic accounting and adjusted-earnings research app for **every NSE-listed company**. You install it on your Android phone as a PWA. It runs free: Render's free tier hosts the server, GitHub Actions runs the nightly scan, and the AI uses a free Gemini or Groq API key.

## What is inside

| Area | What it does |
|---|---|
| **Universe** | Search covers all NSE main-board and SME stocks, using NSE's official master file (refreshed weekly). If a stock isn't in the list, the app falls back to a Yahoo search. |
| **Forensic models** | Beneish M-Score (all 8 variables, with a confidence rating and any imputed inputs shown), Piotroski F-Score (9 tests), Altman Z''-EM, Montier C-Score (6 tests). |
| **Red-flag tests** | 20+ rules. Each flag shows its **evidence** (the number that triggered it) and **what to verify in the annual report**. Examples: multi-year cash conversion, negative CFO alongside profit, accruals, receivables or inventory growing faster than sales, DSO stretching, dependence on other income, the **cash-yield test** (a large cash pile earning little interest, the Satyam pattern), low book tax vs cash tax, depreciation-rate cuts, suspiciously low or high interest cost (possible capitalised interest), a large CWIP balance, capitalisation of intangibles, dilution, one-offs that recur, and governance risk. |
| **Banks / NBFCs** | Detected automatically. Industrial models are switched off, and checks suited to lenders are used instead. |
| **Adjusted earnings** | Three layers: Reported PAT → **Adjusted PAT** (after-tax exceptional and unusual items removed) → **Core PAT** (other non-operating income also removed). Shown per year with EPS and P/E. You can add your own adjustments from annual-report notes, each with a reason and source. They are taxed automatically and saved on the phone. |
| **Filings** | Reads NSE corporate announcements and promoter pledges, and classifies them: auditor resignation, qualified opinion, SEBI/SFIO/ED action, default, rating downgrade, forensic audit, insolvency, KMP exits, pledges, RPTs, delayed results. Produces a "filing-adjusted" risk score. |
| **AI analyst** | Writes a full forensic research note and answers follow-up questions. The model receives only the computed numbers and is told not to invent figures. With no key, a rules engine writes the note instead. |
| **Valuation** | Reverse DCF (the growth the current price implies), a DCF fair value, and P/E on reported, adjusted and core EPS, plus FCF yield. |
| **Screener** | All NSE stocks with risk score, M, F, Z, C, flag counts and adjusted P/E. Presets: Red-flag list, Beneish watch, Quality, Clean growers, Distress, Big one-offs. |
| **Phone app** | Installable, works full screen, keeps the last 6 reports and AI notes for offline use, and stores watchlist, adjustments and settings on the device. |

---

## Option A — Phone app from anywhere (recommended): Render + GitHub, both free

1. **Create a GitHub repo** (for example `quantum-stock-intelligence`) and upload every file in this folder, including the `.github` folder.
2. **Deploy on Render:** go to render.com → **New → Blueprint** → choose the repo. Render reads `render.yaml`. When it asks for environment variables, set:
   - `APP_PIN`: any PIN, e.g. `4821`. This stops strangers using your server and your AI quota.
   - `GEMINI_API_KEY`: a free key from https://aistudio.google.com/apikey (optional; you can also enter it on the phone).
3. When the deploy finishes, you get an address like `https://quantum-stock-intelligence.onrender.com`.
4. **On your Android phone**, open that address in **Chrome** and tap **⋮ → Install app** (or the *Install* chip in the app's top bar). Open Settings and enter your PIN.
5. **Nightly scan of every stock:** in GitHub → **Actions**, enable workflows, then run **"Nightly forensic scan"** once by hand (*Run workflow*). After that it runs every weekday night and commits `data/scan_results.json`, and Render redeploys with the fresh results.
   - If the repo is **public**, you can instead set `SCAN_URL` on Render to `https://raw.githubusercontent.com/<you>/<repo>/main/data/scan_results.json`. The app then fetches new scan results without redeploying.

**Free-tier notes**
- Render's free server sleeps after 15 minutes without use. The first open after that takes about 30–50 seconds.
- NSE often blocks data-centre IP addresses. If the **Filings** tab says NSE is unreachable on Render, run the app on your PC (Option B), where filings work. Everything else uses Yahoo and works on Render.
- If the GitHub log shows `Universe: seed list`, NSE blocked GitHub as well. Run the app once on your PC (it downloads `data/universe.csv`), then commit that file to the repo.

## Option B — Run on your Windows PC, use it from your phone on home Wi-Fi

1. Unzip to, for example, `E:\QuantumStockIntelligence`.
2. Double-click **START_HERE.bat**. The first run installs packages, and the window then shows your PC's Wi-Fi address.
3. On the PC, open http://127.0.0.1:5055. On the phone (same Wi-Fi), open `http://<PC-address>:5055`.
4. Optional: copy `.env.example` to `.env` and add `GEMINI_API_KEY`.
5. Double-click **RUN_FULL_SCAN.bat** to scan every NSE stock locally (about 1–2 hours, and you can resume it). Or use *Settings → Run full scan*.

> Over plain `http://` on Wi-Fi, Chrome adds the app as a home-screen shortcut rather than a full install. Full installation needs HTTPS, which Option A gives you.

## Free AI options
- **Google Gemini** (default): get a key at https://aistudio.google.com/apikey. The app uses `gemini-flash-latest`. If Google retires that name, the app finds a current Flash model on its own. Free-tier limits are set by Google and can change.
- **Groq** (OpenAI-compatible): get a key at https://console.groq.com/keys. In Settings, choose *Groq / OpenAI-compatible*. If the default model is retired, type a current model name from Groq's model list.
- You can enter keys on the phone (stored only on the device and sent to your own server over HTTPS) or as server environment variables.

## Command line
```
python app.py                          # server on port 5055
python scan.py --limit 100             # quick test scan
python scan.py --refresh-universe      # full NSE scan
python tests/test_engine.py            # offline engine tests (synthetic data)
python tests/dev_server.py             # offline demo UI on port 5056
```

## Methodology and limits
- Data comes from Yahoo Finance (via yfinance), usually consolidated statements with up to 5 annual periods. Line items are matched by **exact field name only**. A field is either the provider's figure or marked missing, never guessed. The app shows a data-coverage percentage for every company; a low score backed by low coverage is weak evidence.
- Beneish uses the 8-variable 1999 model: above −1.78 is the manipulator zone, −2.22 to −1.78 is grey. Altman uses Z''-EM (3.25 + 6.56X1 + 3.26X2 + 6.72X3 + 1.05X4), with safe above 5.85 and distress below 4.35.
- Tax on unusual items uses Yahoo's figure where it exists, otherwise the effective tax rate (25% fallback).
- **Red flags and scores are prompts to investigate. They are not findings of fraud.** Anything material must be confirmed against the audited annual report (auditor's report, KAMs, CARO 2020, RPT note, contingent liabilities) and the exchange filings. Not investment advice.
