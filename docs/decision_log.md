# Decision Log

Record every key methodological, modeling, threshold, and tooling decision here for the technical report, thesis connection, and technical interviews.

| Date | Phase | Decision | Alternatives | Reason |
|---|---|---|---|---|
| 2026-12-13 | B0.2 | Store processed time-series data in Parquet and query with DuckDB | Plain CSVs in pandas | Lower disk footprint (~12 GB free on C:) and fast column-pruned reads across multi-year data |
| 2026-12-13 | B0.2 | Exclude `data/raw/` and `data/processed/` from Git | Git LFS / committing data | Keeps repository lightweight and reproducible via `src/download.py` |
| 2026-12-13 | B0.2 | Core scope only, English language, keep raw CSVs locally | Include optional RdTools/interactive report; delete CSVs | User preference; 12 active CSVs total ~624 MB, fitting safely within ~12 GB free on C: |
| 2026-12-13 | B0.3 | Use `2107_electrical_data_v1.csv` and skip `2107_electrical_data.csv` | Download both or use unversioned file | Official 2025-02-17 changelog confirms `_v1` fixes typo header `inv_15_ac_power_iinv_149653` |
| 2026-12-13 | B0.3 | Anchor Phase B5.3 thesis sensor error study on EKO MS-80 (ISO 9060 Class A) and IEC 61724-1 ±0.5° alignment tolerance | Generic synthetic sensor errors | Directly links plant performance impact to user's thesis alignment mechanism and pyranometer |
