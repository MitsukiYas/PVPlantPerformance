# Portfolio Drafts — CV, Notion & 2-Minute Interview Walkthrough

> Ready-to-use local drafts for future GitHub, Notion, and CV publishing. All metrics strictly reflect verified post-audit outputs from **open NREL PVDAQ data** (System 2107, Farm Solar Array, CC BY 4.0) — never implying employment at the plant.

---

## 1. CV Bullet Lines

### English (Concise — 1-line resume bullet)

> Analyzed 5.85 years of open operational telemetry from a real 893 kW commercial PV plant (NREL PVDAQ System 2107): computed IEC 61724-1 weather-corrected PR, built a `pvlib` expected-power model (`R² = 0.949`), developed an inverter-level fault detector (`100%` recall / `0%` FPR on simulated faults), and quantified **547 ± 35 MWh** (`6.9%` of output) in recoverable fault losses — **86%** driven by inverter trips and silent multi-month string losses — alongside a pyranometer alignment sensitivity study validating `±0.5°` (EKO MS-80) tolerances.

### English (Compact — 2-line engineering resume version)

> **PV Plant Performance & Fault Detection (Open NREL PVDAQ Data, Python / `pvlib` / DuckDB)**
> - Built an end-to-end IEC 61724-1 monitoring and fault-detection pipeline across 24 inverters (`892.8 kW DC`, 2018–2023), isolating 1,011 h of SCADA dropouts, reducing seasonal PR swing by 63% via SAPM temperature correction, and quantifying **547 ± 35 MWh** in avoidable fault losses (`8.7×` design AC clipping), including two active silent string losses (`inv_21`, `inv_05`).
> - Linked operational telemetry to thesis instrumentation via an Erbs/Hay–Davies transposition sensitivity study, proving `±0.5°` alignment + EKO MS-80 (`< 1.0 pp` PR error) prevents sensor bias from hiding real inverter failures (`3.4 pp` / `59 MWh/yr`).

### Español (Línea de CV — plantilla de Proyecto B)

> Analicé 5,85 años de datos abiertos de operación de una planta fotovoltaica comercial real de 892,8 kW DC (NREL PVDAQ System 2107): calculé su *performance ratio* corregido por temperatura según la IEC 61724-1, modelé la potencia esperada con `pvlib` (`R² = 0,949`), desarrollé un detector de fallas por inversor (`100%` sensibilidad / `0%` falsas alarmas en fallas simuladas) y cuantifiqué **547 ± 35 MWh** (`6,9%` de la generación, **93,5 MWh/año**) en pérdidas recuperables —el **86%** por disparos de inversor y pérdidas silenciosas de *strings*— además de un estudio de sensibilidad de sensores de irradiancia vinculado a mi tesis (`±0,5°`, EKO MS-80).

---

## 2. Notion Portfolio Page Draft

### One-Line Result (*Resultado*)

- **English:** *End-to-end performance audit and inverter-level fault detector on a real 893 kW commercial PV plant (open NREL PVDAQ data); quantified **547 ± 35 MWh (6.9%)** in avoidable losses — 86% from inverter trips and silent string losses — and proved `±0.5°` EKO MS-80 pyranometer alignment prevents sensor bias from masking real faults.*
- **Español:** *Detector de fallas y análisis de rendimiento de una planta fotovoltaica real (datos abiertos NREL PVDAQ, 893 kW); cuantifiqué **547 ± 35 MWh (6,9%)** en pérdidas recuperables (86% por disparos y pérdidas silenciosas de strings) y demostré que alinear un piranómetro EKO MS-80 dentro de `±0,5°` evita que el error de medición oculte fallas reales.*

### Summary (*Resumen*)

Public solar datasets are messy in the exact same ways real utility SCADA systems are: misaligned sensors, behind-the-meter farm loads corrupting the revenue meter, undocumented inverter metadata, and silent string losses that bleed energy for months without raising an alarm. Using **5.85 years** of open 15-minute telemetry from the **Farm Solar Array (NREL PVDAQ System 2107, Arbuckle, CA — 892.8 kW DC, 24 × 30 kW inverters)**, this project implements a reproducible engineering pipeline from raw CSV ingestion through IEC 61724-1 performance analysis, `pvlib` physics modeling, inverter-level fault detection (rules vs. Isolation Forest ML), GUM-uncertain MWh loss quantification, and an irradiance sensor error study directly connecting field O&M diagnostics to my undergraduate thesis on a `±0.5°` pyranometer alignment mechanism (paired with an EKO MS-80 ISO 9060 Class A pyranometer).

### My Contribution (*Mi aporte*)

- **Forensic Data Audit & Reconciliation (`DuckDB`, `pandas`, `pvlib`):** Reconciled 119 inverter channels against the site revenue meter, discovering a `50–130 kW` behind-the-meter agricultural irrigation load during May–July, isolating `1,010.5 h` of full and partial inverter SCADA dropouts, proving uniform `37.2 kW DC` capacity across all 24 inverters (correcting unlinked metadata), and detecting an empirical `~9.3° W` POA pyranometer azimuth offset via clear-sky/diurnal error analysis.
- **IEC 61724-1 Performance & Physics Baseline:** Computed weather-corrected `PR'` (cutting seasonal swing by `63.2%`) and calibrated a `pvlib` SAPM + PVWatts + 30 kW clipping model strictly on healthy 2020 fleet data (`RMSE = 2.14 kW`, `R² = 0.949` out-of-sample on 2021 + 2023).
- **Fault Detection & Honest Benchmarking:** Designed a zero-overlap, peer-normalized rule-based detector (`2,967` cataloged events across 6 years) and benchmarked it against a 2020-trained Isolation Forest on **200 simulated faults + 64 healthy controls** across all 4 seasons (`100%` recall / `0%` FPR for rules with `100%` fault-class diagnosis; ML matches recall at `p ≥ 4` and reaches `~8%` 1-day MDFS as a complementary subtle-loss watcher).
- **Energy Loss Accounting & Executive Consulting Report:** Translated faults into **`547.0 ± 35.4 MWh`** with JCGM 100:2008 (GUM) uncertainty, verified internal accounting coherence (recovered annual `PR'` flat at `0.839–0.858`), isolated `62.6 MWh` of non-fault AC clipping, and compiled an owner-first 6-page PDF report (`docs/technical_report.pdf`).
- **Thesis Instrumentation Bridge:** Inverted real 2020 POA data into DNI/DHI (Erbs + Hay–Davies, `1.7 W/m²` closure) to test tilt, azimuth, and calibration errors directly against real System 2107 fault sizes (`3.4 pp` per offline inverter).

