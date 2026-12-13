# Energy Loss Quantification, O&M Cause Ranking & Thesis Sensor Error Study (Phase B5)

Translates the 1,764 real-plant fault events detected in Phase B4 into recoverable energy losses with propagated uncertainty (`src/losses.py`, Tasks B5.1–B5.2), proposes actionable Monday-morning O&M priorities across three detailed case studies, and quantifies how irradiance sensor alignment and calibration errors distort plant performance metrics using the thesis **EKO MS-80** pyranometer and **`±0.5°`** alignment tolerance (`src/sensor_error_study.py`, Task B5.3).

---

## 1. Lost Energy Methodology, Zero Double-Counting & Coherence Check (Task B5.1)

### 1.1 Reference Selection & Non-Overlapping Decomposition
- **Single-inverter faults (`inverter_off`, `string_loss`, `partial_derating`):** Evaluated against the **healthy fleet peer median (`peer_p_kw`)**, which cancels out the field POA sensor's `~9.3°` azimuth error and local cloud transients.
- **Plant-wide underperformance (`plant_wide_underperformance`):** Evaluated against the **validated `pvlib` expected power model** (`max(0, p_exp_inv - peer_p) × 24` inverters on active unshaded sun `elev > 15°`).
- **Zero double-counting guarantee:** On every 15-minute timestamp, each inverter can be claimed by at most one local inverter event, and whenever a local inverter fault coincides with a plant-wide event, the total deficit partitions additively with zero overlap:
  $$(P_{\text{exp}} - P_{\text{peer}}) + (P_{\text{peer}} - P_{\text{inv}}) = P_{\text{exp}} - P_{\text{inv}}$$
- **Non-fault AC clipping separated cleanly:** Design-expected AC clipping (`DC/AC = 1.24` at `30.0 kW`) is computed separately from unclipped vs. clipped `pvlib` expected output (`64.5 MWh` across 2018–2023 = `0.80%` of actual generation, `~10.7 MWh/yr`) and excluded from recoverable fault totals.
- **Uncertainty propagation:** Peer-referenced uncertainties combine the empirical 2020 healthy inter-inverter spread (`σ_peer = 0.69%`) with a `2.0%–2.5%` systematic peer-offset floor; model-referenced plant-wide uncertainties propagate Phase B3.3's midday out-of-sample MAE (`3.0%` rated). Full event-level table with `± MWh` margins: [b5_1_event_losses.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b5_1_event_losses.csv).

### 1.2 Coherence Check: Recovering Quantified Faults Restores Healthy PR
Over `2018-01-01` to `2023-11-07` (`5.85 years`, `8,012.4 MWh` valid gross AC generation), total recoverable fault losses sum to **`601.4 ± 9.1 MWh`** (**`7.51%`** of actual energy, averaging **`102.8 MWh/yr`** — **9.3× larger** than design AC clipping!). Adding these quantified fault losses back to actual generation restores every single year's weather-corrected `PR_corr` tightly into the healthy fleet band (`0.828–0.862`, matching top healthy inverters `inv_20 = 0.849` & `inv_11 = 0.842`):

| Year | Valid Actual AC (MWh) | Recoverable Fault Loss (MWh) | Non-Fault Clipping (MWh) | Actual `PR_corr` | Fault-Recovered `PR_corr` | PR Gain (pp) |
|---:|---:|---:|---:|---:|---:|---:|
| **2018** | 1,151.5 | **`172.9 ± 6.0`** | 9.0 | `0.7249` | **`0.8280`** | `+10.3` |
| **2019** | 1,395.0 | **`123.0 ± 1.9`** | 11.9 | `0.7863` | **`0.8551`** | `+6.9` |
| **2020** | 1,485.4 | `69.0 ± 2.7` | 9.2 | `0.8065` | **`0.8460`** | `+4.0` |
| **2021** | 1,317.3 | `56.4 ± 1.2` | 12.3 | `0.8027` | **`0.8369`** | `+3.4` |
| **2022** | 1,364.1 | **`104.4 ± 1.4`** | 11.2 | `0.7826` | **`0.8430`** | `+6.0` |
| **2023*** | 1,299.1 | `75.7 ± 2.3` | 10.9 | `0.8146` | **`0.8621`** | `+4.8` |
| **Total** | **8,012.4** | **`601.4 ± 9.1`** | **64.5** | — | — | — |

