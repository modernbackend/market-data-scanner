# Day Trader Skill — Integration Assessment for Meta Muse NSE/BSE V2 (Phase 3.1)

- **Upstream:** https://github.com/jakeschincariol/day-trader-skill (GitHub owner casing in API responses: `Jakeschincariol`)
- **Commit inspected:** `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd` (the `ref` returned by the GitHub read API for every path; branch name not returned by `get_file_contents`, so no branch is claimed)
- **Plugin version:** 2.0.0 (`.claude-plugin/plugin.json`)
- **Review date:** 2026-12-21 (IST)
- **Method:** read-only review via GitHub `get_file_contents` — root listing, `LICENSE`, `README.md`, `.claude-plugin/{plugin,marketplace}.json`, every skill's `SKILL.md` + Python module + example JSON, and the `tests/` listing/fixtures inventory. **No upstream code was executed**, and upstream tests were not run.
- **Scope rule (unchanged):** Meta Muse is signals/research only — no order placement, no broker credentials.

## Executive verdict

The pre-approved direction is **confirmed by the evidence**:

| Skill | Decision | One-line reason |
|---|---|---|
| trader-scanner | **ADAPT** | Sound two-stage scan + partial-result honesty; universe/data layer is entirely US/Yahoo. |
| trader-news | **ADAPT** | Dedupe/tag/state concepts transfer; Yahoo RSS + SEC 8-K do not. |
| trader-entry | **ADAPT** | Completed-bar trigger state machine transfers; session clock/bars do not. |
| trader-exit | **ADAPT** | Stop/target/R planning with refusals transfers; cent rounding/US times do not. |
| trader-timemachine | **ADAPT** | Seeded bootstrap + historical replay is the most original concept; needs Indian bars/costs/circuits. |
| trader-risk | **ADAPT** | PASS/BLOCK gate design transfers; PDT/Alpaca order schema/USD defaults must be stripped. |
| trader-budget | **ADAPT** | Multi-constraint sizing + "which limit decided" transfers; output must be a signal ticket, not an Alpaca bracket order. |
| trader-alerts | **ADAPT** | Ring-once rule engine transfers; NYSE clock/Yahoo/Stooq quotes do not. |
| trader-analyst | **ADAPT** (concept only, lowest reuse) | YoY/margin/TTM framing transfers; EDGAR XBRL/CIK layer has no Indian equivalent to reuse. |
| trader-broker | **EXCLUDE** | Its entire purpose is order execution via Alpaca MCP / IBKR connector with API keys — outside Meta Muse scope. |
| trader-pelosi | **EXCLUDE** | US Congress STOCK Act PTR tracker (House Clerk PDFs); no Indian-market analogue in scope. |

No skill is **ADOPT** (usable as-is): every module hard-codes US Eastern time handling, and most hard-code USD, NYSE/Nasdaq calendars, or US data endpoints.

**Implementation stance:** concepts are to be **independently implemented** in Meta Muse. **No upstream code is copied.** No snippet was found that is worth reusing verbatim — the reusable parts are ideas (state machines, gate lists, honesty rules), and the code itself is heavily duplicated across modules (each file re-implements Eastern-time conversion; five files embed their own NYSE holiday table), which is an anti-pattern we should not import. If a future change ever does copy a substantial portion, the MIT notice below must be included (see License).

## License verification

**Verdict: MIT, verified from the `LICENSE` file at the inspected commit** (blob SHA `ac31f09aba721de8d139c7bef3d5024421426472`, 1,073 bytes). Exact copyright line:

```
MIT License

Copyright (c) 2026 Jake Schincariol
```

The remainder is the standard MIT text, including the condition: *"The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software."* The README ("Free, MIT, no signup, no API key"), `plugin.json` (`"license": "MIT"`), and author attribution (Jake Schincariol) are consistent with the LICENSE file. Note the copyright year is 2026 as written upstream; it is reproduced exactly, not corrected.

Consequences for us:

1. Independent reimplementation of concepts needs no notice, but attribution in this assessment is retained as good practice.
2. Any future verbatim reuse of code or substantial documentation text **must** carry `Copyright (c) 2026 Jake Schincariol` plus the MIT permission notice in the copy.
3. MIT covers the upstream code/docs only — it grants **no rights in the data sources** (Yahoo Finance, Nasdaq Trader, SEC EDGAR, House Clerk, Stooq, Alpaca). Each source's own terms still apply, which is a separate reason not to adopt the Yahoo-scraping layer.

## Upstream repository structure

