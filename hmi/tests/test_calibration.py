"""Kalibrasyon matematiği: redüktör oranı, eklem limitleri, l3 / yanal ofset, çok noktalı uyum."""
import math

import pytest

from robot_hmi.calibration import (FIT_PARAMS, LIMIT_MARGIN_DEG, CalibrationResult, RatioResult, Sample,
                                   fit_model, l3_from_folded, l3_from_upright, lateral_from_upright,
                                   limit_delta, limits_from_probe, point_errors, ratio_from_turn, rms)
from robot_hmi.config import GEAR_RATIO, JOINTS
from robot_hmi.kinematics import KinematicModel

POSES = [(0, 10, 20), (30, -20, 40), (-45, 30, -30), (60, 0, 90), (10, 45, -60), (-90, 20, 15),
         (120, -40, 70), (-150, 60, -90)]


def samples_from(model: KinematicModel, poses=POSES, noise=0.0):
    out = []
    for i, p in enumerate(poses):
        xyz = model.fk(list(p)).tcp.copy()
        if noise:
            xyz = xyz + noise * math.cos(i * 1.7)          # yinelenebilir, sıfır ortalamalı sapma
        out.append(Sample(tuple(float(a) for a in p), tuple(float(a) for a in xyz)))
    return out


# ------------------------------------------------------------------- redüktör oranı

def test_ratio_matches_when_output_equals_command():
    r = ratio_from_turn(90, 90, GEAR_RATIO, "J1")
    assert r.ok and r.measured == pytest.approx(GEAR_RATIO) and r.error_pct == pytest.approx(0)


def test_ratio_is_larger_when_output_falls_short():
    r = ratio_from_turn(90, 45, GEAR_RATIO, "J2")
    assert r.measured == pytest.approx(2 * GEAR_RATIO)
    assert not r.ok and "tekrarlayın" in r.note
    assert r.correction == pytest.approx(2.0)


def test_ratio_small_deviation_is_reported_but_not_alarming():
    r = ratio_from_turn(90, 89, GEAR_RATIO)              # %1.1 sapma
    assert r.ok is False or abs(r.error_pct) < 2
    r2 = ratio_from_turn(90, 85, GEAR_RATIO)             # %5.9 sapma
    assert not r2.ok and "güncellemek" in r2.note


def test_ratio_opposite_sign_means_direction_inverted():
    r = ratio_from_turn(90, -90, GEAR_RATIO)
    assert not r.ok and "DIR_INVERT" in r.note and r.measured == GEAR_RATIO


@pytest.mark.parametrize("cmd,meas", [(0, 90), (90, 0), (float("nan"), 90), (90, float("inf"))])
def test_ratio_rejects_bad_input(cmd, meas):
    with pytest.raises(ValueError):
        ratio_from_turn(cmd, meas, GEAR_RATIO)


# ------------------------------------------------------------------- eklem limitleri

def test_limits_keep_margin_inside_mechanical_stop():
    r = limits_from_probe(-162.0, 168.0, "J1")
    assert r.safe_min == pytest.approx(-162 + LIMIT_MARGIN_DEG)
    assert r.safe_max == pytest.approx(168 - LIMIT_MARGIN_DEG)
    assert r.complete and "320" in r.note


def test_limits_single_direction_is_incomplete():
    r = limits_from_probe(-80.0, None, "J2")
    assert not r.complete and r.safe_max is None and "eksik" in r.note


def test_limits_reject_inverted_or_too_narrow_range():
    with pytest.raises(ValueError):
        limits_from_probe(10.0, -10.0)
    with pytest.raises(ValueError):
        limits_from_probe(0.0, 2 * LIMIT_MARGIN_DEG - 1)


def test_limit_delta_shows_difference_from_code():
    j = JOINTS[0]
    r = limits_from_probe(j.min_deg, j.max_deg, j.key)      # tam koddaki sınıra kadar gidildi
    text = limit_delta(r, 0)
    assert f"{LIMIT_MARGIN_DEG:+.1f}" in text and f"{-LIMIT_MARGIN_DEG:+.1f}" in text


# --------------------------------------------------------------- l3 ve yanal ofset

def test_l3_from_upright_inverts_forward_kinematics():
    m = KinematicModel(l3=190.0)
    z = float(m.fk([0, 0, 0]).tcp[2])
    assert l3_from_upright(z, m) == pytest.approx(190.0)


def test_l3_from_folded_uses_lateral_and_shoulder_offset():
    m = KinematicModel(l3=205.0, lateral=40.0, a1=12.0)
    f = m.fk([0, 0, 90])
    reach = math.hypot(f.tcp[0], f.tcp[1])
    assert l3_from_folded(reach, m) == pytest.approx(205.0, abs=1e-6)


