# PV Plant Performance & Fault Detection — NREL PVDAQ System 2107

> **Independent analysis of public open operational data** from the **Farm Solar Array** (NREL PVDAQ System 2107, Arbuckle, CA — `892.8 kW DC`, `24 × ABB TRIO-27.6-TL-OUTD-S1B` inverters, `Jan 2018 – Nov 2023`).
>
> 📄 **[Read the 6-Page Consultant Technical Report (`docs/technical_report.pdf`)](docs/technical_report.pdf)**

---

## Core Question & Headline Results

**Engineering question:** *How much energy is a real commercial PV plant silently losing to inverter and string faults over six years of operation, how reliably can physics-based telemetry rules detect and quantify those losses, and could an irradiance sensor alignment or calibration error hide a real plant fault?*

Across **5.85 years** of 15-minute operational telemetry (`7,915.2 MWh` valid gross AC output across 24 inverters):

- **Recoverable fault loss:** **`547.0 ± 35.4 MWh`** (`6.91%` of valid generation, averaging **`93.5 MWh/year`**) — **`8.7×` larger** than design-expected AC clipping (`62.6 MWh`, `0.79%`).
- **Two dominant causes (`86.0%` of recoverable loss):** complete inverter shutdowns/trips (**`315.0 ± 8.3 MWh`**, `57.6%`) and **silent multi-month string losses** (**`155.1 ± 24.4 MWh`**, `28.4%`) that dropped DC current by `1/6` (`-17%`) or `2/6` (`-34%`) at normal DC voltage without ever tripping an inverter-off alarm.
- **Sharp Pareto concentration:** the **top 5 inverters** (`inv_06`, `inv_02`, `inv_07`, `inv_04`, `inv_24`) account for **`42.3%`** of all inverter-level losses, and **two silent string losses (`inv_21` and `inv_05`) remained active** at the end of the dataset (November 2023).
- **Internal accounting coherence:** adding quantified fault losses back to actual generation restores every single year's IEC 61724-1 weather-corrected Performance Ratio (`PR'`) tightly to **`0.839–0.858`** (matching the healthiest fleet units, `inv_20 = 0.849` and `inv_11 = 0.842`).
- **Irradiance sensor error & alignment study (Thesis Link):** evaluating controlled tilt, azimuth, and calibration errors on System 2107's 2020 real weather (inverted from the field sensor's empirically detected `~9.3° W` azimuth offset via Erbs + Hay–Davies transposition, `closure RMSE = 1.7 W/m²`) proves that **`±0.5°` tilt alignment paired with an ISO 9060:2018 Class A EKO MS-80 pyranometer** keeps monitoring error below **`1.0 pp` worst-month PR** and **`10.8 W/m²` sub-daily** (`3.5×` below 1 offline inverter = `3.4 pp`), whereas typical field tilt (`±5°`) or calibration drift (`+5%` to `+10%`) masks **`1.1–2.2` offline inverters** (`68–130 MWh/yr`).

![Energy Loss Quantification, Cause Pareto & Annual PR Reconciliation](results/figures/b5_2_loss_pareto_and_reconciliation.png)

---

## Key Summary Metrics

| Dimension | Verified Metric | Notes |
|---|---|---|
| **Plant Capacity (Verified)** | `892.8 kW DC` (`24 × 37.2 kW DC`, `30.0 kW` max AC) | Operational data proves uniform `20 × 6 = 120` modules/inverter (`DC/AC = 1.35` nom / `1.24` max) |
| **Gross vs. Net Meter Audit** | `4,042` SCADA dropout intervals (`1,010.5 h`) isolated | Site revenue meter subtracts `50–130 kW` behind-the-meter farm irrigation pump load in May–Jul |
| **Performance Ratio (IEC 61724-1)** | Median `PR' = 0.8071` (`T_cell,avg = 41.97 °C`) | SAPM temperature correction reduces Winter–Summer PR swing by **`63.2%`** (`60/73` valid months) |
| **Physics Model (`pvlib`)** | `RMSE = 2.14 kW` (`7.1%` rated), `MAE = 1.28 kW`, `R² = 0.9492` | Calibrated strictly on 2020 healthy median (`L_sys = 6.29%`); validated out-of-sample on 2021 + 2023 (`n = 24,471`) |
| **Fault Detection (Real Plant)** | `2,967` non-overlapping events (`0` per-inverter overlaps) | `1,449` off, `578` string loss, `934` partial derating, `6` plant-wide events |
| **Detector Benchmark (*SIMULATED*)** | Rules: **`100.0%` recall / `0.0%` FPR / `F1 = 1.000`** | `100%` fault-class accuracy, `MDFS ≈ 13–14%`; Isolation Forest (`p≥4`): `100% / 0%`, `MDFS ≈ 8%` (binary only) |
| **Recoverable Fault Losses** | **`547.0 ± 35.4 MWh`** (`95%` GUM uncertainty) | `315.0` off + `155.1` string + `39.3` plant-wide + `37.6` derating vs. `62.6 MWh` non-fault clipping |

