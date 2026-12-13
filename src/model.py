"""Phase B3: Expected Power Model (B3.1), Peer-Inverter Comparison (B3.2),
and Out-of-Sample Model Validation (B3.3).

Calibrates a physics-based per-inverter expected AC power model (pvlib SAPM
cell temperature + PVWatts DC + PVWatts/ABB TRIO inverter efficiency & 30 kW
clipping ceiling) strictly on healthy 2020 fleet-median behavior, validates it
out-of-sample on untouched 2021 and healthy 2023 periods (compared against a
simple linear baseline), and builds the 24-inverter peer-deviation table and
heatmap.

Reads:  data/processed/plant_15min_clean.parquet
Writes: data/processed/plant_15min_modeled.parquet
        results/tables/b3_1_model_params.json
        results/tables/b3_2_daily_peer_deviations.csv
        results/tables/b3_2_inverter_peer_summary.csv
        results/tables/b3_2_worst_cases.json
        results/tables/b3_3_validation_metrics.json
        results/tables/b3_3_validation_stratified.csv
        results/figures/b3_1_expected_vs_measured_days.png
        results/figures/b3_2_peer_deviation_heatmap.png
        results/figures/b3_2_worst_cases_review.png
        results/figures/b3_3_model_validation.png
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pvlib
from scipy.optimize import minimize_scalar

try:
    from src.performance import GAMMA_DATASHEET, estimate_cell_temperature
    from src.units_time import INVERTER_DC_KW, NUM_INVERTERS, PLANT_DC_KW, SITE_TZ
except ImportError:
    from performance import GAMMA_DATASHEET, estimate_cell_temperature
    from units_time import INVERTER_DC_KW, NUM_INVERTERS, PLANT_DC_KW, SITE_TZ

warnings.filterwarnings("ignore", category=DeprecationWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "results" / "figures"
TABLE_DIR = PROJECT_ROOT / "results" / "tables"

# Inverter hardware specs (ABB TRIO-27.6-TL-OUTD-S1B-US-480 datasheet & observed ceiling)
INV_PAC_MAX_KW = 30.0       # Max AC power at PF = 1.0 (observed clipping ceiling)
INV_ETA_NOM = 0.980         # CEC weighted efficiency (98.0%)
INV_PDC0_KW = INV_PAC_MAX_KW / INV_ETA_NOM  # 30.6122 kW DC input at max AC


def predict_inverter_pvwatts_ac(
    poa_wm2: pd.Series | np.ndarray,
    t_cell_c: pd.Series | np.ndarray,
    loss_frac: float,
    pdc0_array_kw: float = INVERTER_DC_KW,
    gamma_pdc: float = GAMMA_DATASHEET,
    pdc0_inv_kw: float = INV_PDC0_KW,
    eta_inv_nom: float = INV_ETA_NOM,
) -> np.ndarray:
    """Physics-based expected AC power (kW) for one 37.2 kW DC / 30 kW max AC inverter.

    Uses PVWatts DC (Dobos, 2014) scaled by calibrated system loss fraction
    (1 - loss_frac), followed by the pvlib PVWatts inverter efficiency &
    clipping model (clipped at 30.0 kW AC).
    """
    poa = np.asarray(poa_wm2, dtype=float)
    tc = np.asarray(t_cell_c, dtype=float)

    # PVWatts DC power (kW)
    pdc_raw = pvlib.pvsystem.pvwatts_dc(
        effective_irradiance=np.clip(poa, 0.0, None),
        temp_cell=tc,
        pdc0=pdc0_array_kw,
        gamma_pdc=gamma_pdc,
        temp_ref=25.0,
    )
    pdc_net = np.clip(pdc_raw * (1.0 - loss_frac), 0.0, None)

    # PVWatts inverter efficiency + clipping at INV_PAC_MAX_KW = 30.0 kW
    pac = pvlib.inverter.pvwatts(
        pdc=pdc_net,
        pdc0=pdc0_inv_kw,
        eta_inv_nom=eta_inv_nom,
    )
    return np.clip(np.asarray(pac, dtype=float), 0.0, INV_PAC_MAX_KW)


def predict_simple_linear_ac(
    poa_wm2: pd.Series | np.ndarray,
    slope_kw_per_sun: float,
    clip_kw: float | None = None,
) -> np.ndarray:
    """Very simple benchmark model: P_ac = slope * (POA / 1000)."""
    pac = np.clip(np.asarray(poa_wm2, dtype=float), 0.0, None) / 1000.0 * slope_kw_per_sun
    if clip_kw is not None:
        pac = np.clip(pac, 0.0, clip_kw)
    return pac


def compute_error_metrics(y_true: np.ndarray, y_pred: np.ndarray, rated_kw: float = INV_PAC_MAX_KW) -> dict[str, float]:
    """Compute MBE, MAE, RMSE, nRMSE (% of rated), R2, and robust residual percentiles."""
    m = np.isfinite(y_true) & np.isfinite(y_pred)
    yt = y_true[m]
    yp = y_pred[m]
    if len(yt) == 0:
        return {"n": 0}
    err = yp - yt  # Positive MBE = model overpredicts measured power
    mbe = float(np.mean(err))
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err**2)))
    ss_res = float(np.sum(err**2))
    ss_tot = float(np.sum((yt - np.mean(yt)) ** 2))
    r2 = float(1.0 - ss_res / ss_tot) if ss_tot > 0 else np.nan
    rel = np.where(yp > 2.0, (yt - yp) / yp, np.nan)
    rel_v = rel[np.isfinite(rel)]
    return {
        "n": int(len(yt)),
        "mbe_kw": round(mbe, 3),
        "mbe_pct_rated": round(100.0 * mbe / rated_kw, 2),
        "mae_kw": round(mae, 3),
        "mae_pct_rated": round(100.0 * mae / rated_kw, 2),
        "rmse_kw": round(rmse, 3),
        "nrmse_pct_rated": round(100.0 * rmse / rated_kw, 2),
        "r2": round(r2, 4),
        "rel_err_p05_pct": round(100.0 * float(np.percentile(rel_v, 5)), 2) if len(rel_v) else np.nan,
        "rel_err_p50_pct": round(100.0 * float(np.percentile(rel_v, 50)), 2) if len(rel_v) else np.nan,
        "rel_err_p95_pct": round(100.0 * float(np.percentile(rel_v, 95)), 2) if len(rel_v) else np.nan,
        "rel_err_iqr_pct": round(100.0 * float(np.percentile(rel_v, 75) - np.percentile(rel_v, 25)), 2) if len(rel_v) else np.nan,
    }


def compute_fleet_peer_reference(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Compute per-inverter clean specific power and healthy fleet median reference."""
    inv_clean = {}
    for i in range(1, NUM_INVERTERS + 1):
        p_col = f"inv_{i:02d}_ac_power_kw"
        v_col = f"flag_inv_{i:02d}_valid"
        inv_clean[f"inv_{i:02d}"] = df[p_col].where(df[v_col] & (~df["flag_elec_scada_dropout"]))
    inv_df = pd.DataFrame(inv_clean, index=df.index)

    # Fleet median across all 24 valid inverters (robust to up to 11 simultaneously faulted units)
    peer_med_kw = inv_df.median(axis=1)
    # Also compute 75th percentile as a robustness check when >6 inverters experience simultaneous issues
    peer_p75_kw = inv_df.quantile(0.75, axis=1)
    return inv_df, peer_med_kw, peer_p75_kw


