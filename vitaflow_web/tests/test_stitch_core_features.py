"""Kiểm thử toàn diện phần lõi Stitch mới & chống lỗi 403 (chạy trên SQLite tạm %TEMP%)."""
import re
from datetime import date, time, timedelta
from pathlib import Path

import pytest

from app import create_app
from extensions import db
from models import (Booking, Branch, ConsultationLead, Escalation, Order, Plan, Post,
                    ReceptionRequest, Shift, ShiftOverride, TrainingSession, User)

IPHONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148 Safari/604.1"


@pytest.fixture
def stitch_env(temp_db_uri, tmp_path):
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": temp_db_uri,
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "SEED_DEMO": False,
        "AUTO_CREATE_DB": True,
    })
    with app.app_context():
        br = Branch(name="Cơ sở 1 - Đô Lương", address="Đô Lương")
        db.session.add(br)
        db.session.flush()

        plan = Plan(code="CB3T", name="Combo S-Line 3 Tháng", kind="combo", days=90, price=7_200_000)
        db.session.add(plan)

        shift = Shift(branch_id=br.id, name="Ca 3", title="Glutes & Core", start=time(17, 0), end=time(18, 0), capacity=1)
        db.session.add(shift)
        db.session.flush()

        mgr = User(full_name="Hoàng Yến", email="mgr@vf.vn", role="manager", branch_id=br.id)
        mgr.set_password("pw123456")
        ca = User(full_name="Mai Anh", email="ca@vf.vn", role="coach", coach_code="HLV-01", branch_id=br.id)
        ca.set_password("pw123456")
        cb = User(full_name="Minh Khôi", email="cb@vf.vn", role="coach", coach_code="HLV-02", branch_id=br.id)
        cb.set_password("pw123456")
        db.session.add_all([mgr, ca, cb])
        db.session.flush()
        shift.coaches.append(ca)

        ma = User(full_name="Mai Phương", email="ma@vf.vn", role="member", member_code="HV-108",
                  branch_id=br.id, coach_id=ca.id, gym_expires=date.today() + timedelta(days=30),
                  coach_share_consent=False, ai_consent=False)
        ma.set_password("pw123456")
        mb = User(full_name="Lan Chi", email="mb@vf.vn", role="member", member_code="HV-109",
                  branch_id=br.id, coach_id=ca.id, gym_expires=date.today() + timedelta(days=30),
                  coach_share_consent=True, ai_consent=False)
        mb.set_password("pw123456")
        db.session.add_all([ma, mb])
        db.session.commit()
        ids = {"mgr": mgr.id, "ca": ca.id, "cb": cb.id, "ma": ma.id, "mb": mb.id,
               "shift": shift.id, "plan": plan.id, "branch": br.id}
    return app, ids


def _login(app, email, ua=None):
    c = app.test_client()
    if ua:
        c.environ_base["HTTP_USER_AGENT"] = ua
    tok = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/login").get_data(as_text=True)).group(1)
    assert c.post("/login", data={"email": email, "password": "pw123456", "csrf_token": tok}).status_code == 302
    c.tok = tok
    c.environ_base["HTTP_X_CSRF_TOKEN"] = tok
    return c


def test_no_403_when_coach_share_consent_is_off(stitch_env):
    """Khi học viên chưa bật coach_share_consent, các trang HTML của Coach & Member hiển thị hướng dẫn mềm thay vì văng lỗi 403."""
    app, ids = stitch_env
    coach = _login(app, "ca@vf.vn")
    member = _login(app, "ma@vf.vn")

    assert coach.get(f"/coach/progress?uid={ids['ma']}").status_code == 200
    assert coach.get(f"/coach/messages?peer={ids['ma']}").status_code == 200
    assert member.get(f"/app/messages?peer={ids['ca']}").status_code == 200