> **Important Methodological Note (Simulated Evaluation & Open Data):**
> Because the public NREL PVDAQ dataset does **not** include site maintenance logs, cleaning records, or inverter fault codes:
> 1. All detector **recall, false-positive rate (FPR), F1, and Minimum Detectable Fault Size (MDFS)** numbers were measured on **SIMULATED faults** injected onto verified healthy 3-day windows from strictly reserved 2021 & 2023 test days (`200` fault cases + `64` untouched healthy controls).
> 2. All real-plant root-cause interpretations are framed strictly as electrical signatures (**"consistent with"**) rather than field-confirmed mechanical failures.
> 3. This is an **independent analysis of public open data**; the author was not employed by or affiliated with the plant operator.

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
│   ├── decision_log.md             # Chronological engineering & audit decision log
│   └── portfolio_drafts.md         # Ready-to-use CV lines, Notion summary & 2-min interview walkthrough
└── data/                           # Local raw CSVs & Parquet intermediates (git-ignored)
```

---

## Data Attribution & License

This project uses public operational telemetry from the **NREL Photovoltaic Data Acquisition (PVDAQ)** open dataset (**System 2107 — Farm Solar Array**, 2023 Solar Data Prize base release, `2018–2023`), distributed under the **Creative Commons Attribution 4.0 International (CC BY 4.0)** license:

> Deline, C., Perry, K., Deceglie, M., Muller, M., Sekulic, W., & Jordan, D. (2021). *Photovoltaic Data Acquisition (PVDAQ) Public Datasets.* Open Energy Data Initiative (OEDI), National Renewable Energy Laboratory (NREL), Submission 4568. https://doi.org/10.25984/1846021

**Key Standards & Technical References:**
- **IEC 61724-1:2021** — *Photovoltaic system performance – Part 1: Monitoring* (Class A POA alignment: `±1°` tilt, `±2°` azimuth; weather-corrected PR).
- **ISO 9060:2018** — *Solar energy — Specification and classification of instruments for measuring hemispherical solar and direct solar radiation* (Class A pyranometers; **EKO MS-80** datasheet: WRR calibration uncertainty `< 0.7%` at `k = 1.96`, tilt response `< ±0.2%`, 5-year stability `< ±0.5%`).
- **JCGM 100:2008 (GUM)** — *Evaluation of measurement data — Guide to the expression of uncertainty in measurement*.
- **King et al. (2004)** SAND2004-3535 (SAPM cell temperature); **Dobos (2014)** NREL/TP-6A20-62641 (PVWatts v5); **Holmgren et al. (2018)** *pvlib python*, JOSS 3(29); **Erbs et al. (1982)** & **Hay & Davies (1980)** (diffuse separation & anisotropic transposition); **Liu et al. (2008)** (Isolation Forest).
