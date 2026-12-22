# Phase B — India day-trade modules (report, 22 Dec 2026)

Status: implemented on PR #8 branch `feature/phaseB-day-trade`
(same PR as the planning scaffold, per owner instruction), based on
main `d85d55e` (Phase A PR #7 + Phase 3 PR #9 merged). Not merged;
stopping for owner approval. Signals/research only: no orders, no
credentials, no hardcoded symbols, no ML, no profitability claims.

Inspiration only: staged scanning / entry timing / replaying past
setup occurrences were inspired by the MIT-licensed
jakeschincariol/day-trader-skill (US market). No code, names, text or
thresholds copied; everything implemented independently for NSE/BSE
reusing this repo's provider interface, entry confirmation, calendar,
cost model and replay engine.

## Built

6. **Staged scanning** (`daytrade.staged_scan`): stage 1 instrument
   master + liquidity pre-filter (tradable flag, avg volume, min
   price; missing liquidity = excluded with reason, never assumed),
   stage 2 discovery candidates intersected + ranked by supplied
   score, stage 3 provider `fetch_intraday` 5-minute bars fetched
   **only for top N** (config `daytrade.top_n`, default 25).
   Provider failure per symbol = recorded warning, no substitute
   source. Stage counts, exclusions with reasons returned.
7. **ORB entry timer** (`daytrade.orb_timer`): opening range anchored
   at 09:15 IST (configurable minutes), completed 5-minute candle
   close above range high via existing `strategies.entry`
   confirmation (wick ≠ breakout), optional volume check
   (`volume_required`, new flag in EntryConfig, default on),
   configurable no-new-entry cutoff (default 14:30 IST),
   flat-before-close guard (default from 15:15 IST), holiday/weekend
   REJECT via NSE calendar, stale-data rejection inherited from
   entry confirmation. Reference entry/stop (range low)/target
   (config R) on CONFIRMED; manual execution only.
8. **Time Machine** (`daytrade.time_machine`): finds past occurrences
   of the same ORB setup in the stock's own recent 5-minute bars
   (first breakout per session, entry at next bar open — no
   look-ahead, replay capped at session end), replays through
   `backtesting_v2.historical_replay` with intraday costs. Returns
   sample size, win odds %, avg net R, outcomes, and an honest
   verdict: n < 30 = INSUFFICIENT SAMPLE, no edge claimed.
9. **Indian costs**: `IndianCostModel` gained DP charge (delivery
   sell only; intraday = 0) and `from_profile()` reading Phase 3
   `charges:` (delivery) + new `charges_intraday:` config, so the
   existing sizer (`risk_v2.position_sizer`) and simulator
   (`backtesting_v2`) share one rate source with the backtester.
   Brokerage (pct capped per order), STT (delivery 0.1% both sides;
   intraday 0.025% sell), stamp duty, exchange txn, SEBI, GST 18%,
   slippage — all configurable estimates, verify vs contract note.

CLI: `daytrade-orb --symbol X --bars bars.csv [--now ISO]` and
`daytrade-replay --symbol X --bars bars.csv` (CSV
ts,open,high,low,close,volume, IST). Config: `daytrade:` +
`charges_intraday:` sections in `config/profile.yaml`.

Files: `src/stock_intel/daytrade.py` (new), `india.py` (DP +
from_profile), `strategies/entry.py` (volume_required flag),
`cli.py` (2 commands), `config/profile.yaml`,
`tests/test_phaseB_daytrade.py`, this report, plan doc status.
Phase A yfinance and Phase 3 backtest/paper files untouched.

## Evidence

Failing test first: `ModuleNotFoundError: stock_intel.daytrade`,
then 5/5 Phase B offline synthetic tests PASS (staged top-N call
count asserted on mock provider; ORB confirm/wick/cutoff/flat/
volume-optional; delivery-vs-intraday DP/STT arithmetic; replay
odds + small-sample verdict). CLI ORB check verified on synthetic
CSV (CONFIRMED, range high 103, target 112.75).

All suites: 114/114 PASS across governance 21, instruments 10,
phase1 11, phase2-data 11, phase2-e2e 6, phase3.1 5+15+9,
phase3-analytics 8, phase3-proof 4, phaseB 5, smoke 9.
Phase A suite: 18/19 — `test_19_config_opt_in_defaults` fails with
`KeyError: 'yfinance'` because main `d85d55e` profile.yaml lacks the
yfinance section (pre-existing; PR #10 follow-up restoring it was
already pending — not a Phase B change, left untouched here).
Hardcoded-symbol audit PASS (0 production findings). Name/secret
scans clean.

## Still unverified

- No live intraday provider wired into staged scan/ORB yet (mocked
  in tests; yfinance intraday is Phase A tier-3, opt-in decision
  pending) — real 5-minute bar quality/delay untested.
- ORB rules (range minutes, volume multiple, cutoff, target R) are
  config defaults, not backtested as a strategy; replay odds are
  descriptive history only. Profitability unproven.
- Cost rates are configurable estimates; not verified against a
  current broker contract note / exchange circulars.
- Replay assumes supplied bars are complete/correct; corporate
  actions, circuit limits, auction/closing-price fills not modelled.
- Phase A config test failure above (PR #10) remains open on main.
