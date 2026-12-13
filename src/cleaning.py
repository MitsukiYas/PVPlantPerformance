"""Phase B1.3: Non-destructive data quality flagging, meter reconciliation,
clipping detection, multi-year irradiance sensor stability audit, and
monthly completeness summary.

Reads:  data/processed/plant_15min_si.parquet
Writes: data/processed/plant_15min_clean.parquet
        results/tables/b1_3_monthly_data_quality.csv
        results/tables/b1_3_sensor_stability_annual.csv
        results/tables/b1_3_quality_summary.json
        results/figures/b1_3_data_quality_summary.png
        results/figures/b1_3_meter_and_sensor_checks.png
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

try:
    from src.units_time import NUM_INVERTERS, PLANT_DC_KW, SITE_TZ
except ImportError:
    from units_time import NUM_INVERTERS, PLANT_DC_KW, SITE_TZ

warnings.filterwarnings("ignore", category=DeprecationWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "results" / "figures"
TABLE_DIR = PROJECT_ROOT / "results" / "tables"

# Physical thresholds (documented in docs/data_quality.md and docs/decision_log.md)
POA_MIN_WM2 = 0.0
POA_MAX_WM2 = 1500.0
POA_NIGHT_MAX_WM2 = 20.0
TEMP_MIN_C = -15.0
TEMP_MAX_C = 55.0
WIND_MIN_MS = 0.0
WIND_MAX_MS = 40.0
WIND_FLOOR_MS = 0.46  # Raw anemometer floors at 1.0 mph = 0.44704 m/s
METER_MIN_KW = -5.0
METER_MAX_KW = 750.0  # 24 * 30 kW max AC = 720 kW (+ margin)
INV_PAC_MIN_KW = -0.5
INV_PAC_MAX_KW = 31.0  # ABB TRIO-27.6-TL-OUTD-S1B clips at 30.0 kW
INV_CLIP_THRESHOLD_KW = 29.5
INV_VDC_MIN_V = 0.0
INV_VDC_MAX_V = 1000.0
INV_IDC_MIN_A = 0.0
INV_IDC_MAX_A = 70.0


def detect_stale_runs(
    series: pd.Series,
    active_mask: pd.Series,
    min_run: int = 6,
    decimals: int = 2,
) -> pd.Series:
    """Flag runs of >= min_run consecutive identical values within active_mask."""
    rounded = series.round(decimals)
    # Break runs whenever value changes, value is NaN, or outside active_mask
    valid = active_mask & rounded.notna()
    change = (rounded != rounded.shift(1)) | (~valid) | (~valid.shift(1, fill_value=False))
    run_id = change.cumsum()
    run_len = valid.groupby(run_id).transform("sum")
    return (valid & (run_len >= min_run)).astype(bool)


def apply_quality_flags(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Attach non-destructive boolean quality flags to the aligned 15-min SI DataFrame."""
    out = df.copy()
    new_cols: dict[str, pd.Series] = {}

    # 1. Day / night separation
    is_daytime = out["solar_elevation_deg"] > 0.0
    is_night = out["solar_elevation_deg"] < -2.0
    new_cols["is_daytime"] = is_daytime

    # 2. Meteorological & irradiance flags
    flag_poa_missing = out["poa_irradiance_wm2"].isna()
    flag_poa_range = (
        (out["poa_irradiance_wm2"] < POA_MIN_WM2)
        | (out["poa_irradiance_wm2"] > POA_MAX_WM2)
        | (is_night & (out["poa_irradiance_wm2"] > POA_NIGHT_MAX_WM2))
    ).fillna(False)
    flag_poa_stale = detect_stale_runs(
        out["poa_irradiance_wm2"],
        active_mask=(out["solar_elevation_deg"] > 5.0) & (out["poa_irradiance_wm2"] > 5.0),
        min_run=6,
        decimals=1,
    )
    # Early-morning POA sensor shading (observed ~06:00-07:30 when array generates but POA stays diffuse-only)
    flag_poa_morning_shade = (
        (out["solar_elevation_deg"] > 0.0)
        & (out["solar_elevation_deg"] < 25.0)
        & (out["solar_azimuth_deg"] < 120.0)
        & (out["poa_clearsky_wm2"] > 60.0)
        & (out["poa_irradiance_wm2"] < 0.55 * out["poa_clearsky_wm2"])
        & (out["inv_sum_ac_power_kw"] > 0.04 * PLANT_DC_KW)
        & ((out["inv_sum_ac_power_kw"] / PLANT_DC_KW) > 1.35 * (out["poa_irradiance_wm2"] / 1000.0))
    ).fillna(False)

    flag_poa_valid = ~(flag_poa_missing | flag_poa_range | flag_poa_stale)

    flag_temp_missing = out["ambient_temp_c"].isna()
    flag_temp_range = (
        (out["ambient_temp_c"] < TEMP_MIN_C) | (out["ambient_temp_c"] > TEMP_MAX_C)
    ).fillna(False)
    flag_temp_stale = detect_stale_runs(
        out["ambient_temp_c"],
        active_mask=pd.Series(True, index=out.index),
        min_run=16,  # 4 hours of identical temperature
        decimals=2,
    )
    flag_temp_valid = ~(flag_temp_missing | flag_temp_range | flag_temp_stale)

    flag_wind_missing = out["wind_speed_ms"].isna()
    flag_wind_range = (
        (out["wind_speed_ms"] < WIND_MIN_MS) | (out["wind_speed_ms"] > WIND_MAX_MS)
    ).fillna(False)
    flag_wind_at_floor = (out["wind_speed_ms"] <= WIND_FLOOR_MS).fillna(False)
    flag_wind_stale = detect_stale_runs(
        out["wind_speed_ms"],
        active_mask=~flag_wind_at_floor,
        min_run=16,
        decimals=2,
    )
    flag_wind_valid = ~(flag_wind_missing | flag_wind_range | flag_wind_stale)

    # 3. Revenue meter flags
    flag_meter_missing = out["meter_ac_power_kw"].isna()
    flag_meter_range = (
        (out["meter_ac_power_kw"] < METER_MIN_KW) | (out["meter_ac_power_kw"] > METER_MAX_KW)
    ).fillna(False)
    flag_meter_stale = detect_stale_runs(
        out["meter_ac_power_kw"],
        active_mask=(out["solar_elevation_deg"] > 5.0)
        & (out["meter_ac_power_kw"] > 5.0)
        & (out["meter_ac_power_kw"] < 700.0),
        min_run=6,
        decimals=2,
    )
    flag_meter_valid = ~(flag_meter_missing | flag_meter_range | flag_meter_stale)

    # 4. Per-inverter flags (preserving real faults / zero output separately from data errors!)
    inv_clipped_count = pd.Series(0, index=out.index, dtype="int16")
    inv_valid_count = pd.Series(0, index=out.index, dtype="int16")
    inv_zero_day_count = pd.Series(0, index=out.index, dtype="int16")

    inv_p_cols = []
    for i in range(1, NUM_INVERTERS + 1):
        p_col = f"inv_{i:02d}_ac_power_kw"
        v_col = f"inv_{i:02d}_dc_voltage_v"
        c_col = f"inv_{i:02d}_dc_current_a"
        inv_p_cols.append(p_col)

        p = out[p_col]
        f_miss = p.isna()
        f_rng = ((p < INV_PAC_MIN_KW) | (p > INV_PAC_MAX_KW)).fillna(False)
        if v_col in out.columns:
            v = out[v_col]
            f_v_rng = ((v < INV_VDC_MIN_V) | (v > INV_VDC_MAX_V)).fillna(False)
        else:
            f_v_rng = pd.Series(False, index=out.index)
        c = out[c_col]
        f_c_rng = ((c < INV_IDC_MIN_A) | (c > INV_IDC_MAX_A)).fillna(False)
        f_any_rng = f_rng | f_v_rng | f_c_rng

        f_clip = (p >= INV_CLIP_THRESHOLD_KW) & (~f_rng)
        f_stale = detect_stale_runs(
            p,
            active_mask=(out["solar_elevation_deg"] > 5.0) & (p > 0.5) & (~f_clip),
            min_run=6,
            decimals=3,
        )
        # Note: daytime zero output is NOT marked invalid because it may be a real inverter trip!
        f_zero_day = (
            (out["solar_elevation_deg"] > 10.0)
            & flag_poa_valid
            & (out["poa_irradiance_wm2"] > 100.0)
            & (p <= 0.05)
            & (~f_miss)
        ).fillna(False)

        f_valid = ~(f_miss | f_rng | f_stale)

        new_cols[f"flag_inv_{i:02d}_ac_range"] = f_rng
        new_cols[f"flag_inv_{i:02d}_dc_range"] = f_v_rng | f_c_rng
        new_cols[f"flag_inv_{i:02d}_range"] = f_any_rng
        new_cols[f"flag_inv_{i:02d}_clipped"] = f_clip
        new_cols[f"flag_inv_{i:02d}_stale"] = f_stale
        new_cols[f"flag_inv_{i:02d}_zero_day"] = f_zero_day
        new_cols[f"flag_inv_{i:02d}_valid"] = f_valid

        inv_clipped_count += f_clip.astype("int16")
        inv_valid_count += f_valid.astype("int16")
        inv_zero_day_count += f_zero_day.astype("int16")

    # Recompute clean inverter sum (excluding out-of-range spikes like inv_07 = 105 kW)
    clean_inv_p = pd.DataFrame(
        {
            f"inv_{i:02d}": out[f"inv_{i:02d}_ac_power_kw"].where(new_cols[f"flag_inv_{i:02d}_valid"])
            for i in range(1, NUM_INVERTERS + 1)
        },
        index=out.index,
    )
    inv_sum_clean_kw = clean_inv_p.sum(axis=1, min_count=NUM_INVERTERS)

    # 5. Meter vs. sum-of-inverters reconciliation
    meter_clean = out["meter_ac_power_kw"].where(flag_meter_valid)
    meter_minus_inv_kw = meter_clean - inv_sum_clean_kw
    meter_to_inv_ratio = (meter_clean / inv_sum_clean_kw).where(
        (inv_sum_clean_kw > 50.0) & (meter_clean > 50.0)
    )

    # Distinguish SCADA electrical dropouts from real outages:
    #  - Full SCADA dropout: all 24 inverters <= 1 kW while net revenue meter exports > 5 kW
    #  - Partial SCADA dropout: >= 2 inverters report 0 kW during sunny daytime while the net
    #    revenue meter exceeds the sum of all 24 inverters by > 60 kW (physically impossible
    #    on a net-export meter unless zero-reporting inverters dropped SCADA comms!)
    flag_full_scada_dropout = (
        is_daytime
        & (inv_sum_clean_kw <= 1.0)
        & (meter_clean > 5.0)
    ).fillna(False)

    flag_partial_scada_dropout = (
        is_daytime
        & flag_meter_valid
        & (~flag_full_scada_dropout)
        & (inv_zero_day_count >= 2)
        & (meter_clean > inv_sum_clean_kw + 60.0)
    ).fillna(False)

    flag_elec_scada_dropout = flag_full_scada_dropout | flag_partial_scada_dropout

    flag_plant_real_outage = (
        (out["solar_elevation_deg"] > 10.0)
        & flag_poa_valid
        & (out["poa_irradiance_wm2"] > 100.0)
        & (inv_sum_clean_kw <= 1.0)
        & (meter_clean <= 5.0)
    ).fillna(False)

    flag_meter_inv_mismatch = (
        (out["solar_elevation_deg"] > 5.0)
        & flag_meter_valid
        & (inv_valid_count == NUM_INVERTERS)
        & ((inv_sum_clean_kw > 50.0) | (meter_clean > 50.0))
        & (
            (meter_clean - 0.98 * inv_sum_clean_kw).abs()
            > np.maximum(40.0, 0.12 * np.maximum(meter_clean.fillna(0), inv_sum_clean_kw.fillna(0)))
        )
    ).fillna(False)

    # Active sun mask for performance modeling / fault analysis
    is_active_sun = (
        (out["solar_elevation_deg"] > 5.0)
        & flag_poa_valid
        & (out["poa_irradiance_wm2"] >= 50.0)
    )

    # Combine all new flag columns in one concat to avoid DataFrame fragmentation
    new_cols.update(
        {
            "is_active_sun": is_active_sun,
            "flag_poa_missing": flag_poa_missing,
            "flag_poa_range": flag_poa_range,
            "flag_poa_stale": flag_poa_stale,
            "flag_poa_morning_shade": flag_poa_morning_shade,
            "flag_poa_valid": flag_poa_valid,
            "flag_temp_missing": flag_temp_missing,
            "flag_temp_range": flag_temp_range,
            "flag_temp_stale": flag_temp_stale,
            "flag_temp_valid": flag_temp_valid,
            "flag_wind_missing": flag_wind_missing,
            "flag_wind_range": flag_wind_range,
            "flag_wind_stale": flag_wind_stale,
            "flag_wind_at_floor": flag_wind_at_floor,
            "flag_wind_valid": flag_wind_valid,
            "flag_meter_missing": flag_meter_missing,
            "flag_meter_range": flag_meter_range,
            "flag_meter_stale": flag_meter_stale,
            "flag_meter_valid": flag_meter_valid,
            "n_inv_valid": inv_valid_count,
            "n_inv_clipped": inv_clipped_count,
            "n_inv_zero_day": inv_zero_day_count,
            "inv_sum_clean_ac_power_kw": inv_sum_clean_kw,
            "meter_minus_inv_kw": meter_minus_inv_kw,
            "meter_to_inv_ratio": meter_to_inv_ratio,
            "flag_full_scada_dropout": flag_full_scada_dropout,
            "flag_partial_scada_dropout": flag_partial_scada_dropout,
            "flag_elec_scada_dropout": flag_elec_scada_dropout,
            "flag_plant_real_outage": flag_plant_real_outage,
            "flag_meter_inv_mismatch": flag_meter_inv_mismatch,
        }
    )
    out = pd.concat([out, pd.DataFrame(new_cols, index=out.index)], axis=1)

    # Build summary statistics
    day_mask = out["is_daytime"]
    n_total = len(out)
    n_day = int(day_mask.sum())

    summary = {
        "n_total_15m": n_total,
        "n_daytime_15m": n_day,
        "n_active_sun_15m": int(out["is_active_sun"].sum()),
        "duplicates_in_raw_files": 0,
        "missing_column_vs_metadata": ["inv_05_dc_voltage_v"],
        "overall_valid_pct_all_hours": {
            "poa_irradiance": round(100.0 * out["flag_poa_valid"].mean(), 2),
            "ambient_temp": round(100.0 * out["flag_temp_valid"].mean(), 2),
            "wind_speed": round(100.0 * out["flag_wind_valid"].mean(), 2),
            "revenue_meter": round(100.0 * out["flag_meter_valid"].mean(), 2),
            "all_24_inverters": round(100.0 * (out["n_inv_valid"] == NUM_INVERTERS).mean(), 2),
        },
        "overall_valid_pct_daytime": {
            "poa_irradiance": round(100.0 * out.loc[day_mask, "flag_poa_valid"].mean(), 2),
            "ambient_temp": round(100.0 * out.loc[day_mask, "flag_temp_valid"].mean(), 2),
            "wind_speed": round(100.0 * out.loc[day_mask, "flag_wind_valid"].mean(), 2),
            "revenue_meter": round(100.0 * out.loc[day_mask, "flag_meter_valid"].mean(), 2),
            "all_24_inverters": round(100.0 * (out.loc[day_mask, "n_inv_valid"] == NUM_INVERTERS).mean(), 2),
        },
        "flag_counts_15m": {
            "poa_missing": int(out["flag_poa_missing"].sum()),
            "poa_range": int(out["flag_poa_range"].sum()),
            "poa_stale": int(out["flag_poa_stale"].sum()),
            "poa_morning_shade": int(out["flag_poa_morning_shade"].sum()),
            "temp_missing": int(out["flag_temp_missing"].sum()),
            "temp_range": int(out["flag_temp_range"].sum()),
            "temp_stale": int(out["flag_temp_stale"].sum()),
            "wind_missing": int(out["flag_wind_missing"].sum()),
            "wind_at_floor_1mph": int(out["flag_wind_at_floor"].sum()),
            "wind_stale_nonfloor": int(out["flag_wind_stale"].sum()),
            "meter_missing": int(out["flag_meter_missing"].sum()),
            "meter_range": int(out["flag_meter_range"].sum()),
            "meter_stale": int(out["flag_meter_stale"].sum()),
            "intervals_any_inv_clipped": int((out["n_inv_clipped"] > 0).sum()),
            "intervals_all_24_inv_clipped": int((out["n_inv_clipped"] == NUM_INVERTERS).sum()),
            "elec_scada_dropout_full": int(out["flag_full_scada_dropout"].sum()),
            "elec_scada_dropout_partial": int(out["flag_partial_scada_dropout"].sum()),
            "elec_scada_dropout_while_meter_active": int(out["flag_elec_scada_dropout"].sum()),
            "plant_real_outage_both_zero": int(out["flag_plant_real_outage"].sum()),
            "meter_inv_mismatch": int(out["flag_meter_inv_mismatch"].sum()),
        },
        "meter_vs_inv_sum": {
            "median_ratio": round(float(out["meter_to_inv_ratio"].median()), 4),
            "p10_ratio": round(float(out["meter_to_inv_ratio"].quantile(0.10)), 4),
            "p90_ratio": round(float(out["meter_to_inv_ratio"].quantile(0.90)), 4),
            "median_diff_kw": round(float(out.loc[out["meter_to_inv_ratio"].notna(), "meter_minus_inv_kw"].median()), 2),
        },
    }
    return out, summary


