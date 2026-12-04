"""vitaflow_web/tests/test_api_rbac_security.py

Kiểm thử bảo mật truy cập chéo vai trò / chéo người dùng cho API JSON + cổng HTML.
Chạy:  cd vitaflow_web ; python -m pytest tests/test_api_rbac_security.py -v

ĐIỂM THÍCH ỨNG DUY NHẤT: hàm make_app() bên dưới. Nó phải khởi tạo app trên một file SQLite TẠM
(tên chứa "_test.db"). Nếu app của bạn không đọc biến DATABASE_URL, hãy sửa hàm này cho đúng cách
bạn cấu hình DB. Có chốt an toàn: nếu DB không phải file tạm, test sẽ DỪNG để không ghi vào vitaflow.db thật.

Giả định: login bằng cách ghi trực tiếp session Flask-Login (không phụ thuộc form /login).
"""
import os
import tempfile
import time as time_module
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
        db.create_all()          # chỉ cho DB test tạm; DB thật dùng Flask-Migrate
    yield app
    try:
        os.remove(app._test_db_path)
    except OSError:
        pass
    for path in Path(app._test_upload_path).iterdir():
        path.unlink()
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
                coach_id=ca.id, coach_share_consent=True)
        mb = mk("member", "mb@t.vn", "Member B", branch_id=br.id, member_code="HV-902", coach_id=cb.id)
        mx = mk("member", "mx@t.vn", "Member Locked", branch_id=br.id, member_code="HV-903", coach_id=ca.id)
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
    """Client chua dang nhap nhung co token CSRF hop le (giong app that gui X-CSRF-Token)."""
    c = app.test_client(); c.environ_base["HTTP_USER_AGENT"] = user_agent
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


def assert_denied(resp, must_not_contain=None):
    """Bị từ chối = 401/403/404, hoặc 302 chuyển đi nơi khác (không phải 200)."""
    assert resp.status_code in (302, 401, 403, 404), f"Không bị chặn! status={resp.status_code}"
    if resp.status_code == 302 and must_not_contain:
        assert must_not_contain not in (resp.headers.get("Location") or "")


# ----------------------------------------------------------------------------- 1. Chưa đăng nhập
def test_anonymous_gets_json_401_not_redirect(app):
    c = anon(app)
    for method, url in [("get", "/api/chat/messages?peer=1"), ("post", "/api/chat/send"),
                        ("post", "/api/notifications/read"),
                        ("post", "/api/device/register"), ("post", "/api/device/unregister")]:
        r = getattr(c, method)(url)
        assert r.status_code == 401, (url, r.status_code)
        assert r.get_json()["ok"] is False


def test_locked_account_with_live_session_is_rejected(app, ids):
    r = login(app, ids["mx"]).post("/api/notifications/read")
    assert r.status_code in (401, 403)


# ----------------------------------------------------------------------------- 2. Coach A -> học viên của Coach B
def test_escalation_api_is_removed(app, ids):
    from models import Escalation
    r = login(app, ids["ca"]).post("/api/chat/escalate", data={"member_id": ids["ma"], "reason": "x"})
    assert r.status_code == 404
    with app.app_context():
        assert Escalation.query.filter_by(member_id=ids["ma"]).count() == 0


def test_coach_cannot_read_other_coachs_member_chat(app, ids):
    """Phụ thuộc services.can_chat: Coach chỉ chat với học viên của mình. Nếu nghiệp vụ khác, chỉnh lại test."""
    r = login(app, ids["cb"]).get(f"/api/chat/messages?peer={ids['ma']}")
    assert r.status_code == 403


def test_coach_cannot_send_to_other_coachs_member(app, ids):
    from models import Message
    r = login(app, ids["cb"]).post("/api/chat/send", data={"peer": ids["ma"], "body": "hi"})
    assert r.status_code == 403
    with app.app_context():
        assert Message.query.filter_by(sender_id=ids["cb"]).count() == 0


def test_chat_unknown_peer_or_shift_is_403(app, ids):
    c = login(app, ids["ma"])
    assert c.get("/api/chat/messages?peer=999999").status_code == 403
    assert c.get("/api/chat/messages?shift=999999").status_code == 403
    assert c.get("/api/chat/messages").status_code == 403           # thiếu tham số
    assert c.get(f"/api/chat/messages?peer={ids['ma']}").status_code == 403   # tự chat với mình


