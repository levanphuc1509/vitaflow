"""VITAFLOW - Hệ thống quản lý phòng tập dành cho nữ.  Chạy: python app.py"""
import os
from datetime import date
from pathlib import Path

from flask import Flask, abort, g, request, send_from_directory, url_for
from flask_login import current_user

from config import BASE_DIR, Config
from extensions import db, migrate, login_manager
from backend.utils import apply_view_param, check_csrf, csrf_token, is_mobile, is_native_app, render_template, time_ago, vnd
from backend.security import init_security
import backend.throttle  # noqa

NAV = {
    "manager": [("manager.dashboard", "Tổng Quan Vận Hành", "dashboard"),
                ("manager.community", "Nhịp Sống & Quảng Bá", "campaign"),
                ("manager.ai_coach", "AI Coach Cá Nhân", "auto_awesome"),
                ("manager.staff", "Nhân Sự & Thành Viên", "corporate_fare"),
                ("manager.shifts", "Ca Tập & Giám Sát", "event_available"),
                ("manager.rewards", "Gói Tập, Nạp & Quà", "payments"),
                ("manager.communications", "Tin Nhắn & Escalate", "forward_to_inbox")],
    "coach": [("coach.dashboard", "Tổng Quan & Lịch Dạy", "calendar_month"),
              ("coach.community", "Nhịp Sống Cộng Đồng", "feed"),
              ("coach.ai_coach", "AI Coach Cá Nhân", "auto_awesome"),
              ("coach.progress", "Học Viên & 1:1", "groups"),
              ("coach.checkin", "Điểm Danh & QR", "qr_code_scanner"),
              ("coach.messages", "Tin Nhắn & Escalate", "forum"),
              ("coach.rewards", "Thưởng & Hồ Sơ", "workspace_premium")],
    "member": [("member.feed", "Nhịp Sống", "feed"),
               ("member.ai_suggest", "AI Gợi Ý", "auto_awesome"),
               ("member.training", "Lịch Tập", "fitness_center"),
               ("member.nutrition", "Dinh Dưỡng", "nutrition"),
               ("member.schedule", "Lịch Ca & Đặt Chỗ", "calendar_month"),
               ("member.qr", "QR Vào Phòng", "qr_code_scanner"),
               ("member.messages", "Nhóm Chat", "chat_bubble"),
               ("member.rewards", "Quà & Thứ Hạng", "workspace_premium"),
               ("member.membership", "Gói Tập & Dịch Vụ", "card_membership"),
               ("member.profile", "Hồ Sơ", "person")],
}
NAV_MOBILE = {  # (endpoint khớp, nhãn, icon, nút giữa nổi bật)
    "manager": [(("manager.dashboard",), "Tổng quan", "dashboard", False),
                (("manager.community", "manager.reports", "manager.ai_coach"), "Nhịp sống", "feed", False),
                (("manager.staff", "manager.members"), "Nhân sự", "corporate_fare", False),
                (("manager.shifts",), "Ca tập", "event_available", False),
                (("manager.rewards",), "Gói & Quà", "payments", False),
                (("manager.communications",), "Escalate", "forward_to_inbox", False)],
    "coach": [(("coach.dashboard", "coach.community"), "Tổng Quan", "dashboard", False),
              (("coach.progress", "coach.nutrition", "coach.training", "coach.ai_coach"), "Học Viên", "groups", False),
              (("coach.checkin",), "Quét QR", "qr_code_scanner", True),
              (("coach.messages",), "Chat 1:1", "chat_bubble", False),
              (("coach.rewards",), "Thưởng & HS", "workspace_premium", False)],
    "member": [(("member.feed", "member.messages"), "Nhịp Sống", "newspaper", False),
               (("member.schedule",), "Lịch Ca", "calendar_month", False),
               (("member.qr", "member.shift_checkin"), "Quét QR", "qr_code_scanner", True),
               (("member.ai_suggest", "member.training", "member.nutrition"), "AI Gợi Ý", "auto_awesome", False),
               (("member.membership", "member.shop", "member.order", "member.profile", "member.rewards"),
                "Gói & Hồ Sơ", "account_balance_wallet", False)],
}
ROLE_LABEL = {"manager": "Quản lý", "coach": "Huấn luyện viên", "member": "Thành viên"}


