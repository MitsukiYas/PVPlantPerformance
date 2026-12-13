# Decision Log

Record every key methodological, modeling, threshold, and tooling decision here for the technical report, thesis connection, and technical interviews.

| Date | Phase | Decision | Alternatives | Reason |
|---|---|---|---|---|
| 2026-12-13 | B0.2 | Store processed time-series data in Parquet and query with DuckDB | Plain CSVs in pandas | Lower disk footprint (~12 GB free on C:) and fast column-pruned reads across multi-year data |
| 2026-12-13 | B0.2 | Exclude `data/raw/` and `data/processed/` from Git | Git LFS / committing data | Keeps repository lightweight and reproducible via `src/download.py` |
| 2026-12-13 | B0.2 | Core scope only, English language, keep raw CSVs locally | Include optional RdTools/interactive report; delete CSVs | User preference; 12 active CSVs total ~624 MB, fitting safely within ~12 GB free on C: |
| 2026-12-13 | B0.3 | Use `2107_electrical_data_v1.csv` and skip `2107_electrical_data.csv` | Download both or use unversioned file | Official 2025-02-17 changelog confirms `_v1` fixes typo header `inv_15_ac_power_iinv_149653` |
| 2026-12-13 | B0.3 | Anchor Phase B5.3 thesis sensor error study on EKO MS-80 (ISO 9060 Class A) and IEC 61724-1 ±0.5° alignment tolerance | Generic synthetic sensor errors | Directly links plant performance impact to user's thesis alignment mechanism and pyranometer |
| 2026-12-13 | B1.1 | Use the 4 base 2018–2023 Solar Data Prize CSVs (~445 MB) with `_v1` electrical file | Include 2024–2025 increments (~624 MB) | User choice; matches `2107_system_metadata.json` (`2018-12-15` to `2023-11-15`, ~4.92 years) and avoids 2025 filename/resolution changes |
| 2026-12-13 | B1.2 | Align all signals on a continuous 15-min UTC grid from left-labeled `US/Pacific` timestamps; evaluate solar position/clear-sky at midpoint `T + 7.5 min` | Fixed PST (UTC-8) or right-labeled 15-min | Clear-sky alignment across 4 seasons proves DST-aware `US/Pacific`; left-labeled 15-min matches revenue meter (`MAD = 6.67` vs `17.79 kW`); cloud-transient lag between POA and inverters is exactly `0 min` (`r = 0.912`) |
| 2026-12-13 | B1.3 | Assign uniform `37.2 kW DC` (`120 modules`: 20/string × 6 strings) to all 24 inverters | Map metadata `mod_fss_20..24` (`160/200/80`) 1-to-1 to `inv_20..24` | All 24 inverters clip at `30.0 kW`, match `~680 V / ~32.2 A` on clear days, and normalize to `116–123` modules in their healthiest year (`24 × 120 = 2,880` modules = `892.8 kW DC`) |
| 2026-12-13 | B1.3 | Use `inv_sum_clean_ac_power_kw` (excluding `flag_elec_scada_dropout`) as gross PV generation rather than `meter_ac_power_kw` | Use revenue meter directly for plant PR | Revenue meter exhibits a `-50` to `-130 kW` behind-the-meter farm irrigation load on `28%–38%` of May–July daytime intervals; using it as gross PV would fabricate summer PR drops |
| 2026-12-13 | B1.3 | Keep daytime zero inverter output valid (`flag_inv_XX_zero_day`) while flagging `2,527` SCADA all-zero intervals separately (`flag_elec_scada_dropout`) | Drop all daytime zeros as invalid | Preserves real single-inverter trips for PR and fault detection while preventing 632 h of SCADA comms dropout from corrupting plant PR |
