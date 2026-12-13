# Photovoltaics Performance & Monitoring Concepts (Task B0.1)

A concise engineering reference connecting solar resource physics, plant power conversion, and **IEC 61724-1** performance metrics before modeling PVDAQ System 2107.

---

## 1. Horizontal vs. Plane-of-Array (POA) Irradiance

Solar irradiance ($G$, in $\text{W/m}^2$) is the instantaneous solar power per unit area; integrating it over time yields **irradiation** ($H$, in $\text{kWh/m}^2$ or $\text{Wh/m}^2$).

- **GHI (Global Horizontal Irradiance):** Total solar irradiance on a flat horizontal surface:
  $$G_{\text{GHI}} = G_{\text{DNI}} \cos(\theta_z) + G_{\text{DHI}}$$
  where $G_{\text{DNI}}$ is Direct Normal Irradiance, $G_{\text{DHI}}$ is Diffuse Horizontal Irradiance, and $\theta_z$ is the solar zenith angle.
- **POA (Plane-of-Array Irradiance, $G_i$):** Total irradiance incident on the tilted, oriented surface of the PV modules (for System 2107: fixed tilt $\beta = 25^\circ$, azimuth $\gamma = 180^\circ$ south). Transposition models (e.g., Hay–Davies [Hay & Davies, 1980], Perez [Perez et al., 1990], or isotropic) decompose POA into three physical components:
  $$G_{\text{POA}} = G_{b,\text{POA}} + G_{d,\text{POA}} + G_{r,\text{POA}}$$
  1. **Direct beam ($G_{b,\text{POA}} = G_{\text{DNI}} \cos(\text{AOI})$):** Sensitive to angle of incidence ($\text{AOI}$), and therefore highly sensitive to sensor tilt/azimuth misalignment.
  2. **Sky diffuse ($G_{d,\text{POA}}$):** Scattered light from the sky dome; decreases gently as tilt increases (reduced sky view factor), though circumsolar and horizon brightening remain anisotropic.
  3. **Ground-reflected ($G_{r,\text{POA}} = \rho \, G_{\text{GHI}} \frac{1 - \cos\beta}{2}$):** Depends on ground albedo ($\rho \approx 0.2$ for typical soil/grass) and tilt $\beta$.

**Why this matters for System 2107 & the thesis (Phase B5.3):** System 2107 measures $G_{\text{POA}}$ directly without separate GHI/DNI/DHI sensors. Because tilted surfaces receive more winter beam irradiance (lower sun elevation) and slightly less high-summer beam irradiance than horizontal surfaces, a POA sensor tilted off the array plane introduces a **seasonally varying bias**—not a simple constant percentage error—which must be modeled using separate direct and diffuse components.

---

## 2. Effect of Temperature on PV Power

Crystalline silicon cells are semiconductor p–n junctions whose bandgap narrows as cell temperature ($T_c$) rises:

- **Short-circuit current ($I_{sc}$)** increases slightly ($\alpha_{I_{sc}} \approx +0.04\%/^\circ\text{C}$).
- **Open-circuit voltage ($V_{oc}$)** drops significantly ($\beta_{V_{oc}} \approx -0.32\%/^\circ\text{C}$).
- **Net effect on maximum power ($P_{mp}$):** Voltage loss dominates, so power declines linearly with temperature above Standard Test Conditions ($T_{\text{STC}} = 25^\circ\text{C}$):
  $$P_{\text{DC}}(G_{\text{POA}}, T_c) \approx P_0 \cdot \frac{G_{\text{POA}}}{G_{\text{STC}}} \cdot \left[1 + \gamma_{P_{mp}} (T_c - 25^\circ\text{C})\right]$$
  For the Hyundai `HiS-M310TI` module, $\gamma_{P_{mp}} = -0.41\%/^\circ\text{C}$.