def _init_db(app):
    """Bootstrap an empty database or upgrade an existing one with Alembic."""
    from sqlalchemy import inspect, text
    from flask_migrate import stamp, upgrade

    if not app.config.get("AUTO_CREATE_DB", True):
        print("[INFO] AUTO_CREATE_DB=False, skipping DB init.")
        return

    table_names = set(inspect(db.engine).get_table_names())
    is_empty = not table_names
    if table_names == {"alembic_version"}:
        with db.engine.connect() as connection:
            is_empty = connection.execute(
                text("SELECT COUNT(*) FROM alembic_version")
            ).scalar_one() == 0

    if is_empty:
        db.create_all()
        stamp(revision="head")
        print("[OK] Initialized empty database at Alembic head.")
        # Không bao giờ nạp demo ở production (SEED_DEMO được đọc lúc import Config nên có thể lệch APP_ENV).
        if app.config["APP_ENV"] != "production" and app.config.get("SEED_DEMO", False):
            from seed import seed_demo
            seed_demo()
    else:
        upgrade()
        print("[OK] Alembic upgrade completed.")


def create_app(config=None):
    app = Flask(__name__, template_folder="frontend/templates", static_folder="frontend/static")
    app.config.from_object(Config)
    if config:
        app.config.update(config)
    (BASE_DIR / "instance").mkdir(exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    if app.config["APP_ENV"] == "production":
        app.config["SESSION_COOKIE_SECURE"] = True   # chỉ gửi cookie phiên qua HTTPS
        if app.config["SECRET_KEY"] == app.config["DEFAULT_SECRET"]:
            raise RuntimeError("APP_ENV=production nhưng chưa đặt SECRET_KEY. Hãy đặt một chuỗi ngẫu nhiên dài trong .env")
    if app.config["BEHIND_PROXY"]:
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db, directory=str(BASE_DIR / "migrations"), render_as_batch=True, compare_type=True)
    login_manager.init_app(app)
    init_security(app)

    from models import Branch, Message, Notification, User

    @login_manager.user_loader
    def load_user(uid):
        try:
            return db.session.get(User, int(uid))
        except (TypeError, ValueError):
            return None

    @app.get("/media-assets/<path:filename>")
    def design_media_asset(filename):
        from backend.media_sync import resolve_external_or_static_path
        resolved = resolve_external_or_static_path(filename)
        if not resolved:
            abort(404)
        return send_from_directory(str(resolved.parent), resolved.name)

    @app.get("/static/uploads/<path:filename>")
    def uploaded_media(filename):
        if not current_user.is_authenticated:
            abort(403)
        from models import MealLog, Post, ProgressPhoto
        from backend.security import can_access_message

        media_url = url_for("static", filename=f"uploads/{filename}")
        progress_photos = ProgressPhoto.query.filter_by(url=media_url).all()
        meal_logs = MealLog.query.filter_by(photo_url=media_url).all()
        messages = Message.query.filter_by(image_url=media_url).all()
        posts = Post.query.filter_by(image_url=media_url).all()
        avatars = User.query.filter((User.avatar_url == media_url) | (User.cover_url == media_url)).count()
        has_health_reference = bool(progress_photos or meal_logs)

        for photo in progress_photos:
            owner = db.session.get(User, photo.user_id)
            if owner and current_user.role == "member" and owner.id == current_user.id:
                return send_from_directory(app.config["UPLOAD_FOLDER"], filename)
            if (owner and current_user.role == "coach" and owner.coach_id == current_user.id
                    and owner.coach_share_consent and owner.photo_visibility != "only_me"):
                return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

        for meal in meal_logs:
            owner = db.session.get(User, meal.user_id)
            if owner and owner.id == current_user.id:
                return send_from_directory(app.config["UPLOAD_FOLDER"], filename)
            if owner and current_user.role == "coach" and owner.coach_id == current_user.id \
                    and owner.coach_share_consent:
                return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

        for message in messages:
            if can_access_message(current_user, message):
                return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

        if current_user.role == "manager" and has_health_reference:
            abort(403)
        if avatars and not has_health_reference:
            return send_from_directory(app.config["UPLOAD_FOLDER"], filename)
        if posts and not has_health_reference:
            if current_user.role in ("member", "coach"):
                return send_from_directory(app.config["UPLOAD_FOLDER"], filename)
            if current_user.role == "manager":
                public_posts = [p for p in posts if p.kind != "meal"]
                if public_posts:
                    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)
                abort(403)
        abort(404)

    app.before_request(apply_view_param)
    app.before_request(check_csrf)
    app.add_template_filter(vnd, "vnd")
    app.add_template_filter(time_ago, "time_ago")

    import backend.services as services
    app.jinja_env.globals.update(csrf_token=csrf_token, rank_info=services.rank_info, sub_status=services.sub_status,
                                 MEAL_LABELS=services.MEAL_LABELS, today=date.today, ROLE_LABEL=ROLE_LABEL, qr_svg=services.qr_svg,
                                 user_avatar_url=services.user_avatar_url, user_cover_url=services.user_cover_url,
                                 media_asset_url=services.media_asset_url, PROGRESS_SLOT_LABELS=services.PROGRESS_SLOT_LABELS,
                                 COMPANY_NAME=app.config["COMPANY_NAME"], SUPPORT_EMAIL=app.config["SUPPORT_EMAIL"], SUPPORT_PHONE=app.config["SUPPORT_PHONE"])

    @app.context_processor
    def inject():
        ctx = {"theme": current_user.role if current_user.is_authenticated else "manager", "is_mobile": is_mobile(), "is_native": is_native_app()}
        if current_user.is_authenticated:
            me = current_user
            ctx["nav_items"] = NAV.get(me.role, [])
            ctx["unread_msgs"] = services.unread_count(me)
            notes_query = Notification.query.filter_by(user_id=me.id)
            if me.role == "manager":
                notes_query = notes_query.filter(
                    (Notification.url.is_(None)) | (Notification.url != "/manager/nutrition")
                )
            notes = notes_query.order_by(Notification.id.desc()).limit(8).all()
            ctx["notes"] = notes
            notes_unread_query = Notification.query.filter_by(user_id=me.id, read=False)
            if me.role == "manager":
                notes_unread_query = notes_unread_query.filter(
                    (Notification.url.is_(None)) | (Notification.url != "/manager/nutrition")
                )
            ctx["notes_unread"] = notes_unread_query.count()
            ctx["branches"] = Branch.query.order_by(Branch.id).all()
            if me.role == "manager":
                from models import ConsultationLead, Escalation
                ctx["open_escalations"] = (
                    Escalation.query.filter(Escalation.status.in_(["open", "in_progress"])).count()
                    + ConsultationLead.query.filter_by(status="new").count()
                )
            elif me.role == "member":
                ctx["me_rank"] = services.rank_info(me)
            if ctx["is_mobile"]:
                ctx["nav_mobile"] = NAV_MOBILE.get(me.role, [])
        return ctx

    from blueprints.api import bp as api_bp
    from blueprints.auth import bp as auth_bp
    from blueprints.coach import bp as coach_bp
    from blueprints.manager import bp as manager_bp
    from blueprints.member import bp as member_bp
    from blueprints.public import bp as public_bp
    for b in (public_bp, auth_bp, api_bp, manager_bp, coach_bp, member_bp):
        app.register_blueprint(b)

    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(400)
    def err(e):
        return render_template("error.html", error=e), getattr(e, "code", 500)

    @app.after_request
    def flush_push(resp):
        """Gửi push (nếu đã cấu hình Firebase) sau khi request hoàn tất để không làm chậm người dùng."""
        from flask import g
        import push
        items = g.pop("pending_push", None)
        if items and resp.status_code < 400 and push.enabled():
            push.dispatch_async(app, items)
        return resp

    with app.app_context():
        _init_db(app)
    return app


app = None

if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    debug = os.getenv("FLASK_DEBUG", "1") == "1"
    port = int(os.getenv("PORT", "5000"))
    create_app().run(debug=debug, host=host, port=port)