# ----------------------------------------------------------------------------- 3. Member / Manager chéo vai trò
def test_member_cannot_call_coach_only_endpoint(app, ids):
    r = login(app, ids["ma"]).post("/api/chat/escalate", data={"member_id": ids["ma"], "reason": "x"})
    assert r.status_code == 404


def test_manager_cannot_call_coach_only_endpoint(app, ids):
    r = login(app, ids["mgr"]).post("/api/chat/escalate", data={"member_id": ids["ma"], "reason": "x"})
    assert r.status_code == 404


def test_member_cannot_enter_manager_or_coach_portal(app, ids):
    c = login(app, ids["ma"])
    assert_denied(c.get("/manager/"), "/manager")
    assert_denied(c.get("/coach/"), "/coach")


def test_coach_cannot_enter_manager_portal_nor_member_portal(app, ids):
    c = login(app, ids["ca"])
    assert_denied(c.get("/manager/"), "/manager")
    assert_denied(c.get("/app/"), "/app")


def test_coach_student_card_cross_access(app, ids):
    assert login(app, ids["cb"]).get(f"/coach/students/{ids['ma']}/card").status_code == 403
    assert login(app, ids["ca"]).get(f"/coach/students/{ids['ma']}/card").status_code == 200


# ----------------------------------------------------------------------------- 4. Dữ liệu cá nhân: thông báo & thiết bị
def test_notifications_read_only_touches_own(app, ids):
    from extensions import db
    from models import Notification
    from services import notify
    with app.app_context():
        notify(ids["ma"], "cho A")
        notify(ids["mb"], "cho B")
        db.session.commit()
    assert login(app, ids["ma"]).post("/api/notifications/read").status_code == 200
    with app.app_context():
        assert Notification.query.filter_by(user_id=ids["ma"], read=False).count() == 0
        assert Notification.query.filter_by(user_id=ids["mb"], read=False).count() >= 1


def test_device_register_validation_and_unregister_scope(app, ids):
    from models import DeviceToken
    tok = "tok_" + "a" * 30
    a, b = login(app, ids["ma"]), login(app, ids["mb"])
    assert a.post("/api/device/register", data={"token": "ngan", "platform": "android"}).status_code == 400
    assert a.post("/api/device/register", data={"token": tok, "platform": "windows-phone"}).status_code == 400
    assert a.post("/api/device/register", data={"token": tok, "platform": "android"}).status_code == 200
    with app.app_context():
        assert DeviceToken.query.filter_by(token=tok, user_id=ids["ma"]).count() == 1
    b.post("/api/device/unregister", data={"token": tok})            # B không xoá được token của A
    with app.app_context():
        assert DeviceToken.query.filter_by(token=tok, user_id=ids["ma"]).count() == 1
    a.post("/api/device/unregister", data={"token": tok})
    with app.app_context():
        assert DeviceToken.query.filter_by(token=tok).count() == 0


# ----------------------------------------------------------------------------- 5. Rate-limit
def test_chat_send_is_rate_limited(app, ids):
    app.config["RATE_CHAT_SEND"] = (3, 60)
    try:
        c = login(app, ids["ca"])
        codes = [c.post("/api/chat/send", data={"peer": ids["ma"], "body": f"m{i}"}).status_code for i in range(5)]
        assert codes[:3] == [200, 200, 200], codes
        assert codes[3] == 429 and codes[4] == 429, codes
        r = c.post("/api/chat/send", data={"peer": ids["ma"], "body": "x"})
        assert r.get_json()["ok"] is False and r.headers.get("Retry-After")
    finally:
        app.config.pop("RATE_CHAT_SEND", None)


def test_login_throttle_locks_after_5_failures_per_email_and_ip(app):
    from throttle import login_failed, login_guard, login_succeeded
    email = "nan@nhan.vn"
    with app.test_request_context("/auth/login", environ_base={"REMOTE_ADDR": "9.9.9.9"}):
        assert login_guard(email) == 0
        assert [login_failed(email) for _ in range(4)] == [0, 0, 0, 0]
        assert login_failed(email) > 0
        assert login_guard(email) > 0
    # Kẻ xấu khoá cặp (email, IP) của mình KHÔNG khoá được nạn nhân đăng nhập từ IP khác
    with app.test_request_context("/auth/login", environ_base={"REMOTE_ADDR": "1.2.3.4"}):
        assert login_guard(email) == 0
    # Đăng nhập đúng sẽ xoá bộ đếm của cặp
    with app.test_request_context("/auth/login", environ_base={"REMOTE_ADDR": "9.9.9.9"}):
        login_succeeded(email)
        assert login_guard(email) == 0