**Why a plant performs worse on a hotter day:** On a hot summer afternoon in Arbuckle, CA ($T_{\text{amb}} = 40^\circ\text{C}$, $G_{\text{POA}} = 1000\text{ W/m}^2$, light wind), open-rack ground-mounted modules heat up to $T_c \approx 65\text{–}70^\circ\text{C}$ ($+40\text{–}45^\circ\text{C}$ above STC). At $-0.41\%/^\circ\text{C}$, that alone cuts DC output by **16–18%** relative to STC—even when every module and inverter is completely healthy. Without temperature correction, normal summer heat looks like a plant-wide fault.

**Estimating $T_c$ without a module sensor:** Because System 2107 has no back-of-module temperature sensor, $T_c$ is estimated from $G_{\text{POA}}$, $T_{\text{amb}}$, and wind speed ($v_w$) using mounting-specific empirical models—specifically the **Sandia Array Performance Model (SAPM)** `open_rack_glass_polymer` parameters ($a = -3.56$, $b = -0.075\text{ s/m}$, $\Delta T = 3^\circ\text{C}$; King et al., 2004) cross-checked against the **Faiman** model ($U_0 = 25.0\text{ W/(m}^2\text{K)}$, $U_1 = 6.84\text{ W/(m}^3\text{s}^{-1}\text{K)}$; Faiman, 2008). Mounting geometry matters because open-rack ground arrays convect heat from both front and rear surfaces, running $10\text{–}15^\circ\text{C}$ cooler than insulated/flush roof mounts under identical weather (King et al., 2004).

---

## 3. Energy Path & Main Losses

```text
Sunlight (G_POA)
  │  ├─ Optical losses: shading (row-to-row / horizon), soiling (dust/pollen), IAM reflection
  ▼
PV Modules (DC)
  │  ├─ Conversion & array losses: thermal (-0.41%/°C), low-irradiance, spectral, LID, degradation, mismatch
  ▼
Strings & DC Cabling
  │  ├─ DC BOS losses: string open-circuit / blown fuse, ohmic I²R voltage drop, combiner issues
  ▼
String Inverters (24 × ABB TRIO-27.6)
  │  ├─ Inverter losses: DC–AC conversion (~1.8–2.0%), MPPT tracking error, AC clipping (DC/AC > 1),
  │  │  thermal derating, standby/night consumption, trips & grid-voltage curtailment
  ▼
AC Collection & Revenue Meter
     └─ AC BOS losses: AC cabling ohmic losses, transformer core/load losses, meter calibration drift
```

---

## 4. IEC 61724-1 Performance Indicators & Monitoring Classes

**IEC 61724-1** (*Photovoltaic system performance – Part 1: Monitoring*) standardizes how PV plants are instrumented and evaluated across climates and sizes:

| Indicator | Symbol | Formula | Meaning |
|---|---|---|---|
| **Reference Yield** | $Y_r$ | $\dfrac{H_{\text{POA}}}{G_{\text{STC}}}$ ($G_{\text{STC}} = 1\text{ kW/m}^2$) | Equivalent peak sun hours (h) received on the array plane |
| **Array Yield** | $Y_a$ | $\dfrac{E_{\text{DC}}}{P_0}$ | Equivalent hours (h) of DC energy delivered per kW DC installed |
| **Final Yield** | $Y_f$ | $\dfrac{E_{\text{AC}}}{P_0}$ | Equivalent hours (h) of AC energy delivered per kW DC installed |
| **Array Capture Loss** | $L_c$ | $Y_r - Y_a$ | Losses from irradiance to DC output (thermal, soiling, shading, DC faults) |
| **BOS / Inverter Loss** | $L_{\text{BOS}}$ | $Y_a - Y_f$ | Losses from DC to AC meter (inverter efficiency, clipping, AC wiring) |
| **Performance Ratio** | $PR$ | $\dfrac{Y_f}{Y_r} = \dfrac{E_{\text{AC}}}{P_0 \cdot (H_{\text{POA}} / G_{\text{STC}})}$ | Dimensionless ratio of actual AC energy to ideal STC energy (typical healthy utility fixed-tilt: **0.75–0.85**) |
| **Temperature-Corrected PR** | $PR'$ | $\dfrac{E_{\text{AC}}}{\sum_k P_0 \cdot \frac{G_{\text{POA},k}}{G_{\text{STC}}} \cdot \left[1 + \gamma (T_{c,k} - T_{\text{ref}})\right] \Delta t_k}$ | Removes seasonal thermal swing by normalizing to $T_{\text{ref}} = 25^\circ\text{C}$ (or annual irradiance-weighted mean $T_{\text{mod,avg}}$ for weather-corrected $PR_{\text{corr}}$) |

