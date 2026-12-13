# Data Quality, Alignment & Sensor Audit Report (Phase B1)

Documents the ingestion (`src/download.py`), unit/time alignment (`src/units_time.py`), and non-destructive quality flagging (`src/cleaning.py`) of the base 2017–2023 NREL PVDAQ dataset for **System 2107 (*Farm Solar Array*)**.

---

## 1. Raw Data Ingestion & Parquet Conversion (Task B1.1)

Four base CSV files were downloaded from OEDI S3 (`s3://oedi-data-lake/pvdaq/2023-solar-data-prize/2107_OEDI/data/`) and retained unmodified in `data/raw/`. Per the official `2025-02-17` changelog, `2107_electrical_data_v1.csv` was selected over the superseded `2107_electrical_data.csv` (which had a typo header `inv_15_ac_power_iinv_149653`). Exact row counts matched 100% between CSV and Parquet across all four files, with **0 duplicate timestamps** in any raw file.

| Stream | Raw CSV File | Native Step | Date Range (Local) | Rows (CSV = Parquet) | Cols | CSV → Parquet Size |
|---|---|---:|---|---:|---:|---:|
| Electrical | `2107_electrical_data_v1.csv` | 5 min | `2017-11-01` – `2023-11-07` | `632,952` | `120` | `438.57 → 104.52 MB` (4.2×) |
| Irradiance | `2107_irradiance_data.csv` | 5 min | `2017-11-01` – `2023-11-01` | `531,019` | `2` | `13.99 → 2.45 MB` (5.7×) |
| Environment | `2107_environment_data.csv` | 15 min* | `2017-12-01` – `2023-10-31` | `206,008` | `4` | `7.70 → 0.92 MB` (8.4×) |
| Revenue Meter | `2107_meter_15m_data.csv` | 15 min | `2017-01-01` – `2023-11-09` | `240,062` | `2` | `6.32 → 1.01 MB` (6.3×) |

*\*Visual inspection (`results/figures/b1_1_sample_week.png`) shows ambient temperature and wind speed exhibit hourly step changes sampled onto 15-min timestamps, and wind speed has a sensor floor at `1.0 mph` (`0.447 m/s`).*

> **Schema discrepancy vs. metadata JSON:** `2107_system_metadata.json` lists 120 inverter channels (24 × 5), but **`inv_05_dc_voltage_v` is absent** from `2107_electrical_data_v1.csv` (119 inverter channels + `measured_on` = 120 columns). `inv_05` still has valid `ac_power`, `ac_voltage`, `ac_current`, and `dc_current`.

---

## 2. Units, Timezone/DST & Clear-Sky Alignment (Task B1.2)

### 2.1 Unit Conversions & Power vs. Energy Check
| Signal | Raw Unit | Target SI Unit | Conversion / Verification |
|---|---|---|---|
| `ambient_temp_c` | `°F` | `°C` | $(T_F - 32) \times 5/9$ (range `-4.8 °C` to `+46.4 °C`) |
| `wind_speed_ms` | `mph` | `m/s` | $v_{\text{mph}} \times 0.44704$ (range `0.45 m/s` floor to `13.8 m/s`) |
| `poa_irradiance_wm2` | `W/m²` | `W/m²` | Verified average irradiance (`0` to `1400 W/m²`) |
| `inv_XX_ac_power_kw` | `kW` | `kW` | Verified **average AC power** (clips flat at `30.0 kW`, matching ABB TRIO-27.6 max AC spec) |
| `meter_ac_power_kw` | `kW` | `kW` | Verified **average AC power** (matches `sum(inv_XX_ac_power_kw)` up to `~708 kW`); 15-min energy = $P_{\text{kW}} \times 0.25\text{ h}$ |

