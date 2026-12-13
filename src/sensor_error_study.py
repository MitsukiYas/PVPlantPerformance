"""Phase B5.3: Irradiance Sensor Alignment & Calibration Error Study (Thesis Connection).

Connects PVDAQ System 2107's real multi-year operational data directly to the
thesis alignment mechanism (+/- 0.5 deg tolerance) and EKO MS-80 ISO 9060:2018
Class A pyranometer (WRR calibration uncertainty < 0.7% at k=1.96, tilt
response < +/- 0.2%).

Crucially decomposes measured POA irradiance (full 100%-valid year 2020) into
physical Direct Normal (DNI), Diffuse Horizontal (DHI), and Ground-Reflected
components via iterative Erbs (1982) + Hay-Davies (1980) inversion so tilted
and azimuth-misaligned sensor simulations properly account for both direct beam
and anisotropic sky/ground diffuse irradiance.

Reads:  data/processed/plant_15min_modeled.parquet
        results/tables/b5_summary.json
Writes: results/tables/b5_3_sensor_error_cases.csv
        results/tables/b5_3_sensor_monthly_pr_bias.csv
        results/tables/b5_3_sensor_study_summary.json
        results/figures/b5_3_sensor_error_study.png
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
    from src.performance import DT_HOURS, GAMMA_DATASHEET, compute_iec_performance_metrics
    from src.units_time import (
        ARRAY_AZIMUTH,
        ARRAY_TILT,
        NUM_INVERTERS,
        PLANT_DC_KW,
        SITE_ALT_M,
        SITE_LAT,
        SITE_LON,
        SITE_TZ,
    )
except ImportError:
    from performance import DT_HOURS, GAMMA_DATASHEET, compute_iec_performance_metrics
    from units_time import (
        ARRAY_AZIMUTH,
        ARRAY_TILT,
        NUM_INVERTERS,
        PLANT_DC_KW,
        SITE_ALT_M,
        SITE_LAT,
        SITE_LON,
        SITE_TZ,
    )

warnings.filterwarnings("ignore", category=DeprecationWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "results" / "figures"
TABLE_DIR = PROJECT_ROOT / "results" / "tables"

GROUND_ALBEDO = 0.20


def decompose_poa_to_components(
    poa_meas: np.ndarray,
    solar_zenith: np.ndarray,
    solar_azimuth: np.ndarray,
    dni_extra: np.ndarray,
    doy: np.ndarray,
    ref_tilt: float = ARRAY_TILT,
    ref_azimuth: float = ARRAY_AZIMUTH,
    albedo: float = GROUND_ALBEDO,
    n_iter: int = 8,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Invert measured POA (at ref_tilt, ref_azimuth) into physical (GHI, DNI, DHI).

    Uses iterative fixed-point inversion coupled with Erbs (1982) diffuse
    fraction decomposition and Hay-Davies (1980) anisotropic transposition so
    that re-transposing (GHI, DNI, DHI) at (ref_tilt, ref_azimuth) reproduces
    poa_meas cleanly while preserving real cloudy vs. clear direct/diffuse splits!
    """
    zen = np.asarray(solar_zenith, dtype=float)
    az = np.asarray(solar_azimuth, dtype=float)
    poa = np.clip(np.asarray(poa_meas, dtype=float), 0.0, None)
    ext = np.asarray(dni_extra, dtype=float)

    cos_z = np.clip(np.cos(np.radians(zen)), 0.05, 1.0)
    aoi = pvlib.irradiance.aoi(ref_tilt, ref_azimuth, zen, az)
    cos_aoi = np.clip(np.cos(np.radians(aoi)), 0.0, 1.0)

    # Initial GHI guess scaled by geometric beam projection (capped reasonably near horizon)
    geom_ratio = np.clip(cos_aoi / cos_z, 0.35, 3.0)
    ghi = np.where((zen < 87.0) & (poa > 1.0), poa / np.where(poa > 50.0, geom_ratio, 1.0), poa)

    dni = np.zeros_like(poa)
    dhi = np.zeros_like(poa)
    active = (zen < 87.0) & (poa > 1.0)

    for _ in range(n_iter):
        # Erbs (1982) GHI -> DNI, DHI decomposition using exact day-of-year extraterrestrial radiation
        erbs_out = pvlib.irradiance.erbs(
            ghi=ghi,
            zenith=zen,
            datetime_or_doy=doy,
        )
        dni_e = np.where(active, erbs_out["dni"], 0.0)
        dhi_e = np.where(active, erbs_out["dhi"], 0.0)
        # Transpose back to reference array plane via Hay-Davies
        poa_re = pvlib.irradiance.get_total_irradiance(
            surface_tilt=ref_tilt,
            surface_azimuth=ref_azimuth,
            solar_zenith=zen,
            solar_azimuth=az,
            dni=dni_e,
            ghi=ghi,
            dhi=dhi_e,
            dni_extra=ext,
            albedo=albedo,
            model="haydavies",
        )["poa_global"]
        # Damped multiplicative update to converge poa_re -> poa_meas
        ratio = np.ones_like(poa)
        np.divide(poa, poa_re, out=ratio, where=active & (poa_re > 1.0))
        ratio = np.clip(ratio, 0.5, 2.0)
        ghi = np.where(active, ghi * (0.3 + 0.7 * ratio), 0.0)
        dni, dhi = dni_e, dhi_e

    # Final consistent Erbs pass
    erbs_final = pvlib.irradiance.erbs(ghi=ghi, zenith=zen, datetime_or_doy=doy)
    dni = np.where(active, erbs_final["dni"], 0.0)
    dhi = np.where(active, erbs_final["dhi"], 0.0)
    # Near sunset/sunrise (zen >= 87 deg), assign small residual POA as pure diffuse
    low_sun = (~active) & (poa > 0.0)
    dhi = np.where(low_sun, poa, dhi)
    ghi = np.where(low_sun, poa, ghi)
    return ghi, dni, dhi


