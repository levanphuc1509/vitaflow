from flask import Blueprint, flash, redirect, request, session, url_for

from extensions import db
from models import Branch, ConsultationLead, Plan, User
from services import notify
from utils import int_or, render_template, safe_next

bp = Blueprint("public", __name__)


@bp.route("/")
def landing():
    plans = Plan.query.filter_by(active=True).order_by(Plan.price).all()
    branches = Branch.query.all()
    return render_template("public/landing.html", plans=plans, branches=branches)


@bp.post("/consultation")
def consultation_submit():
    full_name = (request.form.get("full_name") or "").strip()[:120]
    phone = (request.form.get("phone") or "").strip()[:30]
    branch_id = int_or(request.form.get("branch_id"))
    goal_topic = (request.form.get("goal_topic") or "Tư vấn lộ trình & Đo InBody").strip()[:160]
    preferred_time = (request.form.get("preferred_time") or "").strip()[:100]
    if len(full_name) < 2 or len(phone) < 8:
        flash("Vui lòng nhập họ tên và số điện thoại hợp lệ để lễ tân liên hệ.", "error")
        return redirect(url_for("public.landing") + "#tu-van")
    branch = db.session.get(Branch, branch_id) if branch_id else Branch.query.first()
    lead = ConsultationLead(
        full_name=full_name,
        phone=phone,
        branch_id=branch.id if branch else None,
        goal_topic=goal_topic,
        preferred_time=preferred_time,
    )
    db.session.add(lead)
    for mgr in User.query.filter_by(role="manager", active=True).all():
        notify(mgr.id, f"Khách mới đăng ký tư vấn: {full_name} ({phone})", "/manager/communications?tab=leads", "person_add")
    db.session.commit()
    flash("Đã ghi nhận lịch hẹn! Đội ngũ VitaFlow sẽ liên hệ xác nhận với bạn sớm nhất.", "success")
    return redirect(url_for("public.landing"))


@bp.route("/view/<mode>")
def set_view(mode):
    """Chuyển đổi thủ công giữa giao diện PC và điện thoại."""
    if mode in ("mobile", "desktop"):
        session["view"] = mode
    return redirect(safe_next(request.args.get("next"), "/"))


@bp.route("/privacy")
def privacy():
    return render_template("public/legal.html", page="privacy")


@bp.route("/terms")
def terms():
    return render_template("public/legal.html", page="terms")


@bp.route("/support")
def support():
    return render_template("public/legal.html", page="support")
