# Energy Loss Quantification, O&M Cause Ranking & Thesis Sensor Error Study (Phase B5)

Translates the 1,764 real-plant fault events detected in Phase B4 into recoverable energy losses with propagated uncertainty (`src/losses.py`, Tasks B5.1–B5.2), proposes actionable Monday-morning O&M priorities across three detailed case studies, and quantifies how irradiance sensor alignment and calibration errors distort plant performance metrics using the thesis **EKO MS-80** pyranometer and **`±0.5°`** alignment tolerance (`src/sensor_error_study.py`, Task B5.3).

---

## 1. Lost Energy Methodology, Zero Double-Counting & Coherence Check (Task B5.1)

### 1.1 Reference Selection & Non-Overlapping Decomposition
- **Single-inverter faults (`inverter_off`, `string_loss`, `partial_derating`):** Evaluated against the **healthy fleet peer median (`peer_p_kw`)**, which cancels out the field POA sensor's `~9.3°` azimuth error and local cloud transients.
- **Plant-wide underperformance (`plant_wide_underperformance`):** Evaluated against the **validated `pvlib` expected power model** (`max(0, p_exp_inv - peer_p) × 24` inverters on active unshaded sun `elev > 15°`).
- **Zero double-counting guarantee:** On every 15-minute timestamp, each inverter can be claimed by at most one local inverter event, and whenever a local inverter fault coincides with a plant-wide event, the total deficit partitions additively with zero overlap:
  $$(P_{\text{exp}} - P_{\text{peer}}) + (P_{\text{peer}} - P_{\text{inv}}) = P_{\text{exp}} - P_{\text{inv}}$$
- **Non-fault AC clipping separated cleanly:** Design-expected AC clipping (`DC/AC = 1.24` at `30.0 kW`) is computed separately from unclipped vs. clipped `pvlib` expected output (`62.6 MWh` across 2018–2023 = `0.79%` of actual generation, `~10.7 MWh/yr`) and excluded from recoverable fault totals.
- **GUM uncertainty propagation (JCGM 100:2008):** Random interval spread (`1.96 × σ_peer / √N`, empirical `σ_peer = 0.69%`) combines in quadrature across events, while correlated systematic reference uncertainty (`2.5%–3.0%` of reference energy for peer-based faults; `3.5%` of expected plant energy for model-based plant-wide events) sums linearly within each reference class. Full event-level table with `± MWh` margins: [b5_1_event_losses.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b5_1_event_losses.csv).

### 1.2 Coherence Check: Recovering Quantified Faults Restores Healthy PR
Over `2018-01-01` to `2023-11-07` (`5.85 years`, `7,915.2 MWh` valid gross AC generation excluding full + partial SCADA dropouts), total recoverable fault losses sum to **`547.0 ± 35.4 MWh`** (**`6.91%`** of actual energy, averaging **`93.5 MWh/yr`** — **8.7× larger** than design AC clipping!). Adding these quantified fault losses back to actual generation restores every single year's weather-corrected `PR_corr` tightly onto the healthy fleet benchmark **`0.839–0.858`** (`2018: 0.846`, `2020: 0.846`, `2022: 0.846`!):

| Year | Valid Actual AC (MWh) | Recoverable Fault Loss (MWh) | Non-Fault Clipping (MWh) | Actual `PR_corr` | Fault-Recovered `PR_corr` | PR Gain (pp) |
|---:|---:|---:|---:|---:|---:|---:|
| **2018** | 1,125.0 | **`162.4 ± 16.6`** | 8.7 | `0.7449` | **`0.8463`** | `+10.1` |
| **2019** | 1,389.4 | **`118.7 ± 5.3`** | 11.7 | `0.7894` | **`0.8570`** | `+6.8` |
| **2020** | 1,480.2 | `67.6 ± 7.1` | 9.2 | `0.8081` | **`0.8464`** | `+3.8` |
| **2021** | 1,311.3 | `52.6 ± 3.3` | 12.1 | `0.8057` | **`0.8386`** | `+3.3` |
| **2022** | 1,314.7 | **`84.2 ± 4.1`** | 10.2 | `0.7950` | **`0.8457`** | `+5.1` |
| **2023*** | 1,294.6 | `61.5 ± 5.8` | 10.8 | `0.8191` | **`0.8580`** | `+3.9` |
| **Total** | **7,915.2** | **`547.0 ± 35.4`** | **62.6** | — | — | — |

