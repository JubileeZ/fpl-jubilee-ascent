# Champion Adoption Pilot & Production Preflight Report

**Canonical `main` Merge:** [PR #202](https://github.com/JubileeZ/fpl-jubilee-ascent/pull/202) (`d07d642d`, merging `fac9e2bb` `1220` pytest passed / `0` ruff & scoped pyright errors + `7791f1b0` `verify-adoption-pr` diff-gate fix over `06b96f0a` / `8248c4ce`)
**Gate 9 pilot** — [Archived parity repository](https://github.com/JubileeZ/fpl-champion-adoption-pilot-301), seeded from canonical `main` at `9724bd1f815cf6c5e0a3380b4c8530f2d0699136`. [ADR 0077 attestation](champion-adoption-pilot-attestation.json).
**Live Rollout Status:** Disabled (`CHAMPION_ADOPTION_LIVE_ENABLED=false`)
**Quarantine Status:** `2026-27` active-season outcomes untouched

---

## Positive isolated pilot ([T3])

- Public GitHub Free repository, strict `verify-adoption-pr` and `full-pytest` checks on protected `main`, admin enforcement, human review in `champion-adoption-approval`, App `5858656`, and `allow_auto_merge=false`. [Pilot setup PR](https://github.com/JubileeZ/fpl-champion-adoption-pilot-301/pull/1)
- Synthetic season `2099-00`, GW15, slate `synthetic-gate9-pilot-301`, request `req-2099-00-gw15-d9faa32ae35f4773`. Archive SHA-256 `36d975a3ddf2a86fe54a0c12431a0c6cf1e5ee27abf1aa42e876246db36b0f98`. Pilot adapter simulated scientific pass in memory; stored fixture kept `empirical_admission=false`; unmodified verifier rejected it in regression test; production empirical-admission and evaluator files untouched.
- `GitHubIssueMailProvider` opened Review Issue #2 with single delivered notification (`gh-issue-2`). `JubileeZ` approved Environment gate; App opened adoption PR #3; request workflow posted PR link via Actions token; merge workflow posted final disposition and closed Review Issue. [Request run 47548685817](https://github.com/JubileeZ/fpl-champion-adoption-pilot-301/actions/runs/47548685817) · [Review Issue](https://github.com/JubileeZ/fpl-champion-adoption-pilot-301/issues/2)
- Required checks passed on approved head `94b0c42d18a3090a0009a1831ce6f86afe6ee8e0`. App acquired shared reservation (`e8818dee`), recorded `merge_in_flight` (`cbd32b75`), merged selection and receipt atomically, released reservation (`7cf47251`). Merge SHA `44a738dff58bed56762c598bb44019de3e44f42e`; receipt SHA-256 `e0b5fcae7abf81ffcabf1651164af16f37f2e7d79ba059312650f299163c0c48`. [Adoption PR](https://github.com/JubileeZ/fpl-champion-adoption-pilot-301/pull/3) · [Merge run 47549426171](https://github.com/JubileeZ/fpl-champion-adoption-pilot-301/actions/runs/47549426171) · [Reservation history](https://github.com/JubileeZ/fpl-champion-adoption-pilot-301/commits/validation-evidence/)
- Weekly Transfer Planner raised `StaleCheckoutError` before manual sync. Local HEAD `2dced0facaa65e06e75a6552a4de5580f94e2f93` vs fetched `main` `44a738dff58bed56762c598bb44019de3e44f42e`.
- Pilot archived after disabling Actions and setting pilot live adoption `false`. Production `CHAMPION_ADOPTION_LIVE_ENABLED=false`. [Archived pilot](https://github.com/JubileeZ/fpl-champion-adoption-pilot-301)
- Read-only production preflight at `2026-12-05T17:46:58Z` with local attestation passed `9/10` (Gate 9 PASS via ADR 0077 Path B); subsequent `[T4]` slate freeze (`PR #305`) raised preflight to `10/10` (`2026-12-05T22:46:51Z`), with `CHAMPION_ADOPTION_LIVE_ENABLED=false`.

---

## 1. End-to-End Requirement & Gate Checklist

| Gate / Deliverable | Ticket | Status | Evidence & Artifact |
|---|---|---|---|
| Non-live sparse confirmation & Early-Harm certification (`N=20,000` / scenario, scalar parity, `<=5%` false pass, `>=1/3` standardized `+0.40 SD` SNR efficiency, `<=5%` false terminal exclusion, decoupled fixed-pts/yr diagnostics) | [#201](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/201#issuecomment-7048590496), [#211](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/211) | **PASS (`certified=True`, `advisory` mode, scale-free Early-Harm + `manifest_version=2`)** | `docs/research/sparse-confirmation-certification/certification_result.json` (`gw1_4_material_loss_limit=35.6` advisory-only, `digest=243962e549d2516b2008d96f874a569e0b208cea28b2c72912d5e4889b8cfb6a`, `statistical_protocol_hash=1e818b27815aee47302d73e5872ca1f82eb9919bbe6ad9ada98f65bb5dbd74c1`) |
| Portable checkpoint evidence producer (`collect`/`freeze`/`replay`/`scorecard`/`bootstrap-s1-baseline`), relative POSIX paths, `blobs/<sha256>`, `serving_model_closure_hash`, fresh-root snapshot verifier | [#198](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/198#issuecomment-7048590775) | **PASS** | `backtesting/portable_evidence.py`, `commands/produce_validation_evidence.py`, `.github/workflows/validation-collector.yml`, `tests/test_portable_evidence.py`, `tests/test_produce_validation_evidence.py` |
| Gate 9 readiness | [Positive isolated pilot](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/301) | **PASS via ADR 0077 Path B** | Verified non-live prefixes `2025-26 GW1..7` and `2024-25 GW1`, certified protocol, [pilot attestation](champion-adoption-pilot-attestation.json); admissible historical GW15 passing fixture unavailable. |
| Protected adoption transaction (atomic `adopt_champion`, 1 active request/slate, 30d default expiry, `(net_delta, -podium_index)` priority, webhook/outbox single deduplicated notice + lost-ack reconciliation, shared reservation with `ExclusionLedger` writers, App-token PR API merge without auto-merge, interrupted-merge reconciliation) | [#200](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/200#issuecomment-7048591053) | **PASS (Local Harness + Workflow Audit)** | `backtesting/adoption_transaction.py`, `commands/manage_champion_adoption.py`, `.github/workflows/champion-adoption-{request,pr-checks,merge}.yml`, `tests/test_adoption_transaction.py`, `tests/test_pilot_acceptance_harness.py` |
| Weekly Transfer Planner selection, remote protected `main` freshness (`StaleCheckoutError` manual-sync guard, live `"unverified"` offline Champion-only fallback, root+season evidence sync, never auto-pull), injury-audit rerun model pinning | [#200](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/200#issuecomment-7048591053) | **PASS (Local Harness)** | `models/planner_selection.py`, `models/selection.py`, `commands/solve.py`, `commands/export_dashboard.py`, `commands/dashboard.py`, `solver/transfer_plan.py`, `dashboard/*`, `tests/test_planner_freshness.py` |
| Positive isolated GitHub pilot | [Positive isolated pilot](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/301) | **PASS** | Review Issue opened, commented on, closed; App reserved and merged adoption on protected `main`; Weekly Transfer Planner raised `StaleCheckoutError`; pilot archived. |
| Read-only production preflight | [Finalist slate PR](https://github.com/JubileeZ/fpl-jubilee-ascent/pull/305) | **10/10 PASS** | Gate 9 (`ADR 0077` Path B) & Gate 10 (`M=1` sealed `2026-27` slate: `bundle_292_minutes_goals` vs `def_xg_shrink_challenger`) pass; `CHAMPION_ADOPTION_LIVE_ENABLED=false` pending manual operator sign-off. |

---

## 2. Sparse Confirmation Certification Summary (#201, amended #211)

- **Parity (`docs/research/sparse-confirmation-certification/parity_check.json`):** `525` sampled prefixes + `56` edge cases; `max_abs_numeric_diff = 2.7284841053187847e-11 <= 1e-10`; `binary_agreement_rate = 1.0`.
- **Tuning (`seed=21101`, `manifest_version=2`):** `gw1_4_material_loss_limit = 35.6` net FPL pts (advisory-only under 2026-11-22 ADR 0070 amendment, aligned to ADR 0071 `cold_start` `4 * 8.9`; scale-free superiority calibration on empirical `sigma_gw = 8.5` pooled non-zero active / `11.0` upper stress); `M=1` alphas `(3.369e-05, 0.0016845, 0.0266151)` (`scale=0.6738`); `M=2` alphas `(6.0e-06, 0.00060025, 0.00948395)` (`scale=0.4802`).
- **Primary Enforced (`seed=21102`):** `worst_false_full_pass_upper_95 = 0.043997 <= 0.05` (PASS), standardized `+0.40 SD` `primary_gw38_power_lower_95 = 0.367763 >= 1/3` (PASS), `worst_statistical_false_exclusion_upper_95 = 0.225226 > 0.05` (FAIL -> triggered predeclared `advisory` fallback on untouched `seed=21103`).
- **Certified Predeclared Advisory Fallback (`seed=21103`):**
  - `worst_false_full_pass_upper_95 = 0.042662 <= 0.05` (`806 / 20,000` in `m2_null_persistent_gw30`) — **PASS**
  - Standardized `+0.40 SD` `primary_gw38_power_lower_95 = 0.369009 >= 1/3` (`7,493 / 20,000` in `m2_mixed_r1_imp_r2_null_mild_gw15`; reversed order `7,353 / 20,000`, `lower_95 = 0.362031`) — **PASS**
  - `worst_terminal_false_exclusion_upper_95 = 0.000150 <= 0.05` (`0 / 20,000` across all non-harmful scenarios; terminal exclusion restricted to mandatory projection guard `FAIL`) — **PASS**
- **Decoupled Fixed-FPL-Pts/Yr Empirical Power Diagnostics (`phi=0.10`, locked GW1/GW2):** `M=1, sigma=8.5`: `+40/yr` `13.03%` (2-season `76`-GW `19.19%`), `+60/yr` `21.65%` (`34.88%`), `+80/yr` `32.77%` (`54.47%`); `M=1, sigma=11.0`: `+40/yr` `10.15%` (`14.12%`), `+60/yr` `15.78%` (`24.22%`), `+80/yr` `22.78%` (`36.78%`); `M=2, sigma=8.5`: `+60/yr` `12.63%` (`22.33%`).

---

## 3. Local Pilot Acceptance Matrix (`tests/test_pilot_acceptance_harness.py`)

| Scenario Category | Verified Cases | Result |
|---|---|---|
| Portable snapshot verification | Fresh-root relocation + canonical registry advancement; rejection of altered archive bytes, runtime closure mismatch, expected Champion mismatch, invalid approved revision, and synthetic (`empirical_admission=False`) bundles | **PASS** |
| Single notice & reconciliation | Deduplicated send by durable `request_id`; simulated provider acceptance + lost ack reconciled without resend; unresolved `"unknown"` delivery status blocks blind resend (`UnresolvedDeliveryError`) | **PASS** |
| Human approval & queue priority | Pending/rejected requests leave selection & receipt unchanged; terminal rejection closes request and promotes next eligible pass for fresh review; simultaneous passes apply `(net_delta, -podium_index)` tie-break | **PASS** |
| Atomic reserved merge & races | Green required checks + disabled auto-merge -> 1 atomic merge of selection + matching `(request_id, slate_id)` receipt + slate closure; post-green-check exclusion race & competing exclusion writer under reservation blocked; pre-ack and post-ack interrupted merges retain `merge_outcome_unknown` reservation and reconcile from protected `main` | **PASS** |
| Weekly planner freshness & rerun pinning | Verified common-prefix net-points ranking, tie-breaks, terminal exclusion override rejection, `--xmins-override` rerun model pinning, post-adoption `StaleCheckoutError` blocking fresh plan even when local scorecard matches local Champion, manual-sync recovery, and offline `"unverified"` Confirmed Champion-only fallback | **PASS** |

---

## 4. Read-Only Production Preflight (`docs/testing/production-preflight-report.json`)

- **Refreshed Timestamp:** `2026-12-05T22:46:51.031130Z` (`JubileeZ/fpl-jubilee-ascent`, `$0` GitHub Free public setup).
- **Passing (`10/10`):** `admissible_historical_passing_fixture` (ADR 0077 Path B), `branch_protection_main`, `certified_protocol` (`canonical_digest_match=true`, `manifest_digest_match=true`, `evaluator_revisions_match=true`, `drifted_files=[]`, `digest=243962e549d2516b2008d96f874a569e0b208cea28b2c72912d5e4889b8cfb6a`), `github_app_and_no_bypass`, `immutable_evidence_and_releases`, `live_rollout_disabled`, `mail_delivery_and_reconciliation` (`mode="github_review_issue"`), `protected_environment` (`champion-adoption-approval` reviewer `JubileeZ`), `sealed_slate_and_operator_signoff` (`2026-27`, `bundle_292_minutes_goals` vs `def_xg_shrink_challenger`, protocol `c47a59a2...`), `shared_reservation_wiring`.
- **Blocked (`0/10`):** None (technical preflight `10/10` pass).
- **Live Activation Status:** `CHAMPION_ADOPTION_LIVE_ENABLED=false` (manual operator sign-off pending).

---

## 5. Historical Rollout Runbook (Post-PR #202)

- **Done — Step 1 (Merge `feat/champion-adoption-v1` -> `main`):** Merged [PR #202](https://github.com/JubileeZ/fpl-jubilee-ascent/pull/202) (`d07d642d`); `#201` and `#200` closed; `CHAMPION_ADOPTION_LIVE_ENABLED="false"`.
- **Done — Step 2 (Retire pilot repo & apply `$0` production protections):** Deleted throwaway `JubileeZ/fpl-champion-adoption-pilot`, switched App `5858656` installation & secrets to `JubileeZ/fpl-jubilee-ascent`, and enabled `$0` protections/Environment (`8/10` preflight).
- **Done — Step 3 (Bounded `#206` Candidate Search under ADR 0071):** Completed bounded `EXT-02_1` -> `EXT-03_1` -> `EXT-04_1` -> conditional `EXT-05_1` batch in PR `#215` with `0` Win-Both qualifiers (`provisional_active=null`, `podium_sealed=false`).
- **Done — Step 4 (Amend ADR 0070 Early-Harm, Re-certify Fresh Seeds, & Harden Gates ([#211](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/211))):** Landed on `main` (`#211` CLOSED): amended ADR 0070 (2026-11-22) to scale-free advisory Early-Harm (`gw1_4_material_loss_limit=35.6` advisory-only; terminal exclusion restricted to mandatory projection guard `FAIL`), re-certified on fresh seeds `21101`/`21102`/`21103` (`manifest_version=2`, digest `243962e5...`, `0/20,000` terminal false exclusion, decoupled fixed-pts/yr diagnostics + `empirical_power_diagnostics.csv`), and hardened Gates 8/9/10 + runtime digest/config bindings (`8/10` preflight, `evaluator_revisions_match=true`).

| Historical action | Operator | Agent |
|---|---|---|
| **3. Fresh `/ideate-candidate` & next ADR 0071 Candidate Search batch (`#205`)** | Review & approve fresh candidate hypotheses and resulting frozen slate (`M=1` default) after batch completion. Weekly planner runs normally today. | Generate fresh `/ideate-candidate` proposals avoiding locked/dead lanes and execute bounded ADR 0071 `600s` batch (`0.3*S1+0.7*S2`) on `2025-26` + `2024-25` (`2026-27` quarantined). |
| **4. Optional auto-chaining PR & pre-`2027-28` GW38 carryover policy** | Decide whether scheduled `validation-collector.yml` should automatically trigger `replay` -> `champion-adoption-request.yml` at `GW15`/`GW30`/`GW38`, and approve summer GW38 carryover rule. | Implement & PR auto-chaining in `.github/workflows/validation-collector.yml` (currently `schedule` runs `collect` + `scorecard`; `replay` and request workflow are `workflow_dispatch`) and codify GW38 carryover policy before `2027-28`. |
| **5. Close `#198`/`#199` historical `>=15`-GW fixture & Review Issue pilot** | Supply authentic non-live `>=15`-GW pre-deadline mirror archive if available, or defer positive merge gate to prospective `2027-28 GW1–15` capture (`2026-27` lacks `GW1–10` v2 receipts per `#191`). | Run positive native merge in temporary `$0` public parity repo (post-`#211` commit), explicitly verifying `GitHubIssueMailProvider` (`Adoption Review Issue`) open -> PR comment -> close + `StaleCheckoutError`. |
| **6. Freeze slate (`M=1` default, `M<=2` max), verify `10/10`, & enable live rollout** | Freeze top finalist slate (`action=freeze`), record named operator sign-off, and set `CHAMPION_ADOPTION_LIVE_ENABLED=true`. | Run read-only `commands.manage_champion_adoption production-preflight --repo JubileeZ/fpl-jubilee-ascent` to verify `10/10` pass (while `CHAMPION_ADOPTION_LIVE_ENABLED=false`). |

### Open Caveat After `[T4]` Slate Freeze (`origin/validation-evidence` `79c76678`)

- `bundle_292_minutes_goals` promoted to `models/bundle_292_minutes_goals.py`, sealed as `M=1` `Provisional Active` for `2026-27` in `PR #305` (`4aef0ea6`).
- Frozen `validation-evidence` (`79c76678`) captured without `2025-26` empirical admissions (`development_selections/bundle_292_minutes_goals.json` `traces: {}`, `protocol.json` `windows["2025-26"] = [1, 2]`, `producer_git_sha = 52f8e5ca...`). Resolve S-1 empirical baseline & re-freeze before live `2026-27` checkpoint evaluation, or defer live confirmation to `2027-28`. [Finalist slate ticket](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/302)

---

## 6. Live Isolated GitHub Pilot Results (`#199`)

- **Pilot Repository (Historical, Now Deleted):** `JubileeZ/fpl-champion-adoption-pilot` (`main` seeded from `3f6babc3`; switched to public at $0 per operator GitHub Free amendment [#199#issuecomment-7057665143](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/199#issuecomment-7057665143); GitHub App `5858656`; Webhook.site endpoint + native GitHub approval emails; deleted post-pilot cleanup after migrating App `5858656` to production).
- **Pilot Preflight (`2026-11-21T05:39:00Z`):** **8/10 PASS** (`branch_protection_main`, `certified_protocol`, `github_app_and_no_bypass`, `immutable_evidence_and_releases`, `live_rollout_disabled`, `mail_delivery_and_reconciliation`, `protected_environment`, `shared_reservation_wiring`); only `admissible_historical_passing_fixture` and `sealed_slate_and_operator_signoff` open.

| Run | Workflow / Scenario | Request ID / Slate | Observed Result |
|---|---|---|---|
| [`44871876505`](https://github.com/JubileeZ/fpl-champion-adoption-pilot/actions/runs/44871876505) | `champion-adoption-request.yml` (`decision=reject`, synthetic wiring) | `req-2025-26-gw15-6581bd69563bdb3d` (`pilot-synth-wiring-01`) | **PASS** — `enqueue-and-notify` sent webhook notice (`provider_message_id="webhook-site-ok"`), native email received; operator approved `champion-adoption-approval`; `apply-human-disposition` minted App `5858656` token & recorded hash-chained `rejected`; pilot `main` unchanged (`0` PRs). |
| [`44872502162`](https://github.com/JubileeZ/fpl-champion-adoption-pilot/actions/runs/44872502162) | `validation-collector.yml` (`action=availability`) | `2025-26` | **PASS** — `capture-availability-snapshot` succeeded (`collect-and-evaluate` skipped). |
| [`44872504434`](https://github.com/JubileeZ/fpl-champion-adoption-pilot/actions/runs/44872504434) | `champion-adoption-request.yml` (Q1 pass 1; operator clicked Approve) | `req-2025-26-gw15-2a80ff77b631cfe5` (`pilot-synth-queue-02`) | **FAIL-CLOSED + DEFECT CAUGHT** — `apply-human-disposition` failed closed (`Snapshot archive not found`) opening `0` PRs and leaving pilot `main` unchanged; exposed premature `record_approval` ordering before `adopt_champion` in `_prepare_adoption_pr_command`, now fixed & regression-tested on `feat/champion-adoption-v1` (PR #202). |
| [`44872620511`](https://github.com/JubileeZ/fpl-champion-adoption-pilot/actions/runs/44872620511) | `champion-adoption-request.yml` (Q2 duplicate notice check, cancelled after test) | `req-2025-26-gw15-2a80ff77b631cfe5` (`pilot-synth-queue-02`) | **PASS** — `enqueue-and-notify` succeeded without resending; `notifications.jsonl` contains **exactly `1` `delivered` record** for this `request_id`; cancel triggered `handle-environment-rejection` (`success`), running `--advance-queue` fail-closed against queued Q3 (`stale_closed`). |
| [`44872815585`](https://github.com/JubileeZ/fpl-champion-adoption-pilot/actions/runs/44872815585) | `champion-adoption-request.yml` (Q3 overlapping pass 2; prior [`44872623664`](https://github.com/JubileeZ/fpl-champion-adoption-pilot/actions/runs/44872623664) cancelled by GH >1 pending concurrency limit) | `req-2025-26-gw15-87ddf7a46ef34e44` (`pilot-synth-queue-02`) | **PASS** — `enqueue-and-notify` persisted `status="queued"` (`club_def_prior_challenger`, `net_delta=11.0`) with **`0` premature notices**; downstream approval jobs cleanly skipped. |
| [`44872625528`](https://github.com/JubileeZ/fpl-champion-adoption-pilot/actions/runs/44872625528) | `champion-adoption-request.yml` (F1 staged synthetic archive; operator clicked Reject at Environment) | `req-2025-26-gw15-31723fbd7fc08d78` (`pilot-synth-failclosed-03`) | **PASS** — `enqueue-and-notify` delivered `1` notice; Environment reject triggered `handle-environment-rejection` (`success`), closing request `rejected` (`0` PRs, `main` unchanged). |

- **Historical pilot result** — `0` PRs opened and pilot Champion stayed `def_xg_shrink_challenger`. Follow-up pilot verified protected merge, receipt, and stale-checkout guard under ADR 0077 Path B.