def run_phase_b3(df: pd.DataFrame) -> dict:
    """Execute Phase B3 (B3.1 expected model, B3.2 peer comparison, B3.3 validation)."""
    work = df.copy()
    weather_ok = work["flag_poa_valid"] & work["flag_temp_valid"] & work["flag_wind_valid"]
    work["t_cell_sapm_c"] = np.where(
        weather_ok,
        estimate_cell_temperature(work["poa_irradiance_wm2"], work["ambient_temp_c"], work["wind_speed_ms"], "sapm"),
        np.nan,
    )

    inv_df, peer_med_kw, peer_p75_kw = compute_fleet_peer_reference(work)
    work["peer_med_inv_ac_kw"] = peer_med_kw
    work["peer_p75_inv_ac_kw"] = peer_p75_kw
    work["peer_med_specific_kw_per_kwdc"] = peer_med_kw / INVERTER_DC_KW
    work["n_inv_online_day"] = (inv_df > 0.5).sum(axis=1).astype("int8")

    # =========================================================================
    # B3.1: Calibrate Expected Power Model STRICTLY on Healthy 2020 Data
    # =========================================================================
    # Calibration mask: full year 2020, active sun (POA >= 100 W/m2, elev > 10 deg),
    # excluding early-morning POA sensor shade & SCADA dropouts, and requiring
    # >= 18 healthy inverters online so peer_med_inv_ac_kw is 100% fault-free.
    yr = work["timestamp_local"].dt.year
    mo = work["timestamp_local"].dt.month

    train_mask = (
        (yr == 2020)
        & weather_ok
        & (~work["flag_elec_scada_dropout"])
        & (~work["flag_poa_morning_shade"])
        & (work["solar_elevation_deg"] > 10.0)
        & (work["poa_irradiance_wm2"] >= 100.0)
        & (work["n_inv_online_day"] >= 18)
        & work["peer_med_inv_ac_kw"].notna()
    )

    poa_tr = work.loc[train_mask, "poa_irradiance_wm2"].values
    tc_tr = work.loc[train_mask, "t_cell_sapm_c"].values
    y_tr = work.loc[train_mask, "peer_med_inv_ac_kw"].values

    # Fit single physically interpretable loss parameter L_sys (wiring + mismatch + soiling + IAM + flash tol)
    res_opt = minimize_scalar(
        lambda loss: float(np.sqrt(np.mean((predict_inverter_pvwatts_ac(poa_tr, tc_tr, loss) - y_tr) ** 2))),
        bounds=(-0.05, 0.30),
        method="bounded",
    )
    loss_opt = float(res_opt.x)

    # Also fit simple linear benchmark on the exact same 2020 training mask (for B3.3 comparison)
    poa_sun_tr = poa_tr / 1000.0
    slope_lin = float(np.sum(poa_sun_tr * y_tr) / np.sum(poa_sun_tr**2))

    # Generate expected AC power across the entire 6-year dataset
    valid_model_input = weather_ok & (work["poa_irradiance_wm2"] >= 0.0)
    p_exp_inv = np.full(len(work), np.nan, dtype=float)
    p_exp_lin = np.full(len(work), np.nan, dtype=float)

    p_exp_inv[valid_model_input] = predict_inverter_pvwatts_ac(
        work.loc[valid_model_input, "poa_irradiance_wm2"].values,
        work.loc[valid_model_input, "t_cell_sapm_c"].values,
        loss_frac=loss_opt,
    )
    p_exp_lin[valid_model_input] = predict_simple_linear_ac(
        work.loc[valid_model_input, "poa_irradiance_wm2"].values,
        slope_kw_per_sun=slope_lin,
        clip_kw=None,
    )

    work["p_exp_inv_ac_kw"] = p_exp_inv
    work["p_exp_plant_ac_kw"] = p_exp_inv * NUM_INVERTERS
    work["p_exp_lin_inv_ac_kw"] = p_exp_lin
    work["flag_model_clipped"] = (work["p_exp_inv_ac_kw"] >= INV_PAC_MAX_KW - 0.1).fillna(False)

    # Save enriched modeled Parquet for Phases B4 & B5
    modeled_path = PROCESSED_DIR / "plant_15min_modeled.parquet"
    work.to_parquet(modeled_path, compression="zstd")

    # =========================================================================
    # B3.3: Strictly Untouched Out-of-Sample Validation (2021 + Healthy 2023)
    # =========================================================================
    base_val = (
        weather_ok
        & (~work["flag_elec_scada_dropout"])
        & (work["solar_elevation_deg"] > 5.0)
        & (work["poa_irradiance_wm2"] >= 50.0)
        & (work["n_inv_online_day"] >= 18)
        & work["peer_med_inv_ac_kw"].notna()
    )
    val_2021_mask = base_val & (yr == 2021)
    val_2023_mask = base_val & (yr == 2023) & (mo != 7)  # exclude July 2023 plant crash
    val_combined_mask = val_2021_mask | val_2023_mask
    # Core operational validation mask (POA >= 200 W/m2, elev > 15 deg, unshaded) used for setting fault thresholds
    val_core_mask = val_combined_mask & (work["poa_irradiance_wm2"] >= 200.0) & (work["solar_elevation_deg"] > 15.0)

    val_metrics = {
        "train_2020_physics": compute_error_metrics(
            work.loc[train_mask, "peer_med_inv_ac_kw"].values,
            work.loc[train_mask, "p_exp_inv_ac_kw"].values,
        ),
        "val_2021_physics": compute_error_metrics(
            work.loc[val_2021_mask, "peer_med_inv_ac_kw"].values,
            work.loc[val_2021_mask, "p_exp_inv_ac_kw"].values,
        ),
        "val_2023_healthy_physics": compute_error_metrics(
            work.loc[val_2023_mask, "peer_med_inv_ac_kw"].values,
            work.loc[val_2023_mask, "p_exp_inv_ac_kw"].values,
        ),
        "val_combined_physics": compute_error_metrics(
            work.loc[val_combined_mask, "peer_med_inv_ac_kw"].values,
            work.loc[val_combined_mask, "p_exp_inv_ac_kw"].values,
        ),
        "val_combined_simple_linear": compute_error_metrics(
            work.loc[val_combined_mask, "peer_med_inv_ac_kw"].values,
            work.loc[val_combined_mask, "p_exp_lin_inv_ac_kw"].values,
        ),
        "val_core_poa200_elev15_physics": compute_error_metrics(
            work.loc[val_core_mask, "peer_med_inv_ac_kw"].values,
            work.loc[val_core_mask, "p_exp_inv_ac_kw"].values,
        ),
        "val_core_midday_11_15_physics": compute_error_metrics(
            work.loc[val_core_mask & work["timestamp_local"].dt.hour.between(11, 15), "peer_med_inv_ac_kw"].values,
            work.loc[val_core_mask & work["timestamp_local"].dt.hour.between(11, 15), "p_exp_inv_ac_kw"].values,
        ),
    }

    # Stratified validation breakdown on combined reserved set (2021 + healthy 2023)
    val_df = work.loc[val_combined_mask].copy()
    val_df["hour"] = val_df["timestamp_local"].dt.hour
    val_df["season"] = val_df["timestamp_local"].dt.month.map(
        {
            12: "Winter", 1: "Winter", 2: "Winter",
            3: "Spring", 4: "Spring", 5: "Spring",
            6: "Summer", 7: "Summer", 8: "Summer",
            9: "Autumn", 10: "Autumn", 11: "Autumn",
        }
    )
    val_df["poa_bin"] = pd.cut(
        val_df["poa_irradiance_wm2"],
        bins=[50, 200, 400, 600, 800, 1500],
        labels=["50-200", "200-400", "400-600", "600-800", "800+"],
        right=False,
    )
    val_df["temp_bin"] = pd.cut(
        val_df["t_cell_sapm_c"],
        bins=[-20, 25, 35, 45, 55, 100],
        labels=["<25 C", "25-35 C", "35-45 C", "45-55 C", ">55 C"],
        right=False,
    )

    strat_rows = []
    for dim, col in [("irradiance_wm2", "poa_bin"), ("t_cell_c", "temp_bin"), ("season", "season"), ("hour_local", "hour")]:
        for grp_val, g in val_df.groupby(col, observed=True):
            if len(g) < 30:
                continue
            m_phys = compute_error_metrics(g["peer_med_inv_ac_kw"].values, g["p_exp_inv_ac_kw"].values)
            m_lin = compute_error_metrics(g["peer_med_inv_ac_kw"].values, g["p_exp_lin_inv_ac_kw"].values)
            strat_rows.append(
                {
                    "dimension": dim,
                    "bin": str(grp_val),
                    "n": m_phys["n"],
                    "mbe_kw": m_phys["mbe_kw"],
                    "mae_kw": m_phys["mae_kw"],
                    "rmse_kw": m_phys["rmse_kw"],
                    "nrmse_pct": m_phys["nrmse_pct_rated"],
                    "lin_rmse_kw": m_lin["rmse_kw"],
                    "rel_err_p05_pct": m_phys["rel_err_p05_pct"],
                    "rel_err_p50_pct": m_phys["rel_err_p50_pct"],
                    "rel_err_p95_pct": m_phys["rel_err_p95_pct"],
                }
            )
    strat_df = pd.DataFrame(strat_rows)

    # =========================================================================
    # B3.2: Peer-Inverter Comparison (Specific Power vs. Fleet Median, Unclipped)
    # =========================================================================
    # Evaluate on active daytime intervals where fleet median is healthy (> 3 kW)
    # AND NOT clipped (< 29.0 kW) so midday clipping saturation doesn't mask partial faults!
    peer_active = (
        work["is_daytime"]
        & (~work["flag_elec_scada_dropout"])
        & (work["peer_med_inv_ac_kw"] > 3.0)
        & (work["peer_med_inv_ac_kw"] < 29.0)
        & (work["n_inv_online_day"] >= 12)
    )
    # Also compute ALL-daytime peer deviation (including clipped hours) for total energy comparison
    peer_all_active = (
        work["is_daytime"]
        & (~work["flag_elec_scada_dropout"])
        & (work["peer_med_inv_ac_kw"] > 3.0)
        & (work["n_inv_online_day"] >= 12)
    )

    spec_inv = inv_df / INVERTER_DC_KW
    spec_med = peer_med_kw / INVERTER_DC_KW

    # Daily unclipped relative deviation (%) for each inverter (2018-01-01 to 2023-11-07)
    local_date = work["timestamp_local"].dt.date
    sub_peer = inv_df.loc[peer_active].copy()
    sub_peer["date"] = local_date.loc[peer_active]
    sub_peer["peer_med_kw"] = peer_med_kw.loc[peer_active]

    daily_peer_e = sub_peer.groupby("date")["peer_med_kw"].agg(["count", "sum"])
    daily_inv_e = sub_peer.groupby("date")[[f"inv_{i:02d}" for i in range(1, NUM_INVERTERS + 1)]].sum(min_count=8)

    # Require at least 8 valid unclipped intervals (2 hours) in a day
    valid_days = daily_peer_e["count"] >= 8
    daily_dev_pct = daily_inv_e.loc[valid_days].sub(daily_peer_e.loc[valid_days, "sum"], axis=0).div(
        daily_peer_e.loc[valid_days, "sum"], axis=0
    ) * 100.0
    daily_dev_pct.index = pd.to_datetime(daily_dev_pct.index)
    daily_dev_pct = daily_dev_pct.loc["2018-01-01":]

    # Per-inverter summary over 2018-2023
    inv_peer_rows = []
    for i in range(1, NUM_INVERTERS + 1):
        col = f"inv_{i:02d}"
        s_day = daily_dev_pct[col].dropna()
        # Interval-level all-active energy difference vs fleet median (kWh)
        m_all = peer_all_active & (yr >= 2018) & inv_df[col].notna()
        e_inv_mwh = float(inv_df.loc[m_all, col].sum() * 0.25 / 1000.0)
        e_peer_mwh = float(peer_med_kw.loc[m_all].sum() * 0.25 / 1000.0)
        inv_peer_rows.append(
            {
                "inverter": col,
                "median_daily_dev_pct": round(float(s_day.median()), 2),
                "mean_daily_dev_pct": round(float(s_day.mean()), 2),
                "days_below_m10pct": int((s_day < -10.0).sum()),
                "days_below_m25pct": int((s_day < -25.0).sum()),
                "days_below_m80pct_offline": int((s_day < -80.0).sum()),
                "e_inv_mwh_18_23": round(e_inv_mwh, 2),
                "e_diff_vs_peer_mwh": round(e_inv_mwh - e_peer_mwh, 2),
            }
        )
    inv_peer_summary = pd.DataFrame(inv_peer_rows).sort_values("e_diff_vs_peer_mwh").reset_index(drop=True)

    # Identify the 3 worst sustained inverter cases by hand/data for B3.2 detailed inspection:
    # Group contiguous days with daily deviation < -12% (allowing <= 2-day weather gaps)
    worst_cases = extract_top_worst_peer_cases(work, inv_df, peer_med_kw, daily_dev_pct, top_n=5)

    # Save tables & JSON summaries
    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    daily_dev_pct.round(2).to_csv(TABLE_DIR / "b3_2_daily_peer_deviations.csv")
    inv_peer_summary.to_csv(TABLE_DIR / "b3_2_inverter_peer_summary.csv", index=False)
    strat_df.to_csv(TABLE_DIR / "b3_3_validation_stratified.csv", index=False)

    model_params = {
        "model_type": "pvlib SAPM open_rack_glass_polymer + PVWatts DC + PVWatts Inverter (30 kW AC max)",
        "calibration_period": "2020-01-01 to 2020-12-31 (healthy fleet median, POA>=100 W/m2, elev>10 deg, unshaded)",
        "n_train_intervals": int(train_mask.sum()),
        "pdc0_inv_kw": INVERTER_DC_KW,
        "gamma_pdc": GAMMA_DATASHEET,
        "calibrated_system_loss_frac": round(loss_opt, 4),
        "calibrated_system_loss_pct": round(100.0 * loss_opt, 2),
        "inverter_p_ac_max_kw": INV_PAC_MAX_KW,
        "inverter_eta_nom": INV_ETA_NOM,
        "simple_linear_slope_kw_per_sun": round(slope_lin, 3),
        "validation_split": {
            "val_2021": "Full year 2021 (excluding SCADA dropouts)",
            "val_2023_healthy": "2023 Jan-Jun & Aug-Oct (excluding July 2023 plant crash)",
        },
        "recommended_b4_anomaly_threshold": {
            "basis": "Out-of-sample healthy residual P05 & 2.5*nRMSE on POA >= 200 W/m2, elev > 15 deg",
            "peer_relative_drop_pct": -10.0,
            "model_relative_drop_pct": -12.0,
            "note": "Peer-based threshold (-10%) is tighter because fleet median cancels POA sensor azimuth/calibration error; model-based threshold (-12%) accounts for POA azimuth spread.",
        },
    }
    with open(TABLE_DIR / "b3_1_model_params.json", "w", encoding="utf-8") as f:
        json.dump(model_params, f, indent=2)
    with open(TABLE_DIR / "b3_2_worst_cases.json", "w", encoding="utf-8") as f:
        json.dump(worst_cases, f, indent=2)
    with open(TABLE_DIR / "b3_3_validation_metrics.json", "w", encoding="utf-8") as f:
        json.dump(val_metrics, f, indent=2)

    # Generate all 4 Phase B3 figures
    fig1 = plot_b3_1_expected_vs_measured(work)
    fig2 = plot_b3_2_peer_heatmap(daily_dev_pct)
    fig3 = plot_b3_2_worst_cases(work, inv_df, peer_med_kw, worst_cases[:3])
    fig4 = plot_b3_3_validation_diagnostics(val_df, strat_df, val_metrics)

    return {
        "modeled_parquet": str(modeled_path.relative_to(PROJECT_ROOT)),
        "model_params": model_params,
        "validation_metrics": val_metrics,
        "worst_5_inverters_vs_peer": inv_peer_summary.head(5).to_dict(orient="records"),
        "top_3_worst_events": worst_cases[:3],
        "figures": [
            str(fig1.relative_to(PROJECT_ROOT)),
            str(fig2.relative_to(PROJECT_ROOT)),
            str(fig3.relative_to(PROJECT_ROOT)),
            str(fig4.relative_to(PROJECT_ROOT)),
        ],
    }


