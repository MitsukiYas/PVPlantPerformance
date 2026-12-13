"""Unit tests for Phase B3 expected power model & error metrics."""

from pathlib import Path
import sys

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from model import INV_PAC_MAX_KW, compute_error_metrics, predict_inverter_pvwatts_ac


def test_expected_power_physical_behavior_and_clipping():
    """Verify monotonicity with irradiance, thermal derating, and 30 kW AC clipping."""
    poa = np.array([0.0, 500.0, 500.0, 1200.0])
    tc = np.array([25.0, 25.0, 65.0, 20.0])
    pac = predict_inverter_pvwatts_ac(poa, tc, loss_frac=0.05)

    # Zero irradiance -> zero AC output
    assert pac[0] == 0.0
    # 500 W/m2 at 25 C with 5% loss and ~98% inverter eff -> ~17.3 kW
    assert 16.5 < pac[1] < 18.0
    # Hotter cell (65 C vs 25 C -> +40 C at -0.41%/C = -16.4%) reduces AC output noticeably
    assert pac[2] < pac[1] * 0.86
    # High irradiance + cool cell clips cleanly at 30.0 kW AC ceiling
    assert np.isclose(pac[3], INV_PAC_MAX_KW, atol=0.05)


def test_error_metrics_exact():
    y_true = np.array([10.0, 20.0, 30.0])
    y_pred = np.array([11.0, 19.0, 33.0])
    # err = [+1, -1, +3] -> MBE = +1.0, MAE = 5/3, RMSE = sqrt(11/3)
    m = compute_error_metrics(y_true, y_pred, rated_kw=30.0)
    assert m["n"] == 3
    assert np.isclose(m["mbe_kw"], 1.0, atol=1e-3)
    assert np.isclose(m["mae_kw"], 5.0 / 3.0, atol=1e-3)
    assert np.isclose(m["rmse_kw"], np.sqrt(11.0 / 3.0), atol=1e-3)
