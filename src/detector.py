"""Phase B4.2: Explainable Rule-Based Fault Detector for PVDAQ System 2107.

Applies pre-justified thresholds derived directly from Phase B3.3 out-of-sample
validation errors (no post-hoc threshold tuning) to detect and classify:
  1. inverter_off                 (P_ac <= 0.2 kW while fleet peer >= 5 kW, >= 1.0 h)
  2. string_loss                  (unclipped peer dev < -12%, I_dc/I_peer < 0.88,
                                   normal V_dc/V_peer in [0.92, 1.08], >= 2.0 h)
  3. partial_derating             (unclipped peer dev < -12% with abnormal V_dc or
                                   mixed electrical signature, >= 2.0 h)
  4. plant_wide_underperformance  (midday fleet median < -12% vs pvlib model for >= 3 days)

Power limitation (clipping >= 29.5 kW) and SCADA electrical dropouts are
explicitly excluded so they never generate false fault alarms.

Reads:  data/processed/plant_15min_modeled.parquet
Writes: results/tables/b4_2_detected_events.csv
        results/tables/b4_2_events_summary.json
        results/figures/b4_2_detected_faults_timeline.png
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

try:
    from src.units_time import INVERTER_DC_KW, NUM_INVERTERS
except ImportError:
    from units_time import INVERTER_DC_KW, NUM_INVERTERS

warnings.filterwarnings("ignore", category=DeprecationWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "results" / "figures"
TABLE_DIR = PROJECT_ROOT / "results" / "tables"

# Pre-justified detection thresholds (anchored to Phase B3.3 validation residuals)
PEER_MIN_ACTIVE_KW = 5.0        # Minimum healthy peer power to evaluate inverter faults
PEER_CLIP_UPPER_KW = 29.0       # Exclude midday clipping ceiling (~30 kW) for partial faults
INV_OFF_MAX_KW = 0.2            # Threshold for inverter offline / tripped
PEER_DROP_THRESH = -0.12        # -12% relative drop (well beyond healthy spread, catches 1/6 = -16.7% string loss)
IDC_DROP_RATIO = 0.88           # I_dc / I_peer < 0.88 confirms current loss
VDC_NORM_LOW = 0.92             # Normal V_dc band [0.92, 1.08] separates string loss from voltage derating
VDC_NORM_HIGH = 1.08
MIN_OFF_INTERVALS = 4           # >= 1.0 h (4 x 15 min) for inverter_off
MIN_PARTIAL_INTERVALS = 8       # >= 2.0 h (8 x 15 min) for string_loss / partial_derating
PLANT_MODEL_DROP_THRESH = -0.12 # -12% midday plant vs pvlib model (B3.3 midday P05 = -8.7%)
PLANT_MIN_CONSEC_DAYS = 3       # >= 3 consecutive valid days for plant-wide underperformance
MAX_EVENT_BRIDGE_HOURS = 36.0   # Bridge overnight & single cloudy-day gaps inside one physical fault event


def compute_peer_electrical_references(df: pd.DataFrame) -> pd.DataFrame:
    """Compute fleet median P_ac, I_dc, and V_dc across valid non-dropout inverters."""
    p_cols = [f"inv_{i:02d}_ac_power_kw" for i in range(1, NUM_INVERTERS + 1)]
    i_cols = [f"inv_{i:02d}_dc_current_a" for i in range(1, NUM_INVERTERS + 1)]
    v_cols = [f"inv_{i:02d}_dc_voltage_v" for i in range(1, NUM_INVERTERS + 1) if i != 5]

    not_scada = ~df["flag_elec_scada_dropout"]
    p_clean = pd.DataFrame(
        {c: df[c].where(df[f"flag_inv_{k:02d}_valid"] & not_scada) for k, c in enumerate(p_cols, 1)},
        index=df.index,
    )
    i_clean = pd.DataFrame(
        {c: df[c].where(df[f"flag_inv_{k:02d}_valid"] & not_scada) for k, c in enumerate(i_cols, 1)},
        index=df.index,
    )
    v_clean = pd.DataFrame(
        {c: df[c].where(df[f"flag_inv_{int(c[4:6]):02d}_valid"] & not_scada) for c in v_cols},
        index=df.index,
    )
    refs = pd.DataFrame(
        {
            "peer_p_kw": p_clean.median(axis=1),
            "peer_i_a": i_clean.median(axis=1),
            "peer_v_v": v_clean.median(axis=1),
            "n_inv_online": (p_clean > 0.5).sum(axis=1),
        },
        index=df.index,
    )
    return refs


def apply_persistence_filter(flag_arr: np.ndarray, active_arr: np.ndarray, min_count: int) -> np.ndarray:
    """Require >= min_count consecutive active intervals to confirm an alarm.

    Non-active intervals (night, clouds, midday clipping) pause rather than
    reset an ongoing run if the gap is <= 24 hours (96 intervals), while
    healthy active intervals immediately reset the run.
    """
    n = len(flag_arr)
    out = np.zeros(n, dtype=bool)
    run_indices: list[int] = []
    inactive_gap = 0

    for idx in range(n):
        if not active_arr[idx]:
            if run_indices:
                inactive_gap += 1
                if inactive_gap > 96:  # > 24 h without active evaluation resets
                    if len(run_indices) >= min_count:
                        out[run_indices] = True
                    run_indices = []
                    inactive_gap = 0
            continue

        # Active interval
        if flag_arr[idx]:
            run_indices.append(idx)
            inactive_gap = 0
        else:
            if len(run_indices) >= min_count:
                out[run_indices] = True
            run_indices = []
            inactive_gap = 0

    if len(run_indices) >= min_count:
        out[run_indices] = True
    return out


def detect_inverter_interval_flags(
    p_ac: np.ndarray,
    i_dc: np.ndarray,
    v_dc: np.ndarray | None,
    valid_inv: np.ndarray,
    is_daytime: np.ndarray,
    scada_dropout: np.ndarray,
    peer_p: np.ndarray,
    peer_i: np.ndarray,
    peer_v: np.ndarray,
    n_inv_online: np.ndarray,
) -> dict[str, np.ndarray]:
    """Run rule-based fault detection on a single inverter's 15-min arrays.

    Returns boolean arrays (after persistence filtering) for:
      - inverter_off
      - string_loss
      - partial_derating
      - any_fault (union of the 3 mutually exclusive classes)
    """
    base_ok = (
        is_daytime
        & (~scada_dropout)
        & valid_inv
        & np.isfinite(p_ac)
        & np.isfinite(peer_p)
        & (n_inv_online >= 12)
    )

    # 1. Inverter Off / Trip (evaluated even if peers are clipped — off is unmistakable!)
    active_off = base_ok & (peer_p >= PEER_MIN_ACTIVE_KW)
    raw_off = active_off & (p_ac <= INV_OFF_MAX_KW)
    flag_off = apply_persistence_filter(raw_off, active_off, MIN_OFF_INTERVALS)

    # 2. Partial fault evaluation: strictly unclipped peer window so 30 kW clipping never hides string loss
    active_partial = base_ok & (peer_p >= PEER_MIN_ACTIVE_KW) & (peer_p < PEER_CLIP_UPPER_KW) & (~flag_off) & (p_ac > INV_OFF_MAX_KW)
    rel_dev = np.full(len(p_ac), np.nan, dtype=float)
    np.divide(p_ac - peer_p, peer_p, out=rel_dev, where=np.isfinite(peer_p) & (peer_p > 0.1))
    i_ratio = np.full(len(p_ac), np.nan, dtype=float)
    np.divide(i_dc, peer_i, out=i_ratio, where=np.isfinite(peer_i) & (peer_i > 1.0))
    if v_dc is not None:
        v_ratio = np.full(len(p_ac), np.nan, dtype=float)
        np.divide(v_dc, peer_v, out=v_ratio, where=np.isfinite(peer_v) & (peer_v > 100.0))
        v_normal = np.isfinite(v_ratio) & (v_ratio >= VDC_NORM_LOW) & (v_ratio <= VDC_NORM_HIGH)
    else:
        v_ratio = np.full(len(p_ac), np.nan, dtype=float)
        # inv_05 lacks V_dc channel; classify current-matching drop as string_loss with lower voltage certainty
        v_normal = np.ones(len(p_ac), dtype=bool)

    raw_under = active_partial & (rel_dev < PEER_DROP_THRESH)
    flag_under = apply_persistence_filter(raw_under, active_partial, MIN_PARTIAL_INTERVALS)

    # Interval-level classification (also used by synthetic benchmark); event grouping classifies
    # each contiguous `flag_under` episode holistically using its event-median I_dc & V_dc ratios.
    is_string_sig = np.isfinite(i_ratio) & (i_ratio < IDC_DROP_RATIO) & v_normal
    flag_string = flag_under & is_string_sig
    flag_derate = flag_under & (~is_string_sig)

    return {
        "inverter_off": flag_off,
        "partial_under": flag_under,
        "string_loss": flag_string,
        "partial_derating": flag_derate,
        "any_fault": flag_off | flag_under,
        "rel_dev": rel_dev,
        "i_ratio": i_ratio,
        "v_ratio": v_ratio,
    }


def classify_severity(fault_type: str, active_hours: float, median_dev_pct: float) -> str:
    """Assign actionable O&M severity tier based on fault magnitude and persistence."""
    if fault_type == "inverter_off":
        return "Critical" if active_hours >= 16.0 else ("High" if active_hours >= 4.0 else "Moderate")
    if fault_type == "plant_wide_underperformance":
        return "Critical" if median_dev_pct <= -20.0 else "High"
    # string_loss / partial_derating
    if median_dev_pct <= -30.0 or (active_hours >= 100.0 and median_dev_pct <= -15.0):
        return "Critical"
    if active_hours >= 20.0 or median_dev_pct <= -20.0:
        return "High"
    return "Moderate"


def group_flags_to_events(
    df: pd.DataFrame,
    inv_id: str,
    fault_type: str,
    flag_mask: np.ndarray,
    rel_dev: np.ndarray,
    i_ratio: np.ndarray,
    v_ratio: np.ndarray,
    bridge_hours: float = MAX_EVENT_BRIDGE_HOURS,
    break_mask: np.ndarray | None = None,
) -> list[dict]:
    """Group flagged timestamps into discrete O&M fault events bridging night/short gaps.

    If `break_mask` is provided (e.g., inverter_off intervals while grouping partial
    faults), bridging is broken across any `break_mask` occurrence so event spans
    on the same inverter NEVER overlap!
    """
    idx_pos = np.where(flag_mask)[0]
    if len(idx_pos) == 0:
        return []

    ts_utc = df.index
    ts_loc = df["timestamp_local"]
    max_gap = pd.Timedelta(hours=bridge_hours)

    events = []
    grp_start = 0
    for k in range(1, len(idx_pos) + 1):
        if k == len(idx_pos):
            is_end = True
        else:
            gap_too_big = (ts_utc[idx_pos[k]] - ts_utc[idx_pos[k - 1]]) > max_gap
            has_break = bool(break_mask[idx_pos[k - 1] : idx_pos[k] + 1].any()) if break_mask is not None else False
            is_end = gap_too_big or has_break
        if is_end:
            seg = idx_pos[grp_start:k]
            st_i, en_i = seg[0], seg[-1]
            n_int = int(len(seg))
            active_hrs = round(n_int * 0.25, 2)
            wall_hrs = round((ts_utc[en_i] - ts_utc[st_i]).total_seconds() / 3600.0 + 0.25, 2)
            med_dev = float(np.nanmedian(rel_dev[seg]) * 100.0)
            min_dev = float(np.nanmin(rel_dev[seg]) * 100.0)
            med_i_rat = float(np.nanmedian(i_ratio[seg])) if np.isfinite(i_ratio[seg]).any() else np.nan
            med_v_rat = float(np.nanmedian(v_ratio[seg])) if np.isfinite(v_ratio[seg]).any() else np.nan

            # Classify partial underperformance holistically at the event level so brief
            # 1-interval cloud transients never split a sustained string_loss into micro-events!
            eff_type = fault_type
            if fault_type == "partial_under":
                v_ok = pd.isna(med_v_rat) or (VDC_NORM_LOW <= med_v_rat <= VDC_NORM_HIGH)
                if pd.notna(med_i_rat) and (med_i_rat < IDC_DROP_RATIO) and v_ok:
                    eff_type = "string_loss"
                else:
                    eff_type = "partial_derating"

            sev = classify_severity(eff_type, active_hrs, med_dev)
            if eff_type == "inverter_off":
                reason = f"P_ac <= 0.2 kW while peer >= 5 kW ({active_hrs:.1f} active h)"
            elif eff_type == "string_loss":
                est_strings_lost = max(1, int(round(abs(med_dev) / 16.67)))
                v_note = f"V_dc/peer={med_v_rat:.2f}" if pd.notna(med_v_rat) else "V_dc unavailable (inv_05)"
                reason = f"Peer dev {med_dev:.1f}%, I_dc/peer={med_i_rat:.2f}, {v_note} (~{est_strings_lost}/6 strings)"
            else:
                v_note = f"V_dc/peer={med_v_rat:.2f}" if pd.notna(med_v_rat) else "V_dc unavailable"
                reason = f"Peer dev {med_dev:.1f}%, I_dc/peer={med_i_rat:.2f}, {v_note} (non-string derating)"

            events.append(
                {
                    "inverter": inv_id,
                    "fault_type": eff_type,
                    "start_utc": str(ts_utc[st_i]),
                    "end_utc": str(ts_utc[en_i]),
                    "start_local": str(ts_loc.iloc[st_i]),
                    "end_local": str(ts_loc.iloc[en_i]),
                    "year": int(ts_loc.iloc[st_i].year),
                    "wall_duration_hours": wall_hrs,
                    "wall_duration_days": round(wall_hrs / 24.0, 2),
                    "active_fault_hours": active_hrs,
                    "n_intervals": n_int,
                    "median_dev_pct": round(med_dev, 1),
                    "min_dev_pct": round(min_dev, 1),
                    "midday_i_dc_ratio": round(med_i_rat, 3) if pd.notna(med_i_rat) else None,
                    "midday_v_dc_ratio": round(med_v_rat, 3) if pd.notna(med_v_rat) else None,
                    "severity": sev,
                    "trigger_reason": reason,
                }
            )
            grp_start = k
    return events


def detect_plant_wide_events(df: pd.DataFrame, refs: pd.DataFrame) -> list[dict]:
    """Detect multi-day plant-wide underperformance (soiling/smoke/curtailment) via midday pvlib residuals."""
    mid = (
        df["flag_poa_valid"]
        & df["flag_temp_valid"]
        & df["flag_wind_valid"]
        & (~df["flag_elec_scada_dropout"])
        & (df["timestamp_local"].dt.hour.between(11, 15))
        & (df["poa_irradiance_wm2"] >= 200.0)
        & (df["solar_elevation_deg"] > 15.0)
        & refs["peer_p_kw"].notna()
        & df["p_exp_inv_ac_kw"].notna()
        & (df["p_exp_inv_ac_kw"] > 5.0)
    )
    sub = pd.DataFrame(
        {
            "date": df.loc[mid, "timestamp_local"].dt.floor("D"),
            "peer_p": refs.loc[mid, "peer_p_kw"],
            "exp_p": df.loc[mid, "p_exp_inv_ac_kw"],
            "n_online": refs.loc[mid, "n_inv_online"],
            "meter_kw": df.loc[mid, "meter_ac_power_kw"],
        }
    )
    daily = sub.groupby("date").agg(
        n=("peer_p", "size"),
        peer_sum=("peer_p", "sum"),
        exp_sum=("exp_p", "sum"),
        n_online_min=("n_online", "min"),
        n_online_med=("n_online", "median"),
    )
    daily = daily[daily["n"] >= 6]  # >= 1.5 h of valid midday sun
    daily["rel_dev"] = (daily["peer_sum"] - daily["exp_sum"]) / daily["exp_sum"]
    daily["is_bad"] = daily["rel_dev"] < PLANT_MODEL_DROP_THRESH

    # Reindex to continuous calendar days and find runs of >= PLANT_MIN_CONSEC_DAYS (bridging <= 1 cloudy day)
    full_days = pd.date_range(daily.index.min(), daily.index.max(), freq="D")
    d_full = daily.reindex(full_days)
    bad_idx = np.where(d_full["is_bad"].eq(True).values)[0]
    if len(bad_idx) == 0:
        return []

    events = []
    grp_start = 0
    for k in range(1, len(bad_idx) + 1):
        is_end = (k == len(bad_idx)) or ((bad_idx[k] - bad_idx[k - 1]) > 2)
        if is_end:
            seg = bad_idx[grp_start:k]
            if len(seg) >= PLANT_MIN_CONSEC_DAYS:
                st = full_days[seg[0]]
                en = full_days[seg[-1]]
                wall_days = int((en - st).days + 1)
                med_dev = float(d_full.iloc[seg]["rel_dev"].median() * 100.0)
                min_dev = float(d_full.iloc[seg]["rel_dev"].min() * 100.0)
                min_on = float(d_full.iloc[seg]["n_online_min"].min())
                sev = classify_severity("plant_wide_underperformance", wall_days * 5.0, med_dev)
                cause_note = (
                    "site shutdown / multi-inverter outage"
                    if min_on < 12
                    else "soiling / smoke haze / site-wide derate"
                )
                events.append(
                    {
                        "inverter": "PLANT_FLEET",
                        "fault_type": "plant_wide_underperformance",
                        "start_utc": str(st),
                        "end_utc": str(en + pd.Timedelta(hours=23, minutes=45)),
                        "start_local": st.strftime("%Y-%m-%d 11:00:00"),
                        "end_local": en.strftime("%Y-%m-%d 15:45:00"),
                        "year": int(st.year),
                        "wall_duration_hours": round(wall_days * 24.0, 2),
                        "wall_duration_days": float(wall_days),
                        "active_fault_hours": round(float(d_full.iloc[seg]["n"].sum()) * 0.25, 2),
                        "n_intervals": int(d_full.iloc[seg]["n"].sum()),
                        "median_dev_pct": round(med_dev, 1),
                        "min_dev_pct": round(min_dev, 1),
                        "midday_i_dc_ratio": None,
                        "midday_v_dc_ratio": None,
                        "severity": sev,
                        "trigger_reason": f"Midday fleet median {med_dev:.1f}% vs pvlib model across {len(seg)} valid days ({cause_note}, min online={min_on:.0f}/24)",
                    }
                )
            grp_start = k
    return events


def run_rule_detector(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Run rule-based detector across all 24 inverters + plant-wide monitor (2018-2023)."""
    # Restrict evaluation to operational study window (2018-01-01 to 2023-11-07)
    work = df[df["timestamp_local"] >= pd.Timestamp("2018-01-01")].copy()
    refs = compute_peer_electrical_references(work)

    is_day = work["is_daytime"].values
    scada = work["flag_elec_scada_dropout"].values
    peer_p = refs["peer_p_kw"].values
    peer_i = refs["peer_i_a"].values
    peer_v = refs["peer_v_v"].values
    n_on = refs["n_inv_online"].values

    all_events: list[dict] = []
    for i in range(1, NUM_INVERTERS + 1):
        inv_id = f"inv_{i:02d}"
        p_ac = work[f"{inv_id}_ac_power_kw"].values
        i_dc = work[f"{inv_id}_dc_current_a"].values
        v_col = f"{inv_id}_dc_voltage_v"
        v_dc = work[v_col].values if v_col in work.columns else None
        valid_inv = work[f"flag_{inv_id}_valid"].values

        res = detect_inverter_interval_flags(
            p_ac=p_ac,
            i_dc=i_dc,
            v_dc=v_dc,
            valid_inv=valid_inv,
            is_daytime=is_day,
            scada_dropout=scada,
            peer_p=peer_p,
            peer_i=peer_i,
            peer_v=peer_v,
            n_inv_online=n_on,
        )
        # Break bridging across mutually exclusive fault states so event spans on one inverter NEVER overlap!
        all_events.extend(
            group_flags_to_events(
                work, inv_id, "inverter_off", res["inverter_off"], res["rel_dev"], res["i_ratio"], res["v_ratio"],
                break_mask=res["partial_under"],
            )
        )
        all_events.extend(
            group_flags_to_events(
                work, inv_id, "partial_under", res["partial_under"], res["rel_dev"], res["i_ratio"], res["v_ratio"],
                break_mask=res["inverter_off"],
            )
        )

    all_events.extend(detect_plant_wide_events(work, refs))

    events_df = pd.DataFrame(all_events).sort_values(["start_local", "inverter"]).reset_index(drop=True)
    events_df.insert(0, "event_id", [f"EVT-{k:04d}" for k in range(1, len(events_df) + 1)])

    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    events_df.to_csv(TABLE_DIR / "b4_2_detected_events.csv", index=False)

    fig_path = plot_b4_2_events_timeline(events_df)

    # Sample manual-review events (top longest/highest-impact of each fault type)
    sample_review = []
    for ftype in ("inverter_off", "string_loss", "partial_derating", "plant_wide_underperformance"):
        sub = events_df[events_df["fault_type"] == ftype].sort_values("active_fault_hours", ascending=False).head(3)
        sample_review.extend(
            sub[
                ["event_id", "inverter", "fault_type", "start_local", "end_local", "wall_duration_days", "active_fault_hours", "median_dev_pct", "severity", "trigger_reason"]
            ].to_dict(orient="records")
        )

    summary = {
        "study_period": "2018-01-01 to 2023-11-07",
        "total_events": int(len(events_df)),
        "events_by_type": events_df["fault_type"].value_counts().to_dict(),
        "active_fault_hours_by_type": events_df.groupby("fault_type")["active_fault_hours"].sum().round(1).to_dict(),
        "events_by_severity": events_df["severity"].value_counts().to_dict(),
        "events_by_year": events_df.groupby("year").size().to_dict(),
        "top_5_inverters_by_active_fault_hours": (
            events_df[events_df["inverter"] != "PLANT_FLEET"]
            .groupby("inverter")["active_fault_hours"]
            .sum()
            .sort_values(ascending=False)
            .head(5)
            .round(1)
            .to_dict()
        ),
        "manual_review_sample": sample_review,
        "figure": str(fig_path.relative_to(PROJECT_ROOT)),
    }
    with open(TABLE_DIR / "b4_2_events_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return events_df, summary


def plot_b4_2_events_timeline(events_df: pd.DataFrame) -> Path:
    """Plot Gantt-style timeline of detected inverter faults & event summary bars."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 7.2), gridspec_kw={"width_ratios": [2.2, 1.0]})

    color_map = {
        "inverter_off": "#dc2626",
        "string_loss": "#f59e0b",
        "partial_derating": "#7c3aed",
        "plant_wide_underperformance": "#0284c7",
    }
    label_map = {
        "inverter_off": "Inverter Off / Trip",
        "string_loss": "String Loss (I_dc drop, V_dc normal)",
        "partial_derating": "Partial Derating / Voltage Abnormal",
        "plant_wide_underperformance": "Plant-Wide Underperformance",
    }

    y_labels = [f"inv_{i:02d}" for i in range(1, NUM_INVERTERS + 1)] + ["PLANT_FLEET"]
    y_pos = {lbl: idx for idx, lbl in enumerate(y_labels)}

    plotted_types = set()
    for _, row in events_df.iterrows():
        y = y_pos[row["inverter"]]
        st = mdates.date2num(pd.Timestamp(row["start_local"]))
        en = mdates.date2num(pd.Timestamp(row["end_local"]))
        dur = max(en - st, 2.5)  # minimum visible width on 6-year axis
        ft = row["fault_type"]
        lbl = label_map[ft] if ft not in plotted_types else None
        plotted_types.add(ft)
        ax1.barh(y, dur, left=st, height=0.68, color=color_map[ft], alpha=0.85, label=lbl)

    ax1.xaxis_date()
    ax1.xaxis.set_major_locator(mdates.YearLocator())
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax1.set_yticks(range(len(y_labels)))
    ax1.set_yticklabels(y_labels, fontsize=8.3)
    ax1.invert_yaxis()
    ax1.axhline(NUM_INVERTERS - 0.5, color="#111827", lw=1.0, ls="--")
    ax1.set_xlabel("Date")
    ax1.set_title("Detected Fault Events Timeline (Rule-Based Detector, 2018–2023)")
    ax1.legend(loc="lower left", fontsize=8.2, frameon=True)
    ax1.grid(axis="x", alpha=0.3)

    # Right panel: Total active fault hours by fault type & year
    inv_ev = events_df[events_df["inverter"] != "PLANT_FLEET"]
    piv = inv_ev.pivot_table(index="year", columns="fault_type", values="active_fault_hours", aggfunc="sum", fill_value=0.0)
    years = sorted(piv.index.tolist())
    bottom = np.zeros(len(years))
    for ft in ("inverter_off", "string_loss", "partial_derating"):
        vals = piv[ft].values if ft in piv.columns else np.zeros(len(years))
        ax2.bar(years, vals, bottom=bottom, color=color_map[ft], alpha=0.88, label=label_map[ft])
        bottom += vals
    ax2.set_xlabel("Year")
    ax2.set_ylabel("Cumulative Active Inverter-Fault Hours")
    ax2.set_title("Active Inverter-Fault Hours by Year & Class")
    ax2.legend(loc="upper right", fontsize=8.0, frameon=True)
    ax2.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    out_fig = FIG_DIR / "b4_2_detected_faults_timeline.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def main() -> None:
    df = pd.read_parquet(PROCESSED_DIR / "plant_15min_modeled.parquet")
    _, summary = run_rule_detector(df)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
