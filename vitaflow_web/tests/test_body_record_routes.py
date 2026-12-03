"""Route tests cho số đo 3 vòng và form AI Coach (PC + Mobile) trên SQLite tạm."""
import re

import pytest

from app import create_app
from extensions import db
from models import BodyRecord, Branch, HealthProfile, User


IPHONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148 Safari/604.1"


@pytest.fixture
def client_env(temp_db_uri, tmp_path):
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": temp_db_uri,
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "SEED_DEMO": False,
        "AUTO_CREATE_DB": True,
    })
    with app.app_context():
        b = Branch(name="Test Branch")
        db.session.add(b)
        db.session.flush()
        u = User(email="m@test.vn", full_name="Minh Anh", role="member", branch_id=b.id)
        u.set_password("member123")
        db.session.add(u)
        db.session.flush()
        hp = HealthProfile(user_id=u.id, age=28, height_cm=160.0, weight_kg=55.0,
                           target_calories=1550.0, formula_parameter="minus_161", bmr=1250.0, tdee=1937.5)
        db.session.add(hp)
        db.session.commit()
        uid = u.id
    return app, uid


def _login(app, ua=None):
    c = app.test_client()
    if ua:
        c.environ_base["HTTP_USER_AGENT"] = ua
    html = c.get("/login").get_data(as_text=True)
    tok = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    r = c.post("/login", data={"email": "m@test.vn", "password": "member123", "csrf_token": tok})
    assert r.status_code == 302
    c.tok = tok
    return c


def test_profile_record_stores_3_measurements_and_reference_ratios(client_env):
    app, uid = client_env
    c = _login(app)
    r = c.post("/app/profile/record", data={
        "csrf_token": c.tok,
        "back": "nutrition",
        "weight_kg": "54.5",
        "bust_cm": "86",
        "waist_cm": "65",
        "hip_cm": "94",
        "source": "manual",
    })
    assert r.status_code == 302
    assert r.headers["Location"].endswith("/app/nutrition")
    with app.app_context():
        rec = BodyRecord.query.filter_by(user_id=uid).order_by(BodyRecord.id.desc()).first()
        assert rec is not None
        assert (rec.bust_cm, rec.waist_cm, rec.hip_cm) == (86.0, 65.0, 94.0)
        assert rec.whr == round(65 / 94, 2)
        assert rec.whtr == round(65 / 160, 2)
        assert rec.body_fat is None and rec.lbm_kg is None and rec.body_fat_source is None
        # Không tự ý đổi mục tiêu calo
        hp = HealthProfile.query.filter_by(user_id=uid).first()
        assert hp.target_calories == 1550.0


def test_profile_record_device_computes_lbm_and_manual_rejects_body_fat(client_env):
    app, uid = client_env
    c = _login(app)
    # Manual + body_fat -> bị từ chối, không tạo record
    c.post("/app/profile/record", data={
        "csrf_token": c.tok, "weight_kg": "55", "source": "manual", "body_fat": "24",
    })
    with app.app_context():
        assert BodyRecord.query.filter_by(user_id=uid).count() == 0

    # Device + body_fat -> hợp lệ, lưu LBM và body_fat_source="device"
    c.post("/app/profile/record", data={
        "csrf_token": c.tok, "weight_kg": "60", "source": "device", "body_fat": "25",
    })
    with app.app_context():
        rec = BodyRecord.query.filter_by(user_id=uid).first()
        assert rec is not None
        assert rec.body_fat == 25.0
        assert rec.body_fat_source == "device"
        assert rec.lbm_kg == 45.0


@pytest.mark.parametrize("ua", [None, IPHONE_UA])
def test_nutrition_renders_3_measurements_inputs_and_reference_label(client_env, ua):
    app, _ = client_env
    c = _login(app, ua=ua)
    r = c.get("/app/nutrition")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    for field in ('name="bust_cm"', 'name="waist_cm"', 'name="hip_cm"', 'name="source"', 'name="csrf_token"'):
        assert field in html
    assert "tham khảo" in html