*\*2023 covers Jan 1 – Nov 7 (10 complete calendar months).*

---

## 2. Cause Ranking, Inverter Pareto & O&M Case Studies (Task B5.2)

See [b5_2_loss_pareto_and_reconciliation.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b5_2_loss_pareto_and_reconciliation.png), [b5_2_losses_by_type.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b5_2_losses_by_type.csv), and [b5_2_losses_by_inverter.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b5_2_losses_by_inverter.csv).

### 2.1 Recoverable Fault Losses Ranked by Cause (`2018–2023`)
| Rank | Cause Class | Events | Lost Energy (MWh) | Share of Fault Losses |
|---:|---|---:|---:|---:|
| **1** | **Inverter Off / Trips (`inverter_off`)** | `1,449` | **`315.0 ± 8.3 MWh`** | **`57.6%`** |
| **2** | **String Loss (`string_loss`)** | `578` | **`155.1 ± 24.4 MWh`** | **`28.4%`** |
| **3** | **Plant-Wide Underperformance (`plant_wide`)** | `6` | `39.3 ± 7.7 MWh` | `7.2%` |
| **4** | **Partial Derating (`partial_derating`)** | `934` | `37.6 ± 1.9 MWh` | `6.9%` |
| — | *Non-Fault AC Clipping (design expected)* | — | *`62.6 MWh` (`0.79%` gen)* | *(excluded)* |

> **Key Pareto finding:** Just **two fault classes (`inverter_off` + `string_loss`) account for `86.0%` (`470.1 MWh`)** of all recoverable energy losses, and the **top 5 worst inverters (`inv_06: 50.5 MWh`, `inv_02: 49.4 MWh`, `inv_07: 47.6 MWh`, `inv_04: 34.8 MWh`, `inv_24: 32.6 MWh`) account for `42.3%` (`214.9 MWh`)** of all inverter-level losses (top 12 inverters = `80%`).

### 2.2 Three Actionable Monday-Morning O&M Case Studies

#### Case Study 1 — Chronic Multi-Mode Trips & Voltage Collapse on `inv_06`, `inv_02`, `inv_07`, `inv_04`
- **Quantified Impact:** Combined **`182.3 ± 5.2 MWh`** (`35.9%` of all inverter losses across 6 years): `inv_06` (`50.5 ± 3.2 MWh`), `inv_02` (`49.4 ± 3.2 MWh`), `inv_07` (`47.6 ± 1.8 MWh`), `inv_04` (`34.8 ± 1.5 MWh`).
- **Observed Evidence:** Repeated full-day trips (`inverter_off`), multi-month `-17%` string-current drops, and severe `V_dc` collapse episodes (`V_dc/peer = 0.33`, `-60%` power on `inv_06` & `inv_07` in June 2018; recurrent trip storms across summer 2022). Notably, all four recovered in 2023 (`PR_corr = 0.78–0.82`).
- **Interpretation (Confidence: High):** Electrical signatures are **consistent with** chronic AC/DC protection trips, failing inverter power/MPPT stages or cooling fans during peak summer temperatures, and intermittent DC ground-fault/isolation alarms on this cluster of adjacent units (`inv_02`, `04`, `06`, `07`).
- **Monday-Morning O&M Action:** Pull inverter fault-code histories on `inv_02`, `04`, `06`, `07`; perform IR thermography on AC disconnects, combiner fuses, and inverter heatsinks; clean intake filters/verify cooling fans before peak summer heat; megger-test DC insulation resistance (`R_iso`) on strings feeding `inv_06` & `inv_07`.

