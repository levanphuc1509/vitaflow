from flask import Blueprint, redirect, request, session

from utils import render_template, safe_next

from models import Branch, Plan, User
from services import body_summary, qr_svg

bp = Blueprint("public", __name__)


@bp.route("/")
def landing():
    plans = Plan.query.filter_by(active=True).order_by(Plan.price).all()
    branches = Branch.query.all()
    stories = []
    for m in User.query.filter_by(role="member", active=True).limit(3).all():
        s = body_summary(m.id)
        stories.append({"user": m, "d_weight": s["d_weight"], "d_waist": s["d_waist"]})
    return render_template("public/landing.html", plans=plans, branches=branches, stories=stories)


@bp.get("/connect")
def connect():
    server_url = request.host_url.rstrip("/")
    return render_template("public/connect.html", server_url=server_url, qr=qr_svg(server_url, scale=9, dark="#006039"))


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