def test_post_without_csrf_token_is_rejected(app):
    c = app.test_client()
    assert c.post("/api/chat/send", data={"peer": 1, "body": "x"}).status_code == 400


def test_manager_cannot_read_health_records_or_private_chat(app, ids):
    from extensions import db
    from models import BodyRecord, HealthProfile, MealLog, MenuHistory, Message, Post, Report
    with app.app_context():
        db.session.add(BodyRecord(user_id=ids["ma"], day=date.today(),
                                  weight_kg=123.4, waist_cm=91.2, source="manual"))
        db.session.add(HealthProfile(user_id=ids["ma"], age=36, notes="SECRET_DIET_NOTES"))
        db.session.add(MenuHistory(user_id=ids["ma"], title="menu", menu_data="SECRET_MENU_CONTENT"))
        db.session.add(MealLog(user_id=ids["ma"], meal_key="bua_trua"))
        db.session.add(Message(sender_id=ids["ma"], recipient_id=ids["ca"],
                              body="SECRET_PRIVATE_HEALTH_CHAT", channel="private"))
        db.session.add(Message(sender_id=ids["ma"], recipient_id=ids["mgr"],
                              body="Yêu cầu hỗ trợ về lịch ca", channel="operations", topic="schedule"))
        db.session.add(Message(sender_id=ids["ma"], recipient_id=ids["mgr"],
                              body="hidden attachment", image_url="/static/uploads/hidden.png",
                              channel="operations", topic="schedule"))
        post = Post(user_id=ids["ma"], kind="meal", body="SECRET_MEAL_POST")
        db.session.add(post)
        db.session.flush()
        db.session.add(Report(reporter_id=ids["cb"], target_user_id=ids["ma"],
                              post_id=post.id, reason="SECRET_REPORT_REASON"))
        db.session.commit()

    manager = login(app, ids["mgr"])
    card = manager.get(f"/manager/members/{ids['ma']}/card")
    assert card.status_code == 200
    card_html = card.get_data(as_text=True)
    assert "123.4" in card_html and "91.2" in card_html
    for secret in ("SECRET_DIET_NOTES", "SECRET_MENU_CONTENT"):
        assert secret not in card_html
    assert manager.get("/manager/nutrition").status_code == 404

    report_page = manager.get("/manager/reports").get_data(as_text=True)
    assert "SECRET_MEAL_POST" not in report_page
    assert "SECRET_REPORT_REASON" not in report_page

    messages = manager.get(f"/api/chat/messages?peer={ids['ma']}").get_json()["messages"]
    content = " ".join(message["body"] for message in messages)
    assert "Yêu cầu hỗ trợ về lịch ca" in content
    assert "SECRET_PRIVATE_HEALTH_CHAT" not in content
    assert "hidden attachment" not in content
    assert all(message["image"] is None for message in messages)


def test_manager_chat_accepts_only_structured_operations_topics(app, ids):
    from extensions import db
    from models import Message
    manager = login(app, ids["mgr"])
    denied = manager.post("/api/chat/send", data={"peer": ids["ma"], "body": "HEALTH_DETAIL"})
    assert denied.status_code == 400
    accepted = manager.post("/api/chat/send", data={
        "peer": ids["ma"], "topic": "schedule", "body": "HEALTH_DETAIL",
    })
    assert accepted.status_code == 200
    assert "HEALTH_DETAIL" not in accepted.get_data(as_text=True)
    with app.app_context():
        message = Message.query.filter_by(sender_id=ids["mgr"]).order_by(Message.id.desc()).first()
        assert message.channel == "operations"
        assert message.topic == "schedule"
        assert message.body == "Phản hồi hỗ trợ về lịch ca"