def build_monthly_quality_table(df: pd.DataFrame) -> pd.DataFrame:
    """Summarize percentage of valid daytime data by signal and calendar month."""
    local_ym = df["timestamp_local"].dt.to_period("M").astype(str)
    day = df["is_daytime"]
    sub = df.loc[day].copy()
    sub["year_month"] = local_ym.loc[day]

    inv_valid_cols = [f"flag_inv_{i:02d}_valid" for i in range(1, NUM_INVERTERS + 1)]
    sub["mean_inv_valid"] = sub[inv_valid_cols].mean(axis=1)

    grp = sub.groupby("year_month").agg(
        daytime_intervals=("is_daytime", "size"),
        poa_valid_pct=("flag_poa_valid", lambda s: round(100.0 * s.mean(), 1)),
        temp_valid_pct=("flag_temp_valid", lambda s: round(100.0 * s.mean(), 1)),
        wind_valid_pct=("flag_wind_valid", lambda s: round(100.0 * s.mean(), 1)),
        meter_valid_pct=("flag_meter_valid", lambda s: round(100.0 * s.mean(), 1)),
        inv_mean_valid_pct=("mean_inv_valid", lambda s: round(100.0 * s.mean(), 1)),
        all_24_inv_valid_pct=("n_inv_valid", lambda s: round(100.0 * (s == NUM_INVERTERS).mean(), 1)),
        any_clipped_pct=("n_inv_clipped", lambda s: round(100.0 * (s > 0).mean(), 1)),
        scada_dropout_intervals=("flag_elec_scada_dropout", "sum"),
        plant_zero_intervals=("flag_plant_real_outage", "sum"),
        meter_mismatch_pct=("flag_meter_inv_mismatch", lambda s: round(100.0 * s.mean(), 1)),
    )
    return grp.reset_index()