> **Critical synchronization rule:** Every timestamp $k$ included in $E_{\text{AC}}$ must also have valid $G_{\text{POA},k}$ (and vice versa). Computing $E_{\text{AC}}$ and $H_{\text{POA}}$ over mismatched valid timestamps silently corrupts $PR$.

### Connection to IEC 61724-1 Class A Monitoring & Thesis Scope
- **IEC 61724-1:2021 Class A** (highest accuracy, used for utility/commercial acceptance and performance guarantees) specifies:
  - **ISO 9060:2018 Class A** spectrally flat pyranometer (such as the **EKO MS-80** used in the thesis: calibration uncertainty $< 0.7\%$ at $k=1.96$, tilt response $< \pm 0.2\%$, response time $< 0.5\text{ s}$; EKO Instruments datasheet).
  - **POA sensor mounting alignment tolerance (IEC 61724-1 Class A):** within **$\pm 1^\circ$ in tilt** and **$\pm 2^\circ$ in azimuth** relative to the PV array plane.
  - **Thesis alignment mechanism target ($\pm 0.5^\circ$):** Twice as strict as IEC 61724-1 Class A's $\pm 1^\circ$ tilt limit (matching precision leveling / digital inclinometer specifications). In **Phase B5.3**, we simulate **both** the thesis $\pm 0.5^\circ$ tolerance, the IEC 61724-1 Class A limits ($\pm 1^\circ$ tilt / $\pm 2^\circ$ azimuth), and larger field misalignments (including the $\sim 9^\circ$ azimuth offset empirically observed on System 2107's own POA sensor!).
- Because $PR \propto 1 / H_{\text{POA}}$, any systematic calibration drift or mounting misalignment in the irradiance sensor directly scales $PR$—potentially masking real inverter/soiling losses or creating false alarms.

---

## 5. References

1. **IEC 61724-1:2021** — *Photovoltaic system performance – Part 1: Monitoring* (Edition 2.0, International Electrotechnical Commission, 2021; superseding IEC 61724-1:2017).
2. **ISO 9060:2018** — *Solar energy – Specification and classification of instruments for measuring hemispherical solar and direct solar radiation*.
3. **King, D. L., Boyson, W. E., & Kratochvil, J. A. (2004).** *Photovoltaic Array Performance Model.* Sandia National Laboratories Report `SAND2004-3535`.
4. **Faiman, D. (2008).** Assessing the outdoor operating temperature of photovoltaic modules. *Progress in Photovoltaics: Research and Applications*, 16(4), 307–315. `https://doi.org/10.1002/pip.813`
5. **Hay, J. E., & Davies, J. A. (1980).** Calculation of the solar radiation incident on an inclined surface. *Proceedings of the First Canadian Solar Radiation Data Workshop*, pp. 59–72.
6. **Ineichen, P., & Perez, R. (2002).** A new airmass independent formulation for the Linke turbidity coefficient. *Solar Energy*, 73(3), 151–157. `https://doi.org/10.1016/S0038-092X(02)00045-2`
7. **Holmgren, W. F., Hansen, C. W., & Mikofski, M. A. (2018).** pvlib python: a python package for modeling solar energy systems. *Journal of Open Source Software*, 3(29), 884. `https://doi.org/10.21105/joss.00884`
8. **EKO Instruments.** *MS-80 / MS-80S ISO 9060:2018 Class A Spectrally Flat Fast-Response Pyranometer — Technical Specifications Datasheet.*