```
.claude-plugin/   plugin.json (665 B), marketplace.json (787 B)
LICENSE           MIT, Copyright (c) 2026 Jake Schincariol
README.md         11,216 B — overview, worked TSLA example (19 Oct 2026), fine print
trader-scanner/   SKILL.md (10,940 B), scan.py (47,679 B, ~1,083 lines)
trader-news/      SKILL.md (5,346 B),  news.py (22,467 B, ~546 lines)
trader-entry/     SKILL.md (7,715 B),  entry.py (42,324 B, ~960 lines)
trader-exit/      SKILL.md (6,987 B),  exit.py (31,107 B, ~735 lines)
trader-timemachine/ SKILL.md (9,624 B), timemachine.py (43,070 B, ~956 lines)
trader-risk/      SKILL.md (9,608 B),  check.py (39,151 B, ~819 lines)
trader-budget/    SKILL.md (8,629 B),  size.py (39,238 B, ~881 lines),
                  config.example.json, targets.example.json (Berkshire 13F weights)
trader-alerts/    SKILL.md (8,204 B),  alerts.py (32,825 B, ~787 lines), alerts.example.json
trader-analyst/   SKILL.md (5,943 B),  facts.py (23,996 B, ~548 lines), metrics.example.json
trader-broker/    SKILL.md (11,451 B), ticket.py (32,390 B, ~720 lines),
                  claude_desktop_config.example.json (Alpaca MCP, placeholder keys)
trader-pelosi/    SKILL.md (7,395 B),  ptr.py (22,928 B, ~566 lines)
tests/            unittest suite (test_<skill>.py per skill + test_repo.py, _load.py)
                  + offline fixtures cut from real US data (Yahoo JSON, Stooq CSV,
                  SEC companyfacts/submissions/8-K XML, Nasdaq SymDir excerpts,
                  House Clerk 2026FD.zip + PTR texts, gzipped 5-minute bar walls)
```

Design traits worth noting:

- **Pure standard-library Python 3.8+**, no pip dependencies. Imports across all 11 modules are only `argparse, csv, datetime, decimal, email.utils, gzip, hashlib, io, json, math, os, random, re, shutil, statistics, subprocess (pelosi only), sys, time, urllib.*, xml.etree.ElementTree, zipfile`. That is a genuine supply-chain plus — but each skill is a self-contained monolith, so time/calendar/HTTP helpers are copy-pasted per file.
- **File-based pipeline:** skills communicate through a `trader/` folder (`watchlist.json → entry.json → plan.json → timemachine.json → orders.json → state/risk.json → state/broker.json`, plus `config.json`, `portfolio.json`, `prices.json`, `alerts.json`, `state/news.json`, `state/alerts.json`, `state/pelosi.json`). The staged-artifact idea maps well to our shadow-mode pipeline; the plaintext portfolio/state files do not (see Security).
- **Offline-first testability:** `--offline` fixture modes, `--now` clock pinning, and seeded simulation are built in. This is the single most transferable engineering habit in the pack.
- **Honesty rules in the SKILL.md prompts:** "matched a rule, never a buy", partial scans labelled partial, simulation ≠ prediction, stop ≠ guaranteed fill. These align with our capital-preservation, signals-only posture and should be adapted into report wording.

## Cross-cutting US-market assumptions (all skills)

1. **Clock:** hand-rolled US Eastern conversion with DST rules (`_nth_sunday`, `eastern_offset`, `to_eastern` duplicated in nearly every module). Session 09:30–16:00 ET, entry window default 09:45–15:30, flat-by 15:55, 13:00 early closes, NYSE holidays hard-coded for 2026–2027 in five modules. India: IST (no DST), 09:15–15:30 session, 09:00–09:15 pre-open auction, NSE/BSE holiday calendar + Muhurat session, broker MIS square-off times vary (~15:15–15:20) — all must come from our own calendar module, never constants copied from upstream.
2. **Currency/units:** USD everywhere (`max_order_usd`, `money()`, cent rounding `floor_cents`, $5 min price, $5 min order). India: INR, tick size from the instrument master (do not hard-code ₹0.05 — tick regimes have been revised by price band), equity lot size 1, price bands/circuit limits (5/10/20%), ASM/GSM and T2T/BE-series restrictions that have no US equivalent in the pack.
3. **Costs:** effectively zero-cost modelling (no commissions, spreads only as a "stop too tight" check). India needs the full stack before any R-multiple is honest: brokerage, STT, exchange transaction charges, SEBI turnover fee, GST, stamp duty, DP charges on delivery sells, plus slippage/impact — the same lesson as our 5 EMA backtest, where costs killed the strategy.
4. **Instruments:** plain US tickers (1–5 letters, class shares like BRK.B), OCC option symbols, ADR/preferred/warrant filtering by name heuristics. India: ISIN-canonical master (ours: 5,311 instruments, 2,473 dual-listed), NSE symbol ≠ BSE scrip code, series (EQ/BE/etc.), segment and surveillance flags from the master — name heuristics must not be reused.
5. **Regulation:** FINRA PDT rule guard (with a note that the $25k minimum was removed 4 Jun 2026, phase-in to Oct 2027), margin/short/options/crypto toggles, STOCK Act, wash-sale tax note. None applies in India; relevant Indian constraints (intraday leverage/MIS rules, short-selling only intraday for retail with square-off, SEBI algo/retail API rules if a broker API is ever approved) must be modelled from Indian sources, not translated from these.
6. **Long-only day-trade framing:** entry/exit are long-only, flat by close. Our profile is intraday + swing, so swing holding, overnight gap risk, and delivery (CNC) vs intraday (MIS) distinctions must be added; upstream has no concept of them.