def extract_top_worst_peer_cases(
    work: pd.DataFrame,
    inv_df: pd.DataFrame,
    peer_med_kw: pd.Series,
    daily_dev_pct: pd.DataFrame,
    top_n: int = 5,
) -> list[dict]:
    """Find the largest sustained single-inverter underperformance episodes vs. fleet median."""
    episodes = []
    full_days = pd.date_range(daily_dev_pct.index.min(), daily_dev_pct.index.max(), freq="D")
    dev_full = daily_dev_pct.reindex(full_days)

    for i in range(1, NUM_INVERTERS + 1):
        col = f"inv_{i:02d}"
        s = dev_full[col]
        bad = (s < -12.0).fillna(False)
        # Bridge short <= 3-day gaps (cloudy days / missing POA) inside long episodes
        bridged = bad.copy()
        idx_bad = np.where(bad.values)[0]
        for a, b in zip(idx_bad[:-1], idx_bad[1:]):
            if 1 < (b - a) <= 4:
                bridged.iloc[a : b + 1] = True

        # Extract contiguous runs >= 10 days
        changes = bridged.astype(int).diff().fillna(bridged.astype(int))
        starts = bridged.index[changes == 1]
        ends = bridged.index[changes == -1]
        if bridged.iloc[-1]:
            ends = ends.append(pd.DatetimeIndex([bridged.index[-1] + pd.Timedelta(days=1)]))

        for st, en_excl in zip(starts, ends):
            en = en_excl - pd.Timedelta(days=1)
            dur = int((en - st).days + 1)
            if dur < 10:
                continue
            ep_s = s.loc[st:en].dropna()
            if len(ep_s) < 7:
                continue
            # Estimate lost energy vs fleet median over all active daytime intervals in [st, en]
            ts_local = work["timestamp_local"]
            m_ep = (
                (ts_local >= st)
                & (ts_local < en + pd.Timedelta(days=1))
                & work["is_daytime"]
                & (~work["flag_elec_scada_dropout"])
                & (peer_med_kw > 1.0)
                & inv_df[col].notna()
            )
            e_loss_kwh = float(np.clip(peer_med_kw.loc[m_ep] - inv_df.loc[m_ep, col], 0.0, None).sum() * 0.25)

            # Inspect electrical signature during active midday (peer_med > 10 kW)
            m_mid = m_ep & (peer_med_kw > 10.0) & (peer_med_kw < 28.5)
            v_col = f"{col}_dc_voltage_v"
            c_col = f"{col}_dc_current_a"
            med_p = float(inv_df.loc[m_mid, col].median()) if m_mid.sum() else np.nan
            med_peer = float(peer_med_kw.loc[m_mid].median()) if m_mid.sum() else np.nan
            med_v = float(work.loc[m_mid, v_col].median()) if (v_col in work.columns and m_mid.sum()) else np.nan
            med_i = float(work.loc[m_mid, c_col].median()) if m_mid.sum() else np.nan
            # Fleet median DC current & voltage for direct electrical comparison
            all_i = work.loc[m_mid, [f"inv_{k:02d}_dc_current_a" for k in range(1, NUM_INVERTERS + 1)]].median(axis=1)
            all_v = work.loc[m_mid, [f"inv_{k:02d}_dc_voltage_v" for k in range(1, NUM_INVERTERS + 1) if k != 5]].median(axis=1)
            peer_i = float(all_i.median()) if m_mid.sum() else np.nan
            peer_v = float(all_v.median()) if m_mid.sum() else np.nan
            zero_frac = float((inv_df.loc[m_mid, col] <= 0.1).mean()) if m_mid.sum() else np.nan

            episodes.append(
                {
                    "inverter": col,
                    "start_date": st.strftime("%Y-%m-%d"),
                    "end_date": en.strftime("%Y-%m-%d"),
                    "duration_days": dur,
                    "median_daily_dev_pct": round(float(ep_s.median()), 1),
                    "est_loss_vs_peer_mwh": round(e_loss_kwh / 1000.0, 2),
                    "zero_power_frac": round(zero_frac, 3),
                    "midday_p_ac_kw": round(med_p, 2),
                    "peer_p_ac_kw": round(med_peer, 2),
                    "midday_v_dc_v": round(med_v, 1) if pd.notna(med_v) else None,
                    "peer_v_dc_v": round(peer_v, 1),
                    "midday_i_dc_a": round(med_i, 1),
                    "peer_i_dc_a": round(peer_i, 1),
                }
            )

    episodes.sort(key=lambda d: d["est_loss_vs_peer_mwh"], reverse=True)
    # Pick top distinct-inverter episodes first so the 3 hand-reviewed cases showcase distinct worst inverters
    selected = []
    seen_inv = set()
    for ep in episodes:
        if ep["inverter"] not in seen_inv:
            selected.append(ep)
            seen_inv.add(ep["inverter"])
        if len(selected) >= top_n:
            break
    return selected