*\*2023 covers Jan 1 – Nov 7 (10 complete calendar months).*

---

## 2. Cause Ranking, Inverter Pareto & O&M Case Studies (Task B5.2)

See [b5_2_loss_pareto_and_reconciliation.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b5_2_loss_pareto_and_reconciliation.png), [b5_2_losses_by_type.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b5_2_losses_by_type.csv), and [b5_2_losses_by_inverter.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b5_2_losses_by_inverter.csv).

### 2.1 Recoverable Fault Losses Ranked by Cause (`2018–2023`)
| Rank | Cause Class | Events | Active Fault Hours | Lost Energy (MWh) | Share of Fault Losses |
|---:|---|---:|---:|---:|---:|
| **1** | **Inverter Off / Trips (`inverter_off`)** | `966` | `16,305 h` | **`310.8 ± 2.4 MWh`** | **`51.7%`** |
| **2** | **String Loss (`string_loss`)** | `466` | `30,762 h` | **`177.9 ± 7.7 MWh`** | **`29.6%`** |
| **3** | **Partial Derating (`partial_derating`)** | `326` | `1,777 h` | `58.6 ± 0.8 MWh` | `9.7%` |
| **4** | **Plant-Wide Underperformance (`plant_wide`)** | `6` | `254 h` (midday) | `54.2 ± 4.2 MWh` | `9.0%` |
| — | *Non-Fault AC Clipping (design expected)* | — | — | *`64.5 MWh` (`0.8%` gen)* | *(excluded)* |

> **Key Pareto finding:** Just **two fault classes (`inverter_off` + `string_loss`) account for `81.3%` (`488.7 MWh`)** of all recoverable energy losses, and the **top 5 worst inverters (`inv_06`, `inv_02`, `inv_07`, `inv_04`, `inv_24`) account for `42.6%` (`233.0 MWh`)** of all inverter-level losses (top 12 inverters = `80%`).

### 2.2 Three Actionable Monday-Morning O&M Case Studies

#### Case Study 1 — Chronic Multi-Mode Trips & Voltage Collapse on `inv_06`, `inv_02`, `inv_07`, `inv_04`
- **Quantified Impact:** Combined **`198.7 ± 1.9 MWh`** (`36.3%` of all inverter losses across 6 years): `inv_06` (`55.1 ± 1.3 MWh`), `inv_02` (`53.5 ± 1.2 MWh`), `inv_07` (`51.5 ± 0.7 MWh`), `inv_04` (`38.6 ± 0.6 MWh`).
- **Observed Evidence:** Repeated full-day trips (`inverter_off`), multi-month `-17%` string-current drops, and severe `V_dc` collapse episodes (`V_dc/peer = 0.33`, `-60%` power on `inv_06` & `inv_07` in June 2018; recurrent trip storms across summer 2022). Notably, all four recovered in 2023 (`PR_corr = 0.78–0.82`).
- **Interpretation (Confidence: High):** Electrical signatures are **consistent with** chronic AC/DC protection trips, failing inverter power/MPPT stages or cooling fans during peak summer temperatures, and intermittent DC ground-fault/isolation alarms on this cluster of adjacent units (`inv_02`, `04`, `06`, `07`).
- **Monday-Morning O&M Action:** Pull inverter fault-code histories on `inv_02`, `04`, `06`, `07`; perform IR thermography on AC disconnects, combiner fuses, and inverter heatsinks; clean intake filters/verify cooling fans before peak summer heat; megger-test DC insulation resistance (`R_iso`) on strings feeding `inv_06` & `inv_07`.