def test_l3_rejects_impossible_measurement():
    m = KinematicModel()
    with pytest.raises(ValueError):
        l3_from_upright(m.h1 + m.l2 - 1, m)                 # uç omuzun altında olamaz
    with pytest.raises(ValueError):
        l3_from_folded(-5, m)


def test_lateral_is_the_measured_offset_itself():
    assert lateral_from_upright(-37.5) == pytest.approx(-37.5)
    with pytest.raises(ValueError):
        lateral_from_upright(900)                           # mm yerine başka birim girilmiş


# ------------------------------------------------------------------ çok noktalı uyum

def test_fit_recovers_true_lengths_from_exact_points():
    truth = KinematicModel(h1=170.0, l2=250.0, l3=205.0, lateral=38.0)
    fit = fit_model(KinematicModel(), samples_from(truth), FIT_PARAMS)
    assert fit.after_rms < 0.01 and fit.improved
    for p in FIT_PARAMS:
        assert getattr(fit.model, p) == pytest.approx(getattr(truth, p), abs=0.05)


def test_fit_tolerates_measurement_noise():
    truth = KinematicModel(l3=200.0, lateral=25.0)
    fit = fit_model(KinematicModel(), samples_from(truth, noise=1.5), FIT_PARAMS)
    assert fit.after_rms < 2.0
    assert fit.model.l3 == pytest.approx(200.0, abs=4) and fit.model.lateral == pytest.approx(25.0, abs=4)


def test_fit_single_parameter_only_moves_that_one():
    start = KinematicModel()
    truth = KinematicModel(l3=215.0)
    fit = fit_model(start, samples_from(truth), ("l3",))
    assert fit.model.l3 == pytest.approx(215.0, abs=0.05)
    assert fit.model.l2 == start.l2 and fit.model.lateral == start.lateral


def test_fit_on_matching_model_reports_no_improvement():
    m = KinematicModel()
    fit = fit_model(m, samples_from(m), FIT_PARAMS)
    assert not fit.improved and "iyileşmedi" in fit.note and fit.after_rms < 1e-6


def test_fit_rejects_too_few_points_and_unknown_params():
    m = KinematicModel()
    with pytest.raises(ValueError):
        fit_model(m, samples_from(m, POSES[:1]), FIT_PARAMS)      # 3 denklem < 4 parametre
    with pytest.raises(ValueError):
        fit_model(m, samples_from(m), ("clearance",))
    with pytest.raises(ValueError):
        fit_model(m, samples_from(m), ())


def test_fit_stays_inside_physical_bounds_with_absurd_points():
    m = KinematicModel()
    bad = [Sample(p, (9999.0, -9999.0, 9999.0)) for p in POSES]
    fit = fit_model(m, bad, FIT_PARAMS)
    assert 1 <= fit.model.l3 <= 2000 and abs(fit.model.lateral) <= 300 and 1 <= fit.model.h1 <= 2000


def test_rms_and_point_errors_agree():
    truth = KinematicModel(l3=210.0)
    ss = samples_from(truth)
    errs = point_errors(KinematicModel(), ss)
    assert len(errs) == len(ss)
    assert rms(KinematicModel(), ss) == pytest.approx(math.sqrt(sum(e * e for e in errs) / len(errs)))


# ----------------------------------------------------------------------- toplu sonuç

def test_result_dict_is_json_ready_and_round_trips_samples():
    import json
    cal = CalibrationResult()
    cal.ratios["J1"] = ratio_from_turn(90, 88, GEAR_RATIO, "J1")
    cal.limits["J2"] = limits_from_probe(-85.0, 85.0, "J2")
    cal.lengths["l3"] = 201.25
    cal.samples = samples_from(KinematicModel(l3=201.25))
    cal.fit_before = KinematicModel()
    cal.fit = fit_model(KinematicModel(), cal.samples, FIT_PARAMS)
    cal.notes.append("ölçüm: açıölçer ±0.5°")
    d = json.loads(json.dumps(cal.as_dict(), ensure_ascii=False))
    assert d["schema_version"] == 1
    assert d["gear_ratios"]["J1"]["assumed"] == GEAR_RATIO
    assert d["joint_limits"]["J2"]["safe_min"] == pytest.approx(-85 + LIMIT_MARGIN_DEG)
    assert d["lengths_mm"]["l3"] == pytest.approx(201.25)
    assert len(d["samples"]) == len(POSES)
    assert Sample.from_dict(d["samples"][0]).joints_deg == cal.samples[0].joints_deg
    assert d["fit"]["model"]["l3"] == pytest.approx(201.25, abs=0.05)
    assert not cal.empty and CalibrationResult().empty


def test_sample_from_dict_validates_length():
    with pytest.raises(ValueError):
        Sample.from_dict({"joints_deg": [0, 0], "xyz_mm": [0, 0, 0]})


def test_ratio_result_is_immutable():
    r = RatioResult("J1", 38.4, 38.4, 0.0, True, "")
    with pytest.raises(Exception):
        r.measured = 1.0
