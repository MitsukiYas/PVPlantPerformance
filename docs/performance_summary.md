# Plant Performance Analysis — IEC 61724-1 PR & Monthly Evolution (Phase B2)

Evaluates the historical performance of **PVDAQ System 2107 (*Farm Solar Array*, 892.8 kW DC across 24 × 37.2 kW DC inverters)** from November 2017 to November 2023 using gross inverter AC energy (`inv_sum_clean_ac_power_kw`, excluding SCADA communications dropouts).

---

## 1. Methodology & Manual Verification (Task B2.1)

Following **IEC 61724-1**, every indicator strictly synchronizes AC energy and POA irradiation over identical valid daytime 15-minute intervals ($\Delta t = 0.25\text{ h}$, $G_{\text{STC}} = 1000\text{ W/m}^2$):

$$Y_r = \frac{H_{\text{POA}}}{G_{\text{STC}}}, \qquad Y_f = \frac{E_{\text{AC}}}{P_0}, \qquad PR = \frac{Y_f}{Y_r} = \frac{\sum_{k \in \mathcal{V}} P_{\text{AC},k} \, \Delta t}{\sum_{k \in \mathcal{V}} P_0 \cdot (G_{\text{POA},k} / G_{\text{STC}}) \, \Delta t}$$

- **Manual verification:** `tests/test_performance.py::test_pr_hand_calculated_case` verifies `compute_iec_performance_metrics()` against an exact hand-solved 4-interval case (including one invalid `NaN` interval dropped symmetrically from both numerator and denominator), reproducing `Y_r = 0.50 h`, `Y_f = 0.40 h`, `PR = 0.8000`, and `PR'_25 = 40/46 = 0.869565`.
- **Monthly completeness threshold:** Months require **`≥ 80%` valid synchronized daytime intervals** to be counted as full reporting months (`63 / 73` months valid for standard `PR`; `62 / 73` valid for temperature-corrected `PR'`, excluding `2020-10` for the weather-station gap and `2021-07`/`2021-08` for SCADA electrical dropouts). Excluded/partial months are shaded gray on all charts rather than silently omitted.

---

## 2. Temperature Correction Impact (Task B2.2)

Because System 2107 has no back-of-module temperature sensor, cell temperature $T_c$ is estimated using `pvlib`'s **SAPM `open_rack_glass_polymer`** model ($a = -3.56, b = -0.075\text{ s/m}, \Delta T = 3^\circ\text{C}$; King et al., 2004, matching the open-rack fixed Schletter ground mount) and Hyundai `HiS-M310TI`'s datasheet temperature coefficient **$\gamma_{P_{mp}} = -0.41\%/^\circ\text{C}$**:

$$PR'_{25} = \frac{\sum P_{\text{AC},k}\Delta t}{\sum P_0 \frac{G_{\text{POA},k}}{G_{\text{STC}}}\left[1 + \gamma (T_{c,k} - 25^\circ\text{C})\right]\Delta t}, \qquad PR_{\text{corr}} = \frac{\sum P_{\text{AC},k}\Delta t}{\sum P_0 \frac{G_{\text{POA},k}}{G_{\text{STC}}}\left[1 + \gamma (T_{c,k} - T_{c,\text{avg}})\right]\Delta t}$$

where the multi-year POA-weighted average cell temperature is **$T_{c,\text{avg}} = 41.97^\circ\text{C}$** (varying from `~27 °C` in Dec/Jan to `~54 °C` in July — a `27 °C` seasonal swing producing an `~11%` summer thermal derating).

| Metric (62 Valid Months) | Standard `PR` | Weather-Corrected `PR_corr` (`42.0 °C`) | Temp-Corrected `PR'_25` (`25 °C`) |
|---|---:|---:|---:|
| Median across valid months | `0.8040` | `0.8036` | `0.8643` |
| Calendar-month profile range (max − min) | `0.1141` (`11.4 pp`) | `0.0789` (`7.9 pp`, **−30.9%**) | `0.0848` |
| Calendar-month profile std dev | `0.0308` | `0.0235` (**−23.7%**) | `0.0253` |
| Winter (Dec–Feb) − Summer (Jun–Aug) median | **`+0.0454`** (`+4.5 pp`) | **`−0.0230`** (`−2.3 pp`, **−49.3% swing**) | `−0.0300` |