def test_community_feed_facebook_model_and_media_rbac(stitch_env):
    """Manager & Coach xem được bài đăng cộng đồng tự nguyện và ảnh cộng đồng (không dính 403), nhưng Manager không thấy bài meal cá nhân."""
    app, ids = stitch_env
    img_path = Path(app.config["UPLOAD_FOLDER"]) / "community-share.png"
    img_path.parent.mkdir(parents=True, exist_ok=True)
    img_path.write_bytes(b"png-bytes")

    with app.app_context():
        p_pub = Post(user_id=ids["ma"], kind="checkin", body="PUBLIC_CHECKIN_JOY", image_url="/static/uploads/community-share.png")
        p_meal = Post(user_id=ids["ma"], kind="meal", body="PRIVATE_MEAL_DIARY")
        db.session.add_all([p_pub, p_meal])
        db.session.commit()
        pub_id = p_pub.id

    mgr = _login(app, "mgr@vf.vn")
    coach = _login(app, "ca@vf.vn")

    # Manager đăng sự kiện CLB và xem bảng tin cộng đồng
    assert mgr.post("/manager/community/post", data={
        "csrf_token": mgr.tok, "kind": "event", "event_title": "Workshop Thiền Chuông",
        "event_date": "Chủ nhật 09:00", "body": "Mời hội viên đăng ký!",
    }).status_code == 302

    feed_html = mgr.get("/manager/community").get_data(as_text=True)
    assert "PUBLIC_CHECKIN_JOY" in feed_html
    assert "Workshop Thiền Chuông" in feed_html
    assert "PRIVATE_MEAL_DIARY" not in feed_html

    # Cả Coach và Manager đều tải được ảnh bài viết cộng đồng tự nguyện và thả tim qua API dùng chung
    assert coach.get("/static/uploads/community-share.png").status_code == 200
    assert mgr.get("/static/uploads/community-share.png").status_code == 200
    assert coach.post(f"/api/feed/{pub_id}/like").get_json()["ok"] is True
    assert mgr.post(f"/api/feed/{pub_id}/like").get_json()["ok"] is True


def test_escalation_workflow_coach_to_manager(stitch_env):
    """Luồng Escalation vận hành từ Coach -> Manager nhận xử lý -> phản hồi -> hoàn tất."""
    app, ids = stitch_env
    coach = _login(app, "ca@vf.vn")
    mgr = _login(app, "mgr@vf.vn")

    r = coach.post("/coach/escalate", data={
        "csrf_token": coach.tok, "member_id": ids["ma"], "category": "freeze",
        "summary": "Xin hỗ trợ bảo lưu 14 ngày đi công tác",
    })
    assert r.status_code == 302

    with app.app_context():
        esc = Escalation.query.filter_by(member_id=ids["ma"]).one()
        eid = esc.id
        assert esc.status == "open" and esc.category == "freeze"

    assert mgr.post(f"/manager/escalations/{eid}/claim", data={"csrf_token": mgr.tok}).status_code == 302
    assert mgr.post(f"/manager/escalations/{eid}/resolve", data={
        "csrf_token": mgr.tok, "manager_note": "Đã duyệt hướng dẫn bảo lưu cho HV",
    }).status_code == 302

    with app.app_context():
        esc = db.session.get(Escalation, eid)
        assert esc.status == "resolved"
        assert "bảo lưu" in esc.manager_note


