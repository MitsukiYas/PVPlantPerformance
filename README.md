# PV Plant Performance & Fault Detection — NREL PVDAQ System 2107

Independent analysis of public operational data from the **Farm Solar Array** (NREL PVDAQ System 2107, Arbuckle, CA): 892.8 kW DC, 24 ABB TRIO-27.6 string inverters, January 2018 – November 2023.

📄 **[Technical report (6 pages, PDF)](docs/technical_report.pdf)**

---

## Question

How much energy did a real commercial PV plant lose to inverter and string faults over six years, how well can simple physics-based rules detect those faults from monitoring data, and could an irradiance sensor error hide them?

## Main Results

- **547.0 ± 35.4 MWh of recoverable fault losses** (6.9% of the 7,915 MWh produced; 95% uncertainty following the GUM). Inverter trips and outages account for 58% and string losses for 28%.
- **String losses raised no alarm.** DC current dropped in steps of 1/6 or 2/6 while DC voltage stayed normal. One inverter (inv_19) ran 219 days at about −34%, and inv_21 and inv_05 still showed a one-string loss when the data ends.
- **Losses are concentrated.** Five inverters (inv_06, inv_02, inv_07, inv_04, inv_24) account for 42% of inverter-level losses.
- **Detector performance (on SIMULATED faults):** the rules flagged every injected fault of 15% or more (200 cases) with no false alarms in 64 untouched healthy windows. They missed losses of 10% or less and caught 30% of the 12% losses.
- **Sensor error study, linked to my thesis:** with the thesis alignment tolerance (±0.5°) and its EKO MS-80 (ISO 9060 Class A) pyranometer, the monthly PR error stays below 1 percentage point. A 5° tilt error or a 5% calibration error is enough to hide one offline inverter (3.4 points).

![Energy losses by cause, inverter ranking and annual PR](results/figures/b5_2_loss_pareto_and_reconciliation.png)

## Data Issues Found Along the Way

- **The revenue meter is net of an on-site load.** From May to July it reads 50–130 kW below the sum of the inverters, consistent with farm irrigation behind the meter. Gross PV output is taken from the inverter sum instead.
- **About 1,010 h of SCADA dropouts** (all or several inverters reporting zero while the meter shows production) are flagged so they are not counted as outages.
- **The plane-of-array pyranometer appears rotated about 9° west** of the array: model residuals are antisymmetric between morning and afternoon.
- **Module-to-inverter mapping.** The metadata lists blocks of 80, 120, 160 and 200 modules without linking them to inverters. The data indicates 120 modules (6 strings of 20) per inverter: all 24 clip at 30 kW, have matching DC voltage and current on clear days, and faults appear in 1/6 current steps.

## Other Metrics

| Metric | Value | Notes |
|---|---|---|
| Weather-corrected PR (median month) | 0.807 | SAPM cell temperature; reduces the winter–summer PR swing by 63% |
| Expected-power model (pvlib) | RMSE 2.14 kW (7.1% of rated), R² = 0.949 | Calibrated on 2020; validated on 2021 and 2023 (n = 24,471) |
| Detected real events | 2,967 | 1,449 off, 578 string loss, 934 partial derating, 6 plant-wide |
| AC clipping (not a fault) | 62.6 MWh | Reported separately from fault losses |
| Isolation Forest (SIMULATED faults) | Same recall at ≥ 1 h persistence; detects losses down to ~8% | Does not say which fault type occurred |

## Limitations

1. The public dataset has no maintenance logs, fault codes or cleaning records. Detector recall, false alarms and minimum detectable fault size come from **SIMULATED** faults injected on healthy 2021 and 2023 days. The injected faults are clean step changes, so detection on real faults will be lower.
2. Root causes are electrical signatures ("consistent with"), not field-confirmed failures.
3. Losses are measured against the median of the other inverters, so adding them back brings each year's PR close to the healthy-inverter level by construction. That comparison is a consistency check, not an independent validation.
4. This is an independent analysis of public open data; I was not employed by or affiliated with the plant operator.

---

## Reproducing the Analysis from Scratch

The entire pipeline is deterministic and script-based (zero notebook execution-order dependencies). Running `run_all.py` downloads the 4 base open CSV files (`~467 MB` from AWS Open Energy Data Initiative S3, no credentials required), converts them to ZSTD Parquet, runs every analysis phase (B1–B5), and compiles `docs/technical_report.pdf`.

### 1. Environment Setup

```bash
git clone https://github.com/MitsukiYas/PVPlantPerformance.git
cd PVPlantPerformance

python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Run the Full End-to-End Pipeline

```bash
# Full reproduction from scratch (downloads 4 base CSVs -> generates all tables, figures, and PDF report)
python run_all.py

# Fast offline re-run if data/raw/ and data/processed/parquet/ already exist
python run_all.py --skip-download

