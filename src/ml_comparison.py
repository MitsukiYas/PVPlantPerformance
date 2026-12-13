"""Phase B4.4: Honest Comparison of Rule-Based Detector vs. Unsupervised ML (Isolation Forest).

Trains an Isolation Forest (Liu et al., 2008) strictly on verified healthy
operational intervals from 2020 (zero overlap with the 2021/2023 test windows,
and zero target-leaking rule flags in the feature set), then evaluates both
detectors side-by-side on the exact same synthetic fault-injection benchmark
from src/fault_injection.py.

Reads:  data/processed/plant_15min_modeled.parquet
Writes: results/tables/b4_4_rule_vs_ml_comparison.csv
        results/tables/b4_4_ml_comparison_summary.json
        results/figures/b4_4_rule_vs_ml_comparison.png
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

try:
    from src.detector import (
        PEER_CLIP_UPPER_KW,
        PEER_MIN_ACTIVE_KW,
        apply_persistence_filter,
        compute_peer_electrical_references,
        detect_inverter_interval_flags,
    )
    from src.fault_injection import HEALTHY_CANDIDATE_INVS, build_synthetic_benchmark
except ImportError:
    from detector import (
        PEER_CLIP_UPPER_KW,
        PEER_MIN_ACTIVE_KW,
        apply_persistence_filter,
        compute_peer_electrical_references,
        detect_inverter_interval_flags,
    )
    from fault_injection import HEALTHY_CANDIDATE_INVS, build_synthetic_benchmark

warnings.filterwarnings("ignore", category=DeprecationWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "results" / "figures"
TABLE_DIR = PROJECT_ROOT / "results" / "tables"

# ML Persistence threshold: require >= 6 consecutive active anomalous intervals (1.5 h)
# — fair midpoint between rule detector's 4 (off) and 8 (partial) persistence!
ML_PERSIST_INTERVALS = 6


def build_feature_matrix(
    p_ac: np.ndarray,
    i_dc: np.ndarray,
    v_dc: np.ndarray,
    p_exp: np.ndarray,
    peer_p: np.ndarray,
    peer_i: np.ndarray,
    peer_v: np.ndarray,
) -> np.ndarray:
    """Build pure observable electrical/model features without any target-leaking rule flags."""
    n = len(p_ac)
    rel_p_peer = np.zeros(n, dtype=float)
    np.divide(p_ac - peer_p, peer_p, out=rel_p_peer, where=np.isfinite(peer_p) & (peer_p > 1.0))
    rel_i_peer = np.zeros(n, dtype=float)
    np.divide(i_dc - peer_i, peer_i, out=rel_i_peer, where=np.isfinite(peer_i) & (peer_i > 1.0))
    rel_v_peer = np.zeros(n, dtype=float)
    np.divide(v_dc - peer_v, peer_v, out=rel_v_peer, where=np.isfinite(peer_v) & (peer_v > 100.0) & np.isfinite(v_dc))
    rel_p_model = np.zeros(n, dtype=float)
    np.divide(p_ac - p_exp, p_exp, out=rel_p_model, where=np.isfinite(p_exp) & (p_exp > 2.0))
    p_norm = np.clip(p_ac / 30.0, 0.0, 1.2)

    # 2-hour (8-interval) causal rolling mean of rel_p_peer (no future lookahead!)
    roll_rel_p = pd.Series(rel_p_peer).rolling(window=8, min_periods=1).mean().values

    X = np.column_stack([rel_p_peer, rel_i_peer, rel_v_peer, rel_p_model, roll_rel_p, p_norm])
    return np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)


def train_isolation_forest_2020(df: pd.DataFrame, refs: pd.DataFrame, seed: int = 42) -> tuple[StandardScaler, IsolationForest, int]:
    """Train IsolationForest strictly on verified healthy 2020 operational intervals."""
    m20 = (
        (df["timestamp_local"].dt.year == 2020)
        & df["is_daytime"]
        & (~df["flag_elec_scada_dropout"])
        & (refs["peer_p_kw"] >= PEER_MIN_ACTIVE_KW)
        & (refs["peer_p_kw"] < PEER_CLIP_UPPER_KW)
        & (refs["n_inv_online"] >= 18)
    )
    g20 = df.loc[m20]
    r20 = refs.loc[m20]

    X_blocks = []
    for inv in HEALTHY_CANDIDATE_INVS:
        p = g20[f"{inv}_ac_power_kw"].values
        i_dc = g20[f"{inv}_dc_current_a"].values
        v_dc = g20[f"{inv}_dc_voltage_v"].values
        val = g20[f"flag_{inv}_valid"].values
        pp = r20["peer_p_kw"].values
        pi = r20["peer_i_a"].values
        pv = r20["peer_v_v"].values
        pe = g20["p_exp_inv_ac_kw"].values

        X_inv = build_feature_matrix(p, i_dc, v_dc, pe, pp, pi, pv)
        # Keep strictly healthy training intervals (within +/- 8% of peer & valid)
        healthy = val & (np.abs(X_inv[:, 0]) < 0.08) & (np.abs(X_inv[:, 1]) < 0.09) & (p > 2.0)
        X_blocks.append(X_inv[healthy])

    X_train = np.vstack(X_blocks)
    scaler = StandardScaler()
    X_tr_scaled = scaler.fit_transform(X_train)

    # Low contamination (1.0%) reflects that training data is pre-filtered healthy operation
    clf = IsolationForest(
        n_estimators=200,
        max_samples=512,
        contamination=0.01,
        random_state=seed,
        n_jobs=-1,
    )
    clf.fit(X_tr_scaled)
    return scaler, clf, int(len(X_train))


def compare_rule_vs_ml(df: pd.DataFrame) -> dict:
    """Evaluate Rule-Based Detector and Isolation Forest on the exact same 2021/2023 synthetic benchmark."""
    refs = compute_peer_electrical_references(df)
    scaler, clf, n_train = train_isolation_forest_2020(df, refs, seed=42)
    scenarios = build_synthetic_benchmark(df, refs, seed=42)

    rows = []
    for sc in scenarios:
        # 1. Rule-based detector
        rule_res = detect_inverter_interval_flags(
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
        rule_pred = rule_res["any_fault"]

        # 2. Isolation Forest (evaluated on the exact same active window + persistence filter)
        active_ml = (
            sc["is_daytime"]
            & (~sc["scada"])
            & sc["valid_inv"]
            & (sc["peer_p"] >= PEER_MIN_ACTIVE_KW)
            & (sc["n_inv_online"] >= 12)
            & ((sc["peer_p"] < PEER_CLIP_UPPER_KW) | (sc["p_ac"] <= 0.5))
        )
        X_sc = build_feature_matrix(
            sc["p_ac"], sc["i_dc"], sc["v_dc"], sc["p_exp"], sc["peer_p"], sc["peer_i"], sc["peer_v"]
        )
        raw_ml_anom = np.zeros(len(sc["p_ac"]), dtype=bool)
        if active_ml.any():
            # Only flag underperformance anomalies (rel_p_peer < -0.04) so over-performing days aren't flagged as faults
            preds = clf.predict(scaler.transform(X_sc[active_ml])) == -1
            underperf = X_sc[active_ml, 0] < -0.04
            raw_ml_anom[active_ml] = preds & underperf
        ml_pred = apply_persistence_filter(raw_ml_anom, active_ml, ML_PERSIST_INTERVALS)
        # Also evaluate ML at persistence=4 (1.0 h) to test fairness on 1-hour inverter trips
        ml_pred_p4 = apply_persistence_filter(raw_ml_anom, active_ml, 4)

        def eval_pred(pred_mask: np.ndarray, persist_default: int) -> tuple[bool, bool, float]:
            if not sc["is_fault_case"]:
                return False, bool(pred_mask.any()), np.nan
            gt = sc["gt_fault_mask"]
            ov = np.where(pred_mask & gt)[0]
            det = len(ov) > 0
            fa = bool((pred_mask & (~gt)).any())
            if det:
                pre_act = int(active_ml[sc["onset_idx"] : int(ov[0])].sum())
                d_min = float((pre_act + persist_default) * 15.0)
            else:
                d_min = np.nan
            return det, fa, d_min

        r_persist = 4 if sc["fault_type"] == "inverter_off" else 8
        r_det, r_fa, r_del = eval_pred(rule_pred, r_persist)
        m_det, m_fa, m_del = eval_pred(ml_pred, ML_PERSIST_INTERVALS)
        m4_det, m4_fa, m4_del = eval_pred(ml_pred_p4, 4)

        rows.append(
            {
                "case_id": sc["case_id"],
                "scenario": sc["scenario"],
                "fault_type": sc["fault_type"],
                "severity_pct": sc["severity_pct"],
                "duration_label": sc["duration_label"],
                "is_fault_case": sc["is_fault_case"],
                "rule_det": r_det,
                "rule_fa": r_fa,
                "rule_delay_min": r_del,
                "ml_det": m_det,
                "ml_fa": m_fa,
                "ml_delay_min": m_del,
                "ml_p4_det": m4_det,
                "ml_p4_fa": m4_fa,
                "ml_p4_delay_min": m4_del,
            }
        )

    res_df = pd.DataFrame(rows)
    comp = (
        res_df.groupby(["scenario", "fault_type", "severity_pct", "duration_label"])
        .agg(
            n_cases=("case_id", "size"),
            rule_hit_pct=("rule_det", lambda s: round(100.0 * s.mean(), 1)),
            ml_hit_pct=("ml_det", lambda s: round(100.0 * s.mean(), 1)),
            rule_fa_pct=("rule_fa", lambda s: round(100.0 * s.mean(), 1)),
            ml_fa_pct=("ml_fa", lambda s: round(100.0 * s.mean(), 1)),
            rule_delay_min=("rule_delay_min", lambda s: round(float(s.median()), 1) if s.notna().any() else np.nan),
            ml_delay_min=("ml_delay_min", lambda s: round(float(s.median()), 1) if s.notna().any() else np.nan),
        )
        .reset_index()
        .sort_values(["fault_type", "severity_pct", "duration_label"])
    )

    ctrl = res_df[~res_df["is_fault_case"]]
    tgt = res_df[res_df["fault_type"].isin(["inverter_off", "string_loss", "partial_derating"])]
    mdfs = res_df[res_df["fault_type"] == "small_loss_sweep"]

    def compute_f1(tp: int, fp: int, fn: int) -> float:
        prec = tp / max(tp + fp, 1)
        rec = tp / max(tp + fn, 1)
        return round(2 * prec * rec / max(prec + rec, 1e-9), 4)

    r_tp = int(tgt["rule_det"].sum())
    r_fn = int((~tgt["rule_det"]).sum())
    r_fp = int(ctrl["rule_fa"].sum())
    m_tp = int(tgt["ml_det"].sum())
    m_fn = int((~tgt["ml_det"]).sum())
    m_fp = int(ctrl["ml_fa"].sum())

    m4_tp = int(tgt["ml_p4_det"].sum())
    m4_fn = int((~tgt["ml_p4_det"]).sum())
    m4_fp = int(ctrl["ml_p4_fa"].sum())

    summary = {
        "train_period": "2020 healthy verified intervals only (zero overlap with 2021/2023 test windows)",
        "n_train_intervals_2020": n_train,
        "ml_algorithm": "IsolationForest (n_estimators=200, max_samples=512, contamination=0.01)",
        "target_fault_comparison": {
            "n_target_cases": int(len(tgt)),
            "n_healthy_controls": int(len(ctrl)),
            "rule_hit_rate_pct": round(100.0 * r_tp / len(tgt), 1),
            "ml_p6_hit_rate_pct": round(100.0 * m_tp / len(tgt), 1),
            "ml_p4_hit_rate_pct": round(100.0 * m4_tp / len(tgt), 1),
            "rule_control_fpr_pct": round(100.0 * r_fp / len(ctrl), 2),
            "ml_p6_control_fpr_pct": round(100.0 * m_fp / len(ctrl), 2),
            "ml_p4_control_fpr_pct": round(100.0 * m4_fp / len(ctrl), 2),
            "rule_f1": compute_f1(r_tp, r_fp, r_fn),
            "ml_p6_f1": compute_f1(m_tp, m_fp, m_fn),
            "ml_p4_f1": compute_f1(m4_tp, m4_fp, m4_fn),
            "rule_med_delay_min": round(float(tgt["rule_delay_min"].median()), 1),
            "ml_p6_med_delay_min": round(float(tgt["ml_delay_min"].median()), 1),
            "ml_p4_med_delay_min": round(float(tgt["ml_p4_delay_min"].median()), 1),
        },
        "small_loss_sweep_comparison": (
            mdfs.groupby("severity_pct")
            .agg(
                rule_hit_pct=("rule_det", lambda s: round(100.0 * s.mean(), 1)),
                ml_hit_pct=("ml_det", lambda s: round(100.0 * s.mean(), 1)),
            )
            .reset_index()
            .to_dict(orient="records")
        ),
    }

    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    comp.to_csv(TABLE_DIR / "b4_4_rule_vs_ml_comparison.csv", index=False)
    fig_path = plot_b4_4_comparison(comp, summary)
    summary["figure"] = str(fig_path.relative_to(PROJECT_ROOT))
    with open(TABLE_DIR / "b4_4_ml_comparison_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return summary


def plot_b4_4_comparison(comp: pd.DataFrame, summary: dict) -> Path:
    """Plot side-by-side Rule-Based vs. Isolation Forest benchmark comparison."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.2, 5.6), gridspec_kw={"width_ratios": [1.3, 1.0]})

    tgt = comp[comp["fault_type"].isin(["inverter_off", "string_loss", "partial_derating"])].copy()
    labels = [f"{r['fault_type']}\n({r['severity_pct']:.0f}%, {r['duration_label']})" for _, r in tgt.iterrows()]
    x = np.arange(len(tgt))
    w = 0.38
    ax1.bar(x - w / 2, tgt["rule_hit_pct"], width=w, color="#059669", label="Rule-Based Detector (Hit Rate %)")
    ax1.bar(x + w / 2, tgt["ml_hit_pct"], width=w, color="#6366f1", label="Isolation Forest ML (Hit Rate %)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=35, ha="right", fontsize=8.0)
    ax1.set_ylim(0, 112)
    ax1.set_ylabel("Simulated Hit Rate (TPR %)")
    tc = summary["target_fault_comparison"]
    ax1.set_title(
        f"Target Fault Recall: Rule ({tc['rule_hit_rate_pct']:.1f}%, FPR {tc['rule_control_fpr_pct']:.1f}%) "
        f"vs. ML p>=6 ({tc['ml_p6_hit_rate_pct']:.1f}%, FPR {tc['ml_p6_control_fpr_pct']:.1f}%)"
    )
    ax1.legend(loc="lower right", fontsize=8.5, frameon=True)
    ax1.grid(axis="y", alpha=0.3)

    # Right: Small-loss sensitivity (MDFS) comparison
    sweep = comp[
        (comp["fault_type"] == "small_loss_sweep") | ((comp["fault_type"] == "string_loss") & (comp["duration_label"] == "1d"))
    ].sort_values("severity_pct")
    ax2.plot(sweep["severity_pct"], sweep["rule_hit_pct"], marker="o", lw=2.2, ms=7, color="#059669", label="Rule-Based Detector")
    ax2.plot(sweep["severity_pct"], sweep["ml_hit_pct"], marker="s", lw=2.2, ms=6.5, ls="--", color="#6366f1", label="Isolation Forest (2020-trained)")
    ax2.axvline(16.7, color="#6b7280", ls=":", lw=1.2, label="1-of-6 String Loss (16.7%)")
    ax2.set_xlim(3, 53)
    ax2.set_ylim(-5, 108)
    ax2.set_xlabel("Injected 1-Day Loss Severity (%)")
    ax2.set_ylabel("Simulated Hit Rate (%)")
    ax2.set_title("Sensitivity Comparison (MDFS Sweep, Simulated Faults)")
    ax2.legend(loc="lower right", fontsize=8.5, frameon=True)
    ax2.grid(alpha=0.3)

    fig.suptitle("Phase B4.4 — Rule-Based vs. Isolation Forest Comparison (Identical 2021/2023 Simulated Benchmark)", fontsize=12, fontweight="bold")
    plt.tight_layout()
    out_fig = FIG_DIR / "b4_4_rule_vs_ml_comparison.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def main() -> None:
    df = pd.read_parquet(PROCESSED_DIR / "plant_15min_modeled.parquet")
    summary = compare_rule_vs_ml(df)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