## Cross-cutting security findings

1. **No API keys in 9 of 11 skills** — verified: the only environment variable read anywhere is `SEC_USER_AGENT` (news, analyst). Risk/budget/broker modules make **no network calls at all** (`check.py`, `size.py`, `ticket.py` import no `urllib`). Order placement is never in Python code; it is delegated to an external MCP/connector tool invoked by the LLM (broker skill only).
2. **Unofficial scraping:** Yahoo Finance `query1/query2.finance.yahoo.com` chart/spark endpoints and RSS, Nasdaq Trader SymDir files, Stooq CSV (`.us` suffix). README admits Yahoo is "free and unofficial… can lag, change or rate-limit". Requests use a browser-like User-Agent (`Mozilla/5.0 (compatible; day-trader-skill/2.0; …)`). For Meta Muse this layer is **not adoptable**: terms-of-service, 429/block risk (we already hit NSE 403s), and no data-quality guarantees. Our provider-neutral interfaces + official bhavcopy/master remain the source of truth.
3. **SEC identity disclosure:** news/analyst require a User-Agent containing the user's **name and email** (`sec_user_agent` in `trader/config.json` or `SEC_USER_AGENT` env) per SEC fair-access policy. Personal data in a plaintext config file; irrelevant for India, but a reminder that any future filings fetcher must not embed personal identifiers by default.
4. **Broker credentials (exclude):** `claude_desktop_config.example.json` instructs typing `ALPACA_API_KEY` / `ALPACA_SECRET_KEY` into a plaintext Claude Desktop config, launching `uvx alpaca-mcp-server` **unpinned** (supply-chain exposure: whatever version resolves at run time gets trading keys), plus an Interactive Brokers MCP connector (`https://api.ibkr.com/v1/api/mcp`). Mitigations upstream are real (paper default, "Needs approval", never "Always allow", explicit per-order yes, risk fingerprint match) but the whole surface is out of scope for Meta Muse.
5. **Prompt-injection surface:** news headlines, SEC filings, earnings transcripts, and PTR PDFs are third-party text fed to an LLM that (in the full pack) can reach an order tool. Upstream's gates reduce but do not eliminate this. In our adaptation, filings/news text must be treated as untrusted data: no instruction-following from document content, and since we have no order tool, blast radius stays at report quality.
6. **Local state sensitivity:** `trader/portfolio.json`, `orders.json`, `state/*.json` hold positions, cash, approvals and fills in plaintext, with no integrity protection — the risk gate trusts `state/risk.json` verdicts and order fingerprints (SHA-based, a good concept) but files are user-editable. Our SQLite store + shadow-mode audit trail is the correct replacement.
7. **Subprocess/zip/XML (pelosi, news):** pelosi shells out to `pdftotext -layout` (located via `shutil`) on downloaded PDFs and unzips the House Clerk index; news/analyst parse XML/JSON from the network with `ElementTree`. No `eval`/`exec` of remote content was found (keyword hits were for "evaluate"-style names). Excluded anyway, but any Indian filings parser must sandbox PDF/zip handling similarly.
8. **Rate-limit politeness:** pauses between requests, query2→query1 fallback on 429/5xx, one retry after 5 s, SEC skipped without a User-Agent. Good manners worth keeping in any fetcher we write, within official-source terms.


## Per-skill assessment

### 1. trader-scanner — ADAPT