#### Case Study 2 — Silent Multi-Month String Losses (`inv_19`, `inv_21`, `inv_05`)
- **Quantified Impact:** `inv_19` lost **`24.8 MWh`** to `string_loss` alone (nearly `93%` of its total `26.8 MWh` loss, led by `EVT-0569`: **`9.26 ± 0.57 MWh`** over 120 days in Feb–Jun 2019 at `-33.9%`, `I_dc/peer = 0.66`, `V_dc/peer = 1.00`, zero inverter-off alarms!). Crucially, **active unresolved string losses were still running at dataset end (`Nov 2023`)** on **`inv_21`** (continuous `-17%` since Feb 2023) and **`inv_05`** (`EVT-1715`, continuous `-16.5%` since Jul 2023, `I_dc/peer = 0.83`).
- **Interpretation (Confidence: High on `inv_19`/`inv_21`; Medium–High on `inv_05` due to missing `V_dc`):** Clean `1/6` (`-16.7%`) and `2/6` (`-33.3%`) DC current steps at unchanged `V_dc` are **consistent with** blown DC string fuses, open MC4 connectors, or tripped DC combiner breakers—faults that never trigger inverter-off SCADA alarms and quietly bleed `~10–20 MWh/yr` per unit.
- **Monday-Morning O&M Action:** Dispatch a technician first to **`inv_21` and `inv_05`** (active at end of record) with a clamp ammeter to measure individual string currents inside the integrated ABB `-S1B` combiner box, replace any blown 15 A string fuses, and inspect MC4 homerun terminations. Deploy the Phase B4.2 peer-current rule alert (`I_dc/peer < 0.88` for `≥ 2 h`) to catch future silent string losses within 2 hours instead of 4–7 months.

#### Case Study 3 — Site-Wide Events: July 2023 Multi-Inverter Outage & 2018 Wildfire Smoke/Soiling
- **Quantified Impact:** `54.2 ± 4.2 MWh` in plant-wide residual losses (`6` events) plus concurrent multi-inverter shutdowns:
  1. **July 2023 Crash (`EVT-1707` + `inv_13`–`inv_18` simultaneous trips):** Driven by `6` adjacent inverters (`inv_13`–`inv_18`) tripping offline together alongside a `-50%` 4-day plant-wide drop (`10.7 ± 0.6 MWh`), **consistent with** a shared AC sub-panel/breaker trip or feeder maintenance outage.
  2. **July 26 – Oct 1, 2018 (`EVT-0371`, `EVT-0392`, `EVT-0473`):** **`28.0 MWh`** of fleet-wide midday deficit (`-12.6%` to `-16.6%`) across `39` days, coinciding precisely with the 459,123-acre **Mendocino Complex Fire** in Colusa County (July 27 – September 18, 2018; CAL FIRE, 2018), **consistent with** dense smoke attenuation and post-fire ash soiling persisting until autumn rain.
- **Interpretation (Confidence: Medium–High):** Confirmed by the `pvlib` weather model independently of single-inverter peer deviations.
- **Monday-Morning O&M Action:** Verify AC breaker coordination and nuisance-trip logs on the `inv_13`–`inv_18` AC collection feeder; establish a post-wildfire module washing protocol triggered whenever midday fleet-median `PR_corr` drops `> 8%` below expected `pvlib` power for `≥ 5` dry days.

---

## 3. Thesis Irradiance Sensor Error Study — EKO MS-80 & `±0.5°` Alignment (Task B5.3)

