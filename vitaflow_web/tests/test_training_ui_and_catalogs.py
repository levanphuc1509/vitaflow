"""Tests cho giao diện Training 7 ngày (PC + Mobile) và danh mục món ăn/bài tập."""
import json
import re
from datetime import date
from pathlib import Path

import pytest

from ai_engine.rag import _read_food_csv
from app import create_app
from extensions import db
from models import BodyRecord, Branch, TrainingSession, User

IPHONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148 Safari/604.1"
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def training_env(temp_db_uri, tmp_path):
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
        u = User(email="t@test.vn", full_name="Lan Chi", role="member", branch_id=b.id)
        u.set_password("member123")
        db.session.add(u)
        db.session.flush()
        db.session.add(BodyRecord(user_id=u.id, day=date.today(), weight_kg=54.0,
                                  bust_cm=85.0, waist_cm=64.0, hip_cm=93.0, whr=0.69, source="manual"))
        ts = TrainingSession(user_id=u.id, day=date.today(), session_type="strength",
                             focus_area="lower_body", duration_minutes=50,
                             location="gym", notes="Hơi mỏi gối, tránh nhảy")
        db.session.add(ts)
        db.session.commit()
        ts_id = ts.id
    return app, ts_id


@pytest.mark.parametrize("ua", [None, IPHONE_UA])
def test_training_7day_ui_pc_and_mobile(training_env, ua):
    app, ts_id = training_env
    c = app.test_client()
    if ua:
        c.environ_base["HTTP_USER_AGENT"] = ua
    tok = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/login").get_data(as_text=True)).group(1)
    assert c.post("/login", data={"email": "t@test.vn", "password": "member123", "csrf_token": tok}).status_code == 302

    r = c.get("/app/training")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert html.count("day-card") == 7
    assert f"Phiên bản #{ts_id}" in html
    assert "#{ts.id}" not in html
    assert "tham khảo" in html
    assert 'name="csrf_token"' in html
    assert "0.69" in html
    assert "js/vitaflow_tools.js" in html

    m = re.search(r'<script id="vf-tools-data" type="application/json">(.*?)</script>', html, re.S)
    assert m is not None
    payload = json.loads(m.group(1))
    assert len(payload["weekDays"]) == 7
    assert payload["aiConsent"] is False
    today_item = next(d for d in payload["weekDays"] if d["isToday"])
    assert len(today_item["exercises"]) >= 1


def test_vitaflow_tools_js_has_no_mock_or_localstorage_override():
    js = (ROOT / "frontend" / "static" / "js" / "vitaflow_tools.js").read_text(encoding="utf-8")
    assert "Marcus Vance" not in js
    assert "localStorage" not in js
    assert "#004628" not in js
    assert "/app/water" in js


def test_food_and_exercise_catalogs_valid():
    rows, _ = _read_food_csv()
    assert len(rows) >= 195
    names = [r["TenMon"].strip().lower() for r in rows]
    assert len(names) == len(set(names))

    ex_path = ROOT / "data" / "exercise_catalog.json"
    data = json.loads(ex_path.read_text(encoding="utf-8"))
    assert len(data["home_bodyweight_cardio_mobility"]) >= 10
    assert len(data["gym_strength"]) >= 10
    for grp in ("home_bodyweight_cardio_mobility", "gym_strength"):
        for item in data[grp]:
            assert item["id"] and item["name"] and item["caution"]
