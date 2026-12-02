"""Kiểm thử các route & luồng Tập luyện (Giai đoạn 2).

Chạy: cd vitaflow_web ; python -m pytest tests/test_training_routes.py -v
DB: SQLite tạm trong %TEMP% qua make_app() (DATABASE_URL, AUTO_CREATE_DB=0, SEED_DEMO=0).
"""

import os
import tempfile
from datetime import date, time
from pathlib import Path

import pytest

PWD = "Passw0rd!x"


# ----------------------------------------------------------------------------- app & dữ liệu
def make_app():
    fd, path = tempfile.mkstemp(suffix="_test.db")
    os.close(fd)
    db_uri = "sqlite:///" + path.replace("\\\\", "/")
    os.environ["DATABASE_URL"] = db_uri
    os.environ["DATABASE_URL"] = db_uri
    os.environ["AUTO_CREATE_DB"] = "0"
    os.environ["SEED_DEMO"] = "0"
    from app import create_app
    app = create_app(config={"SQLALCHEMY_DATABASE_URI": db_uri})
    upload_path = tempfile.mkdtemp(prefix="vitaflow-test-uploads-")
    app.config.update(TESTING=True, SESSION_PROTECTION=None, UPLOAD_FOLDER=upload_path,
                      AUTO_CREATE_DB=False, SEED_DEMO=False)
    if "_test.db" not in str(app.config.get("SQLALCHEMY_DATABASE_URI", "")):
        pytest.exit("DỪNG: app không dùng DB tạm. Sửa make_app() để trỏ DB test, tránh ghi vào DB thật.", 2)
    app.login_manager.session_protection = None
    app._test_db_path = path
    app._test_upload_path = upload_path
    return app


@pytest.fixture(scope="module")
def app():
    app = make_app()
    from extensions import db
    with app.app_context():
        db.create_all()  # chỉ cho DB test tạm
    yield app
    try:
        os.remove(app._test_db_path)
    except OSError:
        pass
    for p in Path(app._test_upload_path).iterdir():
        p.unlink()
    os.rmdir(app._test_upload_path)


@pytest.fixture(scope="module")
def ids(app):
    from extensions import db
    from models import Branch, Shift, User
    with app.app_context():
        br = Branch(name="Test", address="x", lat=10.8, lng=106.7)
        db.session.add(br)
        db.session.flush()

        def mk(role, email, name, **kw):
            u = User(full_name=name, email=email, role=role, active=True, **kw)
            u.set_password(PWD)
            db.session.add(u)
            db.session.flush()
            return u

        mgr = mk("manager", "mgr@t.vn", "Manager", branch_id=br.id)
        ca = mk("coach", "ca@t.vn", "Coach A", branch_id=br.id)
        cb = mk("coach", "cb@t.vn", "Coach B", branch_id=br.id)
        ma = mk("member", "ma@t.vn", "Member A", branch_id=br.id, member_code="HV-901",
                coach_id=ca.id, ai_consent=True, coach_share_consent=True)
        mb = mk("member", "mb@t.vn", "Member B", branch_id=br.id, member_code="HV-902",
                coach_id=cb.id, ai_consent=False, coach_share_consent=True)
        mx = mk("member", "mx@t.vn", "Member Locked", branch_id=br.id, member_code="HV-903",
                coach_id=ca.id)
        mx.active = False
        shift = Shift(branch_id=br.id, name="Ca 1", title="Ca sáng", start=time(6), end=time(7), capacity=15)
        shift.coaches.append(ca)
        db.session.add(shift)
        db.session.commit()
        return dict(mgr=mgr.id, ca=ca.id, cb=cb.id, ma=ma.id, mb=mb.id, mx=mx.id, shift=shift.id)


@pytest.fixture(autouse=True)
def _clean_throttle(app):
    from extensions import db
    from throttle import AuthThrottle
    with app.app_context():
        AuthThrottle.query.delete()
        db.session.commit()
    yield


CSRF = "test-csrf-token"


def anon(app, user_agent="VitaFlowApp/1.0"):
    c = app.test_client()
    c.environ_base["HTTP_USER_AGENT"] = user_agent
    c.environ_base["HTTP_X_CSRF_TOKEN"] = CSRF
    with c.session_transaction() as s:
        s["_csrf"] = CSRF
    return c


def login(app, uid, user_agent="VitaFlowApp/1.0"):
    c = anon(app, user_agent)
    with c.session_transaction() as s:
        s["_user_id"] = str(uid)
        s["_fresh"] = True
    return c


def assert_ok_json(resp):
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.get_data(as_text=True)[:200]}"
    data = resp.get_json()
    assert data.get("ok") is True, f"Expected ok=True, got {data}"
    return data

# ----------------------------------------------------------------------------- 4. Coach: GET /coach/training
def test_coach_get_training_requires_login(app):
    c = anon(app)
    r = c.get("/coach/training")
    assert r.status_code in (302, 401)


def test_coach_get_training_ok(app, ids):
    r = login(app, ids["ca"]).get("/coach/training")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Tập luyện" in html or "Kế hoạch tập" in html or "Học viên" in html


# ----------------------------------------------------------------------------- 5. Coach: POST /coach/training/<uid>/generate
def test_coach_post_training_generate_for_student_ok(app, ids, monkeypatch):
    from blueprints import coach as coach_bp
    calls = []
    monkeypatch.setattr(coach_bp, "generate_training_plan",
                        lambda *a, **kw: calls.append((a, kw)) or (
                            {"session_type": "cardio", "focus_area": "lower_body",
                             "duration_minutes": 30, "sessions": []}, {"model": "offline"}))
    r = login(app, ids["ca"]).post(
        f"/coach/training/{ids['ma']}/generate",
        data={"session_type": "cardio", "focus_area": "lower_body", "duration_minutes": "30"}
    )
    assert r.status_code in (200, 302)
    assert calls


def test_coach_cannot_generate_for_other_coachs_student(app, ids, monkeypatch):
    from services import generate_training_plan
    calls = []
    monkeypatch.setattr("services.generate_training_plan",
                        lambda *a, **kw: calls.append((a, kw)) or (
                            {"session_type": "strength", "focus_area": None,
                             "duration_minutes": 30, "sessions": []}, {"model": "offline"}))
    r = login(app, ids["cb"]).post(
        f"/coach/training/{ids['ma']}/generate",
        data={"session_type": "strength", "duration_minutes": "30"}
    )
    assert r.status_code in (302, 403, 404)


# ----------------------------------------------------------------------------- 6. RBAC: member không vào route coach
def test_member_cannot_access_coach_training(app, ids):
    r = login(app, ids["ma"]).get("/coach/training")
    assert r.status_code in (302, 403)


# ----------------------------------------------------------------------------- 7. Manager không vào route training của member/coach
def test_manager_cannot_access_member_training(app, ids):
    r = login(app, ids["mgr"]).get("/app/training")
    assert r.status_code in (302, 403, 404)

    r = login(app, ids["mgr"]).get("/coach/training")
    assert r.status_code in (302, 403, 404)