### 3.1 Physical Simulation Method (Direct + Diffuse + Ground-Reflected)
Simulating sensor tilt purely by scaling direct beam would severely overstate errors on cloudy or winter days. Instead, using System 2107's 100%-complete **2020** dataset (`1,485.4 MWh`, `PR_corr = 0.8066`), we invert measured `POA` into physical **(GHI, DNI, DHI)** components via iterative **Erbs (1982)** diffuse-fraction decomposition coupled with **Hay & Davies (1980)** anisotropic transposition (`albedo = 0.20`, exact day-of-year extraterrestrial irradiance), achieving a tight reconstruction closure RMSE of **`3.4 W/m²`** and a realistic Sacramento Valley annual diffuse fraction (`DHI / GHI = 0.20`). Each sensor error scenario then re-transposes direct beam, circumsolar/isotropic sky diffuse, and ground-reflected irradiance onto the misaligned sensor plane `(25° + Δβ, 180° + Δγ)` and applies calibration bias `(1 + δ_cal)`.

### 3.2 Quantitative Results Across All Sensor Cases (2020 Real Weather)
Full table in [b5_3_sensor_error_cases.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b5_3_sensor_error_cases.csv) and [b5_3_sensor_error_study.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b5_3_sensor_error_study.png).

| Sensor Scenario | Annual `PR_corr` | Annual Bias (pp) | Winter Bias (pp) | Summer Bias (pp) | Worst-Month `|Bias|` (pp) | Equiv. Annual Hidden Energy (MWh/yr) | Equiv. Offline Inverters |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Reference (Ideal `25°`, `180°`, `0%`)** | `0.8066` | `0.00` | `0.00` | `0.00` | `0.00` | `0.0` | `0.00` |
| **Thesis Alignment (`+0.5°` tilt)** | `0.8056` | **`-0.10`** | `-0.40` | `+0.12` | **`0.47`** | **`1.85`** | **`0.03`** |
| **EKO MS-80 Cal Unc. (`+0.7%`, $k=1.96$)** | `0.8010` | **`-0.56`** | `-0.53` | `-0.58` | **`0.60`** | **`9.96`** | **`0.17`** |
| **Thesis + EKO MS-80 Combined (`+0.5°`, `+0.7%`)** | `0.8000` | **`-0.66`** | `-0.93` | `-0.46` | **`0.98`** | **`11.79`** | **`0.20`** |
| **IEC 61724-1 Class A Tilt (`+1.0°`)** | `0.8046` | `-0.20` | `-0.79` | `+0.24` | `0.92` | `3.60` | `0.06` |
| **IEC 61724-1 Class A Azimuth (`+2.0°`)** | `0.8059` | `-0.07` | `-0.03` | `-0.10` | `0.21` | `1.28` | `0.02` |
| **Field Tilt Error (`+5.0°` steeper)** | `0.7985` | `-0.82` | **`-3.60`** | **`+1.44`** | **`4.21`** | `14.47` | `0.24` *(1.25 in Dec!)* |
| **Field Tilt Error (`-5.0°` flatter)** | `0.8168` | `+1.01` | **`+4.54`** | **`-1.50`** | **`5.31`** | `18.00` | `0.30` *(1.58 in Dec!)* |
| **System 2107 Observed Azimuth (`+9.3°` W)** | `0.7952` | `-1.15` | `+0.01` | `-1.75` | **`3.69`** | `20.37` | `0.34` *(1.10 in May!)* |
| **Bad Calibration / Soiled (`+5.0%`)** | `0.7682` | **`-3.84`** | `-3.66` | `-3.99` | **`4.09`** | **`68.21`** | **`1.14`** |
| **Severe Calibration Drift (`+10.0%`)** | `0.7333` | **`-7.33`** | `-6.98` | `-7.62` | **`7.81`** | **`130.22`** | **`2.18`** |

### 3.3 Can a Sensor Error Hide a Real PV Plant Fault? (Thesis Defense Conclusion)
Comparing these sensor-induced PR errors directly against System 2107's real losses from Phase B5.2 (**`1` full offline inverter = `3.36 pp` PR ≈ `60 MWh/yr`**; **plant average annual fault loss = `5.6 pp` PR ≈ `102.8 MWh/yr`**; **1 missing string = `0.56 pp` PR ≈ `10.3 MWh/yr`**) yields a decisive, defense-ready conclusion:

1. **Yes — uncontrolled field alignment or calibration errors easily hide real, costly plant faults:**
   - **Tilt misalignment creates a dangerous seasonal seesaw that cancels in annual totals yet corrupts monthly O&M monitoring:** A `-5.0°` tilt error looks harmless annually (`+1.01 pp`), but inflates winter PR by **`+4.5 to +5.3 pp` (`+6.6%` relative)**—completely masking **an entire offline 37.2 kW inverter (`3.4 pp`)** or **9 silent missing strings** during winter! Conversely, `+5.0°` creates a `-3.6 to -4.2 pp` winter dip that triggers false plant-wide fault alarms every winter.
   - **Azimuth misalignment creates summer/diurnal distortion:** System 2107's own empirically discovered **`+9.3°` westward POA sensor offset** injects a **`-3.7 pp` bias in May–June** (comparable to 1 full offline inverter!) and produces the systematic morning/afternoon residual S-curve seen in Phase B3.3.
   - **Calibration error or uncleaned pyranometer drift hides faults all year long:** A **`+5.0%`** calibration bias shifts PR by **`-3.84 pp` (`68.2 MWh/yr` equiv. = `1.14` offline inverters)**, and a **`+10.0%`** drift shifts PR by **`-7.33 pp` (`130.2 MWh/yr` equiv. = `2.18` inverters)**—**larger than the entire 893 kW plant's average annual recoverable fault loss (`102.8 MWh/yr`)!**
2. **Why the thesis EKO MS-80 + `±0.5°` alignment mechanism solves this problem:**
   - Holding POA tilt within **`±0.5°`** keeps alignment-induced PR distortion below **`0.10 pp` annually (`1.85 MWh/yr`)** and **`0.47 pp` even in the worst winter month**—2× tighter than IEC 61724-1:2021 Class A (`±1.0°`, up to `0.92 pp` monthly).
   - Pairing `±0.5°` alignment with the **EKO MS-80** ISO 9060:2018 Class A pyranometer (`< 0.7%` WRR calibration uncertainty, `< ±0.2%` tilt response, `< ±0.5%` 5-year drift) bounds the **total combined worst-case monitoring error to `0.66 pp` annual / `0.98 pp` worst-month (`11.8 MWh/yr` equiv.)**—more than **3.4× smaller than a single offline inverter (`3.4 pp`)** and **5.7× smaller than System 2107's average annual fault losses (`5.6 pp`)**.
   - **Bottom line for the thesis defense:** High-precision pyranometer alignment (`±0.5°`) and Class A calibration (`EKO MS-80`) are not academic overkill—they are the quantitative prerequisite that keeps irradiance measurement error below the signal of real inverter and multi-string faults in monthly IEC 61724-1 monitoring.

---

## 4. References

1. **Erbs, D. G., Klein, S. A., & Duffie, J. A. (1982).** Estimation of the diffuse radiation fraction for hourly, daily and monthly-average global radiation. *Solar Energy*, 28(4), 293–302. `https://doi.org/10.1016/0038-092X(82)90302-4`
2. **Hay, J. E., & Davies, J. A. (1980).** Calculation of the solar radiation incident on an inclined surface. *Proc. First Canadian Solar Radiation Data Workshop*, pp. 59–72.
3. **IEC 61724-1:2021.** *Photovoltaic system performance – Part 1: Monitoring* (Class A POA alignment: `±1°` tilt, `±2°` azimuth).
4. **ISO 9060:2018.** *Solar energy – Specification and classification of instruments for measuring hemispherical solar and direct solar radiation.*
5. **EKO Instruments.** *MS-80 / MS-80S ISO 9060:2018 Class A Pyranometer Datasheet* (WRR ISO 17025 calibration uncertainty `< 0.7%` at $k = 1.96$, tilt response `< ±0.2%`, 5-year stability `< ±0.5%`).
6. **CAL FIRE (2018).** *Mendocino Complex Incident Archive* (July 27 – September 18, 2018; Colusa County, CA).