#### Case Study 2 — Silent Multi-Month String Losses (`inv_19`, `inv_21`, `inv_05`)
- **Quantified Impact:** `inv_19` lost **`24.8 MWh`** to `string_loss` alone (nearly `93%` of its total `26.8 MWh` loss, led by `EVT-0569`: **`9.26 ± 0.57 MWh`** over 120 days in Feb–Jun 2019 at `-33.9%`, `I_dc/peer = 0.66`, `V_dc/peer = 1.00`, zero inverter-off alarms!). Crucially, **active unresolved string losses were still running at dataset end (`Nov 2023`)** on **`inv_21`** (continuous `-17%` since Feb 2023) and **`inv_05`** (`EVT-1715`, continuous `-16.5%` since Jul 2023, `I_dc/peer = 0.83`).
- **Interpretation (Confidence: High on `inv_19`/`inv_21`; Medium–High on `inv_05` due to missing `V_dc`):** Clean `1/6` (`-16.7%`) and `2/6` (`-33.3%`) DC current steps at unchanged `V_dc` are **consistent with** blown DC string fuses, open MC4 connectors, or tripped DC combiner breakers—faults that never trigger inverter-off SCADA alarms and quietly bleed `~10–20 MWh/yr` per unit.
- **Monday-Morning O&M Action:** Dispatch a technician first to **`inv_21` and `inv_05`** (active at end of record) with a clamp ammeter to measure individual string currents inside the integrated ABB `-S1B` combiner box, replace any blown 15 A string fuses, and inspect MC4 homerun terminations. Deploy the Phase B4.2 peer-current rule alert (`I_dc/peer < 0.88` for `≥ 2 h`) to catch future silent string losses within 2 hours instead of 4–7 months.

#### Case Study 3 — Site-Wide Events: April 2018 Site Shutdown, 2018 Wildfire Smoke/Soiling & July 2023 Feeder Outage
- **Quantified Impact:** `39.3 ± 7.7 MWh` in plant-wide residual losses (`6` events) plus concurrent multi-inverter shutdowns:
  1. **April 7–12, 2018 Site Shutdown (`EVT-0152`, `13.0 ± 0.8 MWh`):** Confirmed full-site shutdown on April 8–9 (`0/24` inverters online AND `meter = 0.0 kW` under `1,011 W/m²` sun), **consistent with** a utility grid outage or site-level breaker/maintenance disconnect.
  2. **July 26 – Oct 1, 2018 Wildfire Smoke/Soiling (`EVT-0516`, `EVT-0700`, etc., `~23.5 MWh`):** Fleet-wide midday deficit (`-12.6%` to `-16.6%` with `18–24/24` inverters online), coinciding precisely with the 459,123-acre **Mendocino Complex Fire** in Colusa County (July 27 – September 18, 2018; CAL FIRE, 2018), **consistent with** dense smoke attenuation and post-fire ash soiling persisting until autumn rain.
  3. **July 2023 Multi-Inverter Feeder Outage (`inv_13`–`inv_18`):** Six adjacent inverters tripped offline simultaneously in July 2023 (with partial SCADA dropout on `2023-07-10` cleanly separated via revenue meter check), **consistent with** a shared AC sub-panel/breaker trip.
- **Interpretation (Confidence: Medium–High):** Confirmed by the `pvlib` weather model independently of single-inverter peer deviations.
- **Monday-Morning O&M Action:** Verify AC breaker coordination and nuisance-trip logs on the `inv_13`–`inv_18` AC collection feeder; establish a post-wildfire module washing protocol triggered whenever midday fleet-median `PR_corr` drops `> 8%` below expected `pvlib` power for `≥ 5` dry days.

---

## 3. Thesis Irradiance Sensor Error Study — EKO MS-80 & `±0.5°` Alignment (Task B5.3)