### Link to Undergraduate Thesis (*Conexión con mi tesis*)

> *Together, my thesis and this project tell one complete PV engineering story:* **how to measure a PV plant accurately in the field** (designing a `±0.5°` mechanical alignment system for an ISO 9060 Class A EKO MS-80 pyranometer) **and how those measurements govern real O&M decisions** (showing on 6 years of real commercial SCADA data that `±5°` tilt error creates a `4.2–5.3 pp` seasonal PR seesaw that hides an entire offline inverter in winter, `+9.3° W` azimuth error destroys 15-minute modeling at `104.5 W/m²`, and `+5–10%` calibration drift permanently masks `68–130 MWh/yr` — whereas `±0.5°` + EKO MS-80 suppresses all three failure modes below `1.0 pp` PR).

### Visual Evidence to Embed on Notion

1. `results/figures/b5_2_loss_pareto_and_reconciliation.png` — Cause Pareto, 24-inverter ranking & annual PR coherence check.
2. `results/figures/b3_2_peer_deviation_heatmap.png` — 6-year 24-inverter heatmap showing silent multi-month string losses (`inv_19`, `inv_21`, `inv_05`) and outages.
3. `results/figures/b5_3_sensor_error_study.png` — Thesis sensor error study vs. real System 2107 fault magnitudes.
4. `docs/technical_report.pdf` — Attached 6-page executive PDF report.

---

## 3. Two-Minute Interview & Defense Walkthrough

### Story Arc (2 Minutes — Case Study + Methodology + Thesis Link)

1. **Hook & Data Reality (25 s):**
   "I analyzed nearly six years of open 15-minute operational data from a real 893 kW commercial PV plant in California (NREL PVDAQ System 2107, 24 string inverters). Before modeling anything, a forensic data audit caught three real-world traps: the revenue meter actually included a 50–130 kW farm irrigation pump load in summer, SCADA had over 1,000 hours of comms dropouts that looked like plant outages, and the metadata listed mismatched module counts even though all 24 inverters physically clipped at the exact same 30 kW ceiling."

2. **Hero Case Study — Silent String Loss (`inv_19` & Active `inv_21` / `inv_05`) (35 s):**
   "Using unclipped peer comparison (filtering out midday 30 kW clipping so saturation doesn't hide missing strings), I found that 86% of the plant's **547 ± 35 MWh** recoverable fault loss came from just two causes: inverter trips (58%) and **silent multi-month string losses (28%)**. For example, `inv_19` ran for **219 straight days** at `-34%` power with DC current at `0.66×` peers and DC voltage at `1.00×` peers — the textbook signature of 2 of 6 parallel strings open-circuited without ever triggering an inverter-off alarm. Even better for Monday-morning O&M, the exact same `-17%` single-string signature was still active on `inv_21` and `inv_05` at the end of the dataset."

3. **Why Each Model & Threshold Was Chosen (30 s):**
   "I kept the expected-power model physics-based (`pvlib` SAPM open-rack cell temperature + PVWatts + 30 kW AC clipping), calibrated strictly on healthy 2020 fleet data (`L_sys = 6.29%`) and validated untouched on 2021 and 2023 (`RMSE = 2.14 kW`, beating a linear baseline by 40% above 55 °C). Because the open dataset has no maintenance logs, I set rule thresholds directly from validation noise (`-12%` unclipped peer power, `I_dc/peer < 0.88`, `≥ 2 h` persistence — well above noise, cleanly below a `1/6 = 16.7%` string loss) and tested both rules and an Isolation Forest on **200 simulated faults + 64 healthy controls**. Rules achieved `100%` recall, `0%` FPR, and `100%` fault-class diagnosis — making rules the primary O&M dispatch engine, with Isolation Forest as an optional weekly watcher for subtle `8–12%` losses."

4. **Bridge to Thesis (`±0.5°` + EKO MS-80) (30 s):**
   "Finally, my validation residuals revealed an antisymmetric morning/afternoon error caused by the plant's real POA pyranometer being twisted `~9.3°` west. That led straight into my thesis link: I inverted the 2020 real weather into direct and diffuse components (`1.7 W/m²` closure) and quantified how sensor errors distort PR. I found three distinct failure modes: `±5°` tilt error creates a `4.2–5.3 pp` winter–summer seesaw that hides an entire offline inverter in winter; `+9.3°` azimuth error cancels annually but wrecks 15-minute modeling (`104.5 W/m²` RMSE); and `+5–10%` calibration drift hides `68–130 MWh/yr`. My thesis spec — `±0.5°` mechanical alignment with an EKO MS-80 Class A pyranometer — suppresses all three below `1.0 pp` monthly PR and `10.8 W/m²` sub-daily."
