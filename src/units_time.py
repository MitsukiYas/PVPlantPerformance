"""Phase B1.1 (sample week) & B1.2: Unit conversions, timezone/DST handling,
clear-sky alignment verification, and 15-minute common-grid alignment.

Reads the 4 raw Parquet tables produced by src/download.py, converts imperial
units to SI (degF -> degC, mph -> m/s), aligns all signals to a common
15-minute left-labeled US/Pacific grid (with UTC timestamps preserved),
computes pvlib solar position and clear-sky POA at interval midpoints
(t + 7.5 min), generates validation figures, and writes:
    data/processed/plant_15min_si.parquet
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import duckdb
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pvlib

warnings.filterwarnings("ignore", category=DeprecationWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_PQ_DIR = PROJECT_ROOT / "data" / "processed" / "raw_parquet"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "results" / "figures"
TABLE_DIR = PROJECT_ROOT / "results" / "tables"

# System 2107 ("Farm Solar Array") physical parameters
SITE_LAT = 38.996306
SITE_LON = -122.134111
SITE_ALT_M = 10.0
SITE_TZ = "US/Pacific"
ARRAY_TILT = 25.0
ARRAY_AZIMUTH = 180.0
NUM_INVERTERS = 24
INVERTER_DC_KW = 37.2  # 120 modules * 310 W (verified empirically across all 24 inverters)
PLANT_DC_KW = NUM_INVERTERS * INVERTER_DC_KW  # 892.8 kW DC


def fahrenheit_to_celsius(temp_f: pd.Series) -> pd.Series:
    """Convert temperature from degrees Fahrenheit to degrees Celsius."""
    return (temp_f - 32.0) * (5.0 / 9.0)


def mph_to_ms(speed_mph: pd.Series) -> pd.Series:
    """Convert wind speed from miles per hour to meters per second."""
    return speed_mph * 0.44704


def localize_pacific_left(naive_ts: pd.Series | pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Localize naive US/Pacific timestamps safely across DST transitions.

    Raw PVDAQ CSVs skip the nonexistent spring-forward hour (02:00-02:59) and
    contain a single pass through the ambiguous fall-back hour (01:00-01:59,
    nighttime). Setting ambiguous=False assigns the fall-back pass to PST
    (UTC-8) deterministically; nonexistent='NaT' guards against any malformed
    spring-forward entries.
    """
    idx = pd.DatetimeIndex(naive_ts)
    return idx.tz_localize(SITE_TZ, ambiguous=False, nonexistent="NaT")


