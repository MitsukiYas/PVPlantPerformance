"""Phase B0.2 environment smoke test using pvlib at PVDAQ System 2107 coordinates."""

import duckdb
import pandas as pd
import pvanalytics
import pvlib
import pyarrow
import sklearn


def test_core_libraries_import():
    """Verify required libraries are installed and importable."""
    assert hasattr(pvlib, "__version__")
    assert hasattr(pvanalytics, "__version__")
    assert hasattr(duckdb, "__version__")
    assert hasattr(pyarrow, "__version__")
    assert hasattr(sklearn, "__version__")


def test_pvlib_clearsky_poa_example():
    """Run an official-style pvlib clear-sky & POA transposition workflow for Arbuckle, CA."""
    site = pvlib.location.Location(
        latitude=38.996306,
        longitude=-122.134111,
        tz="US/Pacific",
        altitude=10.0,
        name="Farm Solar Array (PVDAQ 2107)",
    )
    times = pd.date_range(
        start="2023-06-21 00:00",
        end="2023-06-21 23:45",
        freq="15min",
        tz=site.tz,
    )
    solpos = site.get_solarposition(times)
    clearsky = site.get_clearsky(times, model="ineichen")
    poa = pvlib.irradiance.get_total_irradiance(
        surface_tilt=25.0,
        surface_azimuth=180.0,
        solar_zenith=solpos["apparent_zenith"],
        solar_azimuth=solpos["azimuth"],
        dni=clearsky["dni"],
        ghi=clearsky["ghi"],
        dhi=clearsky["dhi"],
    )

    peak_poa = float(poa["poa_global"].max())
    peak_hour = poa["poa_global"].idxmax().hour

    # Summer solstice in Northern California: peak clear-sky POA ~950-1150 W/m^2 near 13:00 PDT
    assert 900.0 < peak_poa < 1200.0, f"Unexpected clear-sky peak POA: {peak_poa}"
    assert peak_hour in (12, 13), f"Unexpected solar noon hour (PDT): {peak_hour}"