def test_coach_health_visibility_stops_immediately_when_consent_is_revoked(app, ids):
    from extensions import db
    from models import BodyRecord, MenuHistory, Message, User
    with app.app_context():
        db.session.add(BodyRecord(user_id=ids["ma"], weight_kg=73.2, waist_cm=82.1, source="manual"))
        db.session.add(MenuHistory(
            user_id=ids["ma"], title="menu",
            menu_data='{"bua_sang":[{"ten_mon":"MEMBER_MENU_SECRET","dinh_luong_g":100,"calo":100}]}',
        ))
        db.session.add(Message(sender_id=ids["ma"], shift_id=ids["shift"],
                              body="member group photo", image_url="/static/uploads/group-photo.png"))
        db.session.commit()

    coach = login(app, ids["ca"])
    card = coach.get(f"/coach/students/{ids['ma']}/card").get_data(as_text=True)
    assert "73.2" in card
    nutrition = coach.get(f"/coach/nutrition?peer={ids['ma']}")
    assert nutrition.status_code == 200
    assert "MEMBER_MENU_SECRET" in nutrition.get_data(as_text=True)
    group_messages = coach.get(f"/api/chat/messages?shift={ids['shift']}").get_json()["messages"]
    assert any(message["image"] == "/static/uploads/group-photo.png" for message in group_messages)

    with app.app_context():
        member = db.session.get(User, ids["ma"])
        member.coach_share_consent = False
        db.session.commit()

    assert coach.get(f"/coach/nutrition?peer={ids['ma']}").status_code == 403
    group_messages = coach.get(f"/api/chat/messages?shift={ids['shift']}").get_json()["messages"]
    assert all(message["image"] != "/static/uploads/group-photo.png" for message in group_messages)
    card_after_revoke = coach.get(f"/coach/students/{ids['ma']}/card").get_data(as_text=True)
    assert "73.2" in card_after_revoke
    assert "MEMBER_MENU_SECRET" not in card_after_revoke

    with app.app_context():
        db.session.get(User, ids["ma"]).coach_share_consent = True
        db.session.commit()


def test_uploads_require_health_consent_and_manager_never_gets_health_images(app, ids):
    from extensions import db
    from models import ProgressPhoto, User
    filename = "health-photo-test.png"
    path = Path(app.config["UPLOAD_FOLDER"]) / filename
    path.write_bytes(b"test-image")
    with app.app_context():
        db.session.add(ProgressPhoto(user_id=ids["ma"], kind="before",
                                     url=f"/static/uploads/{filename}"))
        db.session.commit()

    assert login(app, ids["ma"]).get(f"/static/uploads/{filename}").status_code == 200
    assert login(app, ids["ca"]).get(f"/static/uploads/{filename}").status_code == 200
    assert login(app, ids["mgr"]).get(f"/static/uploads/{filename}").status_code == 403

    with app.app_context():
        member = db.session.get(User, ids["ma"])
        member.coach_share_consent = False
        db.session.commit()
    assert login(app, ids["ca"]).get(f"/static/uploads/{filename}").status_code in (403, 404)

    with app.app_context():
        member = db.session.get(User, ids["ma"])
        member.coach_share_consent = True
        member.photo_visibility = "only_me"
        db.session.commit()
    assert login(app, ids["ca"]).get(f"/static/uploads/{filename}").status_code in (403, 404)

    with app.app_context():
        member = db.session.get(User, ids["ma"])
        member.photo_visibility = "me_coach"
        db.session.commit()


def test_member_body_fat_requires_device_source(app, ids):
    from extensions import db
    from models import BodyRecord
    member = login(app, ids["ma"])
    denied = member.post("/app/profile/record", data={
        "source": "manual", "weight_kg": "72", "body_fat": "18.5",
    })
    assert denied.status_code == 302
    with app.app_context():
        assert BodyRecord.query.filter_by(user_id=ids["ma"], body_fat=18.5).count() == 0

    accepted = member.post("/app/profile/record", data={
        "source": "device", "weight_kg": "72", "body_fat": "18.5",
    })
    assert accepted.status_code == 302
    with app.app_context():
        record = BodyRecord.query.filter_by(user_id=ids["ma"], body_fat=18.5).one()
        assert record.source == "device"
        assert record.measured_at is not None


