# Expected Power Model, Peer Comparison & Validation (Phase B3)

Documents the physics-based expected power model (`src/model.py`, Task B3.1), peer-inverter comparison (`B3.2`), and strict out-of-sample model validation (`B3.3`) for **PVDAQ System 2107 (*Farm Solar Array*, 24 × 37.2 kW DC / 30.0 kW max AC)**.

---

## 1. Expected Power Model Architecture & Calibration (Task B3.1)

Following the parsimony principle (*start simple, add complexity only when warranted*), the per-inverter expected AC power model links four physical stages implemented via `pvlib` (Holmgren et al., 2018):

1. **Cell temperature ($T_c$):** SAPM `open_rack_glass_polymer` ($a = -3.56, b = -0.075\text{ s/m}, \Delta T = 3^\circ\text{C}$; King et al., 2004) driven by measured `poa_irradiance_wm2`, `ambient_temp_c`, and `wind_speed_ms`.
2. **DC array power ($P_{\text{DC,raw}}$):** PVWatts DC model (Dobos, 2014) with $P_0 = 37.2\text{ kW DC}$ (`120 × 310 W`) and Hyundai `HiS-M310TI` datasheet $\gamma_{P_{mp}} = -0.41\%/^\circ\text{C}$:
   $$P_{\text{DC,net}} = (1 - L_{\text{sys}}) \cdot P_0 \cdot \frac{G_{\text{POA}}}{1000} \cdot \left[1 + \gamma (T_c - 25^\circ\text{C})\right]$$
3. **General system losses ($L_{\text{sys}}$):** Single calibrated lumped loss factor capturing DC wiring, mismatch, light-induced degradation, average soiling, optical IAM, and module flash-power tolerance.
4. **Inverter conversion & AC clipping ($P_{\text{AC,exp}}$):** `pvlib.inverter.pvwatts` parameterized from the ABB/FIMER `TRIO-27.6-TL-OUTD-US-480` datasheet ($\eta_{\text{nom}} = 98.0\%$ CEC efficiency, $P_{\text{AC,max}} = 30.0\text{ kW}$ at $\cos\varphi = 1.0 \implies P_{\text{DC0,inv}} = 30.612\text{ kW}$).

### Fault-Free Calibration Protocol & Strict Train/Validation Split
- **Calibration set (2020 only, $n = 13{,}140$ active 15-min intervals):** Fitted exclusively against the **healthy fleet median inverter** (`peer_med_inv_ac_kw`) during `2020-01-01` to `2020-12-31` (`POA ≥ 100 W/m²`, `solar_elevation > 10°`, unshaded, `≥ 18` online inverters, no SCADA dropouts). Calibrating on the fleet median prevents single-inverter faults from contaminating model parameters.
- **Calibrated system loss:** **`L_sys = 6.30%`** (physically realistic for a 3-year-old utility ground-mount array with `+3%/-0%` positive flash-power tolerance).
- **Simple linear benchmark (for B3.3):** Fitted on the exact same 2020 training mask without temperature or clipping: $P_{\text{lin}} = 31.269 \cdot (G_{\text{POA}} / 1000)\text{ kW/inv}$.
- **Strictly reserved validation sets (never touched during fitting):**
  1. **Full year 2021** ($n = 13{,}140$, all 4 seasons, excluding Jul–Aug SCADA dropout intervals).
  2. **Healthy 2023** ($n = 11{,}369$, Jan–Jun & Aug–Oct, excluding the July 2023 plant crash) — tests 3-year temporal generalization.

See [b3_1_expected_vs_measured_days.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b3_1_expected_vs_measured_days.png) for 2 clear and 2 cloudy/variable validation days from 2021.

---

## 2. Out-of-Sample Model Validation & Error Structure (Task B3.3)

