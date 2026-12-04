"""Chỉ số cơ thể chuẩn hoá cho AI Coach (module thuần, không truy cập DB/Flask).

Nguyên tắc:
- Chỉ tính khi đủ tham số hợp lệ; thiếu thì trả None, không bịa số.
- KHÔNG gán giới tính mặc định: ngưỡng phụ thuộc giới tính (WHR) chỉ phân loại khi người dùng tự cung cấp.
- WHR/WHtR luôn mang nhãn "tham khảo", không thay thế chẩn đoán y khoa.
- Body Fat %/LBM/FFMI chỉ dùng khi body fat đến từ thiết bị đo (source="device").
- Hàm gợi ý KHÔNG bao giờ đổi mục tiêu calo; chỉ trả đề xuất + điều kiện áp dụng.
"""
import math
from datetime import datetime, timedelta

REFERENCE_LABEL = "tham khảo"
DISCLAIMER = "Chỉ số tham khảo, không thay thế chẩn đoán của bác sĩ/chuyên gia."
SOURCES = ("manual", "device", "estimate")
COMPOSITION_SOURCES = ("device",)
SEX_PARAMS = ("female", "male")

# Miền giá trị hợp lệ (người trưởng thành) - ngoài miền coi là nhập sai.
RANGES = {
    "weight_kg": (25, 300),
    "height_cm": (100, 250),
    "bust_cm": (50, 200),
    "waist_cm": (40, 200),
    "hip_cm": (40, 200),
    "neck_cm": (20, 70),
    "thigh_cm": (25, 120),
    "body_fat": (3, 70),
}
LABELS = {"weight_kg": "Cân nặng", "height_cm": "Chiều cao", "bust_cm": "Vòng ngực", "waist_cm": "Vòng eo",
          "hip_cm": "Vòng mông", "neck_cm": "Vòng cổ", "thigh_cm": "Vòng đùi", "body_fat": "Tỷ lệ mỡ"}
# Ngưỡng WHR của WHO (phụ thuộc giới tính) - chỉ dùng khi người dùng tự cung cấp tham số.
WHR_THRESHOLD = {"female": 0.85, "male": 0.90}
_INVALID = object()