- **Purpose:** Build the US universe from Nasdaq Trader symbol directories (~5,943 names after filtering ETFs/test issues/warrants/SPAC units/preferreds/ADRs-in), run a pre-market daily-close scan (20-day closing-high breakout, bull flag, reclaim MA20, RSI14 oversold, oversold bounce) and an intraday opening-range-breakout scan on 5-minute bars; write `trader/watchlist.json`.
- **Source/deps:** `SKILL.md` + `scan.py` (47,679 B). Stdlib only. Two-stage ORB design is the best idea: stage 1 spark closes (20 symbols/request) as a necessary-condition filter, stage 2 per-symbol chart confirmation with real highs/lows, capped by `--max-confirm` with explicit `PARTIAL` labelling. Usable-chart rule: every 5-minute bar present, completed bars only, off-grid live tick dropped.
- **US assumptions:** Nasdaq SymDir formats, ticker grammar, name-based security-type heuristics, 09:30 open, OR = first 15 min (9:30/9:35/9:40 bars), $5 min price, 1M min volume, NYSE calendar.
- **Data deps:** `nasdaqtrader.com/dynamic/SymDir/{nasdaqlisted,otherlisted}.txt`; Yahoo spark + v8 chart (unofficial). Whole-universe daily scan ≈298 requests/~145 s; ORB ≈4 min — i.e. batch, not streaming.
- **Security:** No credentials, no orders. Scraping/ToS + 429 risk only; writes watchlist/universe files.
- **Reusability:** Concepts high (two-stage filter→confirm, completeness rules, partial honesty, liquidity ranking by price×volume); code low (universe, endpoints, clock all US).
- **Indian modifications:** Universe from ISIN master (NIFTY 200 / broad universe per pending decision), tradable/surveillance/series flags instead of name heuristics; EOD setups from bhavcopy OHLC (we have real highs/lows, so closing-high approximations can be upgraded); OR anchored 09:15 IST with pre-open auction handling; min-price/volume thresholds in INR and delivery-% aware; circuit-locked and ASM/GSM names excluded or flagged; intraday bars only from an approved provider (broker deferred — until then scanner intraday mode stays shadow/EOD).
- **Tests required:** Fixture bhavcopy days reproducing known hits; missing-bar/halt/circuit-lock exclusion; partial-scan labelling when confirm cap binds; IST session-boundary and holiday/Muhurat cases; dual-listed ISIN dedupe (NSE vs BSE same company counted once).

### 2. trader-news — ADAPT

- **Purpose:** Per-ticker Yahoo headlines + SEC EDGAR 8-K filings (item-code tagged: 2.02 earnings, 2.03 debt, etc.) + move-vs-prev-close, deduped against `state/news.json` so only new items show, keyword-tagged (earnings/analyst/deal/halt/regulatory/macro), newest first in ET.
- **Source/deps:** `SKILL.md` + `news.py` (22,467 B). RSS/Atom XML parsing, CIK lookup via `sec.gov/files/company_tickers.json`, fingerprint dedupe, mention patterns across watchlist.
- **US assumptions:** EDGAR forms/item codes, CIK identity, US headline sources, ET timestamps, halt terminology (LULD-style).
- **Data deps:** Yahoo RSS (`feeds.finance.yahoo.com/rss/2.0/headline?s=<TICKER>&region=US`), Yahoo chart for moves, `sec.gov` browse-edgar Atom. Requires `SEC_USER_AGENT` name+email or SEC part is skipped.
- **Security:** Personal email in config/env; untrusted headline/filing text into LLM context (injection); scraping terms. No keys, no orders.
- **Reusability:** Dedupe/state/tagging/catalyst taxonomy concepts high; every source adapter must be replaced.
- **Indian modifications:** Sources become NSE/BSE corporate announcements, results/board-meeting intimations, bulk/block deals, shareholding-pattern and insider (PIT Reg 7) / SAST disclosures — there is no EDGAR/CIK/8-K equivalent, and exchange announcement feeds have their own access terms (our NSE 403 experience applies; BSE-first, manual-required fallback as in Phase 2). Identity via ISIN master; timestamps IST with filing-vs-dissemination time distinction; tags remapped (results, order win, promoter pledge, rating action, ASM/GSM inclusion, circuit hit). No personal-data User-Agent.
- **Tests required:** Dedupe across restarts (same announcement via NSE + BSE = one item, ISIN-matched); stale/replayed filing suppression; tag precision on fixture announcements; timezone/filing-time ordering; source-down degradation labelled, not silent.

### 3. trader-entry — ADAPT

