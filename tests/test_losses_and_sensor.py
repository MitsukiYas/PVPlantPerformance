"""Unit tests for Phase B5 energy loss attribution and POA direct/diffuse sensor error simulation."""

from pathlib import Path
import sys

import numpy as np
import pvlib

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from sensor_error_study import decompose_poa_to_components, simulate_sensor_poa


def test_poa_decomposition_and_tilt_physics():
    """Verify POA inversion closes cleanly and steeper tilt boosts winter while lowering summer noon."""
    import pandas as pd

    site = pvlib.location.Location(38.996306, -122.134111, tz="US/Pacific", altitude=10.0)
    # Two clear solar noons: Winter solstice (Dec 21) & Summer solstice (Jun 21)
    times = pd.to_datetime(["2020-12-21 12:15:00-08:00", "2020-06-21 13:15:00-07:00"], utc=True).tz_convert("US/Pacific")
    sp = site.get_solarposition(times)
    cs = site.get_clearsky(times, model="ineichen")
    dni_ex = pvlib.irradiance.get_extra_radiation(times).values
    poa_true = pvlib.irradiance.get_total_irradiance(
        25.0, 180.0, sp["apparent_zenith"], sp["azimuth"],
        cs["dni"], cs["ghi"], cs["dhi"], dni_extra=dni_ex, model="haydavies",
    )["poa_global"].values

    ghi, dni, dhi = decompose_poa_to_components(
        poa_true, sp["apparent_zenith"].values, sp["azimuth"].values, dni_ex, times.dayofyear.values
    )
    # 1. Exact closure at (25 deg, 180 deg)
    poa_closed = simulate_sensor_poa(ghi, dni, dhi, sp["apparent_zenith"].values, sp["azimuth"].values, dni_ex, 25.0, 180.0)
    assert np.allclose(poa_closed, poa_true, rtol=0.02)

    # 2. Steeper tilt (+5 deg -> 30 deg) increases winter noon POA and reduces summer noon POA!
    poa_30 = simulate_sensor_poa(ghi, dni, dhi, sp["apparent_zenith"].values, sp["azimuth"].values, dni_ex, 30.0, 180.0)
    assert poa_30[0] > poa_closed[0]  # Winter solstice: steeper tilt captures more low-angle beam
    assert poa_30[1] < poa_closed[1]  # Summer solstice: steeper tilt increases AOI at high sun

    # 3. Calibration bias (+5%) scales POA by exact 1.05x
    poa_cal = simulate_sensor_poa(ghi, dni, dhi, sp["apparent_zenith"].values, sp["azimuth"].values, dni_ex, 25.0, 180.0, cal_bias_frac=0.05)
    assert np.allclose(poa_cal, poa_closed * 1.05, rtol=1e-6)
