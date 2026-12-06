"""Kiểm thử đồng bộ Single Source of Truth cho Avatar, Ảnh bìa, Bài đăng Nhịp Sống, Kho tiến trình HV-102 & Tin nhắn."""
import re
from pathlib import Path

from app import create_app
from extensions import db
from models import Post, Shift, User
from services import progress_photos_for, resolve_user_media_key, user_avatar_url, user_cover_url

IPHONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148 Safari/604.1"


def _login_email(app, email, password, ua=None):
    c = app.test_client()
    if ua:
        c.environ_base["HTTP_USER_AGENT"] = ua
    tok = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/login").get_data(as_text=True)).group(1)
    assert c.post("/login", data={"email": email, "password": password, "csrf_token": tok}).status_code == 302
    c.tok = tok
    c.environ_base["HTTP_X_CSRF_TOKEN"] = tok
    return c


def test_single_source_media_mapping_and_fallback(temp_db_uri, tmp_path):
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": temp_db_uri,
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "AUTO_CREATE_DB": True,
        "SEED_DEMO": True,
    })
    anon = app.test_client()
    # Chặn path traversal trên endpoint /media-assets/
    assert anon.get("/media-assets/../app.py").status_code == 404
    assert anon.get("/media-assets/avatar_mgr.jpg").status_code == 200

    with app.app_context():
        expected_pairs = [
            ("manager@vitaflow.vn", "mgr", "avatar_mgr.jpg", "cover_mgr.jpg"),
            ("mai.anh@vitaflow.vn", "coach_1", "avatar_coach_1.jpg", "cover_coach_1.jpg"),
            ("linh.dan@gmail.com", "hv101", "avatar_hv101.jpg", "cover_hv101.jpg"),
            ("mai.phuong@gmail.com", "hv102", "avatar_hv102.jpg", "cover_hv102.jpg"),
            ("lan.chi@gmail.com", "hv103", "avatar_hv103.jpg", "cover_hv103.jpg"),
            ("minh.thu@gmail.com", "hv104", "avatar_hv104.jpg", "cover_hv104.jpg"),
            ("ngoc.diep@gmail.com", "hv105", "avatar_hv105.jpg", "cover_hv105.jpg"),
        ]
        for email, key, av_file, cov_file in expected_pairs:
            u = User.query.filter_by(email=email).one()
            assert resolve_user_media_key(u) == key
            assert (user_avatar_url(u) or "").endswith(av_file)
            assert (user_cover_url(u) or "").endswith(cov_file)
            assert anon.get(user_avatar_url(u)).status_code == 200
            assert anon.get(user_cover_url(u)).status_code == 200

        # Fallback an toàn về None (để macro hiển thị chữ cái đầu) khi tài khoản mới chưa có file ảnh riêng
        custom_u = User(full_name="Hoàng Bích Ngọc", email="bich.ngoc@vf.vn", role="member", member_code="HV-999")
        custom_u.set_password("pw123456")
        assert user_avatar_url(custom_u) is None
        assert user_cover_url(custom_u) is None


