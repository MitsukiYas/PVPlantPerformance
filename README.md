# PV Plant Performance & Fault Detection (PVDAQ System 2107)

Performance evaluation (IEC 61724-1), `pvlib` expected-power modeling, inverter-level fault detection, energy loss quantification, and irradiance sensor error sensitivity study using open operational data from the NREL PVDAQ **Farm Solar Array** (System 2107).

> Status: Phases B0, B1, and B2 completed and audited (ready for Phase B3).

## Project Structure

```text
pv-plant-performance/
├── data/
│   ├── raw/          # Original downloaded files (git-ignored, never edited)
│   └── processed/    # Clean Parquet datasets with quality flags (git-ignored)
├── notebooks/        # Exploratory notebooks, one per phase
├── src/              # Reusable Python modules
├── tests/            # Unit tests for core calculations
├── results/
│   ├── figures/      # Generated plots
│   └── tables/       # Summary CSV/Markdown tables
├── docs/             # Concept notes, plant sheet, validation, report, decision log
└── README.md
```