def test_skipping_formula_uses_offline_menu_and_does_not_reuse_targets(app, ids, monkeypatch):
    from extensions import db
    from models import HealthProfile, MenuHistory
    import ai_engine.llm as llm
    calls = []
    monkeypatch.setattr(llm, "generate_menu", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    with app.app_context():
        profile = HealthProfile.query.filter_by(user_id=ids["ma"]).first()
        if not profile:
            profile = HealthProfile(user_id=ids["ma"])
            db.session.add(profile)
        profile.age, profile.height_cm, profile.weight_kg = 30, 160, 55
        profile.bmr, profile.tdee, profile.target_calories = 1500, 2200, 1800
        profile.protein_g, profile.carb_g, profile.fat_g = 100, 200, 60
        profile.formula_parameter = "plus_5"
        profile.notes = "LEGACY_FREE_TEXT_MUST_BE_PRESERVED"
        db.session.commit()

    response = login(app, ids["ma"]).post("/app/nutrition/generate", data={
        "age": 30, "height": 160, "weight": 55, "activity": "vua",
        "goal": "giam_can", "formula_parameter": "skip", "dietary": "vegetarian",
    })
    assert response.status_code == 200
    assert response.get_json()["stats"] is None
    assert calls == []
    with app.app_context():
        profile = HealthProfile.query.filter_by(user_id=ids["ma"]).one()
        assert profile.formula_parameter is None
        assert profile.bmr is None and profile.tdee is None and profile.target_calories is None
        assert profile.protein_g is None and profile.carb_g is None and profile.fat_g is None
        assert profile.notes == "LEGACY_FREE_TEXT_MUST_BE_PRESERVED"
        assert profile.dietary_preferences == '["vegetarian"]'
        assert MenuHistory.query.filter_by(user_id=ids["ma"]).order_by(MenuHistory.id.desc()).first().source == "offline"


def test_ai_prompt_contains_only_allowlisted_aggregate_inputs(monkeypatch):
    from ai_engine import dietary, llm, rag
    from services import generate_menu
    captured = {}
    stats = {"bmr": 1455, "tdee": 2255, "calo_muc_tieu": 1804,
             "macro": {"protein_g": 135, "carb_g": 180, "fat_g": 60}}
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(rag, "get_prompt_catalog", lambda: ("ALLOWED_CATALOG", {"Rice"}))
    monkeypatch.setattr(llm, "generate_menu", lambda user_stats, food_context, dietary_preferences,
                        **kwargs: captured.update(stats=user_stats, context=food_context,
                                                  preferences=dietary_preferences) or (
                            {"bua_sang": [{"ten_mon": "Rice", "dinh_luong_g": 100, "calo": 100}],
                             "bua_trua": [{"ten_mon": "Rice", "dinh_luong_g": 100, "calo": 100}],
                             "bua_toi": [{"ten_mon": "Rice", "dinh_luong_g": 100, "calo": 100}]},
                            {"model": "test", "cached": False, "seconds": 0.1}))
    menu, meta = generate_menu(stats, ["vegetarian"], "anon-seed", allow_ai=True)
    assert meta["model"] == "test"
    prompt = llm._build_prompt(captured["stats"], captured["context"], captured["preferences"])
    assert "1804" in prompt and "135" in prompt and "ALLOWED_CATALOG" in prompt
    for private_value in ("user_id", "full_name", "email", "anon-seed", "ma@t.vn"):
        assert private_value not in prompt
    assert "Rice" in str(menu)
    with pytest.raises(ValueError):
        dietary.normalize_preferences(["allergy_free"])


def test_revoking_ai_consent_clears_cached_ai_output(app, ids):
    from extensions import db
    from models import User
    from ai_engine import llm
    llm._cache["consent-test"] = (time_module.monotonic(), {"cached": True})
    member = login(app, ids["ma"])
    response = member.post("/app/profile/consent", data={"consent": "ai_consent", "enabled": "0"})
    assert response.status_code == 302
    assert "consent-test" not in llm._cache
    with app.app_context():
        assert db.session.get(User, ids["ma"]).ai_consent is False


def test_calculator_requires_explicit_formula_parameter():
    from ai_engine.calculator import tinh_bmr
    assert tinh_bmr(30, "plus_5", 60, 160) == 1455
    assert tinh_bmr(30, "minus_161", 60, 160) == 1289
    with pytest.raises(ValueError):
        tinh_bmr(30, None, 60, 160)


def test_account_deletion_removes_owned_health_uploads(app, ids):
    from extensions import db
    from models import ProgressPhoto, User
    from services import delete_user
    filename = "delete-account-health-test.png"
    path = Path(app.config["UPLOAD_FOLDER"]) / filename
    path.write_bytes(b"test-image")
    with app.app_context():
        user = User(full_name="Delete Me", email="delete-me@t.vn", role="member",
                    active=True, coach_id=ids["ca"])
        user.set_password(PWD)
        db.session.add(user)
        db.session.flush()
        uid = user.id
        db.session.add(ProgressPhoto(user_id=uid, kind="before",
                                     url=f"/static/uploads/{filename}"))
        db.session.commit()
        delete_user(user)
        assert db.session.get(User, uid) is None
    assert not path.exists()