### 2.2 Timezone, DST & Timestamp Convention Verification
1. **Timezone (`US/Pacific`, DST-aware `PST8PDT`):** Confirmed empirically via both (a) 1-hour spring-forward timestamp jumps in March (`dt = 3900 s` in 5-min data, `4500 s` in 15-min data) and (b) `pvlib` clear-sky POA alignment across Winter (PST, UTC-8) and Spring/Summer/Autumn (PDT, UTC-7). Under a fixed-PST hypothesis, summer solar noon shifts by `+70 min` (`r = 0.85`), whereas under `US/Pacific` all four seasons align to the exact 15-minute peak (`results/figures/b1_2_clearsky_time_validation.png`).
2. **Synchronization between electrical & irradiance:** Cloud-transient first-difference cross-correlation ($\text{corr}(\Delta P_{\text{inv}}, \Delta G_{\text{POA}})$ across Spring 2021) peaks sharply at **lag = 0 min (`r = 0.912`)** versus `-0.22` at ±5 min—proving zero clock offset between the weather station and inverter loggers.
3. **Left-labeled (`"L"`) 15-min aggregation:** Comparing 5-min inverter sums resampled to 15-min against the 15-min revenue meter confirms left-labeled bins `[T, T+15min)` achieve `r = 0.9854, MAD = 6.67 kW`, outperforming right-labeled `(T-15min, T]` (`MAD = 17.79 kW`). Accordingly, `pvlib` solar position and clear-sky POA are evaluated at **interval midpoint `T + 7.5 min`**.
4. **Master grid:** `data/processed/plant_15min_clean.parquet` spans **`2017-11-01 00:00` to `2023-11-07 23:45` local (`211,012` continuous 15-min UTC intervals, `84.28 MB`)**.

---

## 3. Empirical Inverter Capacity & Stringing Verification

Although `2107_system_metadata.json` lists unlinked module blocks of `120` (×19), `160` (×1), `200` (×1), and `80` (×3) modules (`inverter_id = "None"`), operational data from 2018–2023 proves that **all 24 inverters have identical installed DC capacity (`120 modules = 37.2 kW DC` each)**:
- Every inverter (`inv_01` through `inv_24`) clips flat at `30.00 kW AC` (`p99.9 = 29.96–30.00 kW`).
- Across each inverter's healthiest year, moderate-irradiance slopes (`POA ∈ [350, 550] W/m²`) normalize to **`116–123` modules** for every single inverter (total = `2,880 modules = 892.8 kW DC`).
- Healthy clear-day operating DC points sit at **$V_{\text{DC}} \approx 680\text{ V}$** and **$I_{\text{DC}} \approx 32.2\text{ A}$** (`~21.5 kW` at moderate morning sun), with visibly faulted inverters dropping in exact `1/6` current steps (`26.8 A` = 5/6 strings, `21.4 A` = 4/6 strings) at unchanged `~682 V`. This identifies the electrical stringing as **`20 modules/string × 6 parallel strings = 120 modules (37.2 kW DC)` per inverter** (`DC/AC = 1.35` nominal / `1.24` at 30 kW max).

---

## 4. Non-Destructive Quality Flags & Exclusion Criteria (Task B1.3)

Raw/SI measurements are **never deleted or overwritten**; instead, explicit boolean flags are appended in `plant_15min_clean.parquet`. Critically, **daytime zero inverter power (`flag_inv_XX_zero_day`) is flagged separately and NOT treated as invalid**, so genuine inverter trips remain visible for Phase B2 PR and Phase B4 fault detection.

