# Zero-Gap Default and Deterministic Digest Caching for 3-Arm Transfer Plans

Default MILP solver relative gap across live Transfer Plans (`commands.solve`, `commands.transfer_plan_scenarios`, and `/api/solve`) transitions from 1% (`gap=0.01`) to exact mathematical optimality (`gap=0.0`). The 20-minute HiGHS execution clock (`secs=1200`) remains the failsafe backstop. To prevent redundant computation when underlying inputs remain identical, a deterministic SHA-256 digest hashes operational input parquet files (`players.parquet`, `user_picks.parquet`, `user_state.parquet`) along with target gameweek, horizon, chip bookings, and champion model. If the digest matches the cached payload in `data/transfer_plan_scenarios.json`, the solution is instantly served with zero re-solve delay. CLI `commands.solve` and Decision Tree Planner `/api/solve` default to solving all 3 canonical arms (**Optimal**, **No Hit**, and **Conservative**) concurrently, streaming progressive results as each arm completes.

**Status:** Accepted. Supersedes ADR 0043.

**Considered:** Retaining 1% gap with caching (rejected: user requested exact 0% proof by default); caching solely on gameweek deadlines (rejected: misses squad edits or injury status updates); keeping CLI as single-arm only (rejected: breaks alignment with the 3-arm Transfer Plan surface and ADR 0053).

**Consequences:** `LIVE_SOLVER_REL_GAP` set to `0.0`. `commands/transfer_plan_scenarios.py` stores `data_digest` in `meta` and bypasses execution on cache hit unless `--force` is passed. `commands/solve.py` executes all 3 arms by default, streams completed arms to stdout, mirrors the Rank 1 arm to `data/solution.json`, and supports `--single` for legacy single-plan execution. `/api/solve` in `commands/dashboard.py` and `DecisionTreeCanvas.jsx` support multi-arm branch generation.

## Experimental expected FPL scoring

Run `uv run python -m commands.solve --expected-fpl-scoring --horizon 6` with HiGHS. Add `--single` for one arm. Writes `data/solution_expected_fpl.json` and, for scenarios, `data/transfer_plan_scenarios_expected_fpl.json`. Default objective and certified native replay retain existing revision.

Experimental objective credits legal ordered autosubs and probability-weighted captaincy. Bench Boost scores all 15 while submitting legal XI and ordered bench. Free Hit scores temporary squad. Existing transfer-policy terms apply. Scenario cache binds objective revision and projection CSV.

Probability flow assumes independent binary whole-Gameweek participation and signed unconditional xP. Uses explicit `<gw>_p_dnp` when present and existing xMins-based fallback otherwise. Zero-minute cards require separate forecast contract for full rules parity. Domination pruning disabled in experimental mode pending proof. Default adoption pending six-Gameweek runtime and memory validation.

Six-Gameweek comparison on 2026-12-18 used saved squad, GW16–21 `glm_def_l10_sup_k8.csv`, Strategic arm, 398 candidates after input filters, no booked chips, one thread, zero target gap, 45s HiGHS limit. Forecast used xMins fallback. Current objective returned feasible incumbent in 45.6s wall, 0.164% gap, 530 MiB peak RSS. Experimental build took 40.6s, generated 606,053 columns and 1,576,074 rows, and reached limit without incumbent in 86.3s wall, 3.33 GiB peak RSS. Wall spans model assembly and solve. Keep opt-in.
