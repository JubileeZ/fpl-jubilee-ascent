# Device-Adaptive Compute Scaling

Reference for sizing replay, backtest, and guardrail concurrency across low- and high-spec hosts while keeping protocol hashes and solver certificates invariant.

## 1. Probe Host Before Batch Work

Run before launching multi-variant replays, sweeps, or `K=3` guardrails:

- **CPU:** `uv run python -c "import os; from solver.parallelism import detect_physical_cores, recommended_backtest_workers; print(os.cpu_count(), detect_physical_cores(), recommended_backtest_workers(heavy=True))"`
- **Available RAM:** `free -g` (Linux), `vm_stat` / `sysctl hw.memsize` (macOS), or `uv run python -c "import psutil; print(round(psutil.virtual_memory().available / 1024**3, 1))"`

## 2. Size Concurrency Budget (`max_concurrent_runs`)

Each `run_s1_replay.py` / `run_s2_filter.py` process peaks at ~1.5–2.5 GiB RAM and runs ~90% single-threaded (`build_features` + `model.predict` GW1–38) before bursting HiGHS workers (`recommended_backtest_workers(heavy=True)`).

| Host tier | Condition | Mode | `max_concurrent_runs` |
|---|---|---|---|
| **Low-spec** | `physical_cores <= 4` OR `available_ram_gb < 8` | `serial-safe` | `1` |
| **Mid-spec** | `5 <= physical_cores <= 8` AND `available_ram_gb >= 8` | bounded parallel | `min(2, available_ram_gb // 4)` |
| **High-spec** | `physical_cores >= 9` AND `available_ram_gb >= 16` | `isolated-work` | `min(physical_cores // 3, available_ram_gb // 4, 5)` |

Example: 12 physical cores + 24 GiB available RAM yields `max_concurrent_runs = 4`.

## 3. Execute Safely (`isolated-work` vs `serial-safe`)

- **`serial-safe` (`max_concurrent_runs = 1`):** Run replays, audits, and `K=3` calendars one at a time. Run post-replay audits sequentially to avoid memory pressure.
- **`isolated-work` (`max_concurrent_runs > 1`):**
  1. Give each concurrent replay its own `--work <root>/w_<id>` directory (`stage_s1_inputs` writes `verified_inputs/` per `--work`). Pre-copy cached `fixtures/` into each isolated directory to skip duplicate fetches.
  2. Point concurrent paired workers at the same read-only `--champion-dir`.
  3. Keep HiGHS `threads=1`, `target_gap=0.0`, and all hashed core/runner files (`models/`, `backtesting/`, `features/`, `solver/`, `projections/`, `run_s1_replay.py`, `run_s2_filter.py`) untouched so `protocol_hash`, `model_version_hash`, `evaluation_identity`, and `OPTIMAL` certificates stay invariant.
  4. Run read-only post-replay scripts (`audit_historical_prefix.py`, projection-effects checks, `compare_historical_replays.py`, `export_development_weekly_scores.py`) concurrently per variant.
  5. For `K=3` guardrails (`early_wildcard`, `mid_wildcard`, `late_wildcard`), run independent calendars across isolated `--work` dirs up to `max_concurrent_runs`.
  6. For `S-2` (`run_s2_filter.py`), preserve canonical single-look reservation `.tmp/agent/explore-candidate/pre-slate/s2_filter/<lane>/`; parallelize independent `champion` and `candidate` arms only after Champion's rolling bank finishes.

## 4. Back-Off Check

If available RAM drops below `3 GiB` or active swap grows during execution, wait for active workers to drain and step down to `serial-safe` (`max_concurrent_runs = 1`).

## Completion Criterion

Host probed, `max_concurrent_runs` recorded in Work Packet or runner log, `isolated-work` directories disjoint whenever `max_concurrent_runs > 1`, and zero `protocol_hash` / `core_closure_hash` drift.
