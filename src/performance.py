"""Phase B2: IEC 61724-1 Performance Ratio, Temperature Correction, and Monthly Evolution.

Reads:  data/processed/plant_15min_clean.parquet
Writes: results/tables/b2_1_plant_monthly_pr.csv
        results/tables/b2_1_plant_annual_pr.csv
        results/tables/b2_3_inverter_monthly_pr.csv
        results/tables/b2_3_inverter_ranking.csv
        results/tables/b2_summary.json
        results/figures/b2_2_pr_temperature_correction.png
        results/figures/b2_3_monthly_yoy_and_ranking.png
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pvlib

try:
    from src.units_time import INVERTER_DC_KW, NUM_INVERTERS, PLANT_DC_KW
except ImportError:
    from units_time import INVERTER_DC_KW, NUM_INVERTERS, PLANT_DC_KW

warnings.filterwarnings("ignore", category=DeprecationWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "results" / "figures"
TABLE_DIR = PROJECT_ROOT / "results" / "tables"

# Physical constants & IEC 61724-1 parameters
G_STC_WM2 = 1000.0
T_STC_C = 25.0
DT_HOURS = 0.25  # 15-minute intervals
GAMMA_DATASHEET = -0.0041  # Hyundai HiS-M310TI datasheet: -0.41 %/degC
GAMMA_CEC = -0.00440234    # pvlib CEC database gamma_r: -0.440 %/degC
MIN_MONTH_VALID_PCT = 80.0

# SAPM open-rack glass/polymer parameters (Schletter fixed ground mount)
SAPM_OPEN_RACK = pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"]["open_rack_glass_polymer"]


def estimate_cell_temperature(
    poa_wm2: pd.Series,
    ambient_temp_c: pd.Series,
    wind_speed_ms: pd.Series,
    model: str = "sapm",
) -> pd.Series:
    """Estimate PV cell temperature (degC) for open-rack ground-mount modules."""
    if model == "sapm":
        return pvlib.temperature.sapm_cell(
            poa_global=poa_wm2,
            temp_air=ambient_temp_c,
            wind_speed=wind_speed_ms,
            **SAPM_OPEN_RACK,
        )
    if model == "faiman":
        return pvlib.temperature.faiman(
            poa_global=poa_wm2,
            temp_air=ambient_temp_c,
            wind_speed=wind_speed_ms,
        )
    raise ValueError(f"Unsupported temperature model: {model}")


def compute_iec_performance_metrics(
    power_ac_kw: pd.Series,
    poa_wm2: pd.Series,
    p0_dc_kw: float,
    valid_mask: pd.Series,
    dt_hours: float = DT_HOURS,
    cell_temp_c: pd.Series | None = None,
    gamma_pdc: float = GAMMA_DATASHEET,
    t_ref_corr_c: float | None = None,
) -> dict[str, float]:
    """Calculate IEC 61724-1 yields (Yr, Yf), PR, and temperature-corrected PR.

    Strictly synchronizes numerator (AC energy) and denominator (POA irradiation)
    over `valid_mask` so gaps in one signal never bias the ratio.
    """
    m = valid_mask & power_ac_kw.notna() & poa_wm2.notna() & (poa_wm2 >= 0.0)
    if int(m.sum()) == 0:
        return {
            "n_valid": 0,
            "e_ac_kwh": np.nan,
            "h_poa_kwh_m2": np.nan,
            "y_r_h": np.nan,
            "y_f_h": np.nan,
            "pr": np.nan,
            "pr_stc25": np.nan,
            "pr_corr": np.nan,
            "t_cell_poa_weighted_c": np.nan,
        }

    p_ac = power_ac_kw.loc[m].astype(float)
    poa = poa_wm2.loc[m].astype(float)

    e_ac_kwh = float((p_ac * dt_hours).sum())
    h_poa_kwh_m2 = float((poa * dt_hours / 1000.0).sum())
    y_r_h = h_poa_kwh_m2 / (G_STC_WM2 / 1000.0)  # kWh/m2 / (1 kW/m2) = peak sun hours
    y_f_h = e_ac_kwh / p0_dc_kw
    pr = float(y_f_h / y_r_h) if y_r_h > 0 else np.nan

    pr_stc25 = np.nan
    pr_corr = np.nan
    t_weighted = np.nan

    if cell_temp_c is not None:
        m_t = m & cell_temp_c.notna()
        if int(m_t.sum()) > 0:
            p_t = power_ac_kw.loc[m_t].astype(float)
            g_t = poa_wm2.loc[m_t].astype(float)
            tc = cell_temp_c.loc[m_t].astype(float)
            e_ac_t = float((p_t * dt_hours).sum())
            g_sum = float(g_t.sum())
            t_weighted = float((g_t * tc).sum() / g_sum) if g_sum > 0 else np.nan

            # Temperature-corrected PR normalized to STC (25 degC)
            denom_25 = float((p0_dc_kw * (g_t / G_STC_WM2) * (1.0 + gamma_pdc * (tc - T_STC_C)) * dt_hours).sum())
            pr_stc25 = float(e_ac_t / denom_25) if denom_25 > 0 else np.nan

            # Weather-corrected PR normalized to annual irradiance-weighted mean cell temp
            t_ref = t_ref_corr_c if t_ref_corr_c is not None else t_weighted
            denom_corr = float((p0_dc_kw * (g_t / G_STC_WM2) * (1.0 + gamma_pdc * (tc - t_ref)) * dt_hours).sum())
            pr_corr = float(e_ac_t / denom_corr) if denom_corr > 0 else np.nan

    return {
        "n_valid": int(m.sum()),
        "e_ac_kwh": e_ac_kwh,
        "h_poa_kwh_m2": h_poa_kwh_m2,
        "y_r_h": y_r_h,
        "y_f_h": y_f_h,
        "pr": pr,
        "pr_stc25": pr_stc25,
        "pr_corr": pr_corr,
        "t_cell_poa_weighted_c": t_weighted,
    }


def run_phase_b2(df: pd.DataFrame) -> dict:
    """Execute full Phase B2 (B2.1, B2.2, B2.3) pipeline."""
    work = df.copy()

    # Estimate cell temperature (primary: SAPM open-rack glass/polymer; check: Faiman)
    weather_ok = work["flag_poa_valid"] & work["flag_temp_valid"] & work["flag_wind_valid"]
    work["t_cell_sapm_c"] = np.where(
        weather_ok,
        estimate_cell_temperature(work["poa_irradiance_wm2"], work["ambient_temp_c"], work["wind_speed_ms"], "sapm"),
        np.nan,
    )
    work["t_cell_faiman_c"] = np.where(
        weather_ok,
        estimate_cell_temperature(work["poa_irradiance_wm2"], work["ambient_temp_c"], work["wind_speed_ms"], "faiman"),
        np.nan,
    )

    # Plant-level synchronized daytime valid mask:
    # Gross PV AC generation (sum of 24 valid inverters), excluding SCADA comms dropouts
    plant_sync_valid = (
        work["is_daytime"]
        & work["flag_poa_valid"]
        & (work["n_inv_valid"] == NUM_INVERTERS)
        & (~work["flag_elec_scada_dropout"])
    )
    plant_temp_valid = plant_sync_valid & work["flag_temp_valid"] & work["flag_wind_valid"]

    # Annual irradiance-weighted mean cell temperature across all valid daytime intervals (IEC 61724-1 T_mod,avg)
    g_all = work.loc[plant_temp_valid, "poa_irradiance_wm2"]
    tc_all = work.loc[plant_temp_valid, "t_cell_sapm_c"]
    t_cell_annual_avg = float((g_all * tc_all).sum() / g_all.sum())

    work["year_month"] = work["timestamp_local"].dt.to_period("M").astype(str)
    work["year"] = work["timestamp_local"].dt.year
    work["month"] = work["timestamp_local"].dt.month

    # --- 1. Plant Monthly PR & Temperature-Corrected PR ---
    monthly_rows = []
    for ym, grp in work.groupby("year_month", sort=True):
        day_n = int(grp["is_daytime"].sum())
        m_sync = plant_sync_valid.loc[grp.index]
        m_temp = plant_temp_valid.loc[grp.index]

        valid_pct = 100.0 * float(m_sync.sum()) / max(day_n, 1)
        temp_valid_pct = 100.0 * float(m_temp.sum()) / max(day_n, 1)

        met = compute_iec_performance_metrics(
            power_ac_kw=grp["inv_sum_clean_ac_power_kw"],
            poa_wm2=grp["poa_irradiance_wm2"],
            p0_dc_kw=PLANT_DC_KW,
            valid_mask=m_sync,
            cell_temp_c=grp["t_cell_sapm_c"],
            gamma_pdc=GAMMA_DATASHEET,
            t_ref_corr_c=t_cell_annual_avg,
        )
        # Sensitivity checks: Faiman temp model & CEC gamma (-0.440%/C)
        met_faiman = compute_iec_performance_metrics(
            power_ac_kw=grp["inv_sum_clean_ac_power_kw"],
            poa_wm2=grp["poa_irradiance_wm2"],
            p0_dc_kw=PLANT_DC_KW,
            valid_mask=m_sync,
            cell_temp_c=grp["t_cell_faiman_c"],
            gamma_pdc=GAMMA_DATASHEET,
            t_ref_corr_c=t_cell_annual_avg,
        )
        met_cec_gamma = compute_iec_performance_metrics(
            power_ac_kw=grp["inv_sum_clean_ac_power_kw"],
            poa_wm2=grp["poa_irradiance_wm2"],
            p0_dc_kw=PLANT_DC_KW,
            valid_mask=m_sync,
            cell_temp_c=grp["t_cell_sapm_c"],
            gamma_pdc=GAMMA_CEC,
            t_ref_corr_c=t_cell_annual_avg,
        )
        # Also track clipping share and net-meter PR (for documentary comparison only)
        clip_pct = 100.0 * float((grp.loc[m_sync, "n_inv_clipped"] > 0).mean()) if m_sync.sum() > 0 else np.nan
        meter_mask = m_sync & grp["flag_meter_valid"]
        met_net = compute_iec_performance_metrics(
            power_ac_kw=grp["meter_ac_power_kw"],
            poa_wm2=grp["poa_irradiance_wm2"],
            p0_dc_kw=PLANT_DC_KW,
            valid_mask=meter_mask,
        )

        monthly_rows.append(
            {
                "year_month": ym,
                "year": int(grp["year"].iloc[0]),
                "month": int(grp["month"].iloc[0]),
                "daytime_intervals": day_n,
                "valid_sync_intervals": int(m_sync.sum()),
                "valid_sync_pct": round(valid_pct, 1),
                "temp_valid_pct": round(temp_valid_pct, 1),
                "is_valid_month": valid_pct >= MIN_MONTH_VALID_PCT,
                "is_valid_temp_month": temp_valid_pct >= MIN_MONTH_VALID_PCT,
                "e_ac_mwh": round(met["e_ac_kwh"] / 1000.0, 2) if pd.notna(met["e_ac_kwh"]) else np.nan,
                "h_poa_kwh_m2": round(met["h_poa_kwh_m2"], 2) if pd.notna(met["h_poa_kwh_m2"]) else np.nan,
                "y_r_h": round(met["y_r_h"], 2) if pd.notna(met["y_r_h"]) else np.nan,
                "y_f_h": round(met["y_f_h"], 2) if pd.notna(met["y_f_h"]) else np.nan,
                "pr": round(met["pr"], 4) if pd.notna(met["pr"]) else np.nan,
                "pr_stc25": round(met["pr_stc25"], 4) if pd.notna(met["pr_stc25"]) else np.nan,
                "pr_corr": round(met["pr_corr"], 4) if pd.notna(met["pr_corr"]) else np.nan,
                "pr_stc25_faiman": round(met_faiman["pr_stc25"], 4) if pd.notna(met_faiman["pr_stc25"]) else np.nan,
                "pr_stc25_cec_gamma": round(met_cec_gamma["pr_stc25"], 4) if pd.notna(met_cec_gamma["pr_stc25"]) else np.nan,
                "pr_net_meter_ref": round(met_net["pr"], 4) if pd.notna(met_net["pr"]) else np.nan,
                "t_cell_weighted_c": round(met["t_cell_poa_weighted_c"], 2) if pd.notna(met["t_cell_poa_weighted_c"]) else np.nan,
                "any_inv_clipped_pct": round(clip_pct, 1) if pd.notna(clip_pct) else np.nan,
            }
        )

    plant_monthly = pd.DataFrame(monthly_rows)

    # Flag abnormal months among valid months (based on deviation from overall valid median PR_corr & calendar-month peer median)
    vm = plant_monthly["is_valid_temp_month"]
    cal_med = plant_monthly.loc[vm].groupby("month")["pr_corr"].median()
    plant_monthly["cal_month_pr_corr_med"] = plant_monthly["month"].map(cal_med).round(4)
    plant_monthly["pr_corr_vs_cal_med"] = (plant_monthly["pr_corr"] - plant_monthly["cal_month_pr_corr_med"]).round(4)
    overall_med_corr = float(plant_monthly.loc[vm, "pr_corr"].median())
    plant_monthly["is_abnormal_month"] = (
        vm
        & (
            (plant_monthly["pr_corr"] < overall_med_corr - 0.04)
            | (plant_monthly["pr_corr_vs_cal_med"] < -0.04)
        )
    )

    # --- 2. Plant Annual Summary (2018-2023) ---
    annual_rows = []
    for yr in range(2018, 2024):
        grp = work[work["year"] == yr]
        m_sync = plant_sync_valid.loc[grp.index]
        met = compute_iec_performance_metrics(
            power_ac_kw=grp["inv_sum_clean_ac_power_kw"],
            poa_wm2=grp["poa_irradiance_wm2"],
            p0_dc_kw=PLANT_DC_KW,
            valid_mask=m_sync,
            cell_temp_c=grp["t_cell_sapm_c"],
            gamma_pdc=GAMMA_DATASHEET,
            t_ref_corr_c=t_cell_annual_avg,
        )
        valid_months_yr = int(plant_monthly[(plant_monthly["year"] == yr) & plant_monthly["is_valid_month"]].shape[0])
        is_full_calendar_year = (grp["timestamp_local"].min().month == 1) and (grp["timestamp_local"].max().month == 12)
        annual_rows.append(
            {
                "year": yr,
                "period_covered": f"{grp['timestamp_local'].min().strftime('%Y-%m-%d')} to {grp['timestamp_local'].max().strftime('%Y-%m-%d')}",
                "is_full_year": is_full_calendar_year,
                "valid_months": valid_months_yr,
                "valid_sync_pct_of_covered": round(100.0 * float(m_sync.sum()) / max(int(grp["is_daytime"].sum()), 1), 1),
                "e_ac_mwh_valid": round(met["e_ac_kwh"] / 1000.0, 1),
                "h_poa_kwh_m2_valid": round(met["h_poa_kwh_m2"], 1),
                "pr": round(met["pr"], 4),
                "pr_stc25": round(met["pr_stc25"], 4),
                "pr_corr": round(met["pr_corr"], 4),
                "t_cell_weighted_c": round(met["t_cell_poa_weighted_c"], 2),
            }
        )
    plant_annual = pd.DataFrame(annual_rows)

    # --- 3. Per-Inverter Monthly & Multi-Year PR ---
    inv_monthly_rows = []
    inv_ranking_rows = []

    for i in range(1, NUM_INVERTERS + 1):
        p_col = f"inv_{i:02d}_ac_power_kw"
        v_col = f"flag_inv_{i:02d}_valid"
        c_col = f"flag_inv_{i:02d}_clipped"
        z_col = f"flag_inv_{i:02d}_zero_day"
        inv_id = f"inv_{i:02d}"

        inv_sync = (
            work["is_daytime"]
            & work["flag_poa_valid"]
            & work[v_col]
            & (~work["flag_elec_scada_dropout"])
        )

        # Overall multi-year (full calendar years 2018-2023)
        m_18_23 = inv_sync & (work["year"] >= 2018) & (work["year"] <= 2023)
        met_all = compute_iec_performance_metrics(
            power_ac_kw=work[p_col],
            poa_wm2=work["poa_irradiance_wm2"],
            p0_dc_kw=INVERTER_DC_KW,
            valid_mask=m_18_23,
            cell_temp_c=work["t_cell_sapm_c"],
            gamma_pdc=GAMMA_DATASHEET,
            t_ref_corr_c=t_cell_annual_avg,
        )
        # Year-by-year PR_corr
        yr_pr = {}
        for yr in range(2018, 2024):
            my = inv_sync & (work["year"] == yr)
            met_y = compute_iec_performance_metrics(
                power_ac_kw=work[p_col],
                poa_wm2=work["poa_irradiance_wm2"],
                p0_dc_kw=INVERTER_DC_KW,
                valid_mask=my,
                cell_temp_c=work["t_cell_sapm_c"],
                gamma_pdc=GAMMA_DATASHEET,
                t_ref_corr_c=t_cell_annual_avg,
            )
            yr_pr[f"pr_corr_{yr}"] = round(met_y["pr_corr"], 4) if pd.notna(met_y["pr_corr"]) else np.nan

        zero_hrs = float(work.loc[m_18_23, z_col].sum()) * DT_HOURS
        clip_hrs = float(work.loc[m_18_23, c_col].sum()) * DT_HOURS

        inv_ranking_rows.append(
            {
                "inverter": inv_id,
                "dc_kw": INVERTER_DC_KW,
                "e_ac_mwh_18_23": round(met_all["e_ac_kwh"] / 1000.0, 2),
                "pr_18_23": round(met_all["pr"], 4),
                "pr_stc25_18_23": round(met_all["pr_stc25"], 4),
                "pr_corr_18_23": round(met_all["pr_corr"], 4),
                "zero_day_hours": round(zero_hrs, 1),
                "clipped_hours": round(clip_hrs, 1),
                **yr_pr,
            }
        )

        # Monthly per inverter
        for ym, grp in work.groupby("year_month", sort=True):
            day_n = int(grp["is_daytime"].sum())
            ms = inv_sync.loc[grp.index]
            vpct = 100.0 * float(ms.sum()) / max(day_n, 1)
            met_m = compute_iec_performance_metrics(
                power_ac_kw=grp[p_col],
                poa_wm2=grp["poa_irradiance_wm2"],
                p0_dc_kw=INVERTER_DC_KW,
                valid_mask=ms,
                cell_temp_c=grp["t_cell_sapm_c"],
                gamma_pdc=GAMMA_DATASHEET,
                t_ref_corr_c=t_cell_annual_avg,
            )
            inv_monthly_rows.append(
                {
                    "year_month": ym,
                    "inverter": inv_id,
                    "valid_sync_pct": round(vpct, 1),
                    "is_valid_month": vpct >= MIN_MONTH_VALID_PCT,
                    "pr": round(met_m["pr"], 4) if pd.notna(met_m["pr"]) else np.nan,
                    "pr_stc25": round(met_m["pr_stc25"], 4) if pd.notna(met_m["pr_stc25"]) else np.nan,
                    "pr_corr": round(met_m["pr_corr"], 4) if pd.notna(met_m["pr_corr"]) else np.nan,
                }
            )

    inv_ranking = pd.DataFrame(inv_ranking_rows).sort_values("pr_corr_18_23", ascending=False).reset_index(drop=True)
    inv_ranking.insert(0, "rank", np.arange(1, len(inv_ranking) + 1))
    inv_monthly = pd.DataFrame(inv_monthly_rows)

    # --- 4. Quantify seasonal variance reduction from temperature correction (B2.2) ---
    vt = plant_monthly[plant_monthly["is_valid_temp_month"]].copy()
    # Seasonal swing: Winter (Dec-Feb) minus Summer (Jun-Aug) median
    win_pr = float(vt[vt["month"].isin([12, 1, 2])]["pr"].median())
    sum_pr = float(vt[vt["month"].isin([6, 7, 8])]["pr"].median())
    win_pr_corr = float(vt[vt["month"].isin([12, 1, 2])]["pr_corr"].median())
    sum_pr_corr = float(vt[vt["month"].isin([6, 7, 8])]["pr_corr"].median())
    win_pr_25 = float(vt[vt["month"].isin([12, 1, 2])]["pr_stc25"].median())
    sum_pr_25 = float(vt[vt["month"].isin([6, 7, 8])]["pr_stc25"].median())

    # Within-year seasonal std (detrended / calendar-month profile std)
    cal_profile = vt.groupby("month")[["pr", "pr_corr", "pr_stc25"]].median()
    cal_std_raw = float(cal_profile["pr"].std())
    cal_std_corr = float(cal_profile["pr_corr"].std())
    cal_range_raw = float(cal_profile["pr"].max() - cal_profile["pr"].min())
    cal_range_corr = float(cal_profile["pr_corr"].max() - cal_profile["pr_corr"].min())

    # Save tables
    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    plant_monthly.to_csv(TABLE_DIR / "b2_1_plant_monthly_pr.csv", index=False)
    plant_annual.to_csv(TABLE_DIR / "b2_1_plant_annual_pr.csv", index=False)
    inv_monthly.to_csv(TABLE_DIR / "b2_3_inverter_monthly_pr.csv", index=False)
    inv_ranking.to_csv(TABLE_DIR / "b2_3_inverter_ranking.csv", index=False)

    # Generate figures
    fig1 = plot_b2_2_temperature_correction(plant_monthly, t_cell_annual_avg)
    fig2 = plot_b2_3_yoy_and_ranking(plant_monthly, inv_ranking)

    # Also compute SAPM vs Faiman & CEC-gamma mean absolute difference
    faiman_mad = float((vt["pr_stc25"] - vt["pr_stc25_faiman"]).abs().mean())
    cec_gamma_diff = float((vt["pr_stc25_cec_gamma"] - vt["pr_stc25"]).mean())

    abnormal_months = plant_monthly.loc[
        plant_monthly["is_abnormal_month"],
        ["year_month", "pr", "pr_corr", "cal_month_pr_corr_med", "pr_corr_vs_cal_med", "valid_sync_pct"],
    ].to_dict(orient="records")

    summary = {
        "plant_dc_kw": PLANT_DC_KW,
        "inverter_dc_kw": INVERTER_DC_KW,
        "gamma_datasheet": GAMMA_DATASHEET,
        "gamma_cec": GAMMA_CEC,
        "t_cell_annual_poa_weighted_avg_c": round(t_cell_annual_avg, 2),
        "n_total_months": int(len(plant_monthly)),
        "n_valid_pr_months_ge80pct": int(plant_monthly["is_valid_month"].sum()),
        "n_valid_temp_months_ge80pct": int(plant_monthly["is_valid_temp_month"].sum()),
        "temperature_correction_impact": {
            "winter_minus_summer_raw_pr": round(win_pr - sum_pr, 4),
            "winter_minus_summer_pr_corr": round(win_pr_corr - sum_pr_corr, 4),
            "winter_minus_summer_pr_stc25": round(win_pr_25 - sum_pr_25, 4),
            "seasonal_swing_reduction_pct": round(100.0 * (1.0 - abs(win_pr_corr - sum_pr_corr) / abs(win_pr - sum_pr)), 1),
            "calendar_month_std_raw_pr": round(cal_std_raw, 4),
            "calendar_month_std_pr_corr": round(cal_std_corr, 4),
            "calendar_month_std_reduction_pct": round(100.0 * (1.0 - cal_std_corr / cal_std_raw), 1),
            "calendar_month_range_raw_pr": round(cal_range_raw, 4),
            "calendar_month_range_pr_corr": round(cal_range_corr, 4),
            "sapm_vs_faiman_mean_abs_diff": round(faiman_mad, 4),
            "cec_gamma_vs_datasheet_mean_diff": round(cec_gamma_diff, 4),
        },
        "overall_valid_months_median": {
            "pr": round(float(vt["pr"].median()), 4),
            "pr_corr": round(float(vt["pr_corr"].median()), 4),
            "pr_stc25": round(float(vt["pr_stc25"].median()), 4),
        },
        "abnormal_months": abnormal_months,
        "top_3_inverters": inv_ranking.head(3)[["rank", "inverter", "pr_corr_18_23", "e_ac_mwh_18_23", "zero_day_hours"]].to_dict(orient="records"),
        "bottom_5_inverters": inv_ranking.tail(5)[["rank", "inverter", "pr_corr_18_23", "e_ac_mwh_18_23", "zero_day_hours"]].to_dict(orient="records"),
        "figures": [str(fig1.relative_to(PROJECT_ROOT)), str(fig2.relative_to(PROJECT_ROOT))],
    }

    with open(TABLE_DIR / "b2_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return summary


def plot_b2_2_temperature_correction(plant_monthly: pd.DataFrame, t_cell_avg: float) -> Path:
    """Plot monthly PR vs Temperature-Corrected PR (STC 25 C & Weather-Corrected) and cell temperature."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    pm = plant_monthly.copy()
    pm["dt"] = pd.to_datetime(pm["year_month"] + "-01")

    valid_pr = pm["is_valid_month"]
    valid_t = pm["is_valid_temp_month"]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8.2), sharex=True, gridspec_kw={"height_ratios": [1.5, 1.0]})

    # Shade excluded/partial months (<80% completeness)
    for _, row in pm[~valid_t].iterrows():
        ax1.axvspan(row["dt"] - pd.Timedelta(days=12), row["dt"] + pd.Timedelta(days=15), color="#e5e7eb", alpha=0.7, zorder=0)
        ax2.axvspan(row["dt"] - pd.Timedelta(days=12), row["dt"] + pd.Timedelta(days=15), color="#e5e7eb", alpha=0.7, zorder=0)

    # Plot only valid months as connected series, partial months as open markers
    pr_valid = pm["pr"].where(valid_pr)
    pr_corr_valid = pm["pr_corr"].where(valid_t)
    pr_25_valid = pm["pr_stc25"].where(valid_t)

    ax1.plot(pm["dt"], pr_valid, color="#2563eb", lw=1.8, marker="o", ms=4, label="Standard PR (IEC 61724-1)")
    ax1.plot(pm["dt"], pr_corr_valid, color="#059669", lw=2.0, marker="s", ms=4, label=f"Weather-Corrected PR' (T_ref = {t_cell_avg:.1f} °C)")
    ax1.plot(pm["dt"], pr_25_valid, color="#d97706", lw=1.4, ls="--", alpha=0.85, label="Temp-Corrected PR'_25 (STC 25 °C)")

    # Highlight abnormal months (annotate only key cluster troughs to avoid label overlap)
    abn = pm[pm["is_abnormal_month"]].copy()
    ax1.scatter(abn["dt"], abn["pr_corr"], s=80, facecolors="none", edgecolors="#dc2626", lw=1.8, zorder=5, label=f"Abnormal Month (n={len(abn)})")
    key_labels = {
        "2018-02": (0, -16),
        "2018-08": (0, -16),
        "2019-02": (0, -16),
        "2020-01": (0, -16),
        "2020-12": (0, -16),
        "2021-10": (0, -16),
        "2022-07": (-8, -16),
        "2022-10": (12, -16),
        "2023-07": (0, -16),
    }
    for _, row in abn.iterrows():
        if row["year_month"] in key_labels:
            dx, dy = key_labels[row["year_month"]]
            ax1.annotate(
                row["year_month"],
                (row["dt"], row["pr_corr"]),
                xytext=(dx, dy),
                textcoords="offset points",
                ha="center",
                fontsize=7.5,
                color="#b91c1c",
                fontweight="bold",
            )

    ax1.set_ylim(0.50, 0.96)
    ax1.set_ylabel("Performance Ratio (dimensionless)")
    ax1.set_title("Phase B2.2 — Monthly Plant Performance Ratio: Raw vs. Temperature-Corrected (PVDAQ 2107, Gross Inverter AC)")
    ax1.legend(loc="lower right", ncol=2, fontsize=8.5, frameon=True)
    ax1.grid(alpha=0.3)

    # Bottom panel: POA-weighted cell temp & monthly POA irradiation
    ax2.bar(pm["dt"], pm["h_poa_kwh_m2"].where(valid_pr), width=20, color="#fbbf24", alpha=0.55, label="Monthly POA Irradiation (kWh/m²)")
    ax2.set_ylabel("POA Irradiation (kWh/m²)", color="#b45309")
    ax2.tick_params(axis="y", labelcolor="#b45309")
    ax2.set_ylim(0, 290)
    ax2.grid(alpha=0.25)

    ax2b = ax2.twinx()
    ax2b.plot(pm["dt"], pm["t_cell_weighted_c"].where(valid_t), color="#dc2626", lw=1.7, marker="^", ms=3.5, label="POA-Weighted Cell Temp (SAPM, °C)")
    ax2b.axhline(t_cell_avg, color="#dc2626", ls=":", lw=1.0, alpha=0.7, label=f"Annual Mean T_cell ({t_cell_avg:.1f} °C)")
    ax2b.set_ylabel("POA-Weighted Cell Temp (°C)", color="#dc2626")
    ax2b.tick_params(axis="y", labelcolor="#dc2626")
    ax2b.set_ylim(10, 65)

    l1, lb1 = ax2.get_legend_handles_labels()
    l2, lb2 = ax2b.get_legend_handles_labels()
    ax2.legend(l1 + l2, lb1 + lb2, loc="upper left", fontsize=8.5, frameon=True)
    ax2.set_xlabel("Month (shaded gray = <80% valid synchronized data)")

    plt.tight_layout()
    out_fig = FIG_DIR / "b2_2_pr_temperature_correction.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def plot_b2_3_yoy_and_ranking(plant_monthly: pd.DataFrame, inv_ranking: pd.DataFrame) -> Path:
    """Plot year-over-year calendar-month PR comparison and 24-inverter ranking."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    vt = plant_monthly[plant_monthly["is_valid_temp_month"]].copy()

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 5.8), gridspec_kw={"width_ratios": [1.15, 1.0]})

    # Left: Year-over-year Weather-Corrected PR by calendar month
    palette = {2018: "#6366f1", 2019: "#0ea5e9", 2020: "#10b981", 2021: "#f59e0b", 2022: "#ef4444", 2023: "#111827"}
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    for yr in range(2018, 2024):
        sub = vt[vt["year"] == yr].sort_values("month")
        if len(sub) > 0:
            ax1.plot(sub["month"], sub["pr_corr"], marker="o", lw=1.8, ms=4.5, color=palette[yr], label=str(yr))
    ax1.set_xticks(range(1, 13))
    ax1.set_xticklabels(month_names)
    ax1.set_ylim(0.55, 0.90)
    ax1.set_ylabel("Weather-Corrected PR' (T_ref = annual mean)")
    ax1.set_xlabel("Calendar Month")
    ax1.set_title("Year-over-Year Monthly Weather-Corrected PR (2018–2023)")
    ax1.legend(title="Year", ncol=2, loc="lower left", fontsize=8.5, frameon=True)
    ax1.grid(alpha=0.3)

    # Right: Horizontal bar chart of all 24 inverters ranked by multi-year PR_corr (2018-2023)
    inv_sorted = inv_ranking.sort_values("pr_corr_18_23", ascending=True)
    med_inv = float(inv_sorted["pr_corr_18_23"].median())
    colors = [
        "#dc2626" if v < med_inv - 0.03 else ("#f59e0b" if v < med_inv - 0.015 else "#059669")
        for v in inv_sorted["pr_corr_18_23"]
    ]
    y = np.arange(len(inv_sorted))
    ax2.barh(y, inv_sorted["pr_corr_18_23"], color=colors, alpha=0.88)
    ax2.axvline(med_inv, color="#111827", ls="--", lw=1.2, label=f"Fleet Median ({med_inv:.3f})")
    ax2.set_yticks(y)
    ax2.set_yticklabels(inv_sorted["inverter"], fontsize=8.5)
    ax2.set_xlim(0.65, 0.86)
    ax2.set_xlabel("Multi-Year Weather-Corrected PR' (2018–2023)")
    ax2.set_title("24-Inverter Performance Ranking (37.2 kW DC Each)")
    for idx, val in enumerate(inv_sorted["pr_corr_18_23"]):
        ax2.text(val + 0.002, idx, f"{val:.3f}", va="center", fontsize=7.5)
    ax2.legend(loc="lower right", fontsize=8.5, frameon=True)
    ax2.grid(axis="x", alpha=0.3)

    plt.tight_layout()
    out_fig = FIG_DIR / "b2_3_monthly_yoy_and_ranking.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def main() -> None:
    df = pd.read_parquet(PROCESSED_DIR / "plant_15min_clean.parquet")
    summary = run_phase_b2(df)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