### 2.1 Error Metrics Explained
| Metric | Formula (Expected $y_p$ vs. Measured $y_t$) | Physical Meaning |
|---|---|---|
| **MBE** | $\frac{1}{n}\sum (y_p - y_t)$ | Systematic over- (`+`) or under-prediction (`-`) bias (kW or `%` of 30 kW rated AC) |
| **MAE** | $\frac{1}{n}\sum |y_p - y_t|$ | Typical absolute magnitude of per-interval prediction error |
| **RMSE / nRMSE** | $\sqrt{\frac{1}{n}\sum (y_p - y_t)^2}$ (`nRMSE = RMSE / 30 kW`) | Penalizes large error spikes; establishes the dispersion scale for fault thresholds |
| **$R^2$** | $1 - \sum (y_p - y_t)^2 / \sum (y_t - \bar{y}_t)^2$ | Fraction of healthy power variance explained by weather inputs |
| **Relative Error P05 / P95 / IQR** | Quantiles of $(y_t - y_p) / y_p$ (where $y_p > 2\text{ kW}$) | Non-parametric healthy envelope directly defining false-alarm boundaries for Phase B4 |

### 2.2 Overall Validation Results (Per Inverter, Rated AC = 30.0 kW)
| Dataset / Model | $n$ | MBE (kW) | MAE (kW / % rated) | RMSE (kW / % rated) | $R^2$ | Rel. Err P05 / P50 / P95 (%) |
|---|---:|---:|---:|---:|---:|---:|
| Train 2020 — Physics (`pvlib`) | 13,140 | `+0.02` | `1.31` (`4.4%`) | `1.94` (`6.5%`) | `0.9459` | `-25.5 / -0.2 / +24.5` |
| **Val 2021 — Physics (`pvlib`)** | 13,140 | `-0.02` | `1.36` (`4.5%`) | `2.47` (`8.3%`) | `0.9331` | `-34.0 / -0.2 / +32.1` |
| **Val 2023 Healthy — Physics (`pvlib`)** | 11,369 | `-0.27` | `1.20` (`4.0%`) | `1.74` (`5.8%`) | `0.9659` | `-23.1 /  0.0 / +34.7` |
| **Val Combined (2021 + 2023) — Physics** | 24,509 | **`-0.13`** | **`1.29` (`4.3%`)** | **`2.16` (`7.2%`)** | **`0.9481`** | `-28.7 / -0.1 / +33.3` |
| Val Combined (2021 + 2023) — Simple Linear | 24,509 | `-0.38` | `1.70` (`5.7%`) | `2.44` (`8.1%`) | `0.9339` | `-24.0 / +2.5 / +43.8` |
| **Val Core (`POA ≥ 200`, `elev > 15°`) — Physics** | 18,795 | `-0.24` | `1.29` (`4.3%`) | `2.16` (`7.2%`) | `0.9093` | **`-13.2 / +0.1 / +20.8`** |
| **Val Midday (`11:00–15:00`, Core) — Physics** | 10,550 | `+0.21` | **`0.90` (`3.0%`)** | **`1.93` (`6.4%`)** | `0.9027` | **`-8.7 / -0.3 / +7.1`** (`IQR 4.3%`) |

### 2.3 Where the Model Works Well vs. Where Systematic Errors Appear
Inspecting the stratified validation breakdown ([b3_3_validation_stratified.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b3_3_validation_stratified.csv) and [b3_3_model_validation.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b3_3_model_validation.png)) reveals **exact operating envelopes**:

1. **Strongest performance (high irradiance, hot weather, midday):**
   - At **`POA ≥ 800 W/m²`**: `MAE = 0.77 kW` (`2.6%` rated), `RMSE = 1.55 kW` (`5.2%` rated), relative error `P05/P95 = [-4.7%, +6.8%]` — **27% lower RMSE** than the simple linear baseline (`2.13 kW`), which fails to clip at `30.0 kW`.
   - At **`T_cell > 55 °C`** (hot summer afternoons): `MAE = 0.66 kW`, `RMSE = 1.29 kW` (`4.3%` rated) vs. `2.14 kW` for simple linear — **40% lower RMSE**, proving the SAPM + $\gamma$ thermal stage works accurately.
   - During **Spring (`RMSE = 1.75 kW`)** and **Summer (`RMSE = 1.78 kW`)**, errors are tight and well-behaved.