| Flag | Criterion | 15-min Count | Justification |
|---|---|---:|---|
| `flag_poa_missing` | `poa_irradiance_wm2` is `NaN` | `14,557` | Gaps in raw irradiance CSV (notably Nov 2017–Jan 2018 & Feb–Jun 2022) |
| `flag_poa_range` | `POA < 0`, `> 1500 W/m²`, or night (`elev < -2°`) `POA > 20 W/m²` | `100` | Physically impossible irradiance / stray nighttime sensor readings |
| `flag_poa_stale` | `≥ 6` identical daytime 15-min readings (`POA > 5 W/m²`) | `0` | No daytime stuck-sensor runs detected |
| `flag_poa_morning_shade` | `0° < elev < 25°`, `az < 120°`, `POA < 0.55×CS`, plant generating | `1,582` | Early-morning local shadow on POA sensor (~06:30–07:30 summer) while array already ramps up; kept valid for full-day PR but available to mask early-morning model residuals |
| `flag_temp_missing / stale` | `NaN` or `≥ 16` identical intervals (4 h); range `[-15, 55] °C` | `5,136 / 104` | `environment_data` starts `2017-12-01` and ends `2023-10-31`, plus Oct 2020 outage |
| `flag_wind_missing / stale` | `NaN` or `≥ 16` identical non-floor intervals (`> 0.46 m/s`) | `5,020 / 80` | `1,376` intervals sit at the anemometer's `1.0 mph` (`0.447 m/s`) floor and are **not** marked invalid |
| `flag_meter_missing / range / stale` | `NaN`, outside `[-5, 750] kW`, or `≥ 6` identical non-clipped | `320 / 1 / 27` | Catches the single `1,783.68 kW` spike (`2018-02-18 12:30`) |
| `flag_inv_XX_ac_range` / `dc_range` | `P_ac ∉ [-0.5, 31] kW` (AC); `V_dc ∉ [0, 1000] V` or `I_dc ∉ [0, 70] A` (DC) | 2 AC + 2 DC rows | Separated AC vs. DC range flags (`inv_04`: 1 AC spike; `inv_06`: 1 DC current spike; `inv_07`: 1 AC `105.34 kW` + 1 DC voltage spike); `flag_inv_XX_valid` gates on AC power validity |
| `flag_inv_XX_clipped` | `P_ac ≥ 29.5 kW` (valid range) | `9,849` (≥1 inv) | Normal AC clipping at 30 kW ceiling (`399` intervals with all 24 clipped); excluded from stale-sensor checks and distinguished from faults |
| `flag_elec_scada_dropout` | Full (`inv_sum ≤ 1 kW, meter > 5 kW`: `2,752`) OR Partial (`≥ 2` zero-day inverters AND `meter > inv_sum + 60 kW`: `1,290`) | **`4,042` (`1,010.5 h`)** | **Inverter SCADA comms outage** (impossible on a net-export meter for `meter` to exceed `inv_sum` unless inverters lost telemetry while exporting; isolates both full Jul 2021 / Jun 2022 dropouts and partial Feb–Mar 2018 / Mar 2019 / Jul 2023 dropouts) |
| `flag_plant_real_outage` | Daytime `POA > 100`, `inv_sum ≤ 1 kW`, AND `meter ≤ 5 kW` | `141` (`35.25 h`) | Confirmed plant-wide shutdown/grid outage |

*Note on partial 5-minute bins:* All `106,665` daytime 15-min electrical intervals contain `3/3` five-minute samples (`100%` complete). For irradiance, `411` daytime intervals (`0.39%`) contain `1/3` or `2/3` five-minute samples (`n_irr_5m ∈ {1, 2}`); these are retained and tracked via `n_irr_5m`.

---

## 5. Key Data Quality & Physical Findings

### 5.1 Overall Valid Data Completeness (2017-11 to 2023-11)
| Signal | All Hours Valid (%) | Daytime Valid (%) | Notes |
|---|---:|---:|---|
| **POA Irradiance** | `93.05%` | `94.84%` | Main gaps: Nov 2017–Jan 2018 (startup), Feb–Mar & Jun 2022 |
| **Ambient Temperature** | `97.52%` | `97.91%` | Main gaps: Nov 2017, Oct 2020 (~60% valid), Nov 2023 |
| **Wind Speed** | `97.58%` | `97.95%` | Same weather-station gaps as ambient temperature |
| **Revenue Meter** | `99.84%` | `99.81%` | Nearly continuous across entire 6-year span |
| **All 24 Inverters Valid** | `99.71%` | `99.77%` | High telemetry availability (note: `4,042` intervals of full + partial SCADA comms dropout are flagged separately via `flag_elec_scada_dropout`) |

Full month-by-month breakdown is saved in [b1_3_monthly_data_quality.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b1_3_monthly_data_quality.csv) and visualized in [b1_3_data_quality_summary.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b1_3_data_quality_summary.png).

### 5.2 Revenue Meter vs. Sum of Inverters: Behind-the-Meter Agricultural Load Discovery
Comparing `meter_ac_power_kw` against `inv_sum_clean_ac_power_kw` (`results/figures/b1_3_meter_and_sensor_checks.png`) revealed two distinct operational regimes:
1. **Baseline export regime (winter & non-irrigation days):** `meter / inv_sum` sits tightly at a median of **`0.980`** (`~2%` AC collection & transformer losses).
2. **Behind-the-meter farm load regime (`16,736` flagged intervals, concentrated May–July):** During California's peak agricultural irrigation season (May–July, `28%–38%` of daytime intervals vs. `3.7%` in January), `meter_ac_power_kw` runs a clean, parallel **`50–130 kW` below** `0.985 × inv_sum` (visible day-by-day on Jun 25 & Jun 28 in `b1_1_sample_week.png`). Because this is a **net export meter** on an operating farm (*Farm Solar Array*), using `meter_ac_power_kw` as gross PV output would falsely look like a 12–18% summer plant fault.
- **Decision for Phase B2+:** Use **`inv_sum_clean_ac_power_kw`** (excluding `flag_elec_scada_dropout`) as the authoritative gross PV AC generation signal for plant Performance Ratio and expected-power modeling, while keeping `meter_ac_power_kw` for SCADA-dropout verification and secondary cross-checks.