**Interpretation of how much variation was due to temperature:**
- Removing module heat cuts the Winter−Summer seasonal swing by **49.3%** (`+4.5 pp → −2.3 pp`) and calendar-month spread by **30.9%** (std dev down **23.7%**), eliminating the summer thermal depression that made healthy summer months look ~4.5 pp worse than winter.
- Once heat is removed, winter months show slightly *lower* array efficiency than healthy summer months (`−2.3 pp`), consistent with low-sun-angle incidence reflection (IAM), winter inter-row shading, and episodic winter inverter outages.
- **Why peak healthy months reach `PR'_25 ≈ 0.90–0.92` (`2020-08`, `2023-02`, `2023-08`):** Verified physically on `2023-02-15` (`T_amb = 10.6 °C`, `T_cell ≈ 27 °C`, `V_dc = 719 V`, `I_dc = 51.5 A/sun` matching `6 × 8.6 A`, `η_inv = 97.5%`). Clean rain-washed glass, high ABB TRIO efficiency (`97.5–98.2%`), Hyundai's `+3% / -0%` positive flash-power tolerance, and the POA sensor's empirical `~9°` westward azimuth offset (which under-reads morning POA relative to the array) combine to produce `PR'_25` values near `0.90–0.92` in the cleanest fault-free months.
- **Model sensitivity check:** Switching from SAPM open-rack (King et al., 2004) to **Faiman (2008)** shifts monthly `PR'_25` by only `0.0074` (`0.74 pp` mean absolute difference), and using the CEC database $\gamma_r = -0.440\%/^\circ\text{C}$ instead of datasheet `-0.410%/°C` shifts `PR'_25` by only `+0.0042` (`0.42 pp`). Conclusions are robust to temperature-model choice.

---

## 3. Annual & Monthly Plant Evolution (Task B2.3)

| Year | Covered Period | Valid Months | Valid Sync (% of Covered) | Valid Gross AC Energy (MWh) | Valid POA (kWh/m²) | Standard `PR` | `PR'_25` (STC) | Weather-Corrected `PR_corr` | POA-Wtd `T_cell` (°C) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **2018** | Jan 1 – Dec 31 (Full) | 9 | 88.2% | 1,151.5 | 1,778.5 | `0.7252` | `0.7791` | **`0.7250`** | 41.94 |
| **2019** | Jan 1 – Dec 31 (Full) | 12 | 99.8% | 1,395.0 | 1,985.3 | `0.7870` | `0.8450` | **`0.7863`** | 41.74 |
| **2020** | Jan 1 – Dec 31 (Full) | 12 | 100.0% | 1,485.4 | 2,061.0 | `0.8073` | `0.8667` | **`0.8065`** | 41.48 |
| **2021** | Jan 1 – Dec 31 (Full) | 10 | 91.8% | 1,317.3 | 1,829.8 | `0.8064` | `0.8625` | **`0.8028`** | 40.87 |
| **2022** | Jan 1 – Dec 31 (Full) | 10 | 91.8% | 1,364.1 | 1,966.1 | `0.7771` | `0.8415` | **`0.7826`** | 43.68 |
| **2023*** | **Jan 1 – Nov 7 (Partial)** | 10 | 98.3% | 1,299.1 | 1,786.6 | `0.8144` | `0.8756` | **`0.8147`** | 42.04 |

*\*2023 ends on November 7 in the base Solar Data Prize dataset (`10` complete calendar months).*

See [b2_2_pr_temperature_correction.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b2_2_pr_temperature_correction.png) and [b2_3_monthly_yoy_and_ranking.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b2_3_monthly_yoy_and_ranking.png).

### High-Level Plant Story (Symptoms Only — Causes to Be Confirmed in Phases B3–B4)
1. **Early underperformance (Feb 2018 – Mar 2019):** The plant's worst sustained period (`PR_corr` between `0.652` and `0.732` across Feb–Mar 2018, Jul–Sep 2018, and Dec 2018–Mar 2019), followed by an abrupt recovery in **April 2019** (`0.815`).
2. **Healthy operational plateau (Apr 2019 – Sep 2021):** `PR_corr` consistently sits near `0.80–0.84` (annual `0.807` in 2020, `0.801` in 2021), interrupted only by minor dips (`2020-01`, `2020-11..12`, `2021-10`). Note `2021-07` was excluded due to SCADA dropout (`<80%` valid sync), not confirmed plant downtime.
3. **2022 mid-year slump (May – Oct 2022):** Sustained `4–7 pp` drop below peer calendar months (`2022-05: 0.773`, `2022-07: 0.749`, `2022-08: 0.777`, `2022-10: 0.741`), pulling annual `PR_corr` down to `0.783`.
4. **2023 peak performance with one sharp single-month crash (`2023-07`):** Overall best year (`PR_corr = 0.815`, reaching `0.861` in Feb and `0.858` in Aug), punctuated by an isolated, steep drop in **July 2023** (`PR_corr = 0.701`, `-11.6 pp` vs. June and `-15.7 pp` vs. August).

---

## 4. Inverter Ranking (2018–2023 Multi-Year `PR_corr`)

Across all 24 identical `37.2 kW DC` inverters, multi-year `PR_corr` spans **`15.1` percentage points** (`0.849` top vs. `0.698` bottom — a **`63.5 MWh`** gap between the best and worst inverter). Full table in [b2_3_inverter_ranking.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b2_3_inverter_ranking.csv).