def test_feed_profile_progress_and_chat_synchronization_with_rbac(temp_db_uri, tmp_path):
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": temp_db_uri,
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "AUTO_CREATE_DB": True,
        "SEED_DEMO": True,
    })
    with app.app_context():
        hv102 = User.query.filter_by(email="mai.phuong@gmail.com").one()
        coach1 = User.query.filter_by(email="mai.anh@vitaflow.vn").one()
        ca3 = Shift.query.filter_by(name="Ca 3").first()
        hv102_id, coach1_id, ca3_id = hv102.id, coach1.id, ca3.id

    mb_pc = _login_email(app, "mai.phuong@gmail.com", "member123")
    mb_mob = _login_email(app, "mai.phuong@gmail.com", "member123", ua=IPHONE_UA)
    mgr_pc = _login_email(app, "manager@vitaflow.vn", "manager123")
    coach_pc = _login_email(app, "mai.anh@vitaflow.vn", "coach123")

    # 1. Bảng tin Nhịp Sống của Member có đủ 6 ảnh feed_* khớp nội dung
    feed_html = mb_pc.get("/app/").get_data(as_text=True)
    for fname in ("feed_meal_1.jpg", "feed_meal_2.jpg", "feed_gym_1.jpg", "feed_friends_1.jpg", "feed_story_1.jpg", "feed_yoga_1.jpg"):
        assert fname in feed_html

    # 2. Bảng tin của Manager thấy ảnh hoạt động cộng đồng nhưng TUYỆT ĐỐI KHÔNG thấy bài meal dinh dưỡng cá nhân
    mgr_feed = mgr_pc.get("/manager/community").get_data(as_text=True)
    for pub_img in ("feed_yoga_1.jpg", "feed_gym_1.jpg", "feed_friends_1.jpg", "feed_story_1.jpg"):
        assert pub_img in mgr_feed
    assert "feed_meal_1.jpg" not in mgr_feed
    assert "feed_meal_2.jpg" not in mgr_feed

    # 3. Hồ sơ HV-102 (PC & Mobile) có ảnh bìa, avatar, 3 mốc tiến trình (w1, w4, now) và khoảnh khắc cá nhân
    for client in (mb_pc, mb_mob):
        prof_html = client.get("/app/profile").get_data(as_text=True)
        assert "avatar_hv102.jpg" in prof_html
        assert "cover_hv102.jpg" in prof_html
        for p_img in ("progress_hv102_w1.jpg", "progress_hv102_w4.jpg", "progress_hv102_now.jpg"):
            assert p_img in prof_html

    # 4. Tôn trọng consent & RBAC cho Kho tiến trình HV-102:
    # - Mặc định coach_share_consent=False -> Coach chưa thấy progress_hv102_*
    coach_before_consent = coach_pc.get(f"/coach/progress?uid={hv102_id}").get_data(as_text=True)
    assert "progress_hv102_w1.jpg" not in coach_before_consent
    # - Manager xem thẻ HV-102 thấy avatar & cover nhưng KHÔNG BAO GIỜ thấy progress_hv102_* hay ảnh meal
    mgr_card = mgr_pc.get(f"/manager/members/{hv102_id}/card").get_data(as_text=True)
    assert "avatar_hv102.jpg" in mgr_card and "cover_hv102.jpg" in mgr_card
    assert "progress_hv102_w1.jpg" not in mgr_card
    assert "feed_meal_1.jpg" not in mgr_card

    # - Khi HV-102 bật coach_share_consent -> Coach Mai Anh thấy đủ 3 mốc tiến trình & chat 1:1 có avatar + ảnh bữa ăn
    assert mb_pc.post("/app/profile/consent", data={"csrf_token": mb_pc.tok, "consent": "coach_share_consent", "enabled": "1"}).status_code == 302
    coach_after_consent = coach_pc.get(f"/coach/progress?uid={hv102_id}").get_data(as_text=True)
    for p_img in ("progress_hv102_w1.jpg", "progress_hv102_w4.jpg", "progress_hv102_now.jpg"):
        assert p_img in coach_after_consent

    # 5. Đồng bộ Tin nhắn 1:1 & Nhóm chat kèm avatar của người gửi
    direct_msgs = mb_pc.get(f"/api/chat/messages?peer={coach1_id}&after=0").get_json()["messages"]
    assert len(direct_msgs) >= 4
    assert any("avatar_coach_1.jpg" in (m.get("avatar") or "") for m in direct_msgs)
    assert any("feed_meal_1.jpg" in (m.get("image") or "") for m in direct_msgs)

    group_msgs = mb_pc.get(f"/api/chat/messages?shift={ca3_id}&after=0").get_json()["messages"]
    assert len(group_msgs) >= 4
    assert any("avatar_coach_1.jpg" in (m.get("avatar") or "") for m in group_msgs)


def test_legacy_unseeded_media_db_enriches_cleanly_at_read_time(temp_db_uri, tmp_path):
    """Giả lập DB demo thế hệ cũ (user.avatar_url=None, bài post cũ chưa có image_url, ProgressPhoto trống):
    Xác nhận giao diện vẫn hiển thị đầy đủ ảnh đồng bộ mà KHÔNG ghi đè xuống SQLite."""
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": temp_db_uri,
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "AUTO_CREATE_DB": True,
        "SEED_DEMO": True,
    })
    with app.app_context():
        for u in User.query.all():
            u.avatar_url = None
            u.cover_url = None
        from models import ProgressPhoto
        ProgressPhoto.query.delete()
        legacy_posts = Post.query.order_by(Post.id).all()
        legacy_captions = [
            ("checkin", "Check-in Ca 3 ✨ Hôm nay tập mông & core, mồ hôi rơi đã đời!"),
            ("meal", "Mâm cơm tối nay theo AI: cá kho, canh bí, rau luộc 🥦"),
            ("general", "Tuần 8 rồi, vòng eo giảm 10cm. Cảm ơn Coach Mai Anh ❤️"),
            ("invite", "Ai tập Ca 3 chiều nay cùng mình không? Rủ bạn tập cùng nè 💪"),
        ]
        for idx, p in enumerate(legacy_posts):
            p.kind, p.body = legacy_captions[idx % 4]
            p.image_url = None
            p.pinned = False
        db.session.commit()

    mb = _login_email(app, "mai.phuong@gmail.com", "member123")
    feed_html = mb.get("/app/").get_data(as_text=True)
    assert "feed_meal_1.jpg" in feed_html and "feed_yoga_1.jpg" in feed_html and "feed_gym_1.jpg" in feed_html
    prof_html = mb.get("/app/profile").get_data(as_text=True)
    assert "progress_hv102_w1.jpg" in prof_html and "progress_hv102_w4.jpg" in prof_html and "progress_hv102_now.jpg" in prof_html

    # Xác nhận các cột trong DB không bị tự ý ghi đè khi đọc trang
    with app.app_context():
        hv102 = User.query.filter_by(email="mai.phuong@gmail.com").one()
        assert hv102.avatar_url is None
        assert len(progress_photos_for(hv102)) == 3
