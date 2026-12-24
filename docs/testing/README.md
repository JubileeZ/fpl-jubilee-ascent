# Testing Guide & Verification Architecture

Standards, commands, and verification protocols for FPL-Jubilee-Ascent.

## Test Commands Quick Reference

| Level | Command | Scope |
|-------|---------|-------|
| **Lint & Style** | `uv run ruff check .` | Static analysis and code style linting across the entire repository. |
| **Test Suite** | `uv run pytest` | Full automated test suite (unit tests, integration tests, contract compliance). |
| **Delivery Gate** | `bash tests/verify.sh` | Harness checks, Ruff, projection parity. |
| **Backtest Smoke** | `uv run python .agents/skills/explore-candidate/smoke.py --show_seasons` | Inspects available historical seasons and smoke harness configuration. |

`uv run pytest` defaults to machine-adaptive `pytest-xdist` (`-n auto --dist worksteal`; pass `-n 0` for serial debugging). For a shorter local run, use `uv run pytest -m 'not slow'`. Use `uv run pytest` for full coverage, including the GW15 replay and snapshot integration tests. To diagnose a slow run, add `--durations=20`.

Managed Windows: if system temp restricted, set `TEMP`/`TMP` + `--basetemp` to writable workspace-local dir; run local-Git tests outside agent sandboxes.
Forecast and diagnostic directory publication retries Windows errors 5, 32, and 33, then surfaces persistent denial. Local Git fixture reports stderr on initialization failure.

---

## Commit, Push, and Merge

- **Commit** — `bash tests/verify.sh`. Run focused pytest tests for changed behavior.
- **Manual Dispatch** — Trigger `.github/workflows/evaluate_model_promotion.yml` via `workflow_dispatch` for read-only `--evidence_request` reconstruction or on-demand GW1–38 diagnostics (no automatic `push` trigger).
- **Merge to `main`** — `full-pytest` requires all three parallel test groups to pass on latest PR revision. Champion adoption still requires `verify-adoption-pr`.

## Testing Layers

### 1. Unit & Functional Tests (`tests/`)
- **Location**: `tests/`
- **Scope**: Core mathematical models, scoring matrices, feature transformers, projection contracts, MILP solver wrappers, and Site snapshot and UI behavior.
- **Safety Invariant**: Test commands must **never** make real external HTTP requests to Premier League servers; all network communication must use HTTPX mocks or static fixtures.

### 2. Delivery Gate (`tests/verify.sh`)
- Executed prior to proposing commits or concluding work sessions.
- Checks:
  - Required operational agent docs exist (`current-state.md`, `progress.md`, `issue-tracker.md`, `triage-labels.md`, `domain.md`).
  - `tests/project-tests.sh` runs Ruff and near-term projection parity. Full-season parity runs in PR CI.

### 3. Historical Backtesting & Archive Testing
- **Specification**: [`archive-testing.md`](archive-testing.md)
- **Mandate**: **MUST** be read before executing historical backtesting or historical data exploration.
- **Key Concepts**:
  - Point-in-time feature isolation: features must never leak post-kickoff information into target gameweek predictions (`model.fit()` uses strictly `< gw` + prior-season seed).
  - Development Season (`S-1` = `2025-26`, seed `2024-25`): Parameter tuning and prototype exploration.
  - Historical Filter (`S-2` = `2024-25`, seed `2023-24`): Un-tuned cross-check before Dual-Tier `Provisional Active`.
  - Active Validation (`S` = `2026-27`, ADR 0069): Quarantined from training/tuning via `config/season_lifecycle.json` (`#185`); validates frozen finalists via `Randdalf/fplcache` (`<= 24h`) at `GW15`/`GW30`/`GW38`.

### 4. Promotion & Operator Workflow
- **Specification**: [`operator-workflow.md`](operator-workflow.md) · [ADR 0066](../adr/0066-backtesting-and-promotion-foundation.md) · [ADR 0069](../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md)
- **Lifecycle**: `register -> capture/generate -> verify/admit -> replay -> evaluate -> recommend -> human adopt -> prospective review/rollback`.
- **Primary Estimand**: Rolling 6-GW Strategic transfer plan net score from neutral GW1 ownership anchor.
- **Manual Adoption**: CLI and CI are read-only; Champion adoption requires explicit verified bundle and human approval.

### 5. Champion Adoption Pilot & Preflight
- **Pilot & Preflight Report**: [`champion-adoption-pilot-report.md`](champion-adoption-pilot-report.md) · [`production-preflight-report.json`](production-preflight-report.json) (ADR 0070 live parity status & run audit).
- **Historical Fixture Inventory**: [`pilot-fixture-inventory.md`](pilot-fixture-inventory.md) (`commands.inventory_pilot_fixture` provenance status).
- **Archived Phase 0–3 Working Notes**: Superseded proposal/boundary drafts moved to [`../archive/foundation-phase-notes/`](../archive/foundation-phase-notes/).