| Tier | Inverters | Multi-Year `PR_corr` | Daytime Zero Hours (2018–23) | Key Symptom Pattern |
|---|---|---:|---:|---|
| **Top 4** | `inv_20`, `inv_11`, `inv_13`, `inv_22` | `0.830 – 0.849` | `152 – 348 h` | Consistently healthy across all 6 years (`0.82–0.87` each year) |
| **Mid Fleet** | 10 inverters (`inv_09`..`inv_03`) | `0.785 – 0.824` | `206 – 1,264 h` | Generally healthy with 1–2 episodic weak years (e.g., `inv_08` in 2019 `0.686`, `inv_16` in 2021 `0.709`) |
| **Lower-Mid** | `inv_17`, `inv_05`, `inv_21`, `inv_19`, `inv_01`, `inv_24` | `0.766 – 0.775` | `318 – 1,641 h` | Distinct intermittent multi-month drops (notably `inv_19` has only `318 h` zero output yet `0.687` in 2019 → partial-output symptom!) |
| **Bottom 4** | **`inv_04`**, **`inv_02`**, **`inv_07`**, **`inv_06`** | **`0.698 – 0.735`** | **`1,721 – 2,374 h`** | Chronic severe underperformance across multiple years, especially `2018–2019` and `2022` (all 4 recover to `0.78–0.82` in 2023!) |

---

## 5. Specific Dates & Inverters to Investigate in Phases B3–B4 (Questions Raised)

At this stage we only observe **symptoms**; Phases B3 (expected-power model & peer heatmap) and B4 (voltage/current fault diagnostics) must resolve the following specific cases:

1. **Chronic bottom-4 inverters (`inv_06`, `inv_07`, `inv_02`, `inv_04`):** Why do these four accumulate `1,721–2,374` daytime zero hours each and drop to `PR_corr = 0.59–0.67` in `2018–2019` and `2022`, then recover above `0.78–0.82` in `2023`? Are these full inverter shutdowns, repeated trips, or combinations of trips + missing strings?
2. **Low-zero-hour partial-power symptom (`inv_19` in 2019 & 2021, `inv_03` in 2019 & 2022):** `inv_19` logged only `318 h` of daytime zero output across 6 years yet dropped to `PR_corr = 0.687` in 2019. Is this consistent with sustained string loss (reduced $I_{\text{DC}}$ at normal $V_{\text{DC}}$)?
3. **Isolated July 2023 crash (`2023-07`, plant `PR_corr = 0.701`):** Which specific inverters drove the sudden `-15 pp` single-month plunge in July 2023, and why did `inv_17` (`0.686`), `inv_21` (`0.743`), `inv_16` (`0.762`), and `inv_15` (`0.764`) underperform in 2023?
4. **2018–early 2019 plant-wide trough (`2018-02..03`, `2018-08..09`, `2018-12..2019-03`):** Was this driven by a subset of offline inverters (`inv_05 = 0.599`, `inv_07 = 0.623`, `inv_06 = 0.627`, `inv_01 = 0.632`, `inv_24 = 0.642` in 2018) or a plant-wide issue (note that California's 459,123-acre Mendocino Complex Fire burned into Colusa County from July 27 to September 18, 2018, blanketing Arbuckle in regional smoke and particulate fallout; CAL FIRE, 2018)?
5. **2022 mid-year slump (`2022-05`, `2022-07`, `2022-08`, `2022-10`):** Notice `inv_07` (`0.594`), `inv_04` (`0.624`), `inv_06` (`0.629`), `inv_02` (`0.648`), and `inv_01` (`0.679`) all dipped sharply in 2022—did they fail simultaneously or in staggered events?
6. **Healthy period selection for Phase B3.1 (`pvlib` model calibration):** Based on the monthly evolution, **2020 (spring–autumn)** provides a clean healthy calibration baseline, while **2021** (excluding Jul–Aug SCADA dropout) and **2023 healthy months (Jan–Jun, Aug–Oct)** provide untouched out-of-sample validation periods.

---

## 6. References

1. **IEC 61724-1:2021.** *Photovoltaic system performance – Part 1: Monitoring.*
2. **King, D. L., Boyson, W. E., & Kratochvil, J. A. (2004).** *Photovoltaic Array Performance Model.* Sandia National Laboratories Report `SAND2004-3535`.
3. **Faiman, D. (2008).** Assessing the outdoor operating temperature of photovoltaic modules. *Progress in Photovoltaics: Research and Applications*, 16(4), 307–315. `https://doi.org/10.1002/pip.813`
4. **CAL FIRE (2018).** *Mendocino Complex Incident Archive* (July 27 – September 18, 2018; Mendocino, Lake, Colusa, and Glenn Counties, CA).