def build_aligned_15min_si() -> tuple[pd.DataFrame, dict]:
    """Load raw Parquet files, convert to SI, and align onto a common 15-min left-labeled grid."""
    con = duckdb.connect()

    # 1. Aggregate 5-min electrical data to 15-min left-labeled bins [T, T+15min)
    elec_cols = [
        c[0]
        for c in con.execute(
            f"DESCRIBE SELECT * FROM read_parquet('{(RAW_PQ_DIR / 'electrical_raw.parquet').as_posix()}')"
        ).fetchall()
        if c[0] != "measured_on"
    ]
    avg_exprs = ", ".join([f'AVG("{c}") AS "{c}"' for c in elec_cols])
    elec_15 = con.execute(
        f"""
        SELECT time_bucket(INTERVAL '15 minutes', measured_on) AS measured_on,
               COUNT(*) AS n_elec_5m,
               {avg_exprs}
        FROM read_parquet('{(RAW_PQ_DIR / 'electrical_raw.parquet').as_posix()}')
        GROUP BY 1
        ORDER BY 1
        """
    ).df()

    # 2. Aggregate 5-min irradiance data to 15-min left-labeled bins [T, T+15min)
    irr_15 = con.execute(
        f"""
        SELECT time_bucket(INTERVAL '15 minutes', measured_on) AS measured_on,
               COUNT(*) AS n_irr_5m,
               AVG(poa_irradiance_wm2) AS poa_irradiance_wm2
        FROM read_parquet('{(RAW_PQ_DIR / 'irradiance_raw.parquet').as_posix()}')
        GROUP BY 1
        ORDER BY 1
        """
    ).df()

    # 3. Load 15-min environment data and convert imperial units to SI
    env_15 = con.execute(
        f"""
        SELECT time_bucket(INTERVAL '15 minutes', measured_on) AS measured_on,
               AVG(ambient_temp_f) AS ambient_temp_f,
               AVG(wind_speed_mph) AS wind_speed_mph,
               AVG(wind_direction_deg) AS wind_direction_deg
        FROM read_parquet('{(RAW_PQ_DIR / 'environment_raw.parquet').as_posix()}')
        GROUP BY 1
        ORDER BY 1
        """
    ).df()
    env_15["ambient_temp_c"] = fahrenheit_to_celsius(env_15["ambient_temp_f"])
    env_15["wind_speed_ms"] = mph_to_ms(env_15["wind_speed_mph"])
    env_15 = env_15.drop(columns=["ambient_temp_f", "wind_speed_mph"])

    # 4. Load 15-min revenue meter data (already kW average power, left-labeled)
    meter_15 = con.execute(
        f"""
        SELECT time_bucket(INTERVAL '15 minutes', measured_on) AS measured_on,
               AVG(meter_ac_power_kw) AS meter_ac_power_kw
        FROM read_parquet('{(RAW_PQ_DIR / 'meter_15m_raw.parquet').as_posix()}')
        GROUP BY 1
        ORDER BY 1
        """
    ).df()
    con.close()

    # Localize each table to US/Pacific and convert index to UTC for unambiguous joins
    def to_utc_indexed(df: pd.DataFrame) -> pd.DataFrame:
        loc_idx = localize_pacific_left(df["measured_on"])
        valid = loc_idx.notna()
        out = df.loc[valid].drop(columns=["measured_on"]).copy()
        out.index = loc_idx[valid].tz_convert("UTC")
        out.index.name = "timestamp_utc"
        # Drop any duplicate UTC index if fall-back collapsed
        out = out[~out.index.duplicated(keep="first")]
        return out

    elec_u = to_utc_indexed(elec_15)
    irr_u = to_utc_indexed(irr_15)
    env_u = to_utc_indexed(env_15)
    meter_u = to_utc_indexed(meter_15)

    # Common continuous 15-min UTC grid covering the electrical operating span (2017-11-01 to 2023-11-07)
    t_start = elec_u.index.min()
    t_end = elec_u.index.max()
    full_grid = pd.date_range(start=t_start, end=t_end, freq="15min", tz="UTC", name="timestamp_utc")

    df = pd.DataFrame(index=full_grid)
    df = df.join(irr_u, how="left")
    df = df.join(env_u, how="left")
    df = df.join(meter_u, how="left")
    df = df.join(elec_u, how="left")

    df["n_elec_5m"] = df["n_elec_5m"].fillna(0).astype("int8")
    df["n_irr_5m"] = df["n_irr_5m"].fillna(0).astype("int8")

    # Add local US/Pacific naive timestamp column for convenient grouping/plotting
    local_idx = df.index.tz_convert(SITE_TZ)
    df.insert(0, "timestamp_local", local_idx.tz_localize(None))

    # Compute solar position & clear-sky POA at 15-min interval midpoint (T + 7.5 min)
    # because timestamps are left-labeled ("L"): [T, T + 15 min)
    midpoint_idx = df.index + pd.Timedelta(minutes=7.5)
    site = pvlib.location.Location(SITE_LAT, SITE_LON, tz=SITE_TZ, altitude=SITE_ALT_M)
    solpos = site.get_solarposition(midpoint_idx)
    clearsky = site.get_clearsky(midpoint_idx, model="ineichen")
    dni_extra = pvlib.irradiance.get_extra_radiation(midpoint_idx)
    poa_cs = pvlib.irradiance.get_total_irradiance(
        surface_tilt=ARRAY_TILT,
        surface_azimuth=ARRAY_AZIMUTH,
        solar_zenith=solpos["apparent_zenith"],
        solar_azimuth=solpos["azimuth"],
        dni=clearsky["dni"],
        ghi=clearsky["ghi"],
        dhi=clearsky["dhi"],
        dni_extra=dni_extra,
        model="haydavies",
    )
    aoi = pvlib.irradiance.aoi(
        surface_tilt=ARRAY_TILT,
        surface_azimuth=ARRAY_AZIMUTH,
        solar_zenith=solpos["apparent_zenith"],
        solar_azimuth=solpos["azimuth"],
    )

    df["solar_zenith_deg"] = solpos["apparent_zenith"].values.astype("float32")
    df["solar_elevation_deg"] = solpos["apparent_elevation"].values.astype("float32")
    df["solar_azimuth_deg"] = solpos["azimuth"].values.astype("float32")
    df["aoi_deg"] = aoi.values.astype("float32")
    df["ghi_clearsky_wm2"] = clearsky["ghi"].values.astype("float32")
    df["dni_clearsky_wm2"] = clearsky["dni"].values.astype("float32")
    df["dhi_clearsky_wm2"] = clearsky["dhi"].values.astype("float32")
    df["poa_clearsky_wm2"] = poa_cs["poa_global"].values.astype("float32")

    # Compute plant aggregate inverter AC power (only where at least 1 inverter reports)
    inv_p_cols = [f"inv_{i:02d}_ac_power_kw" for i in range(1, NUM_INVERTERS + 1)]
    df["n_inv_reporting"] = df[inv_p_cols].notna().sum(axis=1).astype("int8")
    df["inv_sum_ac_power_kw"] = df[inv_p_cols].sum(axis=1, min_count=1)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PROCESSED_DIR / "plant_15min_si.parquet"
    df.to_parquet(out_path, compression="zstd")

    summary = {
        "output_file": str(out_path.relative_to(PROJECT_ROOT)),
        "n_rows": int(len(df)),
        "n_cols": int(df.shape[1]),
        "utc_start": str(df.index.min()),
        "utc_end": str(df.index.max()),
        "local_start": str(df["timestamp_local"].min()),
        "local_end": str(df["timestamp_local"].max()),
        "size_mb": round(out_path.stat().st_size / 1e6, 2),
        "conversions": {
            "ambient_temp_f -> ambient_temp_c": "(T_F - 32) * 5/9",
            "wind_speed_mph -> wind_speed_ms": "v_mph * 0.44704",
            "power_vs_energy": "All power signals (inv_XX_ac_power_kw, meter_ac_power_kw) verified as average kW power; 15-min energy (kWh) = P_kW * 0.25 h",
            "timezone": "US/Pacific (DST-aware PST8PDT), stored on continuous 15-min UTC grid",
            "interval_label": "Left-labeled [T, T+15min); solar position and clear-sky POA evaluated at midpoint T + 7.5 min",
        },
    }
    return df, summary