2. **Systematic morning vs. afternoon residual S-curve (caused by the field POA sensor's ~9.3° westward azimuth offset!):**
   - Look at Panel 2 of `b3_3_model_validation.png`: hourly MBE forms a clean antisymmetric S-curve crossing zero at **12:00 noon (`MBE = +0.015 kW, MAE = 0.65 kW`)**:
     - **Mornings (`07:00–10:00`):** `MBE = -1.30 to -1.84 kW` (model *under-predicts* because the west-rotated POA sensor reads lower irradiance than the south-facing modules).
     - **Afternoons (`15:00–18:00`):** `MBE = +1.09 to +1.21 kW` (model *over-predicts* because the west-rotated POA sensor reads higher irradiance than the array — and winter inter-row shading compounds late-afternoon drops around `15:00–16:30`, visible on `2021-01-18`).
   - **Autumn (`RMSE = 2.97 kW`)** and **`600–800 W/m²` (`RMSE = 3.12 kW`)** show elevated RMSE driven by late-afternoon winter/autumn shading and transient cloud scatter between the single-point weather station and the 893 kW array footprint.
3. **Zero re-tuning on validation:** In accordance with B3.3 discipline, the model was **not** modified after inspecting the 2021/2023 validation errors; instead, these validated error envelopes directly define the Phase B4 anomaly thresholds below.

### 2.4 Anomaly Thresholds Derived from Validation Error (Input to Phase B4.2)
Because the fleet-median peer reference completely cancels the POA sensor's `~9.3°` azimuth error, we use **two complementary anomaly thresholds** grounded in the validation error quantiles:
- **Peer-referenced single-inverter fault threshold:** **`< -10%`** below fleet median (unclipped daytime intervals, `peer_med > 5 kW`) — sits comfortably outside healthy inter-inverter spread (`±2–4%`) while still cleanly detecting a single missing string (`-16.7%` = 1 of 6 strings!).
- **Model-referenced plant/sensor fault threshold:** **`< -12%`** relative to expected `pvlib` power evaluated over **`POA ≥ 200 W/m²`, `solar_elevation > 15°`** (and midday `11:00–15:00` where healthy `P05 = -8.7%` and `IQR = 4.3%`) — avoids false alarms from the morning/late-afternoon POA azimuth bias while detecting plant-wide issues (soiling, curtailment, multi-inverter outages).

---

## 3. Peer-Inverter Comparison & Manual Review of 3 Worst Cases (Task B3.2)

Comparing each inverter's specific power ($P_{\text{inv}} / 37.2\text{ kW}$) against the fleet median on **unclipped** daytime intervals (`3 kW < peer_med < 29 kW`, preventing midday `30 kW` clipping saturation from hiding partial string faults) produced [b3_2_daily_peer_deviations.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b3_2_daily_peer_deviations.csv), [b3_2_inverter_peer_summary.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b3_2_inverter_peer_summary.csv), and the 6-year heatmap [b3_2_peer_deviation_heatmap.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b3_2_peer_deviation_heatmap.png).

### 3.1 Five Worst Inverters Over 2018–2023 (Cumulative Loss vs. Fleet Median)
| Inverter | Median Daily Dev (%) | Days `< -10%` | Days `< -25%` | Days `< -80%` (Offline) | Energy 2018–23 (MWh) | Cumulative Diff vs. Peer (MWh) |
|---|---:|---:|---:|---:|---:|---:|
| **`inv_06`** | `-2.1%` | `691` | `331` | `159` | `295.7` | **`-58.3 MWh`** |
| **`inv_07`** | `-0.7%` | `476` | `348` | `197` | `298.4` | **`-55.6 MWh`** |
| **`inv_02`** | `-2.4%` | `738` | `356` | `164` | `301.4` | **`-52.6 MWh`** |
| **`inv_04`** | `-1.1%` | `387` | `257` | `138` | `311.1` | **`-42.9 MWh`** |
| **`inv_24`** | `+0.5%` | `314` | `158` | `130` | `323.5` | **`-30.4 MWh`** |

### 3.2 Manual Review of the 3 Largest Sustained Single-Inverter Episodes
See [b3_2_worst_cases_review.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b3_2_worst_cases_review.png):

1. **`inv_06` (`2018-12-19` to `2019-07-24`, 218 days — `13.6 MWh` lost vs. peer):**
   - *Electrical trace:* Midday median `P_ac = 13.4 kW` vs. peer `20.6 kW`, `I_dc = 19.5 A` vs. `30.6 A`, `V_dc = 677.8 V` vs. `689.5 V`, with `21%` of midday intervals at `0 kW`.
   - *Symptom pattern:* Begins in December 2018 as a steady **`-16%` to `-18%`** deficit (consistent with 1 missing string), then escalates from April to July 2019 into frequent full-day inverter shutdowns (`0 kWh` spikes) before abruptly returning to normal peer tracking on `2019-07-25`.
2. **`inv_19` (`2018-11-08` to `2019-06-14`, 219 days — `12.3 MWh` lost vs. peer):**
   - *Electrical trace:* Midday median `P_ac = 12.3 kW` vs. peer `20.0 kW` (**`-33.9%` median daily deviation**), **`I_dc = 17.9 A` vs. `28.8 A`** (ratio `0.62`, i.e., `~4/6` strings!), **`V_dc = 700.7 V` vs. `704.6 V`** (normal!), and **only `0.5%` zero-power intervals**!
   - *Symptom pattern:* Textbook **2-of-6 string loss (or 1 failed MPPT/combiner input)** running silently for 7 full months with zero inverter-off alarms until repaired on `2019-06-15`.
3. **`inv_05` (`2018-04-05` to `2018-08-23`, 141 days — `11.8 MWh` lost vs. peer):**
   - *Electrical trace:* Midday median `P_ac = 10.4 kW` vs. peer `20.3 kW`, `I_dc = 15.5 A` vs. `31.7 A` (`V_dc` channel absent from raw CSV), with `34%` zero-power intervals.
   - *Symptom pattern:* Progressive partial derating from April to mid-July 2018 followed by a **complete 34-day continuous inverter outage (`0 kWh/day`)** from `2018-07-20` through `2018-08-22`, recovering abruptly on `2018-08-23`.

**Additional high-value fleet patterns visible on the heatmap (`b3_2_peer_deviation_heatmap.png`):**
- **July 2023 simultaneous group trip:** `inv_13`–`inv_18` (6 consecutive inverters) drop offline together in July 2023, directly explaining the isolated `-15 pp` July 2023 plant PR crash spotted in Phase B2.3!
- **2023 persistent single-string loss on `inv_21`:** Clean `-17%` yellow band running continuously from February 2023 through the end of the dataset (`2023-11-07`).

---

## 4. References

1. **Dobos, A. P. (2014).** *PVWatts Version 5 Manual.* National Renewable Energy Laboratory Technical Report `NREL/TP-6A20-62641`.
2. **King, D. L., Boyson, W. E., & Kratochvil, J. A. (2004).** *Photovoltaic Array Performance Model.* Sandia National Laboratories Report `SAND2004-3535`.
3. **Holmgren, W. F., Hansen, C. W., & Mikofski, M. A. (2018).** pvlib python: a python package for modeling solar energy systems. *Journal of Open Source Software*, 3(29), 884. `https://doi.org/10.21105/joss.00884`
4. **ABB / FIMER.** *`TRIO-27.6-TL-OUTD-US-480` Three-Phase String Inverter Technical Datasheet* (`P_ac,max = 30.0 kW` at $\cos\varphi = 1.0$, `98.0%` CEC efficiency).
5. **Hyundai Heavy Industries.** *`HiS-M310TI` 310 W Multi-Crystalline Module Technical Datasheet* ($\gamma_{P_{mp}} = -0.41\%/^\circ\text{C}$).
