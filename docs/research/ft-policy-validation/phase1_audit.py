"""Phase 1 hand-calculated objective mechanics & boundary audit runner (#330)."""

from __future__ import annotations

import csv
import sys
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from solver.scenarios import apply_scenario_arm  # noqa: E402
from solver.solver import prep_data, solve_multi_period_fpl  # noqa: E402
from solver.utils import load_settings  # noqa: E402

OUT_CSV = Path(__file__).resolve().parent / "phase1_objective_audit.csv"
OUT_NOTE = Path(__file__).resolve().parent / "phase1-objective-audit.md"
TABLE_START = "<!-- BEGIN_AUDIT_TABLE -->"
TABLE_END = "<!-- END_AUDIT_TABLE -->"
ABS_ERR_TOL = 1e-6


def _build_fixture(
    work_dir: Path,
    *,
    next_gw: int = 1,
    horizon: int = 10,
    ft: int = 1,
    ft_base: int | None = None,
    itb_tenths: int = 0,
    extra_players: list[dict[str, Any]] | None = None,
    override_points: dict[tuple[int, int], float] | None = None,
    price_overrides: dict[int, tuple[int, int, int]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    base_specs = [
        (1, "GK_A", "G", 1, 0, 5.0, 4.0, 90.0),
        (2, "GK_B", "G", 1, 1, 4.0, 0.0, 0.0),
        (3, "DEF_1", "D", 2, 0, 5.0, 4.0, 90.0),
        (4, "DEF_2", "D", 2, 1, 5.0, 4.0, 90.0),
        (5, "DEF_3", "D", 2, 2, 5.0, 4.0, 90.0),
        (6, "DEF_4", "D", 2, 3, 5.0, 4.0, 90.0),
        (7, "DEF_5", "D", 2, 4, 4.0, 0.0, 0.0),
        (8, "MID_1", "M", 3, 0, 6.0, 4.0, 90.0),
        (9, "MID_2", "M", 3, 2, 6.0, 4.0, 90.0),
        (10, "MID_3", "M", 3, 3, 6.0, 4.0, 90.0),
        (11, "MID_4", "M", 3, 4, 6.0, 4.0, 90.0),
        (12, "MID_5", "M", 3, 1, 4.5, 0.0, 0.0),
        (13, "FWD_C", "F", 4, 2, 10.0, 10.0, 90.0),
        (14, "FWD_2", "F", 4, 3, 7.0, 4.0, 90.0),
        (15, "FWD_3", "F", 4, 4, 4.5, 0.0, 0.0),
    ]
    players: list[dict[str, Any]] = [
        {
            "id": pid,
            "name": name,
            "pos": pos,
            "pos_id": pos_id,
            "team_id": club_id,
            "price": price,
            "base_pts": pts,
            "xmins": xmins,
        }
        for pid, name, pos, pos_id, club_id, price, pts, xmins in base_specs
    ]
    if extra_players:
        players.extend(extra_players)

    last_gw = min(38, next_gw + horizon - 1)
    gws = list(range(next_gw, last_gw + 1))
    override_points = override_points or {}
    price_overrides = price_overrides or {}

    rows: list[dict[str, Any]] = []
    elements: list[dict[str, Any]] = []
    for p in players:
        pid = int(p["id"])
        now_cost_tenths = price_overrides[pid][2] if pid in price_overrides else int(round(float(p["price"]) * 10))
        row: dict[str, Any] = {
            "ID": pid,
            "Name": p["name"],
            "Pos": p["pos"],
            "Price": now_cost_tenths / 10.0,
            "Team": f"Club{p['team_id']}",
        }
        for gw in gws:
            row[f"{gw}_Pts"] = float(override_points.get((pid, gw), p["base_pts"]))
            row[f"{gw}_xMins"] = float(p.get("xmins", 90.0))
        rows.append(row)
        elements.append(
            {
                "id": pid,
                "web_name": p["name"],
                "team": p["team_id"],
                "element_type": p["pos_id"],
                "now_cost": now_cost_tenths,
            }
        )

    work_dir.mkdir(parents=True, exist_ok=True)
    proj_path = work_dir / "projections.csv"
    pd.DataFrame(rows).to_csv(proj_path, index=False)

    bootstrap = {
        "elements": elements,
        "teams": [{"id": club, "name": f"Club{club}", "short_name": f"C{club}"} for club in range(6)],
        "events": [{"id": gw, "is_next": gw == next_gw, "finished": False} for gw in gws],
        "element_types": [
            {"id": pos, "singular_name_short": label, "squad_min_play": low, "squad_max_play": high, "squad_select": count}
            for pos, label, low, high, count in [(1, "GKP", 1, 1, 2), (2, "DEF", 3, 5, 5), (3, "MID", 2, 5, 5), (4, "FWD", 1, 3, 3)]
        ],
    }
    picks = []
    for idx in range(15):
        pid = base_specs[idx][0]
        default_cost = int(round(base_specs[idx][5] * 10))
        purchase_p, selling_p, _ = price_overrides.get(pid, (default_cost, default_cost, default_cost))
        picks.append(
            {
                "element": pid,
                "position": idx + 1,
                "purchase_price": purchase_p,
                "selling_price": selling_p,
                "is_captain": pid == 13,
                "is_vice_captain": pid == 8,
            }
        )
    my_data = {
        "picks": picks,
        "chips": [],
        "transfers": {"bank": itb_tenths, "limit": ft if ft_base is None else ft_base, "made": 0 if ft_base is None else max(0, ft_base - ft)},
    }
    options = load_settings()
    options.update(
        {
            "horizon": horizon,
            "override_next_gw": next_gw,
            "fpl_bootstrap": bootstrap,
            "fpl_fixtures": [],
            "projections_path": str(proj_path),
            "xmin_lb": 0,
            "keep_top_ev_percent": 100,
            "ev_per_price_cutoff": 0,
            "secs": 30,
            "gap": 0.0,
            "mip_abs_gap": 0.01,
            "threads": 1,
            "parallel": "off",
            "random_seed": 42,
            "verbose": False,
            "objective": "decay",
            "decay_base": 0.85,
            "itb_value": 0.0,
            "itb_loss_per_transfer": 0.0,
            "vcap_weight": 0.0,
            "bench_weights": {0: 0.0, 1: 0.0, 2: 0.0, 3: 0.0},
            "ft_value": 1.5,
            "ft_value_list": {"2": 1.60, "3": 0.70, "4": 0.20, "5": 0.00},
            "ft_use_penalty": 0.15,
            "ft_overflow_penalty": 0.0,
            "spare_ft_hold_weight": 0.0,
            "hit_cost": 4.0,
            "weekly_hit_limit": 1,
            "chip_limits": {},
        }
    )
    return prep_data(my_data, options), options


def _audit_row(
    scenario_id: str,
    sol: dict[str, Any],
    expected_obj: float,
    notes: str,
    *,
    extra_pass: bool = True,
) -> dict[str, Any]:
    audit = sol["ft_objective_audit"]
    actual_obj = float(sol["score"])
    abs_err = abs(actual_obj - expected_obj)
    certified = bool(sol["solver_certified"])
    audit_pass = bool(abs_err <= ABS_ERR_TOL and certified and extra_pass)
    return {
        "scenario_id": scenario_id,
        "ft_objective_mode": audit["ft_objective_mode"],
        "horizon": audit["horizon"],
        "next_gw": audit["next_gw"],
        "last_gw": audit["last_gw"],
        "expected_obj": round(expected_obj, 8),
        "actual_obj": round(actual_obj, 8),
        "abs_err": round(abs_err, 10),
        "incumbent": round(float(sol["solver_incumbent"]), 8),
        "best_bound": round(float(sol["solver_best_bound"]), 8),
        "mip_rel_gap": round(float(sol["solver_rel_gap"]), 10),
        "actual_abs_gap": round(float(sol["solver_actual_abs_gap"]), 10),
        "certified": certified,
        "certification_label": sol["solver_certification_label"],
        "audit_pass": audit_pass,
        "notes": notes,
    }


def run_audit() -> list[dict[str, Any]]:
    gamma = 0.85
    v_norm = {1: 0.0, 2: 1.60, 3: 2.30, 4: 2.50, 5: 2.50}
    rows: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        # 1-3: Short & 10-GW terminal_v2 horizons
        for h, b_end in ((1, 2), (6, 5), (10, 5)):
            data, opts = _build_fixture(root / f"tv2_h{h}", next_gw=1, horizon=h, ft=1)
            opts["ft_objective_mode"] = "terminal_v2"
            sol = solve_multi_period_fpl(data, opts)[0]
            exp = sum((gamma**k) * 60.0 for k in range(h)) + (gamma**h) * v_norm[b_end]
            rows.append(_audit_row(f"terminal_v2_h{h}", sol, exp, f"Single terminal gamma^{h}*V({b_end})"))

        # 4: Regular objective (gamma = 1.0)
        data, opts = _build_fixture(root / "tv2_reg", next_gw=1, horizon=4, ft=1)
        opts["ft_objective_mode"] = "terminal_v2"
        opts["objective"] = "regular"
        sol = solve_multi_period_fpl(data, opts)[0]
        rows.append(_audit_row("terminal_v2_regular_h4", sol, 4 * 60.0 + 2.50, "Undiscounted regular objective weight=1.0"))

        # 5: Legacy diff vs terminal_v2 analytical residual at H=10
        data, opts = _build_fixture(root / "leg_h10", next_gw=1, horizon=10, ft=1)
        opts["ft_objective_mode"] = "legacy_diff"
        sol = solve_multi_period_fpl(data, opts)[0]
        b_traj = [1, 2, 3, 4, 5, 5, 5, 5, 5, 5, 5]
        leg_ft = sum((gamma**k) * (v_norm[b_traj[k + 1]] - v_norm[b_traj[k]]) for k in range(10))
        exp_leg = sum((gamma**k) * 60.0 for k in range(10)) + leg_ft
        rows.append(_audit_row("legacy_diff_h10_roll", sol, exp_leg, "Legacy discounted weekly diff (+1.847314 residual vs terminal_v2)"))

        # 6-7: Early (GW1) vs Late (GW3) undiscounted c_use
        extra_mid = [{"id": 101, "name": "MID_ALT", "pos": "M", "pos_id": 3, "team_id": 5, "price": 6.0, "base_pts": 4.0, "xmins": 90.0}]
        for label, gw_tr in (("early_gw1", 1), ("late_gw3", 3)):
            data, opts = _build_fixture(root / f"cuse_{label}", next_gw=1, horizon=4, ft=1, extra_players=extra_mid)
            opts["ft_objective_mode"] = "terminal_v2"
            opts["booked_transfers"] = [{"gw": gw_tr, "transfer_out": 11, "transfer_in": 101}]
            sol = solve_multi_period_fpl(data, opts)[0]
            exp = sum((gamma**k) * 60.0 for k in range(4)) + (gamma**4) * 2.50 - 0.15
            rows.append(_audit_row(f"c_use_undiscounted_{label}", sol, exp, f"Undiscounted c_use=0.15 for GW{gw_tr} transfer"))

        # 8-12: Paid-hit stacking & GW>1 discounting audit
        extra_hit = [
            {"id": 101, "name": "MID_ALT", "pos": "M", "pos_id": 3, "team_id": 5, "price": 6.0, "base_pts": 4.0, "xmins": 90.0},
            {"id": 102, "name": "FWD_ALT", "pos": "F", "pos_id": 4, "team_id": 5, "price": 7.0, "base_pts": 4.0, "xmins": 90.0},
            {"id": 103, "name": "DEF_ALT", "pos": "D", "pos_id": 2, "team_id": 5, "price": 5.0, "base_pts": 4.0, "xmins": 90.0},
        ]
        booked_hit = [
            {"gw": 1, "transfer_out": 11, "transfer_in": 101},
            {"gw": 1, "transfer_out": 14, "transfer_in": 102},
        ]
        data, opts = _build_fixture(root / "hit_tv2", next_gw=1, horizon=1, ft=1, extra_players=extra_hit)
        opts["ft_objective_mode"] = "terminal_v2"
        opts["booked_transfers"] = booked_hit
        sol = solve_multi_period_fpl(data, opts)[0]
        rows.append(_audit_row("paid_hit_terminal_v2", sol, 60.0 - 4.0 - 0.15, "c_use=0.15 on 1 FT only; hit=-4.0"))

        data, opts = _build_fixture(root / "hit_leg", next_gw=1, horizon=1, ft=1, extra_players=extra_hit)
        opts["ft_objective_mode"] = "legacy_diff"
        opts["booked_transfers"] = booked_hit
        sol = solve_multi_period_fpl(data, opts)[0]
        rows.append(_audit_row("paid_hit_legacy_diff", sol, 60.0 - 4.0 - 0.30, "legacy_diff stacks c_use on both transfers (0.30)"))

        booked_hit_gw2 = [
            {"gw": 2, "transfer_out": 11, "transfer_in": 101},
            {"gw": 2, "transfer_out": 14, "transfer_in": 102},
            {"gw": 2, "transfer_out": 6, "transfer_in": 103},
        ]
        data, opts = _build_fixture(root / "hit_gw2_leg", next_gw=1, horizon=2, ft=1, extra_players=extra_hit)
        opts["ft_objective_mode"] = "legacy_diff"
        opts["booked_transfers"] = booked_hit_gw2
        sol = solve_multi_period_fpl(data, opts)[0]
        rows.append(
            _audit_row(
                "paid_hit_gw2_legacy_diff",
                sol,
                60.0 + 1.60 + gamma * (60.0 - 4.0 - 1.60 - 0.45),
                "legacy_diff discounts GW2 stacked c_use (gamma^1 * 3*0.15)",
            )
        )

        data, opts = _build_fixture(root / "hit_gw2_tv2", next_gw=1, horizon=2, ft=1, extra_players=extra_hit)
        opts["ft_objective_mode"] = "terminal_v2"
        opts["booked_transfers"] = booked_hit_gw2
        sol = solve_multi_period_fpl(data, opts)[0]
        rows.append(
            _audit_row(
                "paid_hit_gw2_terminal_v2",
                sol,
                60.0 + gamma * (60.0 - 4.0) - 0.30,
                "terminal_v2 keeps GW2 c_use undiscounted on 2 FTs only (0.30)",
            )
        )

        data, base_opts = _build_fixture(root / "hit_strat", next_gw=1, horizon=1, ft=1, extra_players=extra_hit)
        opts = apply_scenario_arm(
            base_opts,
            "strategic",
            start_gw=1,
            free_transfer_bank=1,
            horizon=1,
            decay_base=gamma,
            strategic_options={
                "hit_friction": 1.8,
                "starter_xmins_penalty": 0.0,
                "bench_cover_penalty": 0.0,
                "def_stack_penalty": 0.0,
                "gk_transfer_friction": 0.0,
            },
            strategic_ft_schedule={"2": 1.60, "3": 0.70, "4": 0.20, "5": 0.00},
        )
        opts["ft_objective_mode"] = "terminal_v2"
        opts["ft_use_penalty"] = 0.15
        opts["ft_overflow_penalty"] = 0.50
        opts["booked_transfers"] = booked_hit
        sol = solve_multi_period_fpl(data, opts)[0]
        rows.append(
            _audit_row(
                "paid_hit_strategic_terminal_v2",
                sol,
                60.0 - 4.0 - float(opts["hit_friction"]) - 0.15,
                "Strategic scaled hit_friction + -4.0 + 1*c_use(0.15)",
            )
        )

        # 13: Discounted c_waste = 0.50 at gamma^k
        data, opts = _build_fixture(root / "waste_h2", next_gw=1, horizon=2, ft=5)
        opts["ft_objective_mode"] = "terminal_v2"
        opts["ft_overflow_penalty"] = 0.50
        sol = solve_multi_period_fpl(data, opts)[0]
        exp_waste = 60.0 + gamma * 60.0 - 0.50 * (gamma**0 + gamma**1) + (gamma**2) * 2.50
        rows.append(_audit_row("c_waste_discounted_h2", sol, exp_waste, "5-FT overflow discounted at gamma^0 + gamma^1"))

        # 14-17: Season-end boundaries (GW28, GW29, GW30, GW38)
        for next_gw, exp_len, exp_term in ((28, 10, (gamma**10) * 2.50), (29, 10, 0.0), (30, 9, 0.0), (38, 1, 0.0)):
            data, opts = _build_fixture(root / f"bnd_{next_gw}", next_gw=next_gw, horizon=10, ft=5 if next_gw == 38 else 1)
            opts["ft_objective_mode"] = "terminal_v2"
            opts["ft_overflow_penalty"] = 0.50 if next_gw == 38 else 0.0
            sol = solve_multi_period_fpl(data, opts)[0]
            exp = sum((gamma**k) * 60.0 for k in range(exp_len)) + exp_term
            rows.append(_audit_row(f"boundary_gw{next_gw}", sol, exp, f"Horizon len={exp_len}; V(b_39)=0, c_waste(38)=0"))

        # 18-21: WC & FH bank preservation up to 5 (GW1 chip with ft=5) and mid-horizon (ft=3)
        for chip_key in ("wc", "fh"):
            data, opts = _build_fixture(root / f"chip_{chip_key}_5", next_gw=1, horizon=1, ft=5, ft_base=5, extra_players=extra_mid, override_points={(101, 1): 8.0})
            opts["ft_objective_mode"] = "terminal_v2"
            opts["ft_overflow_penalty"] = 0.50
            opts["chip_limits"] = {chip_key: 1}
            opts[f"use_{chip_key}"] = [1]
            sol = solve_multi_period_fpl(data, opts)[0]
            exp = 64.0 + gamma * 2.50
            bank_ok = round(sol["statistics"][1]["ft"]) == 5 and round(sol["statistics"][1]["ft_after"]) == 5
            rows.append(_audit_row(f"bank_preserve_{chip_key}_ft5", sol, exp, f"{chip_key.upper()} preserves 5->5 FT bank (c_use=0, c_waste=0)", extra_pass=bank_ok))

            data3, opts3 = _build_fixture(root / f"chip_{chip_key}_3", next_gw=1, horizon=2, ft=3, ft_base=3, extra_players=extra_mid, override_points={(101, 1): 8.0})
            opts3["ft_objective_mode"] = "terminal_v2"
            opts3["ft_overflow_penalty"] = 0.50
            opts3["chip_limits"] = {chip_key: 1}
            opts3[f"use_{chip_key}"] = [1]
            sol3 = solve_multi_period_fpl(data3, opts3)[0]
            exp3 = 64.0 + gamma * 60.0 + (gamma**2) * 2.50
            bank3_ok = round(sol3["statistics"][1]["ft"]) == 3 and round(sol3["statistics"][1]["ft_after"]) == 3 and round(sol3["statistics"][2]["ft_after"]) == 4
            rows.append(_audit_row(f"bank_preserve_{chip_key}_ft3", sol3, exp3, f"{chip_key.upper()} preserves 3->3 then GW2 rolls 3->4", extra_pass=bank3_ok))

        # 22-23: 50% sell-on profit haircut (regular transfer + Free Hit) independent of c_use
        extra_sell = [
            {"id": 101, "name": "MID_TOO_PRICY", "pos": "M", "pos_id": 3, "team_id": 5, "price": 5.3, "base_pts": 12.0, "xmins": 90.0},
            {"id": 102, "name": "MID_AFFORDABLE", "pos": "M", "pos_id": 3, "team_id": 5, "price": 5.2, "base_pts": 8.0, "xmins": 90.0},
        ]
        sell_prices = {8: (45, 45, 45), 9: (45, 45, 45), 10: (45, 45, 45), 11: (50, 52, 55), 12: (45, 45, 45)}
        data, opts = _build_fixture(root / "sell_on", next_gw=1, horizon=1, ft=1, itb_tenths=0, extra_players=extra_sell, price_overrides=sell_prices)
        opts["ft_objective_mode"] = "terminal_v2"
        opts["weekly_hit_limit"] = 0
        sol = solve_multi_period_fpl(data, opts)[0]
        haircut_ok = "MID_4" in sol["sell"] and "MID_AFFORDABLE" in sol["buy"] and "MID_TOO_PRICY" not in sol["buy"]
        rows.append(_audit_row("sell_on_50pct_haircut", sol, 64.0 - 0.15, "5.0->5.5 sell=5.2 blocks 5.3; c_use=0.15 unchanged", extra_pass=haircut_ok))

        data_fh, opts_fh = _build_fixture(root / "sell_on_fh", next_gw=1, horizon=1, ft=1, itb_tenths=0, extra_players=extra_sell, price_overrides=sell_prices)
        opts_fh["ft_objective_mode"] = "terminal_v2"
        opts_fh["chip_limits"] = {"fh": 1}
        opts_fh["use_fh"] = [1]
        sol_fh = solve_multi_period_fpl(data_fh, opts_fh)[0]
        fh_ids = set(sol_fh["picks"][(sol_fh["picks"]["week"] == 1) & (sol_fh["picks"]["squad"] == 1)]["id"].tolist())
        fh_haircut_ok = 102 in fh_ids and 101 not in fh_ids
        rows.append(_audit_row("sell_on_50pct_haircut_fh", sol_fh, 64.0, "FH budget uses fh_sell_price=5.2; blocks 5.3; preserves ft=1", extra_pass=fh_haircut_ok))

    return rows


def regenerate_note_cache(csv_path: Path, note_path: Path) -> None:
    """Regenerate the Markdown audit table cache in phase1-objective-audit.md from phase1_objective_audit.csv."""
    if not note_path.is_file():
        return
    text = note_path.read_text(encoding="utf-8")
    if TABLE_START not in text or TABLE_END not in text:
        return
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        csv_rows = list(csv.DictReader(fh))
    lines = [
        TABLE_START,
        "| `scenario_id` | `ft_objective_mode` | `horizon` | `expected_obj` | `actual_obj` | `abs_err` | `mip_rel_gap` | `actual_abs_gap` | `certified` | `audit_pass` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in csv_rows:
        lines.append(
            f"| `{r['scenario_id']}` | `{r['ft_objective_mode']}` | {r['horizon']} | `{r['expected_obj']}` | `{r['actual_obj']}` | `{r['abs_err']}` | `{r['mip_rel_gap']}` | `{r['actual_abs_gap']}` | `{r['certified']}` | `{r['audit_pass']}` |"
        )
    lines.append(TABLE_END)
    before, rest = text.split(TABLE_START, 1)
    _, after = rest.split(TABLE_END, 1)
    note_path.write_text(before + "\n".join(lines) + after, encoding="utf-8")


def main() -> int:
    rows = run_audit()
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys())
    with OUT_CSV.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    regenerate_note_cache(OUT_CSV, OUT_NOTE)
    failed = [r for r in rows if not r["audit_pass"]]
    print(f"Wrote {len(rows)} rows to {OUT_CSV} ({len(rows) - len(failed)}/{len(rows)} passed)")
    for r in failed:
        print(f"FAIL: {r['scenario_id']} err={r['abs_err']} cert={r['certification_label']}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