- **Purpose:** Watch one setup bar-by-bar; states waiting / triggered / expired / not-open-yet. Trigger = first **completed** 1m/5m bar closing above opening-range high or a given level, optional volume multiple; writes `trader/entry.json`. Long-only.
- **Source/deps:** `SKILL.md` + `entry.py` (42,324 B). Polling `watch --every 30`, `--offline` fixtures, entry-window defaults 09:45–15:30 ET from config.
- **US assumptions:** 09:30 open, ET window, Yahoo bar grid, long-only, no price bands (a close above range is always tradeable).
- **Data deps:** Yahoo v8 chart 1m/5m (unofficial, delayed/lagging admitted).
- **Security:** No credentials/orders. Risk is decision-grade: acting on lagged unofficial bars — must never feed live signals without an approved feed.
- **Reusability:** State machine + completed-bar discipline + "waiting and how far" reporting: high. Polling loop: replace with our 5-min monitor/digest cadence.
- **Indian modifications:** OR from 09:15 IST (first 15 min = 09:15–09:30 bars, pre-open price excluded or explicitly handled); entry window in IST aligned to our pre-market/intraday schedule; circuit-lock/upper-band check (triggered but unbuyable ≠ entry); volume check vs delivery/intraday norms; swing entries (daily close triggers) added; short side only if/when intraday-short rules are modelled — default remains long-only.
- **Tests required:** Forming-bar never triggers; gap-through-level handling; expired after window; halted/circuit-locked symbol states; replay of fixture sessions reproducing trigger time/price exactly; clock-pinned IST boundary tests.

### 4. trader-exit — ADAPT

- **Purpose:** Pre-entry exit plan: stop at OR midpoint (default) / OR low / price / % / ATR multiple, floored to the cent; target 2R default (1R or price); refuses stop ≥ entry, target ≤ entry, or stop too tight vs spread; flat-by 15:55 ET; writes `trader/plan.json`.
- **Source/deps:** `SKILL.md` + `exit.py` (31,107 B), `decimal` money handling, ATR from Yahoo bars when needed.
- **US assumptions:** Cent tick, USD, 15:55 flat-by, min reward:risk default 1.0, long-only, no costs in R.
- **Data deps:** Entry file from trader-entry; optional Yahoo chart for OR/ATR.
- **Security:** None beyond plan-file integrity. Refusal-with-reason pattern is a safety feature worth keeping.
- **Reusability:** High — this is arithmetic + guardrails. Note the upstream worked example uses 1R while the default is 2R; our own open decision (1.5R Target-1 vs 2R gate) must be settled in our config, not inherited.
- **Indian modifications:** Tick-size rounding from instrument master (stop rounded away from entry to a valid tick); R computed **net of Indian costs + slippage**, not gross; flat-by in IST per product type (MIS square-off vs CNC swing — no forced flat for swing, instead time-stop); stop placement aware of circuit bands (stop beyond lower circuit is fiction); ATR from bhavcopy history.
- **Tests required:** Refusal matrix (invalid stop/target/tight stop); tick rounding both directions; net-R with full cost stack vs gross; swing vs intraday plan variants; plan-file schema validation.

### 5. trader-timemachine — ADAPT