def build_sensor_stability_table(df: pd.DataFrame) -> pd.DataFrame:
    """Audit POA irradiance sensor stability across 2018-2023 using clear-sky midday ratios."""
    sub = df[
        df["flag_poa_valid"]
        & (df["solar_elevation_deg"] > 20.0)
        & (df["poa_clearsky_wm2"] > 350.0)
        & (df["poa_irradiance_wm2"] > 200.0)
    ].copy()
    sub["year"] = sub["timestamp_local"].dt.year
    sub["month"] = sub["timestamp_local"].dt.month
    sub["season"] = sub["month"].map(
        {
            12: "Winter", 1: "Winter", 2: "Winter",
            3: "Spring", 4: "Spring", 5: "Spring",
            6: "Summer", 7: "Summer", 8: "Summer",
            9: "Autumn", 10: "Autumn", 11: "Autumn",
        }
    )
    sub["poa_cs_ratio"] = sub["poa_irradiance_wm2"] / sub["poa_clearsky_wm2"]
    # Also compute instantaneous PR on healthy non-clipped periods (meter valid & active)
    healthy = sub["flag_meter_valid"] & (sub["meter_ac_power_kw"] > 100.0) & (sub["n_inv_clipped"] == 0)
    sub["inst_pr_meter"] = np.where(
        healthy,
        sub["meter_ac_power_kw"] / (PLANT_DC_KW * sub["poa_irradiance_wm2"] / 1000.0),
        np.nan,
    )

    tab = (
        sub.groupby(["year", "season"])
        .agg(
            n_intervals=("poa_cs_ratio", "size"),
            poa_cs_p95=("poa_cs_ratio", lambda s: round(float(s.quantile(0.95)), 3)),
            poa_cs_p90=("poa_cs_ratio", lambda s: round(float(s.quantile(0.90)), 3)),
            unclipped_meter_pr_med=("inst_pr_meter", lambda s: round(float(s.median()), 3) if s.notna().sum() > 30 else np.nan),
        )
        .reset_index()
    )
    return tab