### 5.3 Multi-Year POA Irradiance Sensor Stability & Empirical Azimuth Misalignment Discovery (2018–2023)
Auditing midday clear-sky ratios (`p95(POA_meas / POA_cs)`, using Ineichen & Perez, 2002 + Hay & Davies, 1980) across all 6 years (`results/tables/b1_3_sensor_stability_annual.csv` and right panel of `b1_3_meter_and_sensor_checks.png`) shows **no step changes, replacements, or long-term calibration drift**:
- **Summer (Jun–Aug) `p95`:** `1.042` (2018), `1.072` (2019), `1.066` (2020), `1.041` (2021), `1.076` (2022), `1.054` (2023) — stable within `±1.8%` across 6 years.
- **Winter (Dec–Feb) `p95`:** `1.198` (2018), `1.209` (2019), `1.190` (2020), `1.215` (2021), `1.209` (2022), `1.200` (2023) — rock-steady within `±1.0%` across 6 years.
- **Empirical POA Sensor Azimuth Misalignment (~9° West of Array):** Fitting clear-sky geometry across 5 cloudless days spanning all 4 seasons reveals that `POA_meas` best-fits **`azimuth = 187.5°`** (`RMSE` drops from `73.8 → 55.3 W/m²`), whereas the PV array's own unclipped median DC current best-fits **`azimuth = 178.2°`** with **`I_dc @ 1000 W/m² = 51.37 A`** (a `99.6%` exact match to Hyundai's datasheet `6 strings × 8.6 A = 51.60 A`). This **~9.3° westward azimuth mismatch** (far outside IEC 61724-1:2021 Class A's `±2°` azimuth limit) is independent of Linke turbidity and explains why:
  1. `POA_meas` peaks ~10–12 min later than solar noon while cloud-transient lag against inverters is `0.0 min` (`r = 0.912`);
  2. Instantaneous `P / POA` runs systematically high in the morning (`07:00–10:00`) and slightly low in the late afternoon (`17:00–19:00`), which we will explicitly inspect in Phase B3.3 model validation and tie directly to the thesis sensor-alignment study in Phase B5.3.

---

## 6. Generated Phase B1 Artifacts
- Code: [download.py](file:///C:/Users/Pedro/Documents/pv-plant-performance/src/download.py), [units_time.py](file:///C:/Users/Pedro/Documents/pv-plant-performance/src/units_time.py), [cleaning.py](file:///C:/Users/Pedro/Documents/pv-plant-performance/src/cleaning.py)
- Clean dataset (git-ignored): `data/processed/plant_15min_clean.parquet` (`211,012` rows, `84.33 MB`)
- Figures:
  - [b1_1_sample_week.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b1_1_sample_week.png)
  - [b1_2_clearsky_time_validation.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b1_2_clearsky_time_validation.png)
  - [b1_3_data_quality_summary.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b1_3_data_quality_summary.png)
  - [b1_3_meter_and_sensor_checks.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b1_3_meter_and_sensor_checks.png)
- Tables: [b1_3_monthly_data_quality.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b1_3_monthly_data_quality.csv), [b1_3_sensor_stability_annual.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b1_3_sensor_stability_annual.csv)

## 7. References
1. **Deline, C. et al. (2021).** *Photovoltaic Data Acquisition (PVDAQ) Public Datasets.* NREL / OEDI Submission 4568. `https://doi.org/10.25984/1846021` (CC BY 4.0).
2. **IEC 61724-1:2021.** *Photovoltaic system performance – Part 1: Monitoring.*
3. **Ineichen, P., & Perez, R. (2002).** A new airmass independent formulation for the Linke turbidity coefficient. *Solar Energy*, 73(3), 151–157. `https://doi.org/10.1016/S0038-092X(02)00045-2`
4. **Hay, J. E., & Davies, J. A. (1980).** Calculation of the solar radiation incident on an inclined surface. *Proc. First Canadian Solar Radiation Data Workshop*, pp. 59–72.
5. **Holmgren, W. F., Hansen, C. W., & Mikofski, M. A. (2018).** pvlib python: a python package for modeling solar energy systems. *JOSS*, 3(29), 884. `https://doi.org/10.21105/joss.00884`