- **Purpose:** Pre-trade reality check: 10,000 seeded bootstrap replays of the rest of the session (each future 5-min bar drawn from the stock's own bars at ±2 slots over prior ~59 sessions, scaled), plus historical replay of the same rule on every past session; outputs target-first / stop-first / neither odds, close distribution, average R, one verdict. Seed 19 default for reproducibility.
- **Source/deps:** `SKILL.md` + `timemachine.py` (43,070 B), `random`/`statistics`. Window/seed/replays configurable; fan-chart percentile bands from a second 2,000-path run.
- **US assumptions:** 78 five-minute bars/session (09:30–16:00), Yahoo 60d/5m history, no costs, no circuits/halts in simulation (README admits earnings/halt/headline not modelled), long/short symmetric scaling.
- **Data deps:** Yahoo chart `range=60d&interval=5m` (unofficial; history depth/quality not guaranteed).
- **Security:** None (no keys/orders). Model risk is the issue: bootstrap odds presented as probabilities can mislead — upstream's "simulation, not prediction" framing must be retained and strengthened.
- **Reusability:** Highest originality in the pack; algorithm concept transfers directly, implementation must be ours (seeded RNG, slot-window resampling, historical replay pairing).
- **Indian modifications:** Session = 75 five-minute bars (09:15–15:30 IST); bars from our store/provider, not Yahoo; paths truncated by circuit limits and halt days excluded/flagged; costs + slippage deducted from R; corporate-action-adjusted history; swing variant (multi-day paths from daily bars) since upstream is intraday-only; minimum-history gate (illiquid names → UNAVAILABLE, as with our sector engine) instead of simulating on thin data.
- **Tests required:** Same seed+data ⇒ identical output; degenerate pools (flat/halted history) refuse or label; historical-replay counts reconcile with scanner/entry logic on fixtures; cost deduction verified; odds sanity vs known synthetic distributions; no look-ahead (pool strictly prior sessions).

### 6. trader-risk — ADAPT

- **Purpose:** PASS/BLOCK gate per proposed order before broker: stop required, loss-at-stop ≤ max loss/trade (from higher of entry and fresh price), reward:risk ≥ minimum, daily loss limit, trades/day, entry window/market-open, blocked tickers, order/position caps, cash buffer, margin/short/options/crypto toggles, PDT guard, malformed-order rejection. Verdicts in `state/risk.json`, orders matched by fingerprint.
- **Source/deps:** `SKILL.md` + `check.py` (39,151 B). **No network.** Validates Alpaca order schema (`ALPACA_FIELDS`, order types, TIFs, OCC option regex, US ticker regex).
- **US assumptions:** USD limits (defaults: $50/trade, $150/day, 3 trades/day, 75% max position, $4,000 max order), PDT, ET window 09:45–15:30, Alpaca field names.
- **Data deps:** Local files only (`config/orders/portfolio/prices/state`). Price freshness window 15 min.
- **Security:** Gate integrity depends on plaintext state files; fingerprint matching is a good concept. No credentials, no order placement — it only blocks.
- **Reusability:** Gate-list design + fingerprint + fresh-price loss measurement: high. Schema/defaults: discard.
- **Indian modifications:** Limits in INR tied to the user's profile (capital ₹1–3 lakh; resolve V2 0.5%/trade + max 4 positions vs V1 0.75% + max 5 — upstream defaults must not silently win); loss-at-stop net of costs; surveillance/ASM/GSM/T2T and circuit checks; concentration per ISIN across NSE+BSE; intraday vs swing exposure caps; stale-price rule from our feed timestamps; output is a signal verdict (PASS/BLOCK for a *signal ticket*), never an order authorisation.
- **Tests required:** Each gate blocks independently with reason; fingerprint mismatch after any field change; stale price blocks; daily-loss accumulation across verdicts; dual-listed concentration; config-default regression (Indian defaults locked by test).

### 7. trader-budget — ADAPT

- **Purpose:** Position sizing: whole shares fitting four limits (max loss/trade, position cap, max order, cash after buffer), names the binding constraint, refuses when stop distance makes max loss impossible; writes **one bracket order in Alpaca `place_stock_order` shape** to `trader/orders.json`. Also a v1 weights mode (13F-style target weights → share allocation, `targets.example.json` is Berkshire Q2 2026 top-5).
- **Source/deps:** `SKILL.md` + `size.py` (39,238 B), `config.example.json` ($5,000 budget, $50 max loss, paper:true, broker:alpaca). **No network**; prices from `trader/prices.json` with 15-min freshness.
- **US assumptions:** USD, Alpaca bracket semantics (whole shares, day/GTC), fractional-share toggle, 13F weights source.
- **Data deps:** Local plan/config/portfolio/prices files only.
- **Security:** No keys/orders placed; but its output artifact is literally an executable order payload for the broker skill — that coupling must be severed in adaptation.
- **Reusability:** Sizing arithmetic + binding-constraint explanation + refusal: high. Order-shape output and 13F mode: discard (Indian analogue would be shareholding-pattern data, out of scope here).
- **Indian modifications:** INR sizing for ₹1–3 lakh capital; quantity from risk-per-share **including round-trip costs**; tick/lot from master; margin/product awareness only as information (MIS vs CNC buying power differs; we place no orders); output = signal ticket (ISIN, entry/stop/target, qty, max loss ₹, binding limit) for manual execution; permanent watchlist names get no sizing privilege.
- **Tests required:** Binding-constraint correctness across limit combinations; refusal when 1 share already breaches max loss; cost-inclusive max loss; stale-price refusal; qty never exceeds cash/position caps after rounding.

### 8. trader-alerts — ADAPT

- **Purpose:** Ring-once alerts: above/below/stop/target levels, % move vs prev close, time-of-day, NYSE opening bell; plan → stop+target+flat-by trio in one step; writes `trader/prices.json` for sizing/risk.
- **Source/deps:** `SKILL.md` + `alerts.py` (32,825 B), `alerts.example.json`. NYSE 2026–2027 holidays + 13:00 early closes hard-coded; own ET conversion.
- **US assumptions:** NYSE clock/calendar, USD price levels, `.us` Stooq symbols, delayed quotes acceptable.
- **Data deps:** Yahoo chart JSON or Stooq CSV (`stooq.com/q/l/?s=<sym>.us`), one ticker at a time, unofficial/delayed.
- **Security:** No keys/orders; no webhook/SMTP/Telegram in code (alerts are CLI output/state). Delayed-data alerts on stops can fire late — labelling matters.
- **Reusability:** Rule types + ring-once state + plan-trio generation: high. Quote adapters/calendar: replace.
- **Indian modifications:** NSE/BSE calendar + IST (09:15 bell, 15:30 close, Muhurat); quotes from approved provider/store with explicit as-of timestamp and delay label; circuit-hit alert type; delivery into our existing digest/chat flow rather than a standalone poller; alert state in SQLite, not JSON files.
- **Tests required:** Ring-once across restarts; rearm behaviour; holiday/early-close suppression; stale-quote alert labelled stale; plan-trio generation from a signal ticket; IST boundary tests.

### 9. trader-analyst — ADAPT (concept only)

- **Purpose:** Earnings summary from SEC EDGAR XBRL company-facts (10-Q/10-K): revenue, gross/operating/net margins, net income, diluted EPS, quarter series with YoY, TTM, Q4 derived from annual minus 9M; latest earnings 8-K press release; optional pasted transcript.
- **Source/deps:** `SKILL.md` + `facts.py` (23,996 B), `metrics.example.json` (AAPL/AXP/BAC/GOOGL/KO with CIKs). US-GAAP concept fallback lists (e.g. revenue concepts, bank revenue handling), fiscal-period alignment with ±10-day YoY slack.
- **US assumptions:** CIK identity, EDGAR XBRL taxonomy, 10-Q/10-K/8-K forms, USD reporting, US fiscal calendars.
- **Data deps:** `data.sec.gov/api/xbrl/companyfacts/CIK##########.json`, `data.sec.gov/submissions/…`, `sec.gov/files/company_tickers.json`, Archives index. Requires `SEC_USER_AGENT` name+email.
- **Security:** Personal email disclosure; transcript/filing text injection surface; no keys/orders.
- **Reusability:** Lowest of the nine: framing (YoY + margins + TTM + "what changed" + stale-data note) transfers; the entire data/concept layer does not. Indian results are exchange filings (BSE/NSE results announcements, XBRL filings under Indian taxonomy where available) with consolidated vs standalone, exceptional items, and segment reporting that need independent design. **Challenge to pre-approved direction, mild:** keep ADAPT but sequence it last and treat as a new fundamentals module inspired by the framing, not a port.
- **Indian modifications:** ISIN-keyed company identity; BSE/NSE results + shareholding pattern sources with access-terms check; INR crore presentation; standalone/consolidated separation; bank/NBFC metric set differs (NII, GNPA) vs upstream margin template; results-date catalyst linking into news module; no personal-data User-Agent.
- **Tests required:** Fixture filings reproducing published numbers; consolidated/standalone never mixed; restated quarters handled; missing-concept → UNAVAILABLE not zero; YoY period alignment across fiscal year-ends.

### 10. trader-broker — EXCLUDE

- **Purpose:** Order execution: render ticket + exact Alpaca `place_stock_order` JSON, record user's explicit per-order yes (word-for-word, rejects "sure"/"yes to all"/wrong-stock replies), then LLM calls Alpaca MCP `place_stock_order` behind Claude's Allow-once card; flatten ticket by flat-by; fill/result logging feeding risk daily limit. Setup guides for Alpaca MCP (paper default) and IBKR connector.
- **Source/deps:** `SKILL.md` (11,451 B, longest) + `ticket.py` (32,390 B) + `claude_desktop_config.example.json`. `ticket.py` itself makes **no network calls** — execution is via external MCP/connector tools.
- **US assumptions:** Alpaca/IBKR accounts, USD, ET flat-by, bracket-order semantics, US market structure.
- **Data deps:** Local orders/risk/plan/portfolio/state files; external broker MCP servers.
- **Security:** This is the credential + execution surface: `ALPACA_API_KEY`/`ALPACA_SECRET_KEY` in plaintext desktop config, unpinned `uvx alpaca-mcp-server`, IBKR MCP endpoint, tool-permission configuration ("Needs approval", block options/crypto/close-all). Upstream gates (risk fingerprint PASS today + explicit yes + Allow once, paper default) are well designed, but adopting any of it contradicts Meta Muse's signals-only, no-credentials, manual-execution rules and the deferred-broker ADR. **Pre-approved EXCLUDE confirmed.** The only transferable idea — exact-ticket rendering with fingerprint — is already captured via risk/budget signal tickets, without an execution path.
- **Reusability:** None in scope. Do not import ticket/approval state machine; a signal ticket must not grow an "approve → place" path by accretion.
- **Indian modifications:** N/A — excluded. If broker integration is ever separately approved, it starts from our broker capability matrix/ADR (Upstox etc.), SEBI retail-algo rules, and Secure Vault credential handling — not from this skill.
- **Tests required:** None. Guard test instead: assert no order-placement code path or broker credential handling exists in adapted modules.

### 11. trader-pelosi — EXCLUDE

- **Purpose:** Track US Congress members' STOCK Act Periodic Transaction Reports: House Clerk yearly index zip + PTR PDFs → rows (member, owner, ticker, buy/sell, options strike/expiry, trade date, amount **range**, disclosure lag); alert once per new filing; flag holdings overlap; Senate via documented manual route.
- **Source/deps:** `SKILL.md` + `ptr.py` (22,928 B). Downloads `disclosures-clerk.house.gov/public_disc/financial-pdfs/<YEAR>FD.zip` and `ptr-pdfs/<YEAR>/<DocID>.pdf`; shells out to `pdftotext -layout` via `subprocess`; state in `trader/state/pelosi.json`, PDFs kept in `trader/state/ptr-pdfs/`.
- **US assumptions:** STOCK Act (disclose >$1,000 within 30/45 days), House Clerk formats, USD amount ranges, US tickers/options.
- **Data deps:** House Clerk public disclosures only; no keys.
- **Security:** Downloaded zip/PDF parsing + subprocess on untrusted documents; LLM summarisation of filing text. No credentials/orders (explicitly never copies options trades).
- **Reusability:** None for NSE/BSE scope. India has no equivalent legislator-trade disclosure feed; the nearest analogues (promoter/insider PIT disclosures, bulk/block deals) belong to the news/catalyst module on their own merits, not as a Pelosi port. **Pre-approved EXCLUDE confirmed.** Its honesty framing ("public filings, up to 45 days late, not inside information; amounts are ranges") is noted as report-wording inspiration only.
- **Indian modifications:** N/A — excluded.
- **Tests required:** None.

## Mapping: upstream skill → Meta Muse destination

Destination modules are the existing `stock_intelligence/src/stock_intel/` layout (V1 + Phase 2/3 additions); "new" marks modules to create under Phase 3.1 approval. Concepts only — no code copied.

| Upstream skill | Decision | Meta Muse destination |
|---|---|---|
| trader-scanner | ADAPT | `strategies/scanner/` (patterns) + `filters.py`/`ranking.py`; universe from `instruments.py` |
| trader-news | ADAPT | `news/catalysts.py` (+ filings adapter, new, BSE-first) |
| trader-entry | ADAPT | `strategies/entry.py`; bars via `market_data.py`/`market_store.py` |
| trader-exit | ADAPT | `risk_v2/exit_planner.py` |
| trader-timemachine | ADAPT | `backtesting_v2/scenario_simulator.py` (+ `backtest.py` history replay) |
| trader-risk | ADAPT | `risk_v2/risk_manager.py` (extends `risk.py`) |
| trader-budget | ADAPT | `risk_v2/position_sizer.py` — signal ticket output only |
| trader-alerts | ADAPT | `alerts/rules.py` |
| trader-analyst | ADAPT (concept) | `fundamentals/metrics.py` (new data layer; sequence last) |
| trader-broker | EXCLUDE | — none; broker remains deferred per ADR |
| trader-pelosi | EXCLUDE | — none |

Shared foundations the adaptation must use instead of upstream's per-file duplication: `india.py`/calendar (IST, NSE/BSE holidays), `instruments.py` (ISIN master, tick/series/surveillance), `eod.py`/`market_store.py` (official bars), cost model in risk/sizing (single source), SQLite state (not `trader/*.json`).

## Recommended Phase 3.1 sequencing

1. **Exit + budget + risk first** (pure arithmetic/gates, no new data deps; settle 1.5R-vs-2R and 0.5%/4-vs-0.75%/5 defaults in config with tests locking them).
2. **Entry + scanner on EOD/shadow bars** (completed-bar discipline; intraday only when an approved feed exists).
3. **Timemachine** on stored history with costs/circuits; label simulation limits in every report.
4. **Alerts** on existing monitor cadence with delay labelling.
5. **News/catalysts** BSE-first with dedupe; **analyst/fundamentals last** as a new module.
6. **Broker and Pelosi: no work, no stubs** that could grow into execution or US-disclosure tracking.

## Open questions for the parent/user

- Confirm Indian risk defaults (0.5%/trade, max 4 positions) and Target-1 rule (1.5R vs 2R) before exit/budget/risk adaptation locks them in.
- Broad universe vs NIFTY 200 for scanner adaptation (pending V2 decision) affects fixture/test design.
- Intraday bar source remains the gating dependency for entry/scanner-ORB/alerts live modes; until a broker/provider is approved these stay EOD/shadow.

*Review only: no upstream code was executed, no files other than this assessment were created or edited, and nothing was committed.*