def plot_b1_3_figures(df: pd.DataFrame, monthly_df: pd.DataFrame) -> tuple[Path, Path]:
    """Generate B1.3 data quality summary and meter/sensor audit plots."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    # Figure 1: Monthly valid data completeness heatmap + clipping/outage bar chart
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 7.5), gridspec_kw={"height_ratios": [1.3, 1.0]})

    cols = ["poa_valid_pct", "temp_valid_pct", "wind_valid_pct", "meter_valid_pct", "all_24_inv_valid_pct"]
    labels = ["POA Irradiance", "Ambient Temp", "Wind Speed", "Revenue Meter", "All 24 Inverters"]
    mat = monthly_df[cols].T.values

    im = ax1.imshow(mat, aspect="auto", cmap="RdYlGn", vmin=50, vmax=100)
    ax1.set_yticks(range(len(labels)))
    ax1.set_yticklabels(labels)
    xticks = list(range(0, len(monthly_df), 3))
    ax1.set_xticks(xticks)
    ax1.set_xticklabels([monthly_df["year_month"].iloc[i] for i in xticks], rotation=45, ha="right", fontsize=8.5)
    ax1.set_title("Monthly Daytime Valid Data Completeness (%) — PVDAQ System 2107 (2017-11 to 2023-11)")
    cbar = fig.colorbar(im, ax=ax1, pad=0.01)
    cbar.set_label("Valid Daytime Data (%)")

    x = np.arange(len(monthly_df))
    ax2.bar(x, monthly_df["any_clipped_pct"], color="#f59e0b", alpha=0.85, label="Intervals with >=1 Inverter Clipped (%)")
    ax2_r = ax2.twinx()
    ax2_r.plot(x, monthly_df["scada_dropout_intervals"] / 4.0, color="#dc2626", lw=1.6, marker="o", ms=3, label="Elec SCADA Dropout (hrs, meter active)")
    ax2_r.plot(x, monthly_df["plant_zero_intervals"] / 4.0, color="#1f2937", lw=1.4, ls="--", label="Plant-Wide Zero (hrs, both zero)")
    ax2.set_ylabel("Daytime Intervals Clipped (%)")
    ax2_r.set_ylabel("Outage / Dropout Hours per Month")
    ax2.set_xticks(xticks)
    ax2.set_xticklabels([monthly_df["year_month"].iloc[i] for i in xticks], rotation=45, ha="right", fontsize=8.5)
    ax2.set_xlabel("Month")
    ax2.grid(alpha=0.25)
    l1, lb1 = ax2.get_legend_handles_labels()
    l2, lb2 = ax2_r.get_legend_handles_labels()
    ax2.legend(l1 + l2, lb1 + lb2, loc="upper left", fontsize=8.5, frameon=True)

    plt.tight_layout()
    fig1_path = FIG_DIR / "b1_3_data_quality_summary.png"
    fig.savefig(fig1_path, dpi=150)
    plt.close(fig)

    # Figure 2: Meter vs Sum of Inverters scatter + Multi-year POA sensor clear-sky stability
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.2))

    # Left: Meter vs Sum of Inverters
    valid_both = df["flag_meter_valid"] & (df["n_inv_valid"] == NUM_INVERTERS) & df["is_daytime"]
    sample = df.loc[valid_both, ["inv_sum_clean_ac_power_kw", "meter_ac_power_kw", "flag_meter_inv_mismatch"]].dropna()
    normal = sample[~sample["flag_meter_inv_mismatch"]]
    mismatch = sample[sample["flag_meter_inv_mismatch"]]

    ax1.scatter(normal["inv_sum_clean_ac_power_kw"], normal["meter_ac_power_kw"], s=2, alpha=0.12, color="#2563eb", label=f"Consistent (n={len(normal):,})")
    ax1.scatter(mismatch["inv_sum_clean_ac_power_kw"], mismatch["meter_ac_power_kw"], s=6, alpha=0.45, color="#dc2626", label=f"Flagged mismatch (n={len(mismatch):,})")
    lims = [0, 740]
    ax1.plot(lims, lims, "k--", lw=1.0, label="1:1 line")
    ax1.plot(lims, [0.98 * v for v in lims], color="#059669", lw=1.2, ls=":", label="0.98× (2% AC/xfmr loss)")
    ax1.set_xlim(lims)
    ax1.set_ylim(lims)
    ax1.set_xlabel("Sum of 24 Inverters Clean AC Power (kW)")
    ax1.set_ylabel("Revenue Meter AC Power (kW)")
    ax1.set_title("Revenue Meter vs. Sum of 24 Inverters (15-min Daytime)")
    ax1.legend(loc="upper left", fontsize=8.5, frameon=True)
    ax1.grid(alpha=0.3)

    # Right: Monthly p95(POA_meas / POA_clearsky) across 2018-2023 to detect sensor drift/swaps
    cs_sub = df[
        df["flag_poa_valid"]
        & (df["solar_elevation_deg"] > 20.0)
        & (df["poa_clearsky_wm2"] > 350.0)
        & (df["poa_irradiance_wm2"] > 200.0)
    ].copy()
    cs_sub["ym"] = cs_sub["timestamp_local"].dt.to_period("M").dt.to_timestamp()
    cs_sub["ratio"] = cs_sub["poa_irradiance_wm2"] / cs_sub["poa_clearsky_wm2"]
    monthly_cs = cs_sub.groupby("ym")["ratio"].agg(p95=lambda s: s.quantile(0.95), p90=lambda s: s.quantile(0.90))
    # Year-over-year summer (Jun-Aug) reference line
    summer_cs = cs_sub[cs_sub["timestamp_local"].dt.month.isin([6, 7, 8])].groupby(cs_sub["timestamp_local"].dt.year)["ratio"].quantile(0.95)

    ax2.plot(monthly_cs.index, monthly_cs["p95"], color="#d97706", lw=1.6, marker="o", ms=3.5, label="Monthly p95 (POA_meas / POA_cs)")
    ax2.axhline(1.0, color="#6b7280", ls="--", lw=1.0)
    for yr, val in summer_cs.items():
        ax2.annotate(f"{yr} Sum\n{val:.2f}", xy=(pd.Timestamp(f"{yr}-07-15"), val), xytext=(0, -24),
                     textcoords="offset points", ha="center", fontsize=7.5, color="#92400e",
                     arrowprops=dict(arrowstyle="-", color="#92400e", lw=0.7))
    ax2.set_ylim(0.85, 1.42)
    ax2.set_ylabel("Midday Clear-Sky Ratio (POA_meas / POA_cs)")
    ax2.set_xlabel("Year")
    ax2.set_title("Multi-Year POA Sensor Stability Check (2018–2023)")
    ax2.legend(loc="upper right", fontsize=8.5, frameon=True)
    ax2.grid(alpha=0.3)

    plt.tight_layout()
    fig2_path = FIG_DIR / "b1_3_meter_and_sensor_checks.png"
    fig.savefig(fig2_path, dpi=150)
    plt.close(fig)
    return fig1_path, fig2_path


def main() -> None:
    in_path = PROCESSED_DIR / "plant_15min_si.parquet"
    df = pd.read_parquet(in_path)

    clean_df, summary = apply_quality_flags(df)
    monthly_df = build_monthly_quality_table(clean_df)
    stability_df = build_sensor_stability_table(clean_df)

    out_path = PROCESSED_DIR / "plant_15min_clean.parquet"
    clean_df.to_parquet(out_path, compression="zstd")

    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    monthly_df.to_csv(TABLE_DIR / "b1_3_monthly_data_quality.csv", index=False)
    stability_df.to_csv(TABLE_DIR / "b1_3_sensor_stability_annual.csv", index=False)

    fig1, fig2 = plot_b1_3_figures(clean_df, monthly_df)
    summary["output_parquet"] = str(out_path.relative_to(PROJECT_ROOT))
    summary["output_size_mb"] = round(out_path.stat().st_size / 1e6, 2)
    summary["figures"] = [str(fig1.relative_to(PROJECT_ROOT)), str(fig2.relative_to(PROJECT_ROOT))]

    with open(TABLE_DIR / "b1_3_quality_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(json.dumps(summary, indent=2))
    print("\n--- Sensor Stability (Summer p95 & Unclipped Meter PR) ---")
    print(stability_df[stability_df["season"].isin(["Summer", "Winter"])].to_string(index=False))


if __name__ == "__main__":
    main()
