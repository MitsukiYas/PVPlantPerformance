"""Unit tests for Phase B4 rule-based fault detector."""

from pathlib import Path
import sys

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from detector import detect_inverter_interval_flags


def _make_base_arrays(n: int = 24):
    """Create 24 x 15-min (6 h) healthy unclipped midday synthetic arrays."""
    peer_p = np.full(n, 20.0)
    peer_i = np.full(n, 30.0)
    peer_v = np.full(n, 680.0)
    valid = np.ones(n, dtype=bool)
    day = np.ones(n, dtype=bool)
    scada = np.zeros(n, dtype=bool)
    n_on = np.full(n, 24)
    return peer_p, peer_i, peer_v, valid, day, scada, n_on


def test_detector_clean_healthy_zero_false_alarms():
    peer_p, peer_i, peer_v, valid, day, scada, n_on = _make_base_arrays(24)
    res = detect_inverter_interval_flags(peer_p * 0.99, peer_i * 0.99, peer_v * 1.00, valid, day, scada, peer_p, peer_i, peer_v, n_on)
    assert not res["any_fault"].any()


def test_detector_string_loss_vs_partial_derating_vs_off():
    peer_p, peer_i, peer_v, valid, day, scada, n_on = _make_base_arrays(24)

    # 1. Inverter off for 6 intervals (1.5 h >= 1.0 h threshold)
    p_off = peer_p.copy()
    p_off[4:10] = 0.0
    res_off = detect_inverter_interval_flags(p_off, peer_i, peer_v, valid, day, scada, peer_p, peer_i, peer_v, n_on)
    assert res_off["inverter_off"][4:10].all()
    assert not res_off["string_loss"].any()

    # 2. Single-string loss (-16.7%): I_dc drops 1/6, V_dc stays normal -> classified as string_loss
    p_str = peer_p.copy()
    i_str = peer_i.copy()
    p_str[2:14] *= (5.0 / 6.0)
    i_str[2:14] *= (5.0 / 6.0)
    res_str = detect_inverter_interval_flags(p_str, i_str, peer_v, valid, day, scada, peer_p, peer_i, peer_v, n_on)
    assert res_str["string_loss"][2:14].all()
    assert not res_str["partial_derating"].any()

    # 3. Voltage-abnormal partial derating (-25% P, -25% V_dc, normal I_dc) -> partial_derating
    p_der = peer_p.copy()
    v_der = peer_v.copy()
    p_der[2:14] *= 0.75
    v_der[2:14] *= 0.75
    res_der = detect_inverter_interval_flags(p_der, peer_i, v_der, valid, day, scada, peer_p, peer_i, peer_v, n_on)
    assert res_der["partial_derating"][2:14].all()
    assert not res_der["string_loss"].any()


def test_detector_ignores_clipping_and_scada_dropout():
    peer_p, peer_i, peer_v, valid, day, scada, n_on = _make_base_arrays(24)
    # Clipped midday (peer_p = 29.8 kW) -> partial drop NOT evaluated in clipped saturation
    peer_clip = np.full(24, 29.8)
    res_clip = detect_inverter_interval_flags(peer_clip * 0.85, peer_i * 0.85, peer_v, valid, day, scada, peer_clip, peer_i, peer_v, n_on)
    assert not res_clip["string_loss"].any()

    # SCADA dropout -> zero power MUST NOT trigger inverter_off
    scada_all = np.ones(24, dtype=bool)
    res_sc = detect_inverter_interval_flags(np.zeros(24), np.zeros(24), np.zeros(24), valid, day, scada_all, peer_p, peer_i, peer_v, n_on)
    assert not res_sc["any_fault"].any()
