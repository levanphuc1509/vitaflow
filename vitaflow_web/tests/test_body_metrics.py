"""Unit test cho ai_engine.body_metrics (thuần, không cần DB)."""
from datetime import datetime, timedelta

import pytest

from ai_engine import body_metrics as bm

NOW = datetime(2026, 12, 3, 12, 0)


def v(**kw):
    return bm.validate_measurements({"source": "manual", "weight_kg": 55, **kw}, now=NOW)


# ---------- validate ----------
def test_valid_three_measurements_and_source():
    clean, err = v(bust_cm="86", waist_cm=66, hip_cm=94, height_cm=160)
    assert err == {}
    assert clean["bust_cm"] == 86 and clean["waist_cm"] == 66 and clean["hip_cm"] == 94
    assert clean["source"] == "manual" and clean["measured_at"] == NOW


@pytest.mark.parametrize("key,val", [("bust_cm", 30), ("waist_cm", 250), ("hip_cm", "abc"),
                                     ("neck_cm", 5), ("thigh_cm", 200), ("height_cm", 90), ("weight_kg", "nan")])
def test_out_of_range_rejected(key, val):
    clean, err = v(**{key: val})
    assert key in err and key not in clean


@pytest.mark.parametrize("src", ["", "guess", None])
def test_source_required(src):
    _, err = bm.validate_measurements({"weight_kg": 55, "source": src}, now=NOW)
    assert "source" in err


def test_estimate_is_valid_source_but_no_body_fat():
    clean, err = v(source="estimate", body_fat=25)
    assert clean["source"] == "estimate" and "body_fat" in err and "body_fat" not in clean


def test_body_fat_only_from_device():
    clean, err = v(source="device", body_fat=25)
    assert err == {} and clean["body_fat"] == 25


def test_measured_at_future_or_tz_rejected():
    _, err = v(measured_at=(NOW + timedelta(hours=1)).isoformat())
    assert "measured_at" in err
    _, err = v(measured_at="2026-12-01T07:00:00+07:00")
    assert "measured_at" in err
    clean, err = v(measured_at="2026-12-01T07:00")
    assert err == {} and clean["measured_at"] == datetime(2026, 12, 1, 7)


def test_weight_required():
    _, err = bm.validate_measurements({"source": "manual"}, now=NOW)
    assert "weight_kg" in err


# ---------- chỉ số tham khảo ----------
def test_whr_needs_both_and_never_assumes_sex():
    assert bm.whr(None, 94) is None and bm.whr(66, None) is None
    r = bm.whr(66, 94)
    assert r["value"] == 0.70 and r["label"] == "tham khảo" and r["level"] is None
    assert bm.whr(78, 94, "female")["level"] == "trong ngưỡng"
    assert bm.whr(82, 94, "female")["level"] == "cao"
    assert bm.whr(82, 94, "male")["level"] == "trong ngưỡng"
    assert bm.whr(66, 94, "unknown")["level"] is None


@pytest.mark.parametrize("waist,level", [(60, "thấp"), (75, "trong ngưỡng"), (85, "tăng"), (100, "cao")])
def test_whtr_levels(waist, level):
    r = bm.whtr(waist, 160)
    assert r["level"] == level and r["label"] == "tham khảo" and r["note"]


def test_whtr_missing():
    assert bm.whtr(70, None) is None


def test_composition_only_device():
    assert bm.composition(60, 160, 25, "manual") is None
    assert bm.composition(60, 160, 25, "estimate") is None
    assert bm.composition(60, 160, None, "device") is None
    c = bm.composition(60, 160, 25, "device")
    assert c["value"] == {"body_fat": 25, "lbm_kg": 45.0, "ffmi": 17.6} and c["label"] == "tham khảo"
    assert bm.composition(60, None, 25, "device")["value"]["ffmi"] is None


def test_summarize_from_manual_has_no_composition():
    clean, _ = v(waist_cm=66, hip_cm=94, height_cm=160)
    s = bm.summarize(clean)
    assert s["composition"] is None and s["whtr"]["value"] == 0.41 and s["whr"]["level"] is None
    assert s["measurements"] == {"waist_cm": 66, "hip_cm": 94}


# ---------- gợi ý không đổi mục tiêu calo ----------
def test_nutrition_hints_never_change_calories():
    s = bm.summarize(v(waist_cm=88, hip_cm=96, height_cm=160)[0])
    out = bm.nutrition_hints(s, goal="tang_co")
    assert out["calorie_target_change"] is None and out["requires_confirmation"] is True
    keys = {h["key"] for h in out["hints"]}
    assert {"protein_fiber", "protein_spread"} <= keys
    assert all("applies_when" in h for h in out["hints"])


def test_nutrition_hints_ask_for_measurements_when_missing():
    out = bm.nutrition_hints(bm.summarize(v()[0]))
    assert [h["key"] for h in out["hints"]] == ["need_measure"]


def test_training_hints_joints_and_red_flags():
    s = bm.summarize(v(waist_cm=66, height_cm=160)[0])
    out = bm.training_hints(s, notes="Hơi đau đầu gối và vai")
    assert out["intensity"] == "nhẹ" and set(out["joints"]) == {"knee", "shoulder"}
    assert out["calorie_target_change"] is None
    out = bm.training_hints(s, notes="đau nhói lưng")
    assert out["intensity"] == "tạm dừng" and out["hints"][0]["key"] == "see_doctor"
    assert bm.training_hints(s, readiness=50)["intensity"] == "nhẹ"
    assert bm.training_hints(s)["intensity"] == "vừa"


def test_training_cardio_hint_when_central_high():
    s = bm.summarize(v(waist_cm=90, height_cm=160)[0])
    assert any(h["key"] == "cardio_z2" for h in bm.training_hints(s)["hints"])