def _num(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return _INVALID
    return v if math.isfinite(v) else _INVALID


def validate_measurements(data, now=None):
    """Chuẩn hoá & kiểm tra số đo. Trả (clean, errors).

    clean chỉ chứa trường hợp lệ; errors là dict trường -> thông báo tiếng Việt.
    """
    now = now or datetime.now()
    clean, errors = {}, {}
    for key, (lo, hi) in RANGES.items():
        v = _num(data.get(key))
        if v is None:
            continue
        if v is _INVALID or not lo <= v <= hi:
            errors[key] = f"{LABELS[key]} phải trong khoảng {lo}-{hi}."
        else:
            clean[key] = round(v, 1)

    source = str(data.get("source") or "").strip().lower()
    if source not in SOURCES:
        errors["source"] = "Nguồn đo phải là manual, device hoặc estimate."
    else:
        clean["source"] = source

    measured_at = data.get("measured_at")
    if isinstance(measured_at, str):
        try:
            measured_at = datetime.fromisoformat(measured_at.strip()) if measured_at.strip() else None
        except ValueError:
            measured_at = _INVALID
    if measured_at is None:
        clean["measured_at"] = now
    elif not isinstance(measured_at, datetime) or measured_at.tzinfo is not None \
            or measured_at > now + timedelta(minutes=5):
        errors["measured_at"] = "Thời điểm đo không hợp lệ (không được ở tương lai)."
    else:
        clean["measured_at"] = measured_at

    if "body_fat" in clean and clean.get("source") not in COMPOSITION_SOURCES:
        errors["body_fat"] = "Chỉ nhập tỷ lệ mỡ khi nguồn là thiết bị đo (device)."
        clean.pop("body_fat")
    if "weight_kg" not in clean and "weight_kg" not in errors:
        errors["weight_kg"] = "Vui lòng nhập cân nặng."
    return clean, errors


def _ref(value, **extra):
    return {"value": value, "label": REFERENCE_LABEL, "note": DISCLAIMER, **extra}


def whr(waist_cm, hip_cm, sex_param=None):
    """Tỷ lệ eo/mông. Chỉ phân loại khi người dùng tự cung cấp sex_param."""
    if not waist_cm or not hip_cm:
        return None
    value = round(waist_cm / hip_cm, 2)
    if sex_param in SEX_PARAMS:
        level = "cao" if value >= WHR_THRESHOLD[sex_param] else "trong ngưỡng"
        return _ref(value, level=level, basis=f"Ngưỡng WHO {WHR_THRESHOLD[sex_param]}")
    return _ref(value, level=None, basis="Chưa phân loại vì không có tham số giới tính")


def whtr(waist_cm, height_cm):
    """Tỷ lệ eo/chiều cao (ngưỡng 0.5/0.6 không phụ thuộc giới tính)."""
    if not waist_cm or not height_cm:
        return None
    value = round(waist_cm / height_cm, 2)
    level = "thấp" if value < 0.4 else "trong ngưỡng" if value < 0.5 else "tăng" if value < 0.6 else "cao"
    return _ref(value, level=level, basis="Ngưỡng 0.5 / 0.6")


def bmi(weight_kg, height_cm):
    if not weight_kg or not height_cm:
        return None
    return _ref(round(weight_kg / (height_cm / 100) ** 2, 1))


def composition(weight_kg, height_cm, body_fat, body_fat_source):
    """LBM & FFMI - chỉ khi body fat từ thiết bị đo hợp lệ."""
    if body_fat_source not in COMPOSITION_SOURCES or body_fat is None or not weight_kg:
        return None
    lo, hi = RANGES["body_fat"]
    if not lo <= body_fat <= hi:
        return None
    lbm = round(weight_kg * (1 - body_fat / 100), 1)
    ffmi = round(lbm / (height_cm / 100) ** 2, 1) if height_cm else None
    return _ref({"body_fat": body_fat, "lbm_kg": lbm, "ffmi": ffmi}, source=body_fat_source)


def summarize(m, sex_param=None):
    """Gộp các chỉ số tính được từ một bộ số đo đã validate."""
    return {
        "bmi": bmi(m.get("weight_kg"), m.get("height_cm")),
        "whr": whr(m.get("waist_cm"), m.get("hip_cm"), sex_param),
        "whtr": whtr(m.get("waist_cm"), m.get("height_cm")),
        "composition": composition(m.get("weight_kg"), m.get("height_cm"), m.get("body_fat"), m.get("source")),
        "measurements": {k: m[k] for k in ("bust_cm", "waist_cm", "hip_cm") if m.get(k)},
        "source": m.get("source"),
        "measured_at": m.get("measured_at"),
    }


def _high_central(s):
    w, r = s.get("whtr"), s.get("whr")
    return bool(w and w["level"] in ("tăng", "cao")) or bool(r and r.get("level") == "cao")


def nutrition_hints(summary, goal=None):
    """Đề xuất dinh dưỡng tham khảo. KHÔNG thay đổi mục tiêu calo."""
    hints = []
    if _high_central(summary):
        hints.append({"key": "protein_fiber",
                      "text": "Ưu tiên đạm nạc và rau/chất xơ ở mỗi bữa; hạn chế đồ ngọt, nước có đường.",
                      "applies_when": "WHtR/WHR ở mức tăng (tham khảo)"})
    if goal == "tang_co":
        hints.append({"key": "protein_spread", "text": "Chia đều đạm 3-4 bữa, có bữa phụ sau tập.",
                      "applies_when": "Mục tiêu tăng cơ do người dùng chọn"})
    if not summary.get("whtr"):
        hints.append({"key": "need_measure", "text": "Nhập vòng eo và chiều cao để có gợi ý sát hơn.",
                      "applies_when": "Thiếu số đo"})
    return {"hints": hints, "calorie_target_change": None, "requires_confirmation": True, "note": DISCLAIMER}


JOINT_KEYWORDS = {
    "knee": ("gối",), "shoulder": ("vai",), "back": ("lưng", "cột sống"),
    "wrist": ("cổ tay",), "ankle": ("cổ chân", "mắt cá"),
}
JOINT_ADVICE = {
    "knee": "Tránh nhảy/squat sâu; thay bằng glute bridge, đạp xe nhẹ.",
    "shoulder": "Tránh đẩy qua đầu; giữ tạ nhẹ, biên độ an toàn.",
    "back": "Tránh deadlift nặng/gập người có tải; ưu tiên core ổn định (bird-dog, dead bug).",
    "wrist": "Hạn chế chống đẩy trên bàn tay; dùng tay nắm/khuỷu tay.",
    "ankle": "Tránh bật nhảy; ưu tiên bài ngồi/nằm.",
}
RED_FLAGS = ("đau nhói", "sưng", "chóng mặt", "tức ngực")


def training_hints(summary, notes="", readiness=None):
    """Đề xuất tập luyện tham khảo: cường độ, lưu ý khớp. KHÔNG đổi mục tiêu calo."""
    text = (notes or "").lower()
    joints = [j for j, kws in JOINT_KEYWORDS.items() if any(k in text for k in kws)]
    intensity = "nhẹ" if joints or (readiness is not None and readiness < 60) else "vừa"
    hints = [{"key": f"joint_{j}", "text": JOINT_ADVICE[j], "applies_when": "Người dùng ghi chú về vùng này"}
             for j in joints]
    if _high_central(summary) and not joints:
        hints.append({"key": "cardio_z2", "text": "Thêm 2-3 buổi cardio nhịp tim vùng 2 (20-40 phút) mỗi tuần.",
                      "applies_when": "WHtR/WHR ở mức tăng (tham khảo)"})
    if any(k in text for k in RED_FLAGS):
        hints.insert(0, {"key": "see_doctor", "text": "Dừng tập và hỏi ý kiến bác sĩ trước khi tiếp tục.",
                         "applies_when": "Có dấu hiệu cảnh báo"})
        intensity = "tạm dừng"
    return {"intensity": intensity, "joints": joints, "hints": hints,
            "calorie_target_change": None, "requires_confirmation": True, "note": DISCLAIMER}
