"""Unit & integration tests for Phase B1 (units, timezone, quality flags, clean dataset)."""

from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from cleaning import detect_stale_runs
from units_time import fahrenheit_to_celsius, localize_pacific_left, mph_to_ms


def test_unit_conversions():
    temps_c = fahrenheit_to_celsius(pd.Series([32.0, 77.0, 104.0]))
    assert np.allclose(temps_c.values, [0.0, 25.0, 40.0])

    winds_ms = mph_to_ms(pd.Series([0.0, 1.0, 10.0]))
    assert np.allclose(winds_ms.values, [0.0, 0.44704, 4.4704])


def test_dst_localization_monotonic_utc():
    # Spring forward (2021-03-14 skips 02:00-02:59) and fall back (2021-11-07 single 01:00 pass)
    naive = pd.to_datetime(
        [
            "2021-03-14 01:45:00",
            "2021-03-14 03:00:00",
            "2021-11-07 00:45:00",
            "2021-11-07 01:00:00",
            "2021-11-07 02:00:00",
        ]
    )
    loc = localize_pacific_left(naive)
    utc = loc.tz_convert("UTC")
    assert utc.is_monotonic_increasing
    # 01:45 PST -> 03:00 PDT is exactly 15 minutes apart in UTC!
    assert (utc[1] - utc[0]) == pd.Timedelta(minutes=15)


def test_detect_stale_runs():
    s = pd.Series([1.0, 2.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0, 6.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    active = s > 0.5
    flags = detect_stale_runs(s, active_mask=active, min_run=6, decimals=2)
    assert flags.iloc[2:8].all()
    assert not flags.iloc[0:2].any()
    # Zeros outside active mask must NOT be flagged as stale
    assert not flags.iloc[9:].any()


def test_clean_parquet_integrity():
    clean_path = PROJECT_ROOT / "data" / "processed" / "plant_15min_clean.parquet"
    if not clean_path.exists():
        pytest.skip("Clean Parquet not generated yet")

    df = pd.read_parquet(clean_path)
    assert len(df) == 211012
    assert df.index.is_monotonic_increasing
    assert str(df.index.tz) == "UTC"

    # Non-destructive check: raw outlier values are preserved AND flagged!
    spike_row = df.loc[df["timestamp_local"] == pd.Timestamp("2018-02-18 12:30:00")]
    assert len(spike_row) == 1
    assert float(spike_row["meter_ac_power_kw"].iloc[0]) > 1700.0
    assert bool(spike_row["flag_meter_range"].iloc[0]) is True
    assert bool(spike_row["flag_meter_valid"].iloc[0]) is False

    # Known inv_07 impossible spike (> 31 kW) is preserved AND flagged
    inv07_max = df["inv_07_ac_power_kw"].max()
    assert inv07_max > 31.0
    assert df.loc[df["inv_07_ac_power_kw"] > 31.0, "flag_inv_07_valid"].eq(False).all()

    # Known SCADA dropout intervals flagged separately from real plant outages
    assert int(df["flag_elec_scada_dropout"].sum()) > 2000
    assert int(df["flag_plant_real_outage"].sum()) > 50
