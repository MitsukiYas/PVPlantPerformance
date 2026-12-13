"""Unit tests for Phase B2 IEC 61724-1 Performance Ratio & temperature correction.

Includes a hand-calculated test case verifying exact PR, Y_r, Y_f, PR'_25,
and strict synchronization when one signal contains gaps (Task B2.1).
"""

from pathlib import Path
import sys

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from performance import compute_iec_performance_metrics, estimate_cell_temperature


def test_pr_hand_calculated_case():
    """Verify PR, Yr, Yf, and PR'_25 against exact manual arithmetic.

    Setup (4 x 15-min intervals = 1.0 hour, P0 = 100 kW DC):
      Interval 1: POA = 500 W/m2, P_ac = 40 kW, T_cell = 35 C (valid)
      Interval 2: POA = 1000 W/m2, P_ac = 80 kW, T_cell = 55 C (valid)
      Interval 3: POA = 500 W/m2, P_ac = 40 kW, T_cell = 35 C (valid)
      Interval 4: POA = 800 W/m2, P_ac = NaN,   T_cell = 45 C (INVALID -> must be excluded from BOTH numerator & denominator!)

    Manual calculation over valid intervals 1-3 (dt = 0.25 h):
      E_ac = (40 + 80 + 40) * 0.25 = 40.0 kWh
      H_poa = (500 + 1000 + 500) * 0.25 / 1000 = 0.50 kWh/m2
      Y_r = 0.50 / 1.0 = 0.50 h
      Y_f = 40.0 / 100.0 = 0.40 h
      PR = Y_f / Y_r = 0.40 / 0.50 = 0.8000 exact

    With gamma = -0.004 /C and T_ref = 25 C:
      k=1: 100 * 0.5 * (1 - 0.004*(35-25)) * 0.25 = 12.5 * 0.96 = 12.00 kWh
      k=2: 100 * 1.0 * (1 - 0.004*(55-25)) * 0.25 = 25.0 * 0.88 = 22.00 kWh
      k=3: 100 * 0.5 * (1 - 0.004*(35-25)) * 0.25 = 12.5 * 0.96 = 12.00 kWh
      Denom_25 = 46.00 kWh
      PR'_25 = 40.0 / 46.0 = 0.8695652...
    """
    p_ac = pd.Series([40.0, 80.0, 40.0, np.nan])
    poa = pd.Series([500.0, 1000.0, 500.0, 800.0])
    t_cell = pd.Series([35.0, 55.0, 35.0, 45.0])
    valid = pd.Series([True, True, True, True])  # Interval 4 has NaN P_ac, function must drop from both sides

    res = compute_iec_performance_metrics(
        power_ac_kw=p_ac,
        poa_wm2=poa,
        p0_dc_kw=100.0,
        valid_mask=valid,
        dt_hours=0.25,
        cell_temp_c=t_cell,
        gamma_pdc=-0.004,
        t_ref_corr_c=25.0,
    )

    assert res["n_valid"] == 3
    assert np.isclose(res["e_ac_kwh"], 40.0)
    assert np.isclose(res["h_poa_kwh_m2"], 0.50)
    assert np.isclose(res["y_r_h"], 0.50)
    assert np.isclose(res["y_f_h"], 0.40)
    assert np.isclose(res["pr"], 0.80)
    assert np.isclose(res["pr_stc25"], 40.0 / 46.0, rtol=1e-6)
    assert np.isclose(res["pr_corr"], 40.0 / 46.0, rtol=1e-6)


def test_cell_temperature_physical_monotonicity():
    """Higher irradiance or higher ambient temp raises T_cell; higher wind cools T_cell."""
    poa = pd.Series([200.0, 1000.0, 1000.0])
    tamb = pd.Series([20.0, 20.0, 20.0])
    wind = pd.Series([2.0, 2.0, 8.0])

    tc_sapm = estimate_cell_temperature(poa, tamb, wind, model="sapm")
    tc_faiman = estimate_cell_temperature(poa, tamb, wind, model="faiman")

    for tc in (tc_sapm, tc_faiman):
        # 1000 W/m2 hotter than 200 W/m2
        assert tc.iloc[1] > tc.iloc[0] + 15.0
        # Higher wind (8 m/s) cools modules relative to 2 m/s
        assert tc.iloc[2] < tc.iloc[1]
        # Hot sunny open-rack at 20 C ambient should sit ~42-55 C
        assert 40.0 < tc.iloc[1] < 58.0
