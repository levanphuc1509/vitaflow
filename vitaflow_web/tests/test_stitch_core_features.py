"""Kiểm thử toàn diện phần lõi Stitch mới & chống lỗi 403 (chạy trên SQLite tạm %TEMP%)."""
import re
from datetime import date, time, timedelta
from pathlib import Path

import pytest

from app import create_app
from extensions import db
from models import (Booking, BodyRecord, Branch, CoachShiftRequest, ConsultationLead, Escalation,
                    HealthProfile, MenuHistory, Order, Plan, Post,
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


@pytest.mark.parametrize("ua", [None, IPHONE_UA])
def test_phase4_ai_coach_4row_allergen_filter_7day_and_role_parity(stitch_env, ua):
    """Kiểm thử form AI Coach 4 hàng chuẩn (lọc dị ứng hải sản, ăn chay, số đo 3 vòng -> 7 ngày),
    AI Coach riêng cho Coach & Manager, đơn nghỉ/đổi ca Coach, bài quảng bá ghim + CRUD Quản lý."""
    import json
    app, ids = stitch_env
    mb = _login(app, "mb@vf.vn", ua=ua)
    ca = _login(app, "ca@vf.vn", ua=ua)
    mgr = _login(app, "mgr@vf.vn", ua=ua)

    # 1. Member gửi form 4 hàng chuẩn: dị ứng hải sản + thích khoai lang
    r = mb.post("/app/ai-suggest/analyze", data={
        "csrf_token": mb.tok,
        "has_consent_toggles": "1",
        "age": "27",
        "weight": "56",
        "height": "162",
        "bust_cm": "86",
        "waist_cm": "65",
        "hip_cm": "93",
        "source": "manual",
        "sex": "female",
        "goal": "giam_can",
        "activity": "vua",
        "food_notes": "Dị ứng hải sản, đậu phộng, thích khoai lang",
        "coach_share_present": "1",
        "coach_share_consent": "1",
    })
    assert r.status_code == 302

    with app.app_context():
        hp = HealthProfile.query.filter_by(user_id=ids["mb"]).one()
        assert hp.formula_parameter == "minus_161"
        assert "hải sản" in hp.food_notes.lower()
        br = BodyRecord.query.filter_by(user_id=ids["mb"]).order_by(BodyRecord.id.desc()).first()
        assert (br.bust_cm, br.waist_cm, br.hip_cm) == (86.0, 65.0, 93.0)
        mh = MenuHistory.query.filter_by(user_id=ids["mb"]).order_by(MenuHistory.id.desc()).first()
        menu_str = mh.menu_data.lower()
        for banned in ("tôm", "cua", "mực", "hàu", "nghêu", "đậu phộng"):
            assert banned not in menu_str
        # Đủ 7 buổi TrainingSession trong tuần
        assert TrainingSession.query.filter_by(user_id=ids["mb"]).count() >= 7

    # Tick hoàn thành bài tập, đổi bài giảm tải khớp & hỏi nhanh AI Coach
    assert mb.post("/api/ai-coach/exercise-toggle", data={"key": "d0_e0"}).get_json()["ok"] is True
    assert mb.post("/api/ai-coach/exercise-swap", data={"key": "d0_e0"}).get_json()["ok"] is True
    qchat = mb.post("/api/ai-coach/quick-chat", data={"message": "Hôm nay hơi mỏi gối"}).get_json()
    assert qchat["ok"] is True and "khớp" in qchat["reply"]

    # 2. Coach có Nhịp Sống Cộng Đồng + AI Coach riêng (lưu mẫu) + Xin nghỉ/đổi ca
    assert ca.get("/coach/community").status_code == 200
    assert ca.post("/coach/post", data={"csrf_token": ca.tok, "kind": "tip", "body": "Mẹo tập mông đùi an toàn"}).status_code == 302
    assert ca.get("/coach/ai-coach").status_code == 200
    assert ca.post("/coach/ai-coach/analyze", data={
        "csrf_token": ca.tok, "age": "29", "weight": "53", "height": "164",
        "bust_cm": "85", "waist_cm": "62", "hip_cm": "92", "sex": "female",
        "vegetarian": "1", "save_as_template": "1",
    }).status_code == 302
    with app.app_context():
        tpl = TrainingSession.query.filter_by(user_id=ids["ca"], is_template=True).first()
        assert tpl is not None
        tpl_id = tpl.id

    # Coach áp dụng lịch mẫu cho học viên mb
    assert ca.post(f"/coach/student/{ids['mb']}/apply-plan", data={
        "csrf_token": ca.tok, "template_id": str(tpl_id), "coach_feedback": "Áp dụng giáo án mẫu tuần này",
    }).status_code == 302

    # Coach gửi đơn xin nghỉ ca -> Manager duyệt
    assert ca.post("/coach/shift-request", data={
        "csrf_token": ca.tok, "shift_id": ids["shift"], "day": date.today().isoformat(),
        "req_type": "leave", "substitute_coach_id": ids["cb"], "reason": "Đi khám định kỳ",
    }).status_code == 302
    with app.app_context():
        sreq = CoachShiftRequest.query.filter_by(coach_id=ids["ca"]).one()
        sreq_id = sreq.id
    assert mgr.post(f"/manager/shifts/requests/{sreq_id}/approve", data={
        "csrf_token": mgr.tok, "substitute_coach_id": ids["cb"],
    }).status_code == 302
    with app.app_context():
        assert db.session.get(CoachShiftRequest, sreq_id).status == "approved"

    # 3. Manager có AI Coach riêng + Tạo Thông báo/Quảng bá ghim đầu bảng + CRUD Gói tập/Chi nhánh/Tài khoản quầy
    assert mgr.get("/manager/ai-coach").status_code == 200
    assert mgr.post("/manager/ai-coach/analyze", data={
        "csrf_token": mgr.tok, "age": "34", "weight": "58", "height": "165",
        "sex": "female", "goal": "can_bang", "activity": "vua",
    }).status_code == 302

    assert mgr.post("/manager/community/post", data={
        "csrf_token": mgr.tok, "kind": "promo", "event_title": "Ưu Đãi Hè Giảm 25%",
        "event_date": "Tháng 12", "cta_type": "membership", "pinned": "1",
        "body": "Đăng ký sớm nhận quà ngay!",
    }).status_code == 302
    member_feed = mb.get("/app/").get_data(as_text=True)
    assert "Ưu Đãi Hè Giảm 25%" in member_feed and "Xem gói ưu đãi" in member_feed

    assert mgr.post("/manager/plans/save", data={
        "csrf_token": mgr.tok, "code": "VIP6T", "name": "VIP 6 Tháng", "kind": "combo", "days": "180", "price": "9500000",
    }).status_code == 302
    assert mgr.post("/manager/branches/save", data={
        "csrf_token": mgr.tok, "name": "Cơ sở 3 - Vinh", "address": "TP. Vinh",
    }).status_code == 302
    assert mgr.post("/manager/members/create", data={
        "csrf_token": mgr.tok, "role": "member", "full_name": "Hội Viên Quầy",
        "email": "quay@vf.vn", "password": "pw123456", "branch_id": ids["branch"],
    }).status_code == 302
    with app.app_context():
        assert Plan.query.filter_by(code="VIP6T").count() == 1
        assert Branch.query.filter_by(name="Cơ sở 3 - Vinh").count() == 1
        assert User.query.filter_by(email="quay@vf.vn", role="member").count() == 1


@pytest.mark.parametrize("ua", [None, IPHONE_UA])
def test_phase5_social_profile_direct_metrics_coach_eval_and_sidebar_collapse(stitch_env, ua):
    """Kiểm thử:
    - Cập nhật Ngày sinh, Quê quán, Bio trên Hồ sơ Thành viên & Coach
    - Coach & Quản lý xem luôn thông tin cơ bản + chỉ số cơ thể hiện tại không cần hỏi quyền
    - Coach đánh giá sự thay đổi chỉ số cơ thể -> hiển thị trên Dinh dưỡng & Hồ sơ Thành viên
    - Thanh công cụ Web có nút mũi tên thu gọn (#sidebar-collapse-btn) và không bị cắt lề."""
    app, ids = stitch_env
    ma = _login(app, "ma@vf.vn", ua=ua)  # ma có coach_share_consent=False!
    ca = _login(app, "ca@vf.vn", ua=ua)
    mgr = _login(app, "mgr@vf.vn", ua=ua)

    # Thành viên cập nhật trang cá nhân (Ngày sinh, Quê quán, Bio) + lưu số đo mới
    assert ma.post("/app/profile/info", data={
        "csrf_token": ma.tok,
        "full_name": "Mai Phương",
        "birth_date": "1999-08-15",
        "hometown": "Đô Lương, Nghệ An",
        "phone": "0988112233",
        "bio": "Quyết tâm độ vòng eo 60cm!",
        "goal": "Siết eo S-Line",
    }).status_code == 302
    assert ma.post("/app/profile/record", data={
        "csrf_token": ma.tok, "source": "manual",
        "weight_kg": "53.8", "height_cm": "161", "bust_cm": "85", "waist_cm": "63.5", "hip_cm": "92",
    }).status_code == 302

    prof_html = ma.get("/app/profile").get_data(as_text=True)
    assert "Đô Lương, Nghệ An" in prof_html and "15/08/1999" in prof_html
    if ua is None:
        assert 'id="sidebar-collapse-btn"' in prof_html

    # Coach cập nhật Ngày sinh & Quê quán của riêng Coach
    assert ca.post("/coach/profile", data={
        "csrf_token": ca.tok, "birth_date": "1996-04-20", "hometown": "TP. Vinh, Nghệ An", "bio": "HLV trưởng S-Line",
    }).status_code == 302
    assert "TP. Vinh, Nghệ An" in ca.get("/coach/rewards").get_data(as_text=True)

    # Dù ma chưa bật coach_share_consent, Coach vẫn thấy ngay Ngày sinh, Quê quán & Chỉ số 53.8kg và đánh giá được sự thay đổi!
    cp_html = ca.get(f"/coach/progress?uid={ids['ma']}").get_data(as_text=True)
    assert "Đô Lương, Nghệ An" in cp_html and "53.8" in cp_html
    assert ca.post(f"/coach/student/{ids['ma']}/evaluate-body", data={
        "csrf_token": ca.tok, "coach_rating": "excellent",
        "coach_comment": "Vòng eo xuống 63.5cm rất xuất sắc, giữ vững nhịp ăn hiện tại nhé!",
    }).status_code == 302

    # Thành viên thấy ngay chỉ số hiện tại + đánh giá của Coach ở mục Dinh dưỡng (không bị lặp form 4 hàng)
    nutri_html = ma.get("/app/nutrition").get_data(as_text=True)
    assert "63.5" in nutri_html and "Vòng eo xuống 63.5cm rất xuất sắc" in nutri_html

    # Quản lý cũng xem được ngay Ngày sinh, Quê quán, Chỉ số hiện tại & Đánh giá Coach trên thẻ thành viên
    mgr_card = mgr.get(f"/manager/members/{ids['ma']}/card").get_data(as_text=True)
    assert "Đô Lương, Nghệ An" in mgr_card and "53.8" in mgr_card and "63.5" in mgr_card


def test_qr_direct_scan_and_smooth_member_checkin(stitch_env):
    """Kiểm tra QR có nền trắng chuẩn quiet-zone, JSON check-in trả về trang trước đó và Coach status đồng bộ."""
    from services import shift_token
    app, ids = stitch_env
    ma = _login(app, "ma@vf.vn")
    ca = _login(app, "ca@vf.vn")
    cb = _login(app, "cb@vf.vn")

    # 1. QR ca tập có viewBox co giãn không cắt góc + nền trắng (#fff) chuẩn quiet-zone
    qr_json = ca.get(f"/coach/checkin/qr/{ids['shift']}").get_json()
    assert qr_json["ok"] is True and 'viewbox="0 0 ' in qr_json["svg"].lower() and 'fill="#fff"' in qr_json["svg"].lower()

    # 2. Mở /app/qr từ /app/schedule -> ghi nhớ data-back-url="/app/schedule"
    qr_page = ma.get("/app/qr", headers={"Referer": "http://localhost/app/schedule?d=2026-12-05"}).get_data(as_text=True)
    assert 'data-back-url="/app/schedule?d=2026-12-05"' in qr_page

    # 3. Hội viên quét mã QR qua AJAX -> trả JSON thành công + redirect_url mượt về trang trước đó
    with app.app_context():
        tok = shift_token(db.session.get(Shift, ids["shift"]))
    res = ma.get(
        f"/app/checkin/shift/{tok}?back=/app/schedule",
        headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
    )
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["ok"] is True
    assert payload["redirect_url"] == "/app/schedule"
    assert payload["streak"] >= 1

    # Chặn open-redirect ở tham số back
    res_safe = ma.get(
        f"/app/checkin/shift/{tok}?back=https://evil.example/phish",
        headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
    ).get_json()
    assert res_safe["redirect_url"] == "/app/"

    # 4. API đồng bộ trực tiếp cho Coach trực ca (chặn Coach không được phân ca)
    st = ca.get(f"/coach/checkin/status/{ids['shift']}").get_json()
    assert st["ok"] is True and st["in_count"] >= 1
    assert any(it["user_id"] == ids["ma"] for it in st["items"])
    assert cb.get(f"/coach/checkin/status/{ids['shift']}").status_code == 403