def plot_b1_1_sample_week(df: pd.DataFrame) -> Path:
    """Task B1.1: Plot one clean week of operational signals (June 25 - July 1, 2022)."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    sub = df.tz_convert(SITE_TZ).loc["2022-06-25":"2022-07-01"].copy()
    sub.index = sub.index.tz_localize(None)

    fig, axes = plt.subplots(3, 1, figsize=(13, 8.5), sharex=True)

    # Panel 1: POA irradiance vs clear-sky
    axes[0].plot(sub.index, sub["poa_irradiance_wm2"], label="Measured POA", color="#d97706", lw=1.4)
    axes[0].plot(sub.index, sub["poa_clearsky_wm2"], label="pvlib Clear-Sky POA (Ineichen + Hay-Davies)", color="#2563eb", lw=1.0, ls="--", alpha=0.8)
    axes[0].set_ylabel("Irradiance (W/m²)")
    axes[0].set_title("PVDAQ System 2107 — Sample Operational Week (2022-06-25 to 2022-07-01)")
    axes[0].legend(loc="upper right", frameon=True)
    axes[0].grid(alpha=0.3)

    # Panel 2: Plant AC power (sum of inverters vs revenue meter)
    axes[1].plot(sub.index, sub["inv_sum_ac_power_kw"], label="Sum of 24 Inverters (kW)", color="#059669", lw=1.5)
    axes[1].plot(sub.index, sub["meter_ac_power_kw"], label="Revenue Meter (kW)", color="#111827", lw=1.1, ls="--", alpha=0.85)
    axes[1].axhline(720.0, color="#dc2626", lw=0.9, ls=":", label="Max AC Ceiling (24 × 30 kW = 720 kW)")
    axes[1].set_ylabel("AC Power (kW)")
    axes[1].legend(loc="upper right", frameon=True)
    axes[1].grid(alpha=0.3)

    # Panel 3: Ambient temperature & wind speed (SI)
    ax3 = axes[2]
    ax3.plot(sub.index, sub["ambient_temp_c"], label="Ambient Temp (°C)", color="#dc2626", lw=1.3)
    ax3.set_ylabel("Ambient Temp (°C)", color="#dc2626")
    ax3.tick_params(axis="y", labelcolor="#dc2626")
    ax3.grid(alpha=0.3)

    ax3b = ax3.twinx()
    ax3b.plot(sub.index, sub["wind_speed_ms"], label="Wind Speed (m/s)", color="#0284c7", lw=1.1, alpha=0.75)
    ax3b.set_ylabel("Wind Speed (m/s)", color="#0284c7")
    ax3b.tick_params(axis="y", labelcolor="#0284c7")

    lines1, labels1 = ax3.get_legend_handles_labels()
    lines2, labels2 = ax3b.get_legend_handles_labels()
    ax3.legend(lines1 + lines2, labels1 + labels2, loc="upper right", frameon=True)
    ax3.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    ax3.set_xlabel("Local Time (US/Pacific)")

    plt.tight_layout()
    out_fig = FIG_DIR / "b1_1_sample_week.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def plot_b1_2_clearsky_validation(df: pd.DataFrame) -> Path:
    """Task B1.2: Validate timezone (DST), midpoint alignment, and sensor synchronization across 4 seasons."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    local_df = df.tz_convert(SITE_TZ)

    # Representative clear days across all 4 seasons (both PST winter and PDT summer!)
    sample_days = [
        ("Winter (PST, UTC-8)", "2021-01-18"),
        ("Spring (PDT, UTC-7)", "2021-04-18"),
        ("Summer (PDT, UTC-7)", "2022-07-01"),
        ("Autumn (PDT, UTC-7)", "2022-10-12"),
    ]

    fig, axes = plt.subplots(2, 2, figsize=(13, 8.2), sharey=True)
    axes = axes.ravel()

    for ax, (season_lbl, day_str) in zip(axes, sample_days):
        day = local_df.loc[day_str]
        hrs = day.index.hour + day.index.minute / 60.0

        ax.plot(hrs, day["poa_irradiance_wm2"], label="Measured POA (15-min)", color="#d97706", lw=2.0)
        ax.plot(hrs, day["poa_clearsky_wm2"], label="pvlib Clear-Sky POA (US/Pacific, T+7.5m)", color="#2563eb", lw=1.6, ls="--")

        # Scale plant AC power to compare shape/timing against clear sky
        p_scaled = day["inv_sum_ac_power_kw"] / PLANT_DC_KW * 1000.0
        ax.plot(hrs, p_scaled, label="Scaled Plant AC Power (P_ac / P_dc × 1000)", color="#059669", lw=1.3, alpha=0.85)

        # Annotate solar noon alignment (nan-safe!)
        t_pk_cs = hrs[int(np.nanargmax(day["poa_clearsky_wm2"].values))]
        t_pk_meas = hrs[int(np.nanargmax(day["poa_irradiance_wm2"].values))]
        ax.axvline(t_pk_cs, color="#2563eb", ls=":", lw=1.0, alpha=0.7)
        ax.set_title(f"{season_lbl} — {day_str}\nPeak: CS {t_pk_cs:.2f}h vs Meas {t_pk_meas:.2f}h")
        ax.set_xlim(5, 21)
        ax.set_ylim(-20, 1200)
        ax.set_xlabel("Local Clock Hour (US/Pacific)")
        ax.grid(alpha=0.3)

    axes[0].set_ylabel("Irradiance / Scaled Power (W/m²)")
    axes[2].set_ylabel("Irradiance / Scaled Power (W/m²)")
    axes[0].legend(loc="upper left", fontsize=8.5, frameon=True)

    fig.suptitle(
        "Phase B1.2 — Clear-Sky & Timezone/DST Alignment Validation (US/Pacific, Left-Labeled 15-min)",
        fontsize=12.5,
        fontweight="bold",
    )
    plt.tight_layout()
    out_fig = FIG_DIR / "b1_2_clearsky_time_validation.png"
    fig.savefig(out_fig, dpi=150)
    plt.close(fig)
    return out_fig


def main() -> None:
    df, summary = build_aligned_15min_si()
    fig1 = plot_b1_1_sample_week(df)
    fig2 = plot_b1_2_clearsky_validation(df)
    summary["figures"] = [
        str(fig1.relative_to(PROJECT_ROOT)),
        str(fig2.relative_to(PROJECT_ROOT)),
    ]
    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    with open(TABLE_DIR / "b1_2_alignment_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