# Run pipeline + automated pytest verification suite
python run_all.py --skip-download --run-tests
```

### 3. Run Unit & Coherence Tests Independently

```bash
pytest -v
```

---

## Repository Structure & Documentation

```text
pv-plant-performance/
├── run_all.py                      # Single-command reproducible pipeline (B1 -> B6 PDF)
├── requirements.txt                # Pinned minimum dependencies (pvlib, duckdb, scikit-learn, reportlab, ...)
├── src/
│   ├── download.py                 # B1.1 — S3 download (4 base CSVs) & DuckDB -> ZSTD Parquet conversion
│   ├── units_time.py               # B1.2 — SI unit conversion, UTC 15-min grid & clear-sky clock lag audit
│   ├── cleaning.py                 # B1.3 — Non-destructive quality flags & net-meter SCADA reconciliation
│   ├── performance.py              # B2   — IEC 61724-1 PR, SAPM temperature-corrected PR' & fleet diagnosis
│   ├── model.py                    # B3   — pvlib SAPM+PVWatts calibration (2020) & out-of-sample validation
│   ├── detector.py                 # B4.1–B4.2 — Physics rule-based fault detector & event catalog
│   ├── fault_injection.py          # B4.3 — SIMULATED fault injection & MDFS benchmark (2021/2023)
│   ├── ml_comparison.py            # B4.4 — Isolation Forest ML vs. rule-based detector benchmark
│   ├── losses.py                   # B5.1–B5.2 — Energy loss quantification, GUM uncertainty & Pareto
│   ├── sensor_error_study.py       # B5.3 — Irradiance sensor error study (EKO MS-80 & ±0.5° alignment)
│   └── build_report.py             # B6.1 — Programmatic 6-page consultant PDF report builder
├── tests/                          # Automated unit & physical-coherence tests (pytest)
├── results/
│   ├── figures/                    # All publication-DPI PNG figures (b1_1 .. b5_3)
│   └── tables/                     # All machine-readable CSV & JSON summary tables
├── docs/
│   ├── technical_report.pdf        # 6-page owner-first consultant report (start here)
│   ├── plant_sheet.md              # Verified hardware, geometry, datasheets & metadata corrections
│   ├── concepts.md                 # IEC 61724-1, pyranometer & PV modeling technical primer
│   ├── data_quality.md             # Phase B1 data audit, timestamp alignment & SCADA dropout findings
│   ├── performance_summary.md      # Phase B2 monthly/annual PR & temperature correction results
│   ├── model_validation.md         # Phase B3 physics model calibration & out-of-sample error analysis
│   ├── faults.md                   # Phase B4 fault taxonomy, real catalog & SIMULATED rules vs. ML study
│   ├── losses_and_sensor_study.md  # Phase B5 MWh losses, GUM uncertainty & thesis sensor study
│   └── decision_log.md             # Chronological engineering & audit decision log
└── data/                           # Local raw CSVs & Parquet intermediates (git-ignored)
```

---

## Data Attribution & License

The code in this repository is released under the [MIT License](LICENSE). The plant data is not included and keeps its own license, described below.

This project uses public operational telemetry from the **NREL Photovoltaic Data Acquisition (PVDAQ)** open dataset (**System 2107 — Farm Solar Array**, 2023 Solar Data Prize base release, `2018–2023`), distributed under the **Creative Commons Attribution 4.0 International (CC BY 4.0)** license:

> Deline, C., Perry, K., Deceglie, M., Muller, M., Sekulic, W., & Jordan, D. (2021). *Photovoltaic Data Acquisition (PVDAQ) Public Datasets.* Open Energy Data Initiative (OEDI), National Renewable Energy Laboratory (NREL), Submission 4568. https://doi.org/10.25984/1846021

**Key Standards & Technical References:**
- **IEC 61724-1:2021** — *Photovoltaic system performance – Part 1: Monitoring* (Class A POA alignment: `±1°` tilt, `±2°` azimuth; weather-corrected PR).
- **ISO 9060:2018** — *Solar energy — Specification and classification of instruments for measuring hemispherical solar and direct solar radiation* (Class A pyranometers; **EKO MS-80** datasheet: WRR calibration uncertainty `< 0.7%` at `k = 1.96`, tilt response `< ±0.2%`, 5-year stability `< ±0.5%`).
- **JCGM 100:2008 (GUM)** — *Evaluation of measurement data — Guide to the expression of uncertainty in measurement*.
- **King et al. (2004)** SAND2004-3535 (SAPM cell temperature); **Dobos (2014)** NREL/TP-6A20-62641 (PVWatts v5); **Holmgren et al. (2018)** *pvlib python*, JOSS 3(29); **Erbs et al. (1982)** & **Hay & Davies (1980)** (diffuse separation & anisotropic transposition); **Liu et al. (2008)** (Isolation Forest).