### 3.1 Physical Simulation Method (Direct + Diffuse + Ground-Reflected)
Simulating sensor tilt purely by scaling direct beam would severely overstate errors on cloudy or winter days. Instead, using System 2107's 100%-complete **2020** dataset (`1,480.2 MWh`, `PR_corr = 0.8081`), we invert measured `POA` from the field sensor's empirically verified orientation (`25°` tilt, `187.5°` W azimuth—removing its pre-existing morning/afternoon skew so azimuth errors are never double-rotated!) into physical **(GHI, DNI, DHI)** components via iterative **Erbs (1982)** diffuse-fraction decomposition coupled with **Hay & Davies (1980)** anisotropic transposition (`albedo = 0.20`, exact day-of-year extraterrestrial irradiance), achieving a tight reconstruction closure RMSE of **`1.7 W/m²`** (`DHI / GHI = 0.336`). From these unbiased sky components, we reconstruct the ideal south-facing reference (`25°`, `180°`) and then evaluate every misaligned/miscalibrated sensor `(25° + Δβ, 180° + Δγ, δ_cal)` on **both monthly/annual PR distortion AND sub-daily 15-min POA RMSE**.

### 3.2 Quantitative Results Across All Sensor Cases (2020 Real Weather)
Full table in [b5_3_sensor_error_cases.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b5_3_sensor_error_cases.csv) and [b5_3_sensor_error_study.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b5_3_sensor_error_study.png).

| Sensor Scenario | Annual PR Bias (pp) | Worst-Month `|Bias|` (pp) | Sub-Daily 15-min POA RMSE (`W/m²` / `p95%`) | Equiv. Annual Hidden Energy (MWh/yr) | Equiv. Offline Inverters |
|---|---:|---:|---:|---:|---:|
| **Reference (Ideal `25°`, `180°`, `0%`)** | `0.00` | `0.00` | `0.0` (`0.0%`) | `0.0` | `0.00` |
| **Thesis Alignment (`+0.5°` tilt)** | **`-0.09`** | **`0.47`** | **`10.1`** (`0.7%`) | **`1.6`** | **`0.03`** |
| **EKO MS-80 Cal Unc. (`+0.7%`, $k=1.96$)** | **`-0.56`** | **`0.60`** | **`4.5`** (`0.7%`) | **`10.0`** | **`0.17`** |
| **Thesis + EKO MS-80 Combined (`+0.5°`, `+0.7%`)** | **`-0.65`** | **`0.97`** | **`10.8`** (`1.4%`) | **`11.5`** | **`0.19`** |
| **IEC 61724-1 Class A Tilt (`+1.0°`)** | `-0.17` | `0.92` | `20.1` (`1.4%`) | `3.1` | `0.05` |
| **Field Tilt Error (`+5.0°` steeper)** | `-0.64` | **`4.20`** | **`98.8`** (`6.7%`) | `11.3` *(1.25 inv in Dec!)* | `0.19` |
| **Field Tilt Error (`-5.0°` flatter)** | `+1.12` | **`5.30`** | **`100.5`** (`7.3%`) | `19.9` *(1.58 inv in Dec!)* | `0.33` |
| **System 2107 Observed Azimuth (`+9.3°` W)** | `+0.18` | `1.12` | **`104.5`** (**`11.2%`**) | `3.2` *(ruins 15-min model!)* | `0.05` |
| **Bad Calibration / Soiled (`+5.0%`)** | **`-3.84`** | **`4.09`** | `32.4` (`5.0%`) | **`68.2`** | **`1.14`** |
| **Severe Calibration Drift (`+10.0%`)** | **`-7.33`** | **`7.81`** | `64.8` (`10.0%`) | **`130.2`** | **`2.18`** |

### 3.3 Three Distinct Sensor Error Modes & Thesis Defense Conclusion
Comparing these sensor-induced errors directly against System 2107's real losses from Phase B5.2 (**`1` full offline inverter = `3.4 pp` PR ≈ `59 MWh/yr`**; **plant average annual fault loss = `5.1 pp` PR ≈ `93.5 MWh/yr`**) reveals three distinct physical failure modes:

1. **Tilt misalignment (`±5.0°`) destroys monthly PR monitoring via a seasonal seesaw:** Because winter and summer errors have opposite signs, a `-5.0°` flatter sensor looks small annually (`+1.12 pp`) yet inflates winter PR by **`+4.3 to +5.3 pp`**, **completely hiding an entire offline 37.2 kW inverter (`3.4 pp`)** during winter while producing `100.5 W/m²` sub-daily error!
2. **Azimuth misalignment (`+9.3° W`, System 2107's real field sensor) cancels in annual totals yet wrecks 15-minute modeling:** Over a full day, morning under-reading and afternoon over-reading largely cancel (`+0.18 pp` annual PR bias), **yet sub-daily 15-minute POA RMSE explodes to `104.5 W/m²` (`p95 = 11.2%`)**—the worst 15-minute error of any simulated case, directly causing the morning/afternoon S-curve bias we measured in Phase B3.3!
3. **Calibration bias or soiling drift (`+5%` / `+10%`) permanently masks plant faults year-round:** A `+5.0%` bias shifts PR by **`-3.84 pp` (`68.2 MWh/yr` = `1.14` offline inverters)**, and `+10.0%` shifts PR by **`-7.33 pp` (`130.2 MWh/yr` = `2.18` inverters)**—**exceeding the entire 893 kW plant's average annual recoverable fault loss (`93.5 MWh/yr`)!**
4. **Why the thesis EKO MS-80 + `±0.5°` alignment mechanism solves all three modes simultaneously:**
   - Holding POA alignment within **`±0.5°`** keeps alignment-induced PR distortion below **`0.09 pp` annually (`0.47 pp` worst-month)** and sub-daily POA error to **`10.1 W/m²` (`0.7%`)**—2× tighter than IEC 61724-1:2021 Class A (`±1.0°`, `0.92 pp` monthly / `20.1 W/m²`).
   - Combined with the **EKO MS-80** ISO 9060:2018 Class A pyranometer (`< 0.7%` WRR cal uncertainty, `< ±0.2%` tilt response, `< ±0.5%` 5-year drift), total worst-case error stays within **`0.65 pp` annual / `0.97 pp` worst-month (`10.8 W/m²` sub-daily)**—**3.5× smaller than one offline inverter (`3.4 pp`)** and **5.3× smaller than System 2107's annual fault losses (`5.1 pp`)**.
   - **Defense takeaway:** Precision alignment (`±0.5°`) and Class A radiometry (`EKO MS-80`) simultaneously eliminate monthly tilt seesaws, sub-daily azimuth modeling S-curves, and annual calibration masking—keeping sensor uncertainty strictly below real O&M fault signals.

---

## 4. References

1. **Erbs, D. G., Klein, S. A., & Duffie, J. A. (1982).** Estimation of the diffuse radiation fraction for hourly, daily and monthly-average global radiation. *Solar Energy*, 28(4), 293–302. `https://doi.org/10.1016/0038-092X(82)90302-4`
2. **Hay, J. E., & Davies, J. A. (1980).** Calculation of the solar radiation incident on an inclined surface. *Proc. First Canadian Solar Radiation Data Workshop*, pp. 59–72.
3. **IEC 61724-1:2021.** *Photovoltaic system performance – Part 1: Monitoring* (Class A POA alignment: `±1°` tilt, `±2°` azimuth).
4. **ISO 9060:2018.** *Solar energy – Specification and classification of instruments for measuring hemispherical solar and direct solar radiation.*
5. **EKO Instruments.** *MS-80 / MS-80S ISO 9060:2018 Class A Pyranometer Datasheet* (WRR ISO 17025 calibration uncertainty `< 0.7%` at $k = 1.96$, tilt response `< ±0.2%`, 5-year stability `< ±0.5%`).
6. **CAL FIRE (2018).** *Mendocino Complex Incident Archive* (July 27 – September 18, 2018; Colusa County, CA).
7. **JCGM 100:2008 (GUM).** *Evaluation of measurement data — Guide to the expression of uncertainty in measurement.* Joint Committee for Guides in Metrology (BIPM).