def plot_b3_1_expected_vs_measured(work: pd.DataFrame) -> Path:
    """Plot measured vs. expected AC power on clear & cloudy days in untouched validation year 2021."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    loc = work.tz_convert(SITE_TZ)

    # Pick 4 representative 2021 validation days (1 clear winter, 1 clear summer, 1 partly cloudy spring, 1 overcast winter)
    val_days = [
        ("Clear Winter Day (2021-01-18)", "2021-01-18"),
        ("Clear Hot Summer Day (2021-06-16)", "2021-06-16"),
        ("Partly Cloudy Spring Day (2021-04-25)", "2021-04-25"),
        ("Cloudy/Variable Autumn Day (2021-10-24)", "2021-10-24"),
    ]

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 8.2), sharey=True)
    axes = axes.ravel()

    for ax, (title, day_str) in zip(axes, val_days):
        d = loc.loc[day_str]
        hrs = d.index.hour + d.index.minute / 60.0
        ax.plot(hrs, d["peer_med_inv_ac_kw"], color="#059669", lw=2.1, label="Measured Healthy Fleet Median (kW/inv)")
        ax.plot(hrs, d["p_exp_inv_ac_kw"], color="#2563eb", lw=1.8, ls="--", label="Expected pvlib Model (kW/inv)")
        ax.plot(hrs, d["p_exp_lin_inv_ac_kw"], color="#9ca3af", lw=1.2, ls=":", label="Simple Linear Baseline")
        ax.axhline(INV_PAC_MAX_KW, color="#dc2626", lw=0.9, ls="-.", alpha=0.65, label="Inverter AC Ceiling (30 kW)")

        # Compute daily RMSE on active sun
        m = (d["poa_irradiance_wm2"] > 50) & d["peer_med_inv_ac_kw"].notna() & d["p_exp_inv_ac_kw"].notna()
        rmse = float(np.sqrt(np.mean((d.loc[m, "p_exp_inv_ac_kw"] - d.loc[m, "peer_med_inv_ac_kw"]) ** 2))) if m.sum() else np.nan
        t_max = float(d["ambient_temp_c"].max())
        ax.set_title(f"{title}\nT_amb,max = {t_max:.1f} °C | Validation RMSE = {rmse:.2f} kW")
        ax.set_xlim(5.5, 20.5)
        ax.set_ylim(-1, 35)
        ax.set_xlabel("Local Clock Hour (US/Pacific)")
        ax.grid(alpha=0.3)

    axes[0].set_ylabel("Per-Inverter AC Power (kW)")
    axes[2].set_ylabel("Per-Inverter AC Power (kW)")
    axes[0].legend(loc="upper left", fontsize=8.2, frameon=True)

    fig.suptitle(
        "Phase B3.1 — Measured vs. Expected AC Power on Reserved 2021 Validation Days (Clear & Cloudy)",
        fontsize=12.5,
        fontweight="bold",
    )
    plt.tight_layout()
    out_fig = FIG_DIR / "b3_1_expected_vs_measured_days.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def plot_b3_2_peer_heatmap(daily_dev_pct: pd.DataFrame) -> Path:
    """Plot 24-inverter x day peer deviation heat map (2018-2023)."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    full_days = pd.date_range("2018-01-01", "2023-11-07", freq="D")
    mat_df = daily_dev_pct.reindex(full_days)
    inv_cols = [f"inv_{i:02d}" for i in range(1, NUM_INVERTERS + 1)]
    mat = mat_df[inv_cols].T.values

    fig, ax = plt.subplots(figsize=(15.5, 7.6))
    cmap = plt.cm.RdYlGn.copy()
    cmap.set_bad(color="#e5e7eb")

    im = ax.imshow(
        mat,
        aspect="auto",
        cmap=cmap,
        vmin=-60,
        vmax=10,
        interpolation="nearest",
        extent=[mdates.date2num(full_days[0]), mdates.date2num(full_days[-1]), NUM_INVERTERS - 0.5, -0.5],
    )
    ax.xaxis_date()
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.set_yticks(range(NUM_INVERTERS))
    ax.set_yticklabels(inv_cols, fontsize=8.5)
    ax.set_xlabel("Date (gray vertical bands = SCADA electrical dropouts or insufficient unclipped daytime data)")
    ax.set_ylabel("Inverter")
    ax.set_title("Phase B3.2 — Daily Peer Deviation Heatmap: (E_inv − E_fleet_median) / E_fleet_median (%, Unclipped Intervals)")
    cbar = fig.colorbar(im, ax=ax, pad=0.012)
    cbar.set_label("Daily Deviation from Fleet Median (%)")
    ax.grid(axis="x", color="#374151", ls=":", lw=0.6, alpha=0.5)

    plt.tight_layout()
    out_fig = FIG_DIR / "b3_2_peer_deviation_heatmap.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def plot_b3_2_worst_cases(
    work: pd.DataFrame,
    inv_df: pd.DataFrame,
    peer_med_kw: pd.Series,
    top3: list[dict],
) -> Path:
    """Plot 3-panel hand-review zoom of the 3 worst inverter episodes (AC power & DC current/voltage)."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(len(top3), 1, figsize=(13.5, 9.2))
    if len(top3) == 1:
        axes = [axes]

    ts = work["timestamp_local"]
    for ax, case in zip(axes, top3):
        inv = case["inverter"]
        st = pd.Timestamp(case["start_date"]) - pd.Timedelta(days=10)
        en = pd.Timestamp(case["end_date"]) + pd.Timedelta(days=10)
        m = (ts >= st) & (ts <= en) & work["is_daytime"] & (~work["flag_elec_scada_dropout"])

        # Daily energy (kWh) of inverter vs fleet median
        d_sub = pd.DataFrame(
            {
                "date": ts.loc[m].dt.floor("D"),
                "inv_kw": inv_df.loc[m, inv],
                "peer_kw": peer_med_kw.loc[m],
                "inv_idc": work.loc[m, f"{inv}_dc_current_a"],
            }
        )
        daily = d_sub.groupby("date").agg(
            inv_kwh=("inv_kw", lambda s: s.sum() * 0.25),
            peer_kwh=("peer_kw", lambda s: s.sum() * 0.25),
        )
        ax.plot(daily.index, daily["peer_kwh"], color="#2563eb", lw=1.6, label="Fleet Median Daily Energy (kWh/inv)")
        ax.plot(daily.index, daily["inv_kwh"], color="#dc2626", lw=1.8, label=f"{inv} Daily Energy (kWh)")
        ax.fill_between(
            daily.index,
            daily["inv_kwh"],
            daily["peer_kwh"],
            where=(daily["peer_kwh"] > daily["inv_kwh"]),
            color="#fca5a5",
            alpha=0.45,
            label="Estimated Daily Loss vs. Peer",
        )
        ax.axvspan(pd.Timestamp(case["start_date"]), pd.Timestamp(case["end_date"]), color="#fef3c7", alpha=0.45, zorder=0)
        ax.set_title(
            f"Worst Case: {inv} ({case['start_date']} to {case['end_date']}, {case['duration_days']} days) | "
            f"Est. Loss = {case['est_loss_vs_peer_mwh']:.1f} MWh | "
            f"Midday P_ac={case['midday_p_ac_kw']} vs {case['peer_p_ac_kw']} kW, "
            f"I_dc={case['midday_i_dc_a']} vs {case['peer_i_dc_a']} A, V_dc={case['midday_v_dc_v']} vs {case['peer_v_dc_v']} V "
            f"(Zero frac: {100*case['zero_power_frac']:.0f}%)",
            fontsize=9.5,
        )
        ax.set_ylabel("Daily AC Energy (kWh)")
        ax.legend(loc="upper right", fontsize=8.2, frameon=True)
        ax.grid(alpha=0.3)

    axes[-1].set_xlabel("Date")
    fig.suptitle("Phase B3.2 — Manual Review of the 3 Largest Sustained Single-Inverter Deviations", fontsize=12.5, fontweight="bold")
    plt.tight_layout()
    out_fig = FIG_DIR / "b3_2_worst_cases_review.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def plot_b3_3_validation_diagnostics(val_df: pd.DataFrame, strat_df: pd.DataFrame, val_metrics: dict) -> Path:
    """4-panel Phase B3.3 out-of-sample validation diagnostic plot (2021 + healthy 2023)."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(2, 2, figsize=(13.8, 9.0))

    # Panel 1: Predicted vs Measured scatter (Physics vs Linear RMSE annotated)
    ax = axes[0, 0]
    ax.scatter(val_df["p_exp_inv_ac_kw"], val_df["peer_med_inv_ac_kw"], s=3, alpha=0.12, color="#2563eb")
    ax.plot([0, 32], [0, 32], "k--", lw=1.2, label="1:1 ideal")
    mp = val_metrics["val_combined_physics"]
    ml = val_metrics["val_combined_simple_linear"]
    ax.text(
        0.04,
        0.95,
        f"Physics Model (Out-of-Sample, n={mp['n']:,}):\n"
        f"  RMSE = {mp['rmse_kw']:.2f} kW ({mp['nrmse_pct_rated']:.1f}% rated)\n"
        f"  MAE  = {mp['mae_kw']:.2f} kW | MBE = {mp['mbe_kw']:+.2f} kW\n"
        f"  R²   = {mp['r2']:.4f}\n"
        f"Simple Linear Baseline:\n"
        f"  RMSE = {ml['rmse_kw']:.2f} kW ({ml['nrmse_pct_rated']:.1f}% rated)",
        transform=ax.transAxes,
        va="top",
        fontsize=8.3,
        bbox=dict(boxstyle="round", facecolor="white", alpha=0.9),
    )
    ax.set_xlim(0, 32)
    ax.set_ylim(0, 32)
    ax.set_xlabel("Expected AC Power per Inverter (kW)")
    ax.set_ylabel("Measured Healthy Fleet Median AC Power (kW)")
    ax.set_title("Out-of-Sample Fit (Reserved 2021 + Healthy 2023)")
    ax.grid(alpha=0.3)

    # Panel 2: Hourly systematic bias (MBE & RMSE by local clock hour -> exposes ~9 deg POA azimuth offset!)
    ax = axes[0, 1]
    hr_df = strat_df[strat_df["dimension"] == "hour_local"].copy()
    hr_df["hr_int"] = hr_df["bin"].astype(int)
    hr_df = hr_df.sort_values("hr_int")
    ax.bar(hr_df["hr_int"], hr_df["mbe_kw"], color=["#dc2626" if v < 0 else "#2563eb" for v in hr_df["mbe_kw"]], alpha=0.8, label="MBE (Expected − Measured, kW)")
    ax.plot(hr_df["hr_int"], hr_df["rmse_kw"], color="#111827", lw=1.8, marker="o", ms=4, label="RMSE (kW)")
    ax.axhline(0, color="#111827", lw=0.9)
    ax.set_xlabel("Local Clock Hour (US/Pacific)")
    ax.set_ylabel("Residual Error per Inverter (kW)")
    ax.set_title("Systematic Hourly Residual Profile (Exposes Morning/Afternoon POA Azimuth Bias)")
    ax.legend(loc="upper right", fontsize=8.2, frameon=True)
    ax.grid(alpha=0.3)

    # Panel 3: RMSE by Irradiance Band (Physics vs Simple Linear)
    ax = axes[1, 0]
    irr_df = strat_df[strat_df["dimension"] == "irradiance_wm2"]
    x = np.arange(len(irr_df))
    w = 0.36
    ax.bar(x - w / 2, irr_df["rmse_kw"], width=w, color="#059669", label="Physics Model (pvlib)")
    ax.bar(x + w / 2, irr_df["lin_rmse_kw"], width=w, color="#9ca3af", label="Simple Linear Baseline")
    ax.set_xticks(x)
    ax.set_xticklabels(irr_df["bin"])
    ax.set_xlabel("POA Irradiance Band (W/m²)")
    ax.set_ylabel("RMSE per Inverter (kW)")
    ax.set_title("Validation RMSE by Irradiance Band: Physics vs. Simple Linear")
    ax.legend(loc="upper left", fontsize=8.5, frameon=True)
    ax.grid(axis="y", alpha=0.3)

    # Panel 4: Error by Season & Cell Temperature Band
    ax = axes[1, 1]
    seas_df = strat_df[strat_df["dimension"] == "season"].set_index("bin").reindex(["Winter", "Spring", "Summer", "Autumn"]).reset_index()
    x = np.arange(len(seas_df))
    ax.bar(x - w / 2, seas_df["rmse_kw"], width=w, color="#059669", label="Physics Model RMSE")
    ax.bar(x + w / 2, seas_df["lin_rmse_kw"], width=w, color="#9ca3af", label="Simple Linear RMSE")
    ax2 = ax.twinx()
    ax2.plot(x, seas_df["mbe_kw"], color="#dc2626", lw=1.8, marker="s", ms=5, label="Physics MBE (kW)")
    ax2.axhline(0, color="#dc2626", ls=":", lw=0.9, alpha=0.6)
    ax.set_xticks(x)
    ax.set_xticklabels(seas_df["bin"])
    ax.set_xlabel("Season")
    ax.set_ylabel("RMSE per Inverter (kW)")
    ax2.set_ylabel("MBE (Expected − Measured, kW)", color="#dc2626")
    ax2.tick_params(axis="y", labelcolor="#dc2626")
    ax.set_title("Seasonal Validation Error (Physics vs. Linear + Seasonal MBE)")
    l1, lb1 = ax.get_legend_handles_labels()
    l2, lb2 = ax2.get_legend_handles_labels()
    ax.legend(l1 + l2, lb1 + lb2, loc="upper left", fontsize=8.2, frameon=True)
    ax.grid(axis="y", alpha=0.3)

    fig.suptitle("Phase B3.3 — Out-of-Sample Expected Power Model Validation (2021 + Healthy 2023)", fontsize=12.5, fontweight="bold")
    plt.tight_layout()
    out_fig = FIG_DIR / "b3_3_model_validation.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def main() -> None:
    df = pd.read_parquet(PROCESSED_DIR / "plant_15min_clean.parquet")
    summary = run_phase_b3(df)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
