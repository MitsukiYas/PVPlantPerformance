"""Phase B4.3: Synthetic Fault Injection Benchmark (Zero-Label Evaluation).

Because PVDAQ System 2107 has no maintenance logs, we take verified healthy
days across all 4 seasons from the strictly reserved 2021 and healthy 2023
periods (never overlapping with 2020 training data), inject realistic faults
of controlled type, severity, and duration alongside untouched healthy control
windows, and measure exact Hit Rate (TPR), False Alarm Rate (FPR), Precision,
Detection Delay, and Minimum Detectable Fault Size (MDFS) on the unmodified
rule-based detector.

All metrics from this script are explicitly labeled as SIMULATED.

Reads:  data/processed/plant_15min_modeled.parquet
Writes: results/tables/b4_3_fault_injection_results.csv
        results/tables/b4_3_fault_injection_summary.json
        results/figures/b4_3_fault_injection_eval.png
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

try:
    from src.detector import (
        compute_peer_electrical_references,
        detect_inverter_interval_flags,
    )
    from src.units_time import NUM_INVERTERS
except ImportError:
    from detector import (
        compute_peer_electrical_references,
        detect_inverter_interval_flags,
    )
    from units_time import NUM_INVERTERS

warnings.filterwarnings("ignore", category=DeprecationWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "results" / "figures"
TABLE_DIR = PROJECT_ROOT / "results" / "tables"

# Healthy candidate inverters (top stable performers in 2021 & 2023)
HEALTHY_CANDIDATE_INVS = ["inv_11", "inv_13", "inv_20", "inv_22", "inv_09", "inv_12"]


def select_verified_healthy_windows(
    df: pd.DataFrame,
    refs: pd.DataFrame,
    window_days: int = 3,
    seed: int = 42,
) -> list[dict]:
    """Select verified fault-free 3-day windows spanning all 4 seasons from 2021 & healthy 2023.

    Strictly excludes 2020 (reserved for ML training in B4.4) and July 2023.
    """
    yr = df["timestamp_local"].dt.year
    mo = df["timestamp_local"].dt.month
    allowed = ((yr == 2021) & (~mo.isin([7, 8]))) | ((yr == 2023) & (~mo.isin([7, 11])))
    sub = df.loc[allowed].copy()
    sub_refs = refs.loc[allowed]

    # Identify clean calendar days with >= 20 active unclipped daytime intervals & zero SCADA dropout
    dates = sorted(sub["timestamp_local"].dt.floor("D").unique())
    day_ok: dict[pd.Timestamp, bool] = {}
    for d in dates:
        m = sub["timestamp_local"].dt.floor("D") == d
        g = sub.loc[m]
        r = sub_refs.loc[m]
        n_act = int(((r["peer_p_kw"] >= 5.0) & (r["peer_p_kw"] < 29.0) & (~g["flag_elec_scada_dropout"]) & (r["n_inv_online"] >= 18)).sum())
        has_scada = bool(g["flag_elec_scada_dropout"].any())
        day_ok[d] = (n_act >= 18) and (not has_scada)

    # Build verified 3-day windows where the chosen inverter stays within +/- 4.5% of peer median
    windows_by_season: dict[str, list[dict]] = {"Winter": [], "Spring": [], "Summer": [], "Autumn": []}
    season_map = {
        12: "Winter", 1: "Winter", 2: "Winter",
        3: "Spring", 4: "Spring", 5: "Spring",
        6: "Summer", 7: "Summer", 8: "Summer",
        9: "Autumn", 10: "Autumn", 11: "Autumn",
    }

    for idx in range(0, len(dates) - window_days + 1, window_days):
        d0 = dates[idx]
        d_list = [d0 + pd.Timedelta(days=k) for k in range(window_days)]
        if not all(day_ok.get(d, False) for d in d_list):
            continue
        m_win = (sub["timestamp_local"] >= d0) & (sub["timestamp_local"] < d0 + pd.Timedelta(days=window_days))
        g_win = sub.loc[m_win]
        r_win = sub_refs.loc[m_win]

        for inv in HEALTHY_CANDIDATE_INVS:
            p = g_win[f"{inv}_ac_power_kw"].values
            i_dc = g_win[f"{inv}_dc_current_a"].values
            v_dc = g_win[f"{inv}_dc_voltage_v"].values
            val = g_win[f"flag_{inv}_valid"].values
            if not val.all():
                continue
            act = (r_win["peer_p_kw"].values >= 5.0) & (r_win["peer_p_kw"].values < 29.0)
            if act.sum() < 45:
                continue
            rel_p = (p[act] - r_win["peer_p_kw"].values[act]) / r_win["peer_p_kw"].values[act]
            rel_i = (i_dc[act] - r_win["peer_i_a"].values[act]) / r_win["peer_i_a"].values[act]
            rel_v = (v_dc[act] - r_win["peer_v_v"].values[act]) / r_win["peer_v_v"].values[act]
            # Strict healthy check: inverter tracks peer within +/-5% and has zero trips
            if (
                np.nanpercentile(np.abs(rel_p), 95) < 0.055
                and np.nanpercentile(np.abs(rel_i), 95) < 0.065
                and np.nanpercentile(np.abs(rel_v), 95) < 0.045
                and np.nanmin(p[act]) > 3.0
            ):
                seas = season_map[int(d0.month)]
                windows_by_season[seas].append(
                    {
                        "season": seas,
                        "start_date": d0,
                        "end_date": d0 + pd.Timedelta(days=window_days),
                        "inverter": inv,
                        "index": g_win.index,
                    }
                )
                break  # 1 inverter per 3-day calendar block for independence

    rng = np.random.default_rng(seed)
    selected = []
    # Take up to 16 balanced windows per season (64 total 3-day windows across 4 seasons)
    for seas in ("Winter", "Spring", "Summer", "Autumn"):
        pool = windows_by_season[seas]
        rng.shuffle(pool)
        selected.extend(pool[:16])
    return selected


def build_synthetic_benchmark(df: pd.DataFrame, refs: pd.DataFrame, seed: int = 42) -> list[dict]:
    """Generate mixed benchmark of untouched healthy controls + synthetic fault cases.

    Each returned scenario dict contains the modified 3-day arrays (p_ac, i_dc, v_dc),
    reference arrays, ground-truth fault mask, and metadata (fault_type, severity, duration).
    """
    windows = select_verified_healthy_windows(df, refs, window_days=3, seed=seed)

    # Fault scenarios matrix: (scenario_name, fault_type, severity_frac, duration_active_intervals)
    # 8 intervals = 2h, 28 intervals ~ 1 day active sun, 80 intervals ~ 3 days active sun
    fault_specs = [
        # Inverter Off (-100%)
        ("off_1h", "inverter_off", 1.00, 4),
        ("off_2h", "inverter_off", 1.00, 8),
        ("off_1d", "inverter_off", 1.00, 28),
        # String Loss (1/6 = 16.7%, 2/6 = 33.3%, 3/6 = 50.0% — I_dc & P_ac scale, V_dc unchanged)
        ("string_1of6_2h", "string_loss", 1.0 / 6.0, 8),
        ("string_1of6_1d", "string_loss", 1.0 / 6.0, 28),
        ("string_1of6_3d", "string_loss", 1.0 / 6.0, 999),
        ("string_2of6_1d", "string_loss", 2.0 / 6.0, 28),
        ("string_3of6_1d", "string_loss", 3.0 / 6.0, 28),
        # Minimum Detectable Fault Size (MDFS) sweep (1-day duration, current-scaled)
        ("mdfs_05pct_1d", "small_loss_sweep", 0.05, 28),
        ("mdfs_08pct_1d", "small_loss_sweep", 0.08, 28),
        ("mdfs_10pct_1d", "small_loss_sweep", 0.10, 28),
        ("mdfs_12pct_1d", "small_loss_sweep", 0.12, 28),
        ("mdfs_15pct_1d", "small_loss_sweep", 0.15, 28),
        # Partial Derating with Voltage Drop (-20%, -35%: V_dc drops 15%, I_dc drops remainder)
        ("derate_20pct_1d", "partial_derating", 0.20, 28),
        ("derate_35pct_1d", "partial_derating", 0.35, 28),
    ]

    scenarios: list[dict] = []

    # 1. Untouched Healthy Control Windows (all selected windows, zero modification -> exact FPR!)
    for idx, win in enumerate(windows):
        g = df.loc[win["index"]]
        r = refs.loc[win["index"]]
        inv = win["inverter"]
        scenarios.append(
            {
                "case_id": f"CTRL-{idx+1:03d}",
                "scenario": "healthy_control",
                "fault_type": "none",
                "severity_pct": 0.0,
                "duration_label": "3d_clean",
                "season": win["season"],
                "inverter": inv,
                "start_date": win["start_date"].strftime("%Y-%m-%d"),
                "is_fault_case": False,
                "p_ac": g[f"{inv}_ac_power_kw"].values.copy(),
                "i_dc": g[f"{inv}_dc_current_a"].values.copy(),
                "v_dc": g[f"{inv}_dc_voltage_v"].values.copy(),
                "p_exp": g["p_exp_inv_ac_kw"].values.copy(),
                "valid_inv": g[f"flag_{inv}_valid"].values.copy(),
                "is_daytime": g["is_daytime"].values.copy(),
                "scada": g["flag_elec_scada_dropout"].values.copy(),
                "peer_p": r["peer_p_kw"].values.copy(),
                "peer_i": r["peer_i_a"].values.copy(),
                "peer_v": r["peer_v_v"].values.copy(),
                "n_inv_online": r["n_inv_online"].values.copy(),
                "gt_fault_mask": np.zeros(len(g), dtype=bool),
                "onset_idx": None,
            }
        )

    # 2. Synthetic Fault Scenarios across 16 balanced windows (4 per season) per fault spec
    rng = np.random.default_rng(seed + 1)
    by_seas = {s: [w for w in windows if w["season"] == s] for s in ("Winter", "Spring", "Summer", "Autumn")}
    eval_windows = []
    for s in ("Winter", "Spring", "Summer", "Autumn"):
        eval_windows.extend(by_seas[s][:5])  # 20 balanced windows (5 per season) per fault spec

    case_counter = 0
    for spec_name, ftype, sev, dur_act in fault_specs:
        for win in eval_windows:
            case_counter += 1
            g = df.loc[win["index"]]
            r = refs.loc[win["index"]]
            inv = win["inverter"]

            p_ac = g[f"{inv}_ac_power_kw"].values.copy()
            i_dc = g[f"{inv}_dc_current_a"].values.copy()
            v_dc = g[f"{inv}_dc_voltage_v"].values.copy()
            peer_p = r["peer_p_kw"].values.copy()
            peer_i = r["peer_i_a"].values.copy()
            peer_v = r["peer_v_v"].values.copy()

            # Find active daytime indices on Day 2 (or Day 1 for 3-day faults) to inject cleanly
            day_mask = (peer_p >= 5.0) & (~g["flag_elec_scada_dropout"].values)
            if ftype != "inverter_off":
                day_mask = day_mask & (peer_p < 29.0)
            act_idx = np.where(day_mask)[0]
            if len(act_idx) < 12:
                continue

            if dur_act >= 999:
                start_pos = 0
                fault_indices = act_idx
            else:
                # Start fault on morning of Day 2 (around 1/3 into the 3-day active list)
                start_pos = min(max(len(act_idx) // 3, 2), max(len(act_idx) - dur_act, 0))
                fault_indices = act_idx[start_pos : start_pos + dur_act]

            if len(fault_indices) == 0:
                continue

            # Span from first injected active index to last injected active index
            onset_i = int(fault_indices[0])
            end_i = int(fault_indices[-1])
            gt_mask = np.zeros(len(g), dtype=bool)
            gt_mask[onset_i : end_i + 1] = True

            # Apply physical fault signature (keeping healthy pre-fault & post-fault intact!)
            if ftype == "inverter_off":
                p_ac[gt_mask] = 0.0
                i_dc[gt_mask] = 0.0
                v_dc[gt_mask] = 0.0
            elif ftype in ("string_loss", "small_loss_sweep"):
                # Scaling current & power while holding voltage constant (respecting 30 kW clipping)
                scale = 1.0 - sev
                p_ac[gt_mask] = np.minimum(p_ac[gt_mask] * scale, 30.0)
                i_dc[gt_mask] = i_dc[gt_mask] * scale
            elif ftype == "partial_derating":
                # MPPT/voltage derating: V_dc drops 15%, I_dc drops remainder so P_ac drops by sev
                v_scale = 0.85
                p_scale = 1.0 - sev
                i_scale = p_scale / v_scale
                p_ac[gt_mask] = np.minimum(p_ac[gt_mask] * p_scale, 30.0)
                v_dc[gt_mask] = v_dc[gt_mask] * v_scale
                i_dc[gt_mask] = i_dc[gt_mask] * i_scale

            dur_lbl = "3d" if dur_act >= 999 else ("1d" if dur_act >= 20 else f"{dur_act*0.25:.0f}h")
            scenarios.append(
                {
                    "case_id": f"SIM-{case_counter:03d}",
                    "scenario": spec_name,
                    "fault_type": ftype,
                    "severity_pct": round(sev * 100.0, 1),
                    "duration_label": dur_lbl,
                    "season": win["season"],
                    "inverter": inv,
                    "start_date": win["start_date"].strftime("%Y-%m-%d"),
                    "is_fault_case": True,
                    "p_ac": p_ac,
                    "i_dc": i_dc,
                    "v_dc": v_dc,
                    "p_exp": g["p_exp_inv_ac_kw"].values.copy(),
                    "valid_inv": g[f"flag_{inv}_valid"].values.copy(),
                    "is_daytime": g["is_daytime"].values.copy(),
                    "scada": g["flag_elec_scada_dropout"].values.copy(),
                    "peer_p": peer_p,
                    "peer_i": peer_i,
                    "peer_v": peer_v,
                    "n_inv_online": r["n_inv_online"].values.copy(),
                    "gt_fault_mask": gt_mask,
                    "onset_idx": onset_i,
                }
            )
    return scenarios


def evaluate_detector_on_benchmark(scenarios: list[dict]) -> tuple[pd.DataFrame, dict]:
    """Run the unmodified rule-based detector across all simulated cases & controls."""
    case_rows = []
    for sc in scenarios:
        res = detect_inverter_interval_flags(
            p_ac=sc["p_ac"],
            i_dc=sc["i_dc"],
            v_dc=sc["v_dc"],
            valid_inv=sc["valid_inv"],
            is_daytime=sc["is_daytime"],
            scada_dropout=sc["scada"],
            peer_p=sc["peer_p"],
            peer_i=sc["peer_i"],
            peer_v=sc["peer_v"],
            n_inv_online=sc["n_inv_online"],
        )
        pred_any = res["any_fault"]

        if not sc["is_fault_case"]:
            false_alarm = bool(pred_any.any())
            case_rows.append(
                {
                    "case_id": sc["case_id"],
                    "scenario": sc["scenario"],
                    "fault_type": "none",
                    "severity_pct": 0.0,
                    "duration_label": sc["duration_label"],
                    "season": sc["season"],
                    "is_fault_case": False,
                    "detected": False,
                    "class_correct": not false_alarm,
                    "false_alarm": false_alarm,
                    "delay_active_min": np.nan,
                }
            )
        else:
            gt = sc["gt_fault_mask"]
            # Hit = detector raises alarm overlapping ground-truth fault window
            overlap_idx = np.where(pred_any & gt)[0]
            detected = len(overlap_idx) > 0
            # False alarm outside ground-truth window
            outside_fa = bool((pred_any & (~gt)).any())

            # Check classification accuracy (string_loss vs inverter_off vs partial_derating)
            expected_class = "string_loss" if sc["fault_type"] == "small_loss_sweep" else sc["fault_type"]
            class_ok = bool((res[expected_class] & gt).any()) if expected_class in res else detected

            # Detection delay: active evaluated intervals from onset until first alarm is confirmed
            # Note: persistence filter back-fills alarm to onset_i; in real-time operation,
            # the operator receives the alert at the min_count-th active fault interval!
            if detected:
                first_hit = int(overlap_idx[0])
                # Real-time alert delay = active intervals before first_hit + persistence confirmation (4 for off, 8 for partial)
                persist_min = 4 if sc["fault_type"] == "inverter_off" else 8
                active_eval = (sc["peer_p"] >= 5.0) & (~sc["scada"])
                if sc["fault_type"] != "inverter_off":
                    active_eval = active_eval & (sc["peer_p"] < 29.0)
                pre_active = int(active_eval[sc["onset_idx"] : first_hit].sum())
                delay_min = float((pre_active + persist_min) * 15.0)
            else:
                delay_min = np.nan

            case_rows.append(
                {
                    "case_id": sc["case_id"],
                    "scenario": sc["scenario"],
                    "fault_type": sc["fault_type"],
                    "severity_pct": sc["severity_pct"],
                    "duration_label": sc["duration_label"],
                    "season": sc["season"],
                    "is_fault_case": True,
                    "detected": detected,
                    "class_correct": class_ok,
                    "false_alarm": outside_fa,
                    "delay_active_min": delay_min,
                }
            )

    case_df = pd.DataFrame(case_rows)

    # Aggregate by scenario
    agg = (
        case_df.groupby(["scenario", "fault_type", "severity_pct", "duration_label"])
        .agg(
            n_cases=("case_id", "size"),
            hits=("detected", "sum"),
            hit_rate_pct=("detected", lambda s: round(100.0 * s.mean(), 1)),
            class_acc_pct=("class_correct", lambda s: round(100.0 * s.mean(), 1)),
            false_alarms=("false_alarm", "sum"),
            false_alarm_rate_pct=("false_alarm", lambda s: round(100.0 * s.mean(), 1)),
            med_delay_min=("delay_active_min", lambda s: round(float(s.median()), 1) if s.notna().any() else np.nan),
        )
        .reset_index()
        .sort_values(["fault_type", "severity_pct", "duration_label"])
    )

    ctrl = case_df[~case_df["is_fault_case"]]
    target_faults = case_df[case_df["fault_type"].isin(["inverter_off", "string_loss", "partial_derating"])]
    mdfs_rows = agg[agg["fault_type"] == "small_loss_sweep"].sort_values("severity_pct")

    summary = {
        "note": "ALL METRICS BELOW ARE FROM SIMULATED FAULTS INJECTED ONTO VERIFIED HEALTHY 2021/2023 DAYS (NO MAINTENANCE LOGS EXIST).",
        "n_healthy_control_windows": int(len(ctrl)),
        "control_false_alarms": int(ctrl["false_alarm"].sum()),
        "control_fpr_pct": round(100.0 * float(ctrl["false_alarm"].mean()), 2),
        "target_fault_cases_total": int(len(target_faults)),
        "target_fault_hit_rate_pct": round(100.0 * float(target_faults["detected"].mean()), 1),
        "target_fault_class_acc_pct": round(100.0 * float(target_faults["class_correct"].mean()), 1),
        "target_fault_med_delay_min": round(float(target_faults["delay_active_min"].median()), 1),
        "mdfs_sweep_1d": mdfs_rows[["severity_pct", "hit_rate_pct", "med_delay_min"]].to_dict(orient="records"),
        "by_scenario": agg.to_dict(orient="records"),
    }
    return agg, summary


def plot_b4_3_evaluation(agg: pd.DataFrame, summary: dict) -> Path:
    """Plot Simulated Fault Injection Evaluation: Hit Rate by Scenario + MDFS Curve."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.2, 5.6), gridspec_kw={"width_ratios": [1.25, 1.0]})

    # Left: Target fault classes hit rate & class accuracy
    tgt = agg[agg["fault_type"].isin(["inverter_off", "string_loss", "partial_derating"])].copy()
    labels = [f"{r['fault_type']}\n({r['severity_pct']:.0f}%, {r['duration_label']})" for _, r in tgt.iterrows()]
    x = np.arange(len(tgt))
    w = 0.38
    ax1.bar(x - w / 2, tgt["hit_rate_pct"], width=w, color="#059669", label="Detection Hit Rate (TPR %)")
    ax1.bar(x + w / 2, tgt["class_acc_pct"], width=w, color="#2563eb", alpha=0.85, label="Exact Fault Class Accuracy (%)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=35, ha="right", fontsize=8.0)
    ax1.set_ylim(0, 112)
    ax1.set_ylabel("Rate (%)")
    ax1.set_title(
        f"Simulated Target Fault Detection (Rule Detector)\n"
        f"Overall Hit Rate = {summary['target_fault_hit_rate_pct']:.1f}% | "
        f"Healthy Control FPR = {summary['control_fpr_pct']:.1f}% (n={summary['n_healthy_control_windows']})"
    )
    ax1.legend(loc="lower right", fontsize=8.5, frameon=True)
    ax1.grid(axis="y", alpha=0.3)

    # Right: Minimum Detectable Fault Size (MDFS) curve across -5% to -50% (1-day duration)
    mdfs = agg[
        ((agg["fault_type"] == "small_loss_sweep") | ((agg["fault_type"] == "string_loss") & (agg["duration_label"] == "1d")))
    ].sort_values("severity_pct")
    ax2.plot(mdfs["severity_pct"], mdfs["hit_rate_pct"], marker="o", lw=2.2, ms=7, color="#d97706", label="Simulated 1-Day Hit Rate (%)")
    ax2.axvline(12.0, color="#dc2626", ls="--", lw=1.2, label="Pre-Set Peer Rule Threshold (12%)")
    ax2.axvline(16.7, color="#059669", ls=":", lw=1.4, label="1-of-6 String Loss (16.7%)")
    ax2.set_xlim(3, 53)
    ax2.set_ylim(-5, 108)
    ax2.set_xlabel("Injected Power & Current Loss Severity (%)")
    ax2.set_ylabel("Hit Rate / Recall (%)")
    ax2.set_title("Minimum Detectable Fault Size (MDFS, Simulated 1-Day Faults)")
    ax2.legend(loc="lower right", fontsize=8.5, frameon=True)
    ax2.grid(alpha=0.3)

    fig.suptitle("Phase B4.3 — Synthetic Fault Injection Benchmark (Simulated Faults on Healthy 2021 & 2023 Days)", fontsize=12, fontweight="bold")
    plt.tight_layout()
    out_fig = FIG_DIR / "b4_3_fault_injection_eval.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def main() -> None:
    df = pd.read_parquet(PROCESSED_DIR / "plant_15min_modeled.parquet")
    refs = compute_peer_electrical_references(df)
    scenarios = build_synthetic_benchmark(df, refs, seed=42)
    agg, summary = evaluate_detector_on_benchmark(scenarios)

    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    agg.to_csv(TABLE_DIR / "b4_3_fault_injection_results.csv", index=False)
    fig_path = plot_b4_3_evaluation(agg, summary)
    summary["figure"] = str(fig_path.relative_to(PROJECT_ROOT))
    with open(TABLE_DIR / "b4_3_fault_injection_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
