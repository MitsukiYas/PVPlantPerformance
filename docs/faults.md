# Fault Taxonomy, Rule-Based Detection, Simulated Evaluation & ML Comparison (Phase B4)

Defines the detectable fault classes for **PVDAQ System 2107 (*Farm Solar Array*)** (`B4.1`), documents the explainable rule-based detector (`src/detector.py`, `B4.2`), evaluates its accuracy on simulated faults (`src/fault_injection.py`, `B4.3`), and compares it honestly against an unsupervised Isolation Forest model (`src/ml_comparison.py`, `B4.4`).

---

## 1. Fault Taxonomy & Detectability Matrix (Task B4.1)

Every inverter in System 2107 has identical installed capacity (`20 modules/string × 6 parallel strings = 120 modules = 37.2 kW DC`, `30.0 kW` max AC) and reports `P_ac`, `V_ac`, `I_ac`, `I_dc`, and `V_dc` (except `inv_05`, which lacks `V_dc`).

| Fault Type | Electrical Trace (`V_dc`, `I_dc`, `P_ac`) | Spatial Scope | Onset Speed | Main Confusers | Detectable in Our Data? |
|---|---|---|---|---|---|
| **Inverter Off / Trip** | `P_ac ≈ 0`, `I_dc ≈ 0`, `V_dc ≈ 0` (or open-circuit `V_oc`) while peers generate | Single inverter (or multi-inverter feeder group) | Sudden (step drop) | Inverter SCADA comms dropout (all 24 = `0` while meter exports), nighttime/dense overcast | **Yes (High confidence)** — SCADA dropouts already isolated via revenue meter cross-check |
| **String Loss** (open string / blown fuse / disconnected combiner) | `V_dc` normal (`±8%` of peer), `I_dc` drops in `~1/6` (`-16.7%`) steps, `P_ac` drops proportionally | Single inverter | Sudden (step drop, often persistent for weeks/months) | Midday `30 kW` AC clipping (masks `1/6` loss at peak sun), localized shading | **Yes (High confidence)** — evaluated strictly on unclipped peer intervals (`5–29 kW`); `inv_05` relies on `P_ac` + `I_dc` without `V_dc` |
| **Partial Derating / MPPT-Voltage Fault** | `P_ac` drops `>12%` with abnormal `V_dc` (`V_dc / V_peer ∉ [0.92, 1.08]`, e.g., bypassed substrings, thermal/grid derating, MPPT stuck) | Single inverter | Sudden or intermittent | Partial shading on 1 inverter, intermittent trips inside 15-min averages | **Yes (Medium–High confidence)** — separated from `string_loss` via event-median `V_dc` & `I_dc` ratios |
| **Soiling / Wildfire Ash / Plant-Wide Curtailment** | `I_dc` and `P_ac` drop gradually across **all** inverters together (`V_dc` normal) relative to `pvlib` expected power | Plant-wide (all 24 inverters) | Gradual (days to weeks) or multi-day plateau | POA sensor calibration drift/soiling, seasonal winter shading, wildfire smoke spectral shifts | **Partially (Plant-wide multi-day)** — detectable via midday (`11:00–15:00`) fleet median vs. `pvlib` model (`< -12%` for `≥ 3` days); cannot separate module soiling from site-wide curtailment without cleaning logs |
| **Shading** (inter-row / local obstacle) | Predictable diurnal drop in `I_dc` & `P_ac` (and sometimes `V_dc` bypass-diode step) at identical solar azimuth/elevation angles | Single inverter (pole/tree) or plant-wide (winter rows) | Gradual & recurring daily | Morning POA sensor azimuth offset (`~9.3°` west) | **Excluded as fault class** — winter afternoon inter-row shading & morning POA shading are documented as operational geometry effects rather than equipment failures |
| **Power Limitation (AC Clipping)** | Flat `P_ac = 29.5–30.0 kW` plateau while `POA` keeps rising; `V_dc` rises slightly off MPP, `I_dc` caps | Single or all inverters (`DC/AC = 1.24` at `30 kW`) | Smooth daily midday cap | Faulty underperforming peer looks identical when clipped | **Tracked separately (`flag_inv_XX_clipped`), NOT a fault** — explicitly excluded from partial-fault rules |
| **Sensor Fault / Misalignment** | Missing, out-of-range, stale POA/weather readings, or diurnal antisymmetric residual vs. clear sky | Weather station (plant-wide impact on model) | Sudden (failure) or permanent (misalignment) | Plant-wide soiling or cloud cover | **Tracked separately in Phase B1.3 & B3.3** — peer-based inverter detection is 100% immune to POA sensor errors |