def simulate_sensor_poa(
    ghi: np.ndarray,
    dni: np.ndarray,
    dhi: np.ndarray,
    solar_zenith: np.ndarray,
    solar_azimuth: np.ndarray,
    dni_extra: np.ndarray,
    tilt_deg: float,
    azimuth_deg: float,
    cal_bias_frac: float = 0.0,
    albedo: float = GROUND_ALBEDO,
) -> np.ndarray:
    """Simulate irradiance measured by a pyranometer at (tilt_deg, azimuth_deg) with calibration bias."""
    poa_total = pvlib.irradiance.get_total_irradiance(
        surface_tilt=tilt_deg,
        surface_azimuth=azimuth_deg,
        solar_zenith=solar_zenith,
        solar_azimuth=solar_azimuth,
        dni=dni,
        ghi=ghi,
        dhi=dhi,
        dni_extra=dni_extra,
        albedo=albedo,
        model="haydavies",
    )["poa_global"]
    return np.clip(np.asarray(poa_total, dtype=float) * (1.0 + cal_bias_frac), 0.0, None)


def run_sensor_error_study(df: pd.DataFrame, b5_summary: dict) -> dict:
    """Run Phase B5.3 sensor alignment & calibration sensitivity study on full-year 2020 data."""
    # Use full-year 2020 (12/12 valid months, 100.0% synchronized completeness, 1,485.4 MWh)
    sub = df[df["timestamp_local"].dt.year == 2020].copy()
    m_valid = (
        sub["is_daytime"]
        & sub["flag_poa_valid"]
        & sub["flag_temp_valid"]
        & sub["flag_wind_valid"]
        & (sub["n_inv_valid"] == NUM_INVERTERS)
        & (~sub["flag_elec_scada_dropout"])
    )

    midpoint = sub.index + pd.Timedelta(minutes=7.5)
    dni_extra = pvlib.irradiance.get_extra_radiation(midpoint).values
    zen = sub["solar_zenith_deg"].values
    az = sub["solar_azimuth_deg"].values
    poa_meas = sub["poa_irradiance_wm2"].fillna(0.0).values

    # Decompose measured 2020 POA into unbiased (GHI, DNI, DHI) sky components!
    # CRITICAL AUDIT FIX: System 2107's field POA sensor is empirically oriented ~187.5 deg W
    # (discovered in Phase B1/B3 audit). Inverting at its ACTUAL field azimuth (187.5 deg)
    # removes the pre-existing morning/afternoon skew so simulated azimuth errors (+9.3 deg W)
    # are NOT double-rotated!
    doy = midpoint.dayofyear.values
    OBSERVED_FIELD_SENSOR_AZ = 187.5
    ghi, dni, dhi = decompose_poa_to_components(
        poa_meas, zen, az, dni_extra, doy, ref_tilt=ARRAY_TILT, ref_azimuth=OBSERVED_FIELD_SENSOR_AZ
    )
    # Verify exact closure at the field sensor's own plane (25 deg, 187.5 deg)
    poa_field_check = simulate_sensor_poa(ghi, dni, dhi, zen, az, dni_extra, ARRAY_TILT, OBSERVED_FIELD_SENSOR_AZ, 0.0)
    closure_rmse = float(np.sqrt(np.mean((poa_field_check[m_valid.values] - poa_meas[m_valid.values]) ** 2)))
    diffuse_share_annual = float(np.sum(dhi[m_valid.values]) / max(np.sum(ghi[m_valid.values]), 1.0))

    # Reconstruct true ideal south-facing array POA (25 deg, 180 deg) as our zero-error baseline!
    poa_ref_ideal = simulate_sensor_poa(ghi, dni, dhi, zen, az, dni_extra, ARRAY_TILT, ARRAY_AZIMUTH, 0.0)
    poa_base = pd.Series(poa_ref_ideal, index=sub.index)
    t_cell = sub["t_cell_sapm_c"]
    p_plant = sub["inv_sum_clean_ac_power_kw"]
    t_cell_avg = 41.97

    base_ann = compute_iec_performance_metrics(
        p_plant, poa_base, PLANT_DC_KW, m_valid, cell_temp_c=t_cell, gamma_pdc=GAMMA_DATASHEET, t_ref_corr_c=t_cell_avg
    )

    # Monthly baseline PR_corr
    sub["month"] = sub["timestamp_local"].dt.month
    base_monthly = {}
    for mo in range(1, 13):
        mm = m_valid & (sub["month"] == mo)
        base_monthly[mo] = compute_iec_performance_metrics(
            p_plant, poa_base, PLANT_DC_KW, mm, cell_temp_c=t_cell, gamma_pdc=GAMMA_DATASHEET, t_ref_corr_c=t_cell_avg
        )["pr_corr"]

    # Case Matrix linking Thesis (EKO MS-80, +/-0.5 deg), IEC 61724-1 Class A (+/-1 deg tilt, +/-2 deg az),
    # and realistic field misalignments/calibration drifts (including System 2107's observed +9.3 deg az!)
    cases = [
        ("Reference (Ideal 25°, 180°, 0% cal)", "reference", 0.0, 0.0, 0.0),
        ("Thesis Tilt Tolerance (+0.5°)", "thesis_spec", +0.5, 0.0, 0.0),
        ("Thesis Tilt Tolerance (-0.5°)", "thesis_spec", -0.5, 0.0, 0.0),
        ("EKO MS-80 Cal Uncertainty (+0.7%, k=1.96)", "thesis_spec", 0.0, 0.0, +0.007),
        ("EKO MS-80 + Thesis Combined (+0.5°, +0.7% cal)", "thesis_spec", +0.5, 0.0, +0.007),
        ("EKO MS-80 5-yr Stability (+0.5% drift)", "thesis_spec", 0.0, 0.0, +0.005),
        ("IEC 61724-1 Class A Tilt (+1.0°)", "iec_class_a", +1.0, 0.0, 0.0),
        ("IEC 61724-1 Class A Tilt (-1.0°)", "iec_class_a", -1.0, 0.0, 0.0),
        ("IEC 61724-1 Class A Azimuth (+2.0°)", "iec_class_a", 0.0, +2.0, 0.0),
        ("Field Tilt Error (+3.0°)", "field_misalignment", +3.0, 0.0, 0.0),
        ("Field Tilt Error (-3.0°)", "field_misalignment", -3.0, 0.0, 0.0),
        ("Field Tilt Error (+5.0°)", "field_misalignment", +5.0, 0.0, 0.0),
        ("Field Tilt Error (-5.0°)", "field_misalignment", -5.0, 0.0, 0.0),
        ("Field Tilt Error (+10.0°)", "field_misalignment", +10.0, 0.0, 0.0),
        ("System 2107 Observed Azimuth (+9.3° W)", "field_misalignment", 0.0, +9.3, 0.0),
        ("Bad Calibration / Soiled Sensor (+3.0%)", "bad_calibration", 0.0, 0.0, +0.03),
        ("Bad Calibration / Soiled Sensor (-5.0%)", "bad_calibration", 0.0, 0.0, -0.05),
        ("Bad Calibration / Soiled Sensor (+5.0%)", "bad_calibration", 0.0, 0.0, +0.05),
        ("Severe Calibration Drift (+10.0%)", "bad_calibration", 0.0, 0.0, +0.10),
    ]

    case_rows = []
    monthly_bias_rows = []
    ann_energy_mwh = base_ann["e_ac_kwh"] / 1000.0

    for label, group, dtilt, daz, cal in cases:
        poa_sim = pd.Series(
            simulate_sensor_poa(ghi, dni, dhi, zen, az, dni_extra, ARRAY_TILT + dtilt, ARRAY_AZIMUTH + daz, cal),
            index=sub.index,
        )
        met = compute_iec_performance_metrics(
            p_plant, poa_sim, PLANT_DC_KW, m_valid, cell_temp_c=t_cell, gamma_pdc=GAMMA_DATASHEET, t_ref_corr_c=t_cell_avg
        )

        # Monthly PR_corr bias (in percentage points: (PR_sim - PR_ref) * 100)
        mo_errs = {}
        for mo in range(1, 13):
            mm = m_valid & (sub["month"] == mo)
            pr_m = compute_iec_performance_metrics(
                p_plant, poa_sim, PLANT_DC_KW, mm, cell_temp_c=t_cell, gamma_pdc=GAMMA_DATASHEET, t_ref_corr_c=t_cell_avg
            )["pr_corr"]
            err_pp = 100.0 * (pr_m - base_monthly[mo])
            mo_errs[mo] = round(err_pp, 3)
            monthly_bias_rows.append({"case": label, "group": group, "month": mo, "pr_corr_bias_pp": round(err_pp, 3)})

        ann_err_pp = 100.0 * (met["pr_corr"] - base_ann["pr_corr"])
        ann_rel_pct = 100.0 * (met["pr_corr"] / base_ann["pr_corr"] - 1.0)
        # Equivalent annual hidden/fabricated energy (MWh/yr) = |ann_rel_pct|/100 * 2020 annual plant energy
        equiv_ann_mwh = abs(ann_rel_pct) / 100.0 * ann_energy_mwh
        max_mo_abs_pp = max(abs(v) for v in mo_errs.values())
        winter_mo_pp = float(np.mean([mo_errs[12], mo_errs[1], mo_errs[2]]))
        summer_mo_pp = float(np.mean([mo_errs[6], mo_errs[7], mo_errs[8]]))
        # Equivalent peak-month hidden energy (annualized rate if that month's bias masks a fault!)
        max_mo_rel_pct = 100.0 * (max_mo_abs_pp / (100.0 * base_ann["pr_corr"]))

        # Also compute 15-min sub-daily POA distortion RMSE (W/m2 & % of 1000 W/m2) — crucial for azimuth errors
        # which largely cancel in daily/annual totals yet wreck 15-min expected-power modeling!
        m_hi = m_valid.values & (poa_ref_ideal >= 100.0)
        subdaily_poa_rmse_wm2 = float(np.sqrt(np.mean((poa_sim.values[m_hi] - poa_ref_ideal[m_hi]) ** 2)))
        subdaily_poa_p95_abs_pct = float(np.percentile(np.abs(poa_sim.values[m_hi] - poa_ref_ideal[m_hi]) / poa_ref_ideal[m_hi], 95) * 100.0)

        case_rows.append(
            {
                "case": label,
                "group": group,
                "delta_tilt_deg": dtilt,
                "delta_azimuth_deg": daz,
                "cal_bias_pct": round(cal * 100.0, 2),
                "annual_pr": round(met["pr"], 4),
                "annual_pr_corr": round(met["pr_corr"], 4),
                "annual_pr_bias_pp": round(ann_err_pp, 3),
                "annual_rel_error_pct": round(ann_rel_pct, 2),
                "winter_avg_bias_pp": round(winter_mo_pp, 3),
                "summer_avg_bias_pp": round(summer_mo_pp, 3),
                "max_monthly_abs_bias_pp": round(max_mo_abs_pp, 3),
                "max_monthly_rel_error_pct": round(max_mo_rel_pct, 2),
                "subdaily_poa_rmse_wm2": round(subdaily_poa_rmse_wm2, 1),
                "subdaily_poa_p95_err_pct": round(subdaily_poa_p95_abs_pct, 2),
                "equiv_annual_mwh_masked": round(equiv_ann_mwh, 2),
                "equiv_inverters_masked": round(equiv_ann_mwh / (ann_energy_mwh / NUM_INVERTERS), 2),
            }
        )

    cases_df = pd.DataFrame(case_rows)
    monthly_df = pd.DataFrame(monthly_bias_rows)

    # Compare sensor errors directly against real fault losses from Phase B5.2!
    avg_ann_fault_mwh = b5_summary["avg_annual_fault_loss_mwh_per_yr"]
    avg_inv_yr_mwh = ann_energy_mwh / NUM_INVERTERS  # ~61.9 MWh/yr per inverter
    single_string_yr_mwh = avg_inv_yr_mwh / 6.0      # ~10.3 MWh/yr per string (1 of 144 plant strings!)
    worst_inv_ann_loss_mwh = b5_summary["top_6_inverters"][0]["total_lost_mwh"] / 5.85  # ~9.9 MWh/yr

    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    cases_df.to_csv(TABLE_DIR / "b5_3_sensor_error_cases.csv", index=False)
    monthly_df.to_csv(TABLE_DIR / "b5_3_sensor_monthly_pr_bias.csv", index=False)

    fig_path = plot_b5_3_sensor_study(cases_df, monthly_df, avg_ann_fault_mwh, avg_inv_yr_mwh, single_string_yr_mwh)

    summary = {
        "reference_year": 2020,
        "reference_plant_energy_mwh": round(ann_energy_mwh, 1),
        "reference_annual_pr_corr": round(base_ann["pr_corr"], 4),
        "poa_decomposition_closure_rmse_wm2": round(closure_rmse, 2),
        "annual_diffuse_fraction_dhi_over_ghi": round(diffuse_share_annual, 3),
        "real_fault_benchmarks_from_b5_2": {
            "plant_avg_annual_fault_loss_mwh_yr": round(avg_ann_fault_mwh, 2),
            "one_full_inverter_annual_mwh_yr": round(avg_inv_yr_mwh, 2),
            "one_string_annual_mwh_yr": round(single_string_yr_mwh, 2),
            "worst_inverter_avg_annual_loss_mwh_yr": round(worst_inv_ann_loss_mwh, 2),
        },
        "key_cases": cases_df[
            cases_df["case"].isin(
                [
                    "Thesis Tilt Tolerance (+0.5°)",
                    "EKO MS-80 Cal Uncertainty (+0.7%, k=1.96)",
                    "EKO MS-80 + Thesis Combined (+0.5°, +0.7% cal)",
                    "IEC 61724-1 Class A Tilt (+1.0°)",
                    "Field Tilt Error (+5.0°)",
                    "Field Tilt Error (-5.0°)",
                    "System 2107 Observed Azimuth (+9.3° W)",
                    "Bad Calibration / Soiled Sensor (+5.0%)",
                    "Severe Calibration Drift (+10.0%)",
                ]
            )
        ].to_dict(orient="records"),
        "figure": str(fig_path.relative_to(PROJECT_ROOT)),
    }
    with open(TABLE_DIR / "b5_3_sensor_study_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return summary


def plot_b5_3_sensor_study(
    cases_df: pd.DataFrame,
    monthly_df: pd.DataFrame,
    avg_ann_fault_mwh: float,
    avg_inv_yr_mwh: float,
    single_string_yr_mwh: float,
) -> Path:
    """2-panel publication figure connecting EKO MS-80 & +/-0.5 deg thesis spec to real plant fault losses."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0, 5.8), gridspec_kw={"width_ratios": [1.15, 1.0]})

    # Left panel: Monthly PR_corr bias (pp) across Jan-Dec 2020 -> exposes seasonal tilt seesaw vs flat cal shift!
    plot_specs = [
        ("Thesis Tilt Tolerance (+0.5°)", "#059669", "-", "o", 2.0),
        ("IEC 61724-1 Class A Tilt (+1.0°)", "#10b981", "--", "^", 1.5),
        ("Field Tilt Error (+5.0°)", "#d97706", "-", "s", 2.0),
        ("Field Tilt Error (-5.0°)", "#f59e0b", "--", "s", 1.7),
        ("System 2107 Observed Azimuth (+9.3° W)", "#7c3aed", "-.", "d", 1.8),
        ("Bad Calibration / Soiled Sensor (+5.0%)", "#dc2626", "-", "x", 2.0),
    ]
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    for lbl, col, ls, mk, lw in plot_specs:
        sub = monthly_df[monthly_df["case"] == lbl].sort_values("month")
        ax1.plot(sub["month"], sub["pr_corr_bias_pp"], color=col, ls=ls, marker=mk, ms=4.5, lw=lw, label=lbl)
    ax1.axhline(0, color="#111827", lw=0.9)
    ax1.axhspan(-0.5, 0.5, color="#d1fae5", alpha=0.45, label="±0.5 pp negligible error band")
    ax1.set_xticks(range(1, 13))
    ax1.set_xticklabels(month_names)
    ax1.set_ylim(-5.0, 7.2)
    ax1.set_ylabel("Monthly PR_corr Distortion (percentage points)")
    ax1.set_xlabel("Calendar Month (2020 Real Weather — Direct + Diffuse Transposition)")
    ax1.set_title("Monthly PR Bias: Seasonal Tilt Seesaw vs. Flat Calibration Shift")
    ax1.legend(loc="upper center", ncol=2, fontsize=7.4, frameon=True)
    ax1.grid(alpha=0.3)

    # Right panel: Worst-Month Absolute PR Bias (pp) vs Real Plant Fault Thresholds!
    # Comparing worst-month |PR bias| makes tilt errors (which cancel annually between winter & summer!)
    # directly comparable to monthly O&M monitoring where a +5 deg tilt creates +/-3.5 pp winter/summer swings!
    bar_cases = [
        ("Thesis Tilt\n(±0.5°)", "Thesis Tilt Tolerance (+0.5°)", "#059669"),
        ("EKO MS-80\nCal (±0.7%)", "EKO MS-80 Cal Uncertainty (+0.7%, k=1.96)", "#047857"),
        ("Thesis +\nMS-80 Comb.", "EKO MS-80 + Thesis Combined (+0.5°, +0.7% cal)", "#10b981"),
        ("IEC Class A\nTilt (±1.0°)", "IEC 61724-1 Class A Tilt (+1.0°)", "#2563eb"),
        ("Field Tilt\n(+3.0°)", "Field Tilt Error (+3.0°)", "#f59e0b"),
        ("Field Tilt\n(+5.0°)", "Field Tilt Error (+5.0°)", "#d97706"),
        ("Sys 2107\nAz (+9.3°)", "System 2107 Observed Azimuth (+9.3° W)", "#7c3aed"),
        ("Bad Cal\n(+5.0%)", "Bad Calibration / Soiled Sensor (+5.0%)", "#dc2626"),
        ("Severe Drift\n(+10.0%)", "Severe Calibration Drift (+10.0%)", "#991b1b"),
    ]
    c_idx = cases_df.set_index("case")
    x = np.arange(len(bar_cases))
    ann_abs = [abs(float(c_idx.loc[k, "annual_pr_bias_pp"])) for _, k, _ in bar_cases]
    max_mo = [float(c_idx.loc[k, "max_monthly_abs_bias_pp"]) for _, k, _ in bar_cases]
    cols = [c for _, _, c in bar_cases]

    w = 0.38
    ax2.bar(x - w / 2, ann_abs, width=w, color=cols, alpha=0.92, label="Annual |PR Bias| (pp)")
    ax2.bar(x + w / 2, max_mo, width=w, color=cols, alpha=0.45, hatch="//", edgecolor="#111827", lw=0.6, label="Worst-Month |PR Bias| (pp)")

    # Overlay real System 2107 fault magnitudes expressed in plant PR percentage points!
    # 1 full inverter offline = 1/24 of plant = 4.17% of PR (~3.36 pp of 0.806 PR!)
    one_inv_pp = 100.0 * 0.8065 / NUM_INVERTERS
    avg_fault_pp = 100.0 * 0.8065 * (avg_ann_fault_mwh / 1485.4)
    ax2.axhline(one_inv_pp, color="#dc2626", ls="--", lw=1.3, label=f"1 Full Inverter Offline ({one_inv_pp:.1f} pp ≈ {avg_inv_yr_mwh:.0f} MWh/yr)")
    ax2.axhline(avg_fault_pp, color="#111827", ls=":", lw=1.4, label=f"Plant Avg Annual Fault Loss ({avg_fault_pp:.1f} pp ≈ {avg_ann_fault_mwh:.0f} MWh/yr)")

    ax2.set_xticks(x)
    ax2.set_xticklabels([lbl for lbl, _, _ in bar_cases], rotation=28, ha="right", fontsize=8.0)
    ax2.set_ylabel("PR_corr Distortion Magnitude (percentage points)")
    ax2.set_title("Sensor Error vs. Real Plant Fault Magnitudes (Can Sensor Error Hide a Fault?)")
    ax2.legend(loc="upper left", fontsize=7.6, frameon=True)
    ax2.grid(axis="y", alpha=0.3)

    fig.suptitle(
        "Phase B5.3 — Thesis Sensor Error Study: EKO MS-80 & ±0.5° Alignment Tolerance on Real PVDAQ 2107 Data (2020)",
        fontsize=12.0,
        fontweight="bold",
    )
    plt.tight_layout()
    out_fig = FIG_DIR / "b5_3_sensor_error_study.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def main() -> None:
    df = pd.read_parquet(PROCESSED_DIR / "plant_15min_modeled.parquet")
    with open(TABLE_DIR / "b5_summary.json", encoding="utf-8") as f:
        b5_summary = json.load(f)
    summary = run_sensor_error_study(df, b5_summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