def test_shift_capacity_override_and_promote_member_to_coach(stitch_env):
    """Duyệt vượt sĩ số đặc biệt mở thêm chỗ đặt lịch + Bổ nhiệm HV lên Coach + Đối soát tay."""
    app, ids = stitch_env
    mgr = _login(app, "mgr@vf.vn")
    ma = _login(app, "ma@vf.vn")
    mb = _login(app, "mb@vf.vn")
    tomorrow = date.today()  # override áp dụng trong ngày hôm nay

    # Ca 3 gốc chỉ có capacity=1 -> ma đặt thành công, mb bị đầy chỗ
    ma.post("/app/schedule/book", data={"csrf_token": ma.tok, "shift_id": ids["shift"], "day": tomorrow.isoformat()})
    mb.post("/app/schedule/book", data={"csrf_token": mb.tok, "shift_id": ids["shift"], "day": tomorrow.isoformat()})
    with app.app_context():
        assert Booking.query.filter_by(shift_id=ids["shift"], day=tomorrow).count() == 1

    # Manager duyệt mở thêm +2 chỗ hôm nay -> mb đặt chỗ thành công!
    mgr.post(f"/manager/shifts/{ids['shift']}/override", data={"csrf_token": mgr.tok, "extra_slots": 2})
    mb.post("/app/schedule/book", data={"csrf_token": mb.tok, "shift_id": ids["shift"], "day": tomorrow.isoformat()})
    with app.app_context():
        assert ShiftOverride.query.filter_by(shift_id=ids["shift"], day=tomorrow).one().extra_slots == 2
        assert Booking.query.filter_by(shift_id=ids["shift"], day=tomorrow).count() == 2

    # Đối soát tay cộng ngày tập
    mgr.post("/manager/rewards/order/manual", data={
        "csrf_token": mgr.tok, "member_id": ids["ma"], "plan_id": ids["plan"],
    })
    with app.app_context():
        assert Order.query.filter_by(user_id=ids["ma"], status="confirmed").count() == 1

    # Bổ nhiệm ma lên Coach
    mgr.post("/manager/staff/promote", data={
        "csrf_token": mgr.tok, "member_id": ids["ma"], "specialty": "Pilates Reformer",
    })
    with app.app_context():
        promoted = db.session.get(User, ids["ma"])
        assert promoted.role == "coach" and promoted.coach_code.startswith("HLV-")


@pytest.mark.parametrize("ua", [None, IPHONE_UA])
def test_ai_suggest_hub_qr_refresh_ics_and_landing_lead(stitch_env, ua):
    """Kiểm tra AI Gợi Ý Hub, versioning khi tạo lại, QR refresh, lịch .ics và form Tư vấn Landing trên cả PC & Mobile."""
    app, ids = stitch_env
    # Public consultation lead
    anon = app.test_client()
    if ua:
        anon.environ_base["HTTP_USER_AGENT"] = ua
    tok = re.search(r'name="csrf_token" value="([^"]+)"', anon.get("/").get_data(as_text=True)).group(1)
    assert anon.post("/consultation", data={
        "csrf_token": tok, "full_name": "Khách Hàng Mới", "phone": "0912345678", "branch_id": ids["branch"],
    }).status_code == 302
    with app.app_context():
        assert ConsultationLead.query.count() >= 1

    # Member AI Suggest, Regenerate, QR Refresh, Reception Request, ICS
    mb = _login(app, "mb@vf.vn", ua=ua)
    assert mb.get("/app/ai-suggest").status_code == 200
    assert mb.post("/app/ai-suggest/regenerate", data={"csrf_token": mb.tok, "stream": "both"}).status_code == 302
    assert mb.post("/app/ai-suggest/regenerate", data={"csrf_token": mb.tok, "stream": "training"}).status_code == 302
    with app.app_context():
        sessions = TrainingSession.query.filter_by(user_id=ids["mb"]).order_by(TrainingSession.id).all()
        assert len(sessions) == 2 and sessions[-1].version == 2 and sessions[-1].plan_data

    qr_json = mb.get("/api/member/qr-refresh").get_json()
    assert qr_json["ok"] is True and "<svg" in qr_json["svg"]
    assert mb.get("/app/qr/svg").mimetype == "image/svg+xml"
    assert mb.post("/app/qr/request", data={"csrf_token": mb.tok, "kind": "towel"}).status_code == 302
    with app.app_context():
        assert ReceptionRequest.query.filter_by(user_id=ids["mb"], kind="towel").count() == 1

    ics_resp = mb.get("/app/schedule/ics")
    assert ics_resp.status_code == 200 and "BEGIN:VCALENDAR" in ics_resp.get_data(as_text=True)

    # Coach 1:1 feedback cho mb (đã bật coach_share_consent)
    ca = _login(app, "ca@vf.vn", ua=ua)
    assert ca.post(f"/coach/student/{ids['mb']}/feedback", data={
        "csrf_token": ca.tok, "feedback": "Giữ lưng thẳng khi Squat nhé!",
    }).status_code == 302
    assert "Giữ lưng thẳng" in mb.get("/app/ai-suggest").get_data(as_text=True)
