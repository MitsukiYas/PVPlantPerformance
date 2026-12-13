# Plant Sheet — PVDAQ System 2107 ("Farm Solar Array") (Task B0.3)

## 1. System & Site Summary

Source: `data/raw/metadata/2107_system_metadata.json` (NREL PVDAQ / OpenEI Submission 4568, DOE Solar Data Prize 2023).

| Attribute | Value | Notes |
|---|---|---|
| **System ID / Public Name** | `2107` — *Farm Solar Array* | Site ID `7211` (`FSA_1`) |
| **Location** | Arbuckle, CA, USA | Agricultural area (Sacramento Valley) |
| **Coordinates / Elevation** | `38.996306° N`, `122.134111° W`, `10.0 m` | Köppen climate: `Csa` (hot-summer Mediterranean) |
| **Commissioned (`started_on`)** | `2017-01-01` (modules `start_on: 2017-11-01`) | Base electrical/irradiance CSVs start `2017-11-01`; meter CSV starts `2017-01-01` (contradicting metadata JSON's `first_timestamp: 2018-12-15`) |
| **Reported DC Capacity** | `893.0 kW DC` | Sum of 2,880 × 310 W modules = `892.8 kW DC` |
| **Nominal / Max AC Capacity** | `662.4 kW AC` nominal / `720.0 kW AC` max | 24 × ABB `TRIO-27.6-TL-OUTD-S1B` (`27.6 kW` nominal / `30.0 kW` max AC at $\cos\varphi=1$; ABB/FIMER datasheet) |
| **Plant-level DC/AC Ratio** | `1.348` (nominal) / `1.240` (at 30 kW max AC) | Uniform across all 24 inverters (`37.2 kW DC` each, verified in Phase B1) |
| **Mounting** | Fixed ground-mount (`Schletter`, `mnt_fss_1`) | Open-rack, metadata tilt **`25.0°`**, azimuth **`180.0°`** (true south) |
| **Timezone** | `PST8PDT` (`US/Pacific`) | Verified DST-aware `US/Pacific` empirically in Phase B1.2 |
| **Timestamp Convention** | `time_interval: "L"` (left-labeled / start of interval) | Verified left-labeled `[T, T+15min)` in Phase B1.2 |
| **Selected Base Dataset Span** | `2017-11-01` through `2023-11-07` (~6.0 years) | 4 base Solar Data Prize CSVs (`466.6 MB`); optional 2024–2025 OEDI increments excluded per scope decision |
| **Resolution** | `5 min` (electrical, irradiance) / `15 min` (env, meter) | Aligned to common 15-min UTC grid (`211,012` intervals) |
| **Total Channels** | `125` in metadata / **`124` in raw CSVs** | `119` inverter channels (`inv_05_dc_voltage_v` absent from CSV) + `1` meter + `4` weather/irradiance |

---

## 2. Equipment Datasheets Summary

### 2.1 PV Module — Hyundai `HiS-M310TI`
> **Metadata & CEC Database Discrepancies:**
> 1. `2107_system_metadata.json` lists `"type": "mono-Si"`, whereas both the Hyundai TI-Series datasheet and `pvlib`'s CEC database (`Hyundai_Heavy_Industries_Green_Energy_Co__HiS_M310TI`) confirm **`Multi-c-Si`** (multi-crystalline silicon).
> 2. `pvlib`'s CEC record lists `N_s = 60` cells, which is a known SAM/CEC entry quirk—its electrical parameters ($V_{oc} = 45.3\text{ V}$, $V_{mp} = 36.0\text{ V}$) and physical dimensions ($1.960 \times 0.998\text{ m}$) confirm a **72-cell** module. Avoid relying blindly on CEC `N_s` in single-diode modeling (Phase B3.1).

| Parameter (STC: 1000 W/m², 25 °C, AM 1.5) | Datasheet Spec | `pvlib` CEC Database Value |
|---|---|---|
| Nominal Power ($P_{mp}$) | `310 W` (`+3% / -0%`) | `309.6 W` (`PTC = 279.6 W`) |
| Voltage at Max Power ($V_{mp}$) | `36.1 V` | `36.0 V` |
| Current at Max Power ($I_{mp}$) | `8.6 A` | `8.6 A` |
| Open-Circuit Voltage ($V_{oc}$) | `45.3 V` | `45.3 V` |
| Short-Circuit Current ($I_{sc}$) | `8.9 A` | `8.9 A` |
| Temp. Coefficient of $P_{mp}$ ($\gamma_{P_{mp}}$) | **`-0.41 %/°C`** | **`-0.440 %/°C`** (`gamma_r`) |
| Temp. Coefficient of $V_{oc}$ ($\beta_{V_{oc}}$) | `-0.32 %/°C` | `-0.1417 V/°C` (`-0.313 %/°C`) |
| Temp. Coefficient of $I_{sc}$ ($\alpha_{I_{sc}}$) | `+0.039 %/°C` | `+0.00433 A/°C` (`+0.049 %/°C`) |
| NOCT / Area ($A_c$) | `46 ± 2 °C` | `46.5 °C` / `1.956 m²` (`1.96 × 0.998 m`) |
| Max System Voltage | `1000 V DC` | — |

### 2.2 String Inverter — ABB `TRIO-27.6-TL-OUTD-S1B` (24 units)
Three-phase transformerless string inverter (`-S1B` = US 480 V variant with integrated string combiner/fuses and Class II SPD). Exact `pvlib` CEC entry: `ABB__TRIO_27_6_TL_OUTD_S1B_US_480__480V_`.

| Parameter | Datasheet Spec | `pvlib` CEC Database Value |
|---|---|---|
| Nominal AC Output Power ($P_{ac,\text{nom}}$) | `27.6 kW` (`27,600 W`) | `Paco = 27,600 W` |
| Maximum AC Output Power ($P_{ac,\text{max}}$) | `30.0 kW` / `30.0 kVA` (verify ceiling in data) | — |
| Rated / Max DC Input Power | `28.6 kW` rated / `31.0 kW` max usable DC | `Pdco = 28,199 W` (`Pso = 92.1 W`, `Pnt = 8.28 W`) |
| Independent MPPT Channels | `2` (`16.0 kW` max/MPPT) | — |
| Full-Power MPPT Voltage Range | `520 – 800 V DC` (abs max `1000 V DC`) | `520 – 800 V DC` (`Vdco = 715 V`) |
| Startup Voltage ($V_{\text{start}}$) | `360 V DC` (adjustable `250 – 500 V`) | — |
| Max Usable DC Current | `30.9–32 A` per MPPT (`64 A` total max) | `Idcmax = 39.44 A` (at `Vdco`) |
| Max / CEC Weighted Efficiency | `98.2%` max / `98.0%` CEC | Sandia coefficients `C0..C3` included |
| Nominal Grid AC Voltage / Frequency | `480 V` 3-phase / `60 Hz` | `Vac = 480 V` |

### 2.3 Thesis Reference Pyranometer — EKO `MS-80` (for Phase B5.3 Sensor Error Study)
Used as the reference sensor specification connecting this plant analysis to the thesis alignment mechanism (thesis mechanical alignment target: **$\pm 0.5^\circ$**, which is 2× stricter than IEC 61724-1:2021 Class A's **$\pm 1^\circ$ tilt / $\pm 2^\circ$ azimuth** requirement).

| Parameter | Specification (ISO 9060:2018 Class A, Spectrally Flat, Fast-Response) |
|---|---|
| Response Time (95%) | `< 0.5 s` |
| Calibration Uncertainty (WRR traceable, ISO 17025) | **`< 0.7%` ($k = 1.96$)** |
| Tilt Response ($0^\circ \text{ to } 90^\circ$ at $1000\text{ W/m}^2$) | **`< ±0.2%`** (quartz diffusor, hermetically sealed) |
| Non-Linearity ($100\text{–}1000\text{ W/m}^2$) | `±0.2%` |
| Directional Response (up to $80^\circ$ at $1000\text{ W/m}^2$) | `< ±10 W/m²` |
| Temperature Dependency ($-20^\circ\text{C}$ to $+50^\circ\text{C}$) | `< 1%` (`< 0.4%` smart variants) |
| Zero Offset A (thermal, $200\text{ W/m}^2$) / Offset B ($5\text{ K/h}$) | `< 1 W/m²` / `±1 W/m²` |
| Non-Stability (long-term drift) | `< ±0.5%` over 5 years |
| Spectral Range | `285 – 3000 nm` |

---

## 3. Plant & Sensor Signal-Flow Diagram

```mermaid
flowchart LR
    subgraph MET["Weather Station (ws_fss_1 — Unknown model)"]
        POA["poa_irradiance (W/m²)<br/>avg | id: 149574"]
        TAMB["ambient_temperature (°F -> °C)<br/>sample | id: 149575"]
        WSPD["wind_speed (mph -> m/s)<br/>sample | id: 149576"]
        WDIR["wind_direction (deg)<br/>sample | id: 149577"]
    end

    subgraph PV["Fixed Ground Array (Schletter, Tilt 25°, Azimuth 180°)<br/>2,880 × Hyundai HiS-M310TI = 892.8 kW DC"]
        M1["mod_fss_1 .. mod_fss_19<br/>(19 groups × 120 mods = 37.2 kW DC each)"]
        M2["mod_fss_20 (160 mods = 49.6 kW DC)<br/>mod_fss_21 (200 mods = 62.0 kW DC)"]
        M3["mod_fss_22 .. mod_fss_24<br/>(3 groups × 80 mods = 24.8 kW DC each)"]
    end

    subgraph INV["24 × ABB TRIO-27.6-TL-OUTD-S1B<br/>(inv_01 .. inv_24 | 27.6 kW nom / 30 kW max AC each)"]
        DC["DC side (per inverter)<br/>V_dc (V), I_dc (A) — avg"]
        AC["AC side (per inverter)<br/>P_ac (kW), V_ac (V), I_ac (A) — avg"]
        DC --> AC
    end

    subgraph GRID["AC Collection & Revenue Meter"]
        MTR["meter_fss_1 (revenue grade)<br/>meter_revenue_grade_ac_output (kW)<br/>avg | 15-min | id: 149578"]
        UTL["Utility Grid (480 V 3Φ / Transformer)"]
        MTR --> UTL
    end

    MET -. "Co-located meteorological reference<br/>(No module temp sensor)" .-> PV
    M1 & M2 & M3 -- "Unlinked in metadata<br/>(inverter_id = None)<br/>Verify mapping from data!" --> DC
    AC --> MTR
```

---

## 4. DC Capacity Breakdown & Unlinked Inverter Mapping Warning

All 24 module entries in `2107_system_metadata.json` have **`"inverter_id": "None"`**, and all 24 inverter entries leave `modules_per_string` and `num_strings` blank (`""`).

| Module Group(s) | Count of Groups | Modules / Group | DC Capacity / Group | Implied DC/AC (vs 27.6 kW nom) | Implied DC/AC (vs 30.0 kW max) | Total DC Capacity |
|---|---:|---:|---:|---:|---:|---:|
| `mod_fss_1` – `mod_fss_19` | 19 | `120` | `37.20 kW` | `1.35` | `1.24` | `706.80 kW` |
| `mod_fss_20` | 1 | `160` | `49.60 kW` | `1.80` | `1.65` | `49.60 kW` |
| `mod_fss_21` | 1 | `200` | `62.00 kW` | **`2.25`** | **`2.07`** | `62.00 kW` |
| `mod_fss_22` – `mod_fss_24` | 3 | `80` | `24.80 kW` | `0.90` | `0.83` | `74.40 kW` |
| **Plant Total** | **24** | **2,880** | — | **`1.35`** | **`1.24`** | **`892.80 kW`** |

> **Phase B1 Empirical Resolution:** Operational data across 2018–2023 resolved this red flag completely:
> - **All 24 inverters have uniform capacity (`120 modules = 37.2 kW DC` each; `20 modules/string × 6 parallel strings`)**, totaling `2,880 modules = 892.8 kW DC` (`DC/AC = 1.35` nominal / `1.24` at the observed `30.0 kW` AC clipping ceiling).
> - Healthy inverters operate near `V_dc ≈ 680 V` and `I_dc ≈ 32.2 A` on clear mornings, while faulted units drop in exact `1/6` current steps (`26.8 A`, `21.4 A`) at unchanged `V_dc`. The `160/200/80` counts in `mod_fss_20..24` represent physical array blocks, not inverter allocations.
> - **Missing CSV channel:** `inv_05_dc_voltage_v` is absent from `2107_electrical_data_v1.csv` (119 inverter channels present instead of 120).
> - **Revenue meter is net-of-farm-load:** `meter_ac_power_kw` subtracts a `50–130 kW` behind-the-meter agricultural irrigation load during May–July (`28–38%` of daytime intervals). Gross PV analysis uses `inv_sum_clean_ac_power_kw` (excluding `4,042` full + partial SCADA electrical dropout intervals).

---

## 5. Signal Catalog (All 125 Channels)

### 5.1 Meteorological & Revenue Meter Signals (5 channels)

| Metadata Key | Sensor Name | Raw Unit | Target Unit (SI) | Agg. Type | Source | Meaning |
|---|---|---|---|---|---|---|
| `poa_irradiance_o_149574` | `poa_irradiance (W/m^2)` | `W/m^2` | `W/m^2` | `avg` | `OTHER` (`ws_fss_1`) | Plane-of-array solar irradiance |
| `ambient_temperature_o_149575` | `ambient_temperature (F)` | **`F`** | **`°C`** | `sample` | `OTHER` (`ws_fss_1`) | Ambient air temperature (convert: $(T_F - 32)\times 5/9$) |
| `wind_speed_o_149576` | `wind_speed (mph)` | **`mph`** | **`m/s`** | `sample` | `OTHER` (`ws_fss_1`) | Wind speed (convert: $\times 0.44704$) |
| `wind_direction_o_149577` | `wind_direction (degree)` | `degree` | `deg` | `sample` | `OTHER` (`ws_fss_1`) | Wind direction |
| `meter_revenue_grade_ac_output_meter_149578` | `meter_revenue_grade_ac_output (kW)` | `kw` | `kW` | `avg` | `METER` (`meter_fss_1`) | Plant-level revenue-grade AC power output (15-min) |

### 5.2 Per-Inverter Electrical Signals (24 inverters × 5 signals = 120 channels)

For every inverter `XX` from `01` to `24` (`inv_fss_1` .. `inv_fss_24`):

| Pattern | Raw Unit | Target Unit | Agg. Type | Meaning |
|---|---|---|---|---|
| `inv_XX_dc_voltage_inv_<id>` | `V` | `V` | `avg` | Inverter DC bus / MPPT input voltage |
| `inv_XX_dc_current_inv_<id>` | `A` | `A` | `avg` | Inverter DC input current |
| `inv_XX_ac_voltage_inv_<id>` | `V` | `V` | `avg` | Inverter AC output voltage |
| `inv_XX_ac_current_inv_<id>` | `A` | `A` | `avg` | Inverter AC output current |
| `inv_XX_ac_power_inv_<id>` | `kw` | `kW` | `avg` | Inverter AC active output power |

- All 125 channels have `calc_scale = 1.0`, `calc_offset = 0.0`, `offline = false`.
- **Note on DC power:** No `dc_power` channel exists directly; approximate DC power can be computed as $P_{\text{DC}} \approx V_{\text{DC}} \cdot I_{\text{DC}} / 1000$ (kW), keeping in mind that the inverter has 2 MPPT channels and average-of-products differs slightly from product-of-averages during cloud transients.

---

## 6. What the Metadata Does NOT Say (Known Gaps & Risks)

1. **Module-to-inverter mapping (`inverter_id = "None"`):** No explicit mapping links `mod_fss_1..24` (with 80/120/160/200 modules) to `inv_01..24`.
2. **String configuration (`modules_per_string`, `num_strings`):** Blank for all 24 inverters; number of strings per MPPT channel must be inferred from $V_{\text{DC}}$ (e.g., 16–20 modules/string × 36.1 V = 578–722 V, matching the 520–800 V full-power MPPT window) and $I_{\text{DC}}$.
3. **Irradiance sensor model & calibration:** Weather station `ws_fss_1` has `manufacturer: "Unknown"`, `model: ""`. We do **not** know whether the POA sensor is a thermopile pyranometer or a silicon reference cell, its calibration dates, or whether it was replaced/recalibrated/drifted across 2018–2025 (must check in Phase B1.3!).
4. **No module/cell temperature sensor:** Back-of-module temperature is not measured; $T_c$ must be modeled from `poa_irradiance`, `ambient_temperature`, and `wind_speed`.
5. **No horizontal/component irradiance (GHI, DNI, DHI):** Only POA irradiance is recorded. Clear-sky checks (B1.2) and tilted-sensor simulations (B5.3) require transposition/decomposition models (`pvlib`).
6. **No maintenance, cleaning, or outage logs:** No ground-truth fault labels exist (hence synthetic fault injection in Phase B4.3 is required).
7. **No site layout / shading geometry:** Row pitch (ground coverage ratio), inter-row shading, or nearby agricultural obstacles (trees, barns, irrigation equipment) are undocumented.
8. **Revenue meter & AC auxiliary load details:** `meter_fss_1` manufacturer/model is `Unknown`; transformer losses or parasitic loads between the 24 inverters and the revenue meter must be checked by comparing $\sum P_{\text{inv}}$ vs. $P_{\text{meter}}$ in Phase B1.3.
9. **Module chemistry mismatch:** Metadata states `mono-Si`, while `HiS-M310TI` is multi-crystalline Si.
10. **Metadata staleness vs. OEDI S3 files:** `2107_system_metadata.json` reports `last_timestamp: 2023-11-15` (`445 MB`), whereas OEDI S3 also contains **2024** and **2025** data increments (confirmed by the 2025-06-16 and 2026-05-19 changelogs).

---

## 7. Data Source, Files & License

- **Source:** Open Energy Data Initiative (OEDI) — NREL PVDAQ Public Datasets ([OpenEI Submission 4568](https://data.openei.org/submissions/4568), DOI: `10.25984/1846021`).
- **S3 Prefix:** `s3://oedi-data-lake/pvdaq/2023-solar-data-prize/2107_OEDI/`
- **License:** **Creative Commons Attribution 4.0 International (CC BY 4.0)**.
- **Citation:** Deline, C., Perry, K., Deceglie, M., Muller, M., Sekulic, W., & Jordan, D. (2021). *Photovoltaic Data Acquisition (PVDAQ) Public Datasets* [Data set]. Open Energy Data Initiative (OEDI), National Renewable Energy Laboratory (NREL). `https://doi.org/10.25984/1846021`
- **File Versioning & Selected Scope (from `change_log_2023_Solar_Data_Prize_20250227.pdf`):**
  - `2107_electrical_data_v1.csv` (`438.57 MB`) is the **corrected** base electrical file (fixes header typo `inv_15_ac_power_iinv_149653` → `inv_15_ac_power_inv_149653`).
  - `2107_electrical_data.csv` is the **superseded** version and is **skipped** by `src/download.py`.
  - Selected project scope uses the **4 base Solar Data Prize CSVs (`466.58 MB` total, `2017-11-01` to `2023-11-09`)**; optional 2024–2025 OEDI increments are excluded per scope decision.

## 8. Equipment & Standard References

1. **Deline, C., Perry, K., Deceglie, M., Muller, M., Sekulic, W., & Jordan, D. (2021).** *Photovoltaic Data Acquisition (PVDAQ) Public Datasets.* Open Energy Data Initiative (OEDI), NREL, Submission 4568. `https://doi.org/10.25984/1846021` (CC BY 4.0).
2. **Hyundai Heavy Industries Green Energy Co., Ltd.** *TI-Series Multi-Crystalline Photovoltaic Module `HiS-M310TI` (72-cell, 310 W) Technical Datasheet*, cross-checked against `pvlib` CEC Module Database (`SAM 2018.11.11 r2`).
3. **ABB / FIMER.** *`TRIO-27.6-TL-OUTD-US-480` (`-S1B`) Three-Phase String Inverter Technical Datasheet* (`27.6 kW` nominal / `30.0 kW` max AC at $\cos\varphi = 1.0$, `30,670 VA` max apparent power), cross-checked against `pvlib` CEC Inverter Database.
4. **EKO Instruments.** *`MS-80` Pyranometer (ISO 9060:2018 Class A Spectrally Flat Fast-Response) Datasheet* (WRR ISO 17025 calibration uncertainty `< 0.7%` at $k = 1.96$, tilt response `< ±0.2%`, 95% response `< 0.5 s`).
5. **IEC 61724-1:2021.** *Photovoltaic system performance – Part 1: Monitoring* (Class A POA alignment: `±1°` tilt, `±2°` azimuth).