---

## 2. Rule-Based Detector Design & Real-Plant Results (Task B4.2)

Implemented in [detector.py](file:///C:/Users/Pedro/Documents/pv-plant-performance/src/detector.py). Every threshold was **pre-justified from Phase B3.3's validation residual distribution** before running on the 6-year dataset:

1. **Inverter Off / Trip (`inverter_off`):** `P_ac ≤ 0.2 kW` while fleet median `peer_p ≥ 5.0 kW` (`n_inv_online ≥ 12`, non-SCADA-dropout), persistence **`≥ 4` active intervals (`1.0 h`)**.
2. **Partial Underperformance (`string_loss` vs. `partial_derating`):** Evaluated strictly on unclipped intervals (`5.0 ≤ peer_p < 29.0 kW`, `P_ac > 0.2 kW`), requiring `(P_ac − peer_p) / peer_p < -12%` for **`≥ 8` active intervals (`2.0 h`)** (safely outside Phase B3's `±2–4%` healthy peer spread while capturing a single `1/6 = -16.7%` string loss). Contiguous alarms are grouped into physical events (bridging overnight/clipping/cloudy gaps `≤ 36 h`) and classified holistically at the event level:
   - **`string_loss`:** Event-median `I_dc / I_peer < 0.88` AND normal `V_dc / V_peer ∈ [0.92, 1.08]` (or `inv_05` where `V_dc` is absent).
   - **`partial_derating`:** Event-median deviates outside the pure current-only string-loss signature (e.g., depressed `V_dc`).
3. **Plant-Wide Underperformance (`plant_wide_underperformance`):** Daily midday (`11:00–15:00`, `POA ≥ 200 W/m²`, `elev > 15°`) healthy fleet median falls **`< -12%`** below `pvlib` expected power (outside Phase B3.3's midday `P05 = -8.7%`) for **`≥ 3` consecutive valid days**.

### Summary of Real-Plant Detected Events (`2018-01-01` to `2023-11-07`)
Full catalog in [b4_2_detected_events.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b4_2_detected_events.csv) and timeline in [b4_2_detected_faults_timeline.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b4_2_detected_faults_timeline.png).

| Fault Class | Events | Active Fault Hours | Share of Inverter Fault Hours | Typical Physical Signature |
|---|---:|---:|---:|---|
| **`string_loss`** | `466` | **`30,762.0 h`** | **`63.0%`** | Silent multi-week/month `-17%` or `-34%` drops (`I_dc/peer ≈ 0.83` or `0.66`, `V_dc/peer ≈ 1.00`) |
| **`inverter_off`** | `966` | **`16,305.2 h`** | **`33.4%`** | Complete shutdowns (`-100%`) ranging from 1-hour trips to 43-day outages |
| **`partial_derating`** | `326` | `1,776.5 h` | `3.6%` | Voltage-abnormal or mixed derating (e.g., `inv_06`/`inv_07` in June 2018 at `V_dc/peer = 0.33`, `-60%`) |
| **`plant_wide_underperformance`** | `6` | `254.2 h` (midday) | — | Multi-day fleet-wide drops vs. `pvlib`, led by **July 26 – Oct 1, 2018** (`-13%` to `-17%`, matching the 2018 Mendocino Complex Fire smoke/ash window!) |
| **Total** | **`1,764`** | **`49,097.9 h`** | `100%` | Severity split: `670` Critical, `478` High, `616` Moderate |

### Manual Review of Representative Real Events
- **`EVT-0247` (`inv_24`, `inverter_off`, `2018-05-28` to `2018-07-10`, 43 days / `463.5` active h):** Complete shutdown (`-100%`) during peak summer irradiance.
- **`EVT-0569` (`inv_19`, `string_loss`, `2019-02-14` to `2019-06-14`, 120 days / `843.5` active h):** Median `-33.9%`, `I_dc/peer = 0.66`, `V_dc/peer = 1.00` — textbook 2-of-6 string loss.
- **`EVT-1715` (`inv_05`, `string_loss`, `2023-07-12` to `2023-11-01`, 112 days / `972.8` active h):** Median `-16.5%`, `I_dc/peer = 0.83` (~1/6 string loss; `V_dc` unavailable on `inv_05`).
- **`EVT-0267` (`inv_07`, `partial_derating`, `2018-06-11` to `2018-06-16`, 5.4 days / `41.3` active h):** Median `-60.6%`, `I_dc/peer = 0.39`, `V_dc/peer = 0.33` — severe DC bus/MPPT voltage collapse.
- **`EVT-0371`, `EVT-0392`, `EVT-0473` (`PLANT_FLEET`, `plant_wide_underperformance`, `2018-07-26` to `2018-10-01`):** Fleet-wide `-12.6%` to `-16.6%` midday deficit coinciding precisely with the 2018 Mendocino Complex Fire in Colusa County (CAL FIRE, 2018).

---

## 3. Synthetic Fault Injection Benchmark — SIMULATED RESULTS (Task B4.3)

> **Important disclaimer:** Because System 2107 has no maintenance logs, **all recall, false-alarm, and delay figures in §3 and §4 are measured on SIMULATED faults** injected onto verified healthy 3-day windows from strictly reserved **2021 and healthy 2023** days across all 4 seasons (`64` untouched healthy control windows + `20` balanced windows per fault scenario).

Implemented in [fault_injection.py](file:///C:/Users/Pedro/Documents/pv-plant-performance/src/fault_injection.py); results in [b4_3_fault_injection_results.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b4_3_fault_injection_results.csv) and [b4_3_fault_injection_eval.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b4_3_fault_injection_eval.png).

| Simulated Fault Category | Injected Scenarios (`n = 20` each) | Hit Rate (TPR) | Exact Class Accuracy | Outside-GT FA Rate | Median Detection Delay |
|---|---|---:|---:|---:|---:|
| **Healthy Controls (no fault)** | `64` clean 3-day windows (4 seasons) | — | `100.0%` clean | **`0.0%`** (`0/64`) | — |
| **Inverter Off (`-100%`)** | `1 h`, `2 h`, `1 d` (`n = 60`) | **`100.0%`** | **`100.0%`** | `0.0%` | **`60 min`** |
| **String Loss (`1/6`, `2/6`, `3/6`)** | `16.7%` (`2 h, 1 d, 3 d`), `33.3%`, `50%` (`n = 100`) | **`100.0%`** | **`100.0%`** | `3.0%` | **`120 min`** |
| **Partial Derating (V-drop)** | `-20%` (`1 d`), `-35%` (`1 d`) (`n = 40`) | **`100.0%`** | **`100.0%`** | `5.0%` | **`120 min`** |
| **MDFS Sweep (`1 d` duration)** | `-5%` / `-8%` / `-10%` / **`-12%`** / **`-15%`** | `0%` / `0%` / `0%` / **`25%`** / **`100%`** | — | `0%–5%` | `120–135 min` |

- **Minimum Detectable Fault Size (MDFS) of Rule Detector:** **`~13–14%`** power/current loss (`25%` recall at `-12%`, jumping to **`100%` recall at `-15%` and at `1/6 = -16.7%` single-string loss**), with **`0.0%` false alarms across 64 clean 3-day control windows**.

---

## 4. Honest Comparison with Machine Learning — Isolation Forest (Task B4.4)

Implemented in [ml_comparison.py](file:///C:/Users/Pedro/Documents/pv-plant-performance/src/ml_comparison.py). An unsupervised **Isolation Forest** (Liu et al., 2008; `n_estimators = 200, contamination = 0.01`, persistence `≥ 6` active intervals = `1.5 h`) was trained **strictly on `59,368` verified healthy operational intervals from 2020** using 6 pure observable features (`rel_p_peer`, `rel_i_peer`, `rel_v_peer`, `rel_p_model`, causal 2-hour rolling `rel_p_peer`, and `P_ac / 30`)—with **zero overlap with the 2021/2023 test windows** and **zero target-leaking rule flags**.

Full comparison in [b4_4_rule_vs_ml_comparison.csv](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/tables/b4_4_rule_vs_ml_comparison.csv) and [b4_4_rule_vs_ml_comparison.png](file:///C:/Users/Pedro/Documents/pv-plant-performance/results/figures/b4_4_rule_vs_ml_comparison.png).

| Criterion (Identical 2021/2023 Simulated Benchmark) | Rule-Based Detector (`src/detector.py`) | Isolation Forest ML (`2020`-trained) |
|---|---|---|
| **Target Fault Hit Rate (`n = 200` cases)** | **`100.0%`** (`200/200`) | `90.0%` (`180/200`; missed 1-h trips due to `1.5 h` persistence; `100%` on `≥ 2 h` faults) |
| **Healthy Control False Alarm Rate (`n = 64` windows)** | **`0.0%`** (`0/64`) | **`0.0%`** (`0/64`) |
| **Target Fault F1 Score** | **`1.000`** | `0.947` |
| **Median Detection Delay (Target Faults)** | `60 min` (off) / `120 min` (partial) | `90 min` (uniform `6 × 15 min` persistence) |
| **Minimum Detectable Fault Size (1-day MDFS)** | `~13–14%` (`0%` at `8–10%`, `25%` at `12%`, `100%` at `15%`) | **`~8%`** (**`100%` at `8%`, `10%`, `12%`, `15%`**, `5%` at `5%`) |
| **Fault-Type Classification (`off` / `string` / `derate`)** | **Built-in (`100%` simulated accuracy)** | **None** (binary anomaly flag only) |
| **Operator Explainability & Maintenance** | **Very high** — every alarm states exact `ΔP`, `I_dc/peer`, `V_dc/peer`, and estimated missing strings; zero retraining | **Low–Moderate** — opaque anomaly score; requires periodic retraining as array degrades or hardware changes |

### Practical Plant Recommendation
**Use the Rule-Based Detector as the primary O&M alarm engine, optionally paired with Isolation Forest as a low-priority early-warning watcher:**
1. For daily O&M dispatch on System 2107, the **rule-based detector is sufficient and strictly preferable**: it achieves `100%` simulated recall and `0%` control FPR on every physically actionable inverter fault (`inverter_off`, `≥1/6` string loss, voltage derating), tells the technician *what* failed (`~1/6` vs `~2/6` strings vs tripped inverter vs voltage collapse), and requires no model retraining.
2. **Where ML genuinely adds value:** Because Isolation Forest evaluates `P_ac`, `I_dc`, `V_dc`, and 2-hour rolling trends jointly, it lowers MDFS from **`~13–14%` down to `~8%`** with `0%` control FPR—making it genuinely useful as a secondary weekly *subtle-degradation/soiling* alert for partial faults smaller than one full string (`-8%` to `-12%`).

---

## 5. References

1. **Liu, F. T., Ting, K. M., & Zhou, Z.-H. (2008).** Isolation Forest. *Proceedings of the 8th IEEE International Conference on Data Mining (ICDM)*, pp. 413–422. `https://doi.org/10.1109/ICDM.2008.17`
2. **Pedregosa, F. et al. (2011).** Scikit-learn: Machine Learning in Python. *Journal of Machine Learning Research*, 12, 2825–2830.
3. **IEC 61724-1:2021.** *Photovoltaic system performance – Part 1: Monitoring.*
4. **CAL FIRE (2018).** *Mendocino Complex Incident Archive* (July 27 – September 18, 2018; Colusa County, CA).
