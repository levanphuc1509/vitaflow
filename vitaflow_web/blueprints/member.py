"""Cổng Thành viên (Member Portal) - mạng xã hội thu nhỏ, tông Pink & Lavender."""
import calendar
import json
import time as _time
from datetime import date, datetime, timedelta
from urllib.parse import quote, urlsplit

from flask import (Blueprint, Response, abort, current_app, flash, jsonify, redirect, request, session,
                   url_for)
from flask_login import current_user, logout_user

from extensions import db
from models import (ReceptionRequest, Report, TrainingSession, UserBlock, Booking, BodyRecord, Branch, Checkin,
                    FreezeRequest, HealthProfile, MealLog, MenuHistory,
                    Order, Plan, Post, PostComment, PostLike, ProgressPhoto, Shift, User, Voucher, WaterLog)
from services import (RECEPTION_LABELS, ai_coach_context, community_posts, delete_user, effective_shift_capacity, MEAL_LABELS,
                      parse_training_exercises, personal_gallery_for, progress_photos_for, RANK_ORDER, body_records, body_summary, body_trend_series, body_trend_hints, contacts_for, current_shift,
                      can_chat, can_group, extend_subscription, generate_menu, generate_training_plan, groups_for,
                      member_token, notify, nutrition_stats, parse_shift_token, qr_svg, rank_info, ranked_members,
                      register_checkin, run_personal_ai_coach, shift_extra_slots, shifts_today, similar_food, sub_status, today_menu,
                      today_training, transfer_code, water_today)
from utils import float_or, int_or, is_mobile, member_required, render_template, safe_next, save_image
from throttle import clear, key_for, locked_for, register
from security import owned_record, resolve_member_target, scope_to_user
from ai_engine.dietary import DIETARY_OPTIONS, normalize_preferences
from ai_engine import body_metrics

bp = Blueprint("member", __name__, url_prefix="/app")


# ======================================================================= Bảng tin
@bp.route("/")
@member_required
def feed():
    me = current_user
    blocked = {b.blocked_id for b in UserBlock.query.filter_by(user_id=me.id)}
    posts = community_posts(me, limit=30)
    liked = {l.post_id for l in PostLike.query.filter_by(user_id=me.id).all()}
    ranks = {}
    for p in posts:
        if p.user_id not in ranks:
            ranks[p.user_id] = rank_info(p.user)["name"] if p.user.role == "member" else p.user.role.upper()
    branch_shifts = shifts_today(me.branch_id)
    events = Post.query.filter_by(kind="event").order_by(Post.id.desc()).limit(3).all()
    today_ck = Checkin.query.filter_by(user_id=me.id, day=date.today()).first()
    return render_template("member/feed.html", posts=posts, liked=liked, ranks=ranks, blocked=blocked, shifts=branch_shifts,
                           water=water_today(me.id), goal=current_app.config["WATER_GOAL_ML"],
                           my_rank=rank_info(me), status=sub_status(me), cur=current_shift(me.branch_id),
                           events=events, today_ck=today_ck)


@bp.post("/post")
@member_required
def post_create():
    body = request.form.get("body", "").strip()[:1500]
    kind = request.form.get("kind", "general")
    kind = kind if kind in ("checkin", "meal", "general") else "general"
    img = save_image(request.files.get("image"))
    if not body and not img:
        flash("Hãy viết gì đó hoặc chọn một tấm ảnh nhé.", "warning")
    else:
        db.session.add(Post(user_id=current_user.id, kind=kind, body=body, image_url=img))
        db.session.commit()
        flash("Đã đăng lên bảng tin!", "success")
    return redirect(url_for("member.feed"))


@bp.post("/post/<int:pid>/like")
@member_required
def post_like(pid):
    p = db.session.get(Post, pid) or abort(404)
    like = PostLike.query.filter_by(post_id=pid, user_id=current_user.id).first()
    if like:
        db.session.delete(like)
        state = False
    else:
        db.session.add(PostLike(post_id=pid, user_id=current_user.id))
        state = True
        if p.user_id != current_user.id:
            notify(p.user_id, f"{current_user.full_name} đã thả tim bài viết của bạn", "/app/", "favorite")
    db.session.commit()
    return jsonify(ok=True, liked=state, count=PostLike.query.filter_by(post_id=pid).count())


@bp.post("/post/<int:pid>/comment")
@member_required
def post_comment(pid):
    p = db.session.get(Post, pid) or abort(404)
    body = request.form.get("body", "").strip()[:500]
    if body:
        db.session.add(PostComment(post_id=pid, user_id=current_user.id, body=body))
        if p.user_id != current_user.id:
            notify(p.user_id, f"{current_user.full_name} đã bình luận bài viết của bạn", "/app/", "chat_bubble")
        db.session.commit()
    return redirect(url_for("member.feed") + f"#post-{pid}")


@bp.post("/post/<int:pid>/delete")
@member_required
def post_delete(pid):
    p = db.session.get(Post, pid) or abort(404)
    if p.user_id != current_user.id:
        abort(403)
    db.session.delete(p)
    db.session.commit()
    return redirect(url_for("member.feed"))


@bp.post("/water")
@member_required
def water():
    delta = max(-1000, min(1000, int_or(request.form.get("ml"), 0)))
    w = WaterLog.query.filter_by(user_id=current_user.id, day=date.today()).first()
    if not w:
        w = WaterLog(user_id=current_user.id, day=date.today(), ml=0)
        db.session.add(w)
    w.ml = max(0, min(6000, w.ml + delta))
    db.session.commit()
    return jsonify(ok=True, ml=w.ml, goal=current_app.config["WATER_GOAL_ML"])


@bp.post("/period-mode")
@member_required
def period_mode():
    current_user.period_mode = not current_user.period_mode
    db.session.commit()
    return jsonify(ok=True, on=current_user.period_mode, streak=current_user.streak)


@bp.post("/invite")
@member_required
def invite():
    shift = db.session.get(Shift, request.form.get("shift_id", type=int) or 0) or abort(404)
    msg = request.form.get("message", "").strip()[:200] or "Ai tập cùng mình không nè? 💪"
    db.session.add(Post(user_id=current_user.id, kind="invite", shift_id=shift.id,
                        body=f"{msg}\n📍 {shift.name} · {shift.start:%H:%M}-{shift.end:%H:%M} · {shift.branch.name}"))
    db.session.commit()
    flash("Đã đăng lời rủ bạn tập cùng lên bảng tin!", "success")
    return redirect(url_for("member.feed"))


# ======================================================================= Hồ sơ & Nhật ký Body
def _photos_unlocked():
    return session.get("photos_until", 0) > _time.time()


@bp.route("/profile")
@member_required
def profile():
    target = resolve_member_target(request.args.get("uid", type=int))
    me = current_user
    recs = body_records(me.id)
    chart = {"labels": [f"{r.day:%d/%m}" for r in recs], "weight": [r.weight_kg for r in recs],
             "waist": [r.waist_cm for r in recs]}
    photos = progress_photos_for(me); _legacy_k = (
              "before", "after"); personal_gallery = personal_gallery_for(me, me)
    blocked_users = [db.session.get(User, b.blocked_id) for b in UserBlock.query.filter_by(user_id=me.id)]
    last = body_summary(me.id)["last"]
    ratios = {
        "whr": round(last.waist_cm / last.hip_cm, 3)
        if last and last.source in ("manual", "device") and last.waist_cm and last.hip_cm else None,
        "whtr": round(last.waist_cm / (last.height_cm or (me.health_profile.height_cm if me.health_profile else None)), 3)
        if last and last.source in ("manual", "device") and last.waist_cm
        and (last.height_cm or (me.health_profile.height_cm if me.health_profile else None)) else None,
    }
    return render_template("member/profile.html", blocked_users=[u for u in blocked_users if u], recs=list(reversed(recs)), chart=chart, summary=body_summary(me.id),
                           rank=rank_info(me), photos=photos, personal_gallery=personal_gallery, unlocked=_photos_unlocked(), status=sub_status(me),
                           total_checkins=Checkin.query.filter_by(user_id=me.id).count(), ratios=ratios)


_RECORD_BACK = {
    "nutrition": "member.nutrition",
    "profile": "member.profile",
    "training": "member.training",
    "ai_suggest": "member.ai_suggest",
}


def _body_record_from(clean, user):
    """Tạo BodyRecord từ số đo đã validate. WHR/WHtR chỉ lưu cho số đo thật (manual/device);
    body_fat/LBM chỉ có khi nguồn là thiết bị. Không đụng tới mục tiêu calo."""
    measured = clean["source"] in ("manual", "device")
    height = clean.get("height_cm") or (user.health_profile.height_cm if user.health_profile else None)
    whr = body_metrics.whr(clean.get("waist_cm"), clean.get("hip_cm")) if measured else None
    whtr = body_metrics.whtr(clean.get("waist_cm"), height) if measured else None
    comp = body_metrics.composition(clean["weight_kg"], height, clean.get("body_fat"), clean["source"])
    return BodyRecord(user_id=user.id, day=clean["measured_at"].date(), weight_kg=clean["weight_kg"],
                      height_cm=clean.get("height_cm"), bust_cm=clean.get("bust_cm"),
                      waist_cm=clean.get("waist_cm"), hip_cm=clean.get("hip_cm"),
                      body_fat=clean.get("body_fat"), body_fat_source="device" if comp else None,
                      lbm_kg=comp["value"]["lbm_kg"] if comp else None,
                      whr=whr["value"] if whr else None, whtr=whtr["value"] if whtr else None,
                      source=clean["source"], measured_at=clean["measured_at"],
                      note=request.form.get("note", "").strip()[:200])


@bp.post("/profile/record")
@member_required
def profile_record():
    back = url_for(_RECORD_BACK.get(request.form.get("back"), "member.profile"))
    clean, errors = body_metrics.validate_measurements(request.form)
    if errors:
        flash(next(iter(errors.values())), "error")
        return redirect(back)
    db.session.add(_body_record_from(clean, current_user))
    db.session.commit()
    flash("Đã cập nhật số đo mới. Cố lên nhé! 💗", "success")
    return redirect(back)


@bp.post("/profile/consent")
@member_required
def profile_consent():
    consent = request.form.get("consent")
    enabled_value = request.form.get("enabled")
    if consent not in ("ai_consent", "coach_share_consent") or enabled_value not in ("0", "1"):
        abort(400)
    enabled = enabled_value == "1"
    setattr(current_user, consent, enabled)
    if consent == "ai_consent" and not enabled:
        from ai_engine.llm import clear_cache
        clear_cache()
    db.session.commit()
    flash("Đã cập nhật lựa chọn quyền riêng tư.", "success")
    return redirect(url_for("member.profile"))


@bp.post("/profile/goal")
@member_required
def profile_goal():
    current_user.goal = request.form.get("goal", "").strip()[:200]
    db.session.commit()
    flash("Đã cập nhật mục tiêu.", "success")
    return redirect(url_for("member.profile"))


@bp.post("/profile/info")
@member_required
def profile_info():
    f = request.form
    if f.get("full_name", "").strip():
        current_user.full_name = f.get("full_name").strip()[:120]
    if "phone" in f:
        current_user.phone = f.get("phone", "").strip()[:30]
    if "hometown" in f:
        current_user.hometown = f.get("hometown", "").strip()[:160] or None
    if "birth_date" in f:
        raw_bd = (f.get("birth_date") or "").strip()
        try:
            current_user.birth_date = date.fromisoformat(raw_bd) if raw_bd else None
        except ValueError:
            pass
    if "bio" in f:
        current_user.bio = f.get("bio", "").strip()[:500]
    if "goal" in f:
        current_user.goal = f.get("goal", "").strip()[:200]
    img = save_image(request.files.get("avatar"))
    if img:
        current_user.avatar_url = img
    cov = save_image(request.files.get("cover"))
    if cov:
        current_user.cover_url = cov
    db.session.commit()
    flash("Đã cập nhật trang cá nhân của bạn! ✨", "success")
    return redirect(url_for("member.profile"))


@bp.post("/profile/photo")
@member_required
def profile_photo():
    kind = request.form.get("kind")
    url = save_image(request.files.get("image"))
    if kind not in ("before", "week4", "after") or not url:
        flash("Ảnh không hợp lệ (chỉ nhận PNG/JPG/WEBP).", "error")
    else:
        db.session.add(ProgressPhoto(user_id=current_user.id, kind=kind, url=url))
        db.session.commit()
        flash("Đã lưu ảnh vào kho riêng tư.", "success")
    return redirect(url_for("member.profile"))


@bp.post("/profile/visibility")
@member_required
def profile_visibility():
    v = request.form.get("visibility")
    current_user.photo_visibility = v if v in ("me_coach", "only_me") else "me_coach"
    db.session.commit()
    return jsonify(ok=True, visibility=current_user.photo_visibility)


@bp.post("/profile/unlock")
@member_required
def profile_unlock():
    if request.form.get("lock"):
        session.pop("photos_until", None)
        return jsonify(ok=True)
    if current_user.check_password(request.form.get("password", "")):
        session["photos_until"] = _time.time() + 600
        return jsonify(ok=True)
    return jsonify(ok=False, error="Mật khẩu chưa đúng."), 403


# ======================================================================= Lịch ca & đặt chỗ
@bp.route("/schedule")
@member_required
def schedule():
    me = current_user
    today = date.today()
    try:
        y, m = [int(x) for x in request.args.get("m", today.strftime("%Y-%m")).split("-")]
        first = date(y, m, 1)
    except ValueError:
        first = today.replace(day=1)
    try:
        sel = date.fromisoformat(request.args.get("d", today.isoformat()))
    except ValueError:
        sel = today
    weeks = calendar.Calendar(0).monthdatescalendar(first.year, first.month)
    start, end = weeks[0][0], weeks[-1][-1]
    bookings = Booking.query.filter(Booking.user_id == me.id, Booking.day.between(start, end)).all()
    checks = {c.day for c in Checkin.query.filter(Checkin.user_id == me.id, Checkin.day.between(start, end)).all()}
    booked_days = {b.day for b in bookings if b.status == "booked"}
    shift_rows = []
    for s in shifts_today(me.branch_id):
        taken = Booking.query.filter_by(shift_id=s.id, day=sel, status="booked").count()
        mine = next((b for b in bookings if b.shift_id == s.id and b.day == sel), None) or \
            Booking.query.filter_by(user_id=me.id, shift_id=s.id, day=sel).first()
        cap = effective_shift_capacity(s, sel)
        shift_rows.append({"shift": s, "taken": taken, "mine": mine, "capacity": cap, "extra": shift_extra_slots(s.id, sel)})
    upcoming = (Booking.query.filter(Booking.user_id == me.id, Booking.day >= today)
                .order_by(Booking.day).limit(10).all())
    prev_m, next_m = (first - timedelta(days=1)).replace(day=1), (first + timedelta(days=32)).replace(day=1)
    return render_template("member/schedule.html", weeks=weeks, first=first, sel=sel, checks=checks,
                           booked_days=booked_days, shift_rows=shift_rows, upcoming=upcoming,
                           prev_m=prev_m.strftime("%Y-%m"), next_m=next_m.strftime("%Y-%m"),
                           status=sub_status(me), all_shifts=shifts_today(me.branch_id))


@bp.get("/schedule/ics")
@member_required
def schedule_ics():
    """Xuất lịch tập sắp tới của hội viên ra chuẩn iCalendar (.ics) cho Apple/Google Calendar."""
    upcoming = (Booking.query.filter(Booking.user_id == current_user.id, Booking.day >= date.today(), Booking.status == "booked")
                .order_by(Booking.day).limit(60).all())
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//VitaFlow//Schedule//VI",
        "CALSCALE:GREGORIAN",
    ]
    for b in upcoming:
        s = b.shift
        dt_start = f"{b.day:%Y%m%d}T{s.start:%H%M}00"
        dt_end = f"{b.day:%Y%m%d}T{s.end:%H%M}00"
        loc = s.branch.name if s.branch else "VitaFlow"
        summary = f"VitaFlow · {s.name}" + (f" ({s.title})" if s.title else "")
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:vitaflow-booking-{b.id}@vitaflow.vn",
            f"DTSTART:{dt_start}",
            f"DTEND:{dt_end}",
            f"SUMMARY:{summary}",
            f"LOCATION:{loc}",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return Response("\r\n".join(lines), mimetype="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="vitaflow-lich-tap.ics"'})


def _back(sel):
    return redirect(url_for("member.schedule", d=sel.isoformat(), m=sel.strftime("%Y-%m")))


@bp.post("/schedule/book")
@member_required
def book():
    shift = db.session.get(Shift, request.form.get("shift_id", type=int) or 0) or abort(404)
    try:
        day = date.fromisoformat(request.form.get("day", ""))
    except ValueError:
        abort(400)
    exp = current_user.gym_expires
    if day < date.today():
        flash("Không thể đặt chỗ cho ngày đã qua.", "error")
    elif not exp or day > exp:
        flash("Gói tập của bạn không còn hiệu lực vào ngày này. Hãy gia hạn nhé!", "warning")
    elif Booking.query.filter_by(user_id=current_user.id, shift_id=shift.id, day=day).first():
        flash("Bạn đã đặt ca này rồi.", "warning")
    elif Booking.query.filter_by(shift_id=shift.id, day=day, status="booked").count() >= effective_shift_capacity(shift, day):
        flash("Ca này đã đủ chỗ. Hãy chọn ca khác.", "warning")
    else:
        db.session.add(Booking(user_id=current_user.id, shift_id=shift.id, day=day))
        db.session.commit()
        flash(f"Đã đặt chỗ {shift.name} ngày {day:%d/%m}.", "success")
    return _back(day)


def _own_booking(bid):
    b = db.session.get(Booking, bid) or abort(404)
    if b.user_id != current_user.id:
        abort(403)
    return b


@bp.post("/schedule/<int:bid>/absent")
@member_required
@owned_record(Booking, "bid", owner_field="user_id", as_kwarg="b")
def absent(bid, b):
    b.status, b.note = "absent", request.form.get("note", "").strip()[:200] or "Báo vắng"
    if b.shift.coaches and current_user.coach_id:
        notify(current_user.coach_id, f"{current_user.full_name} báo vắng {b.shift.name} ngày {b.day:%d/%m}", None, "event_busy")
    db.session.commit()
    flash("Đã báo vắng. Chế độ nghỉ giữ streak sẽ bảo vệ chuỗi ngày tập của bạn.", "success")
    return _back(b.day)


@bp.post("/schedule/<int:bid>/swap")
@member_required
@owned_record(Booking, "bid", owner_field="user_id", as_kwarg="b")
def swap(bid, b):
    new = db.session.get(Shift, request.form.get("shift_id", type=int) or 0) or abort(404)
    if Booking.query.filter_by(user_id=current_user.id, shift_id=new.id, day=b.day).first():
        flash("Bạn đã có lịch ở ca đó rồi.", "warning")
    elif Booking.query.filter_by(shift_id=new.id, day=b.day, status="booked").count() >= effective_shift_capacity(new, b.day):
        flash("Ca muốn đổi đã đủ chỗ.", "warning")
    else:
        b.shift_id, b.status = new.id, "booked"
        db.session.commit()
        flash(f"Đã đổi sang {new.name}.", "success")
    return _back(b.day)


@bp.post("/schedule/<int:bid>/cancel")
@member_required
@owned_record(Booking, "bid", owner_field="user_id", as_kwarg="b")
def cancel(bid, b):
    day = b.day
    db.session.delete(b)
    db.session.commit()
    flash("Đã huỷ đặt chỗ.", "success")
    return _back(day)


# ======================================================================= AI Coach & nhật ký bữa ăn
def _menu_ctx(me):
    menu_row = today_menu(me.id)
    menu = json.loads(menu_row.menu_data) if menu_row else None
    logs = {l.meal_key: l for l in MealLog.query.filter_by(user_id=me.id, day=date.today()).all()}
    return {"menu_row": menu_row, "menu": menu, "logs": logs}


@bp.route("/nutrition")
@member_required
def nutrition():
    me = current_user
    prof = me.health_profile
    if not prof:
        last = body_summary(me.id)["last"]
        prof = HealthProfile(age=30, height_cm=(last.height_cm if last and last.height_cm else 160),
                             weight_kg=(last.weight_kg if last else 55), activity_level="vua", fitness_goal="giam_can")
    stats = None
    if prof.formula_parameter and prof.bmr:
        stats = {"bmr": prof.bmr, "tdee": prof.tdee, "calo_muc_tieu": prof.target_calories,
                 "macro": {"protein_g": prof.protein_g, "carb_g": prof.carb_g, "fat_g": prof.fat_g}}
    try:
        dietary_preferences = normalize_preferences(json.loads(prof.dietary_preferences or "[]"))
    except (ValueError, TypeError):
        dietary_preferences = ()
    bsum = body_summary(me.id)
    last_body = bsum["last"]
    h_val = (last_body.height_cm if last_body and last_body.height_cm else (prof.height_cm if prof else None))
    w_val = (last_body.weight_kg if last_body and last_body.weight_kg else (prof.weight_kg if prof else None))
    bmi_val = round(w_val / ((h_val / 100.0) ** 2), 1) if (w_val and h_val) else None
    m_ctx = _menu_ctx(me)
    followed_count = sum(1 for lg in m_ctx["logs"].values() if lg.followed_ai)
    return render_template("member/nutrition.html", prof=prof, stats=stats, water=water_today(me.id),
                           dietary_preferences=dietary_preferences, dietary_options=DIETARY_OPTIONS,
                           food_notes=(prof.food_notes or "") if prof else "",
                           sex_choice="male" if (prof and prof.formula_parameter == "plus_5") else "female",
                           goal=current_app.config["WATER_GOAL_ML"], last_body=last_body, summary=bsum,
                           bmi_val=bmi_val, followed_count=followed_count,
                            body_disclaimer=body_metrics.DISCLAIMER, trend_series=body_trend_series(me.id), trend_hints=body_trend_hints(me.id), **m_ctx)


@bp.post("/nutrition/generate")
@member_required
def nutrition_generate():
    f, me = request.form, current_user
    age, weight, height = int_or(f.get("age")), float_or(f.get("weight")), float_or(f.get("height"))
    activity, goal = f.get("activity", "vua"), f.get("goal", "giam_can")
    sex_raw = (f.get("sex") or "").strip().lower()
    formula_parameter = f.get("formula_parameter") or None
    if not formula_parameter and sex_raw in ("male", "nam"):
        formula_parameter = "plus_5"
    elif not formula_parameter and sex_raw in ("female", "nu", "nữ"):
        formula_parameter = "minus_161"
    if formula_parameter == "skip":
        formula_parameter = None
    if formula_parameter not in (None, "plus_5", "minus_161"):
        return jsonify(ok=False, error="Tham số công thức không hợp lệ."), 400
    if f.get("notes", "").strip():
        return jsonify(ok=False, error="Vui lòng chọn giới hạn ăn uống từ danh sách; không nhận ghi chú tự do."), 400
    food_notes = (f.get("food_notes") or "").strip()[:600]
    raw_dietary = list(f.getlist("dietary"))
    if f.get("vegetarian") in ("1", "on", "true") and "vegetarian" not in raw_dietary:
        raw_dietary.append("vegetarian")
    try:
        dietary_preferences = normalize_preferences(raw_dietary)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    if activity not in ("nhe", "vua", "nhieu") or goal not in ("giam_can", "tang_co", "can_bang"):
        return jsonify(ok=False, error="Vui lòng kiểm tra lại tuổi (≥18), cân nặng và chiều cao."), 400
    if formula_parameter and not (
        age and 18 <= age <= 100 and weight and 25 <= weight <= 300 and height and 100 <= height <= 250
    ):
        return jsonify(ok=False, error="Cần tuổi (18-100), cân nặng (25-300kg) và chiều cao (100-250cm) để tính theo công thức."), 400
    if not formula_parameter and (
        (age is not None and not 18 <= age <= 100)
        or (weight is not None and not 25 <= weight <= 300)
        or (height is not None and not 100 <= height <= 250)
    ):
        return jsonify(ok=False, error="Thông tin tuổi, cân nặng hoặc chiều cao nằm ngoài giới hạn hợp lệ."), 400
    try:
        stats = nutrition_stats(age, weight, height, activity, goal, formula_parameter)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    try:
        seed = f"{me.id}-{date.today()}-{_time.time() if f.get('fresh') else ''}"
        menu, meta = generate_menu(stats, dietary_preferences, seed=seed, fresh=bool(f.get("fresh")),
                                   allow_ai=bool(me.ai_consent), food_notes=food_notes)
    except Exception as exc:  # noqa: BLE001
        current_app.logger.exception("Lỗi tạo thực đơn")
        return jsonify(ok=False, error=getattr(exc, "user_message", "Không tạo được thực đơn lúc này, thử lại nhé.")), 502
    prof = me.health_profile or HealthProfile(user_id=me.id)
    if age is not None:
        prof.age = age
    if weight is not None:
        prof.weight_kg = weight
    if height is not None:
        prof.height_cm = height
    prof.activity_level, prof.fitness_goal = activity, goal
    prof.formula_parameter = formula_parameter
    prof.dietary_preferences = json.dumps(dietary_preferences)
    if "food_notes" in f:
        prof.food_notes = food_notes
    if any(f.get(k) for k in ("bust_cm", "waist_cm", "hip_cm")) and weight:
        clean_m, m_errs = body_metrics.validate_measurements({
            "weight_kg": weight, "height_cm": height,
            "bust_cm": f.get("bust_cm"), "waist_cm": f.get("waist_cm"), "hip_cm": f.get("hip_cm"),
            "source": f.get("source") or "manual",
        })
        if not m_errs:
            db.session.add(_body_record_from(clean_m, me))
    if stats:
        prof.bmr, prof.tdee, prof.target_calories = stats["bmr"], stats["tdee"], stats["calo_muc_tieu"]
        prof.protein_g, prof.carb_g, prof.fat_g = (stats["macro"][k] for k in ("protein_g", "carb_g", "fat_g"))
    else:
        prof.bmr = prof.tdee = prof.target_calories = None
        prof.protein_g = prof.carb_g = prof.fat_g = None
    db.session.add(prof)
    prev_menu = today_menu(me.id)
    next_ver = (prev_menu.version + 1) if prev_menu else 1
    total_calo = (stats["calo_muc_tieu"] if stats else
                  sum(item["calo"] for meal in menu.values() for item in meal))
    db.session.add(MenuHistory(user_id=me.id, title=f"Thực đơn ngày {date.today():%d/%m/%Y} (v{next_ver})",
                               total_calo=round(total_calo), menu_data=json.dumps(menu, ensure_ascii=False),
                               source="offline" if meta.get("model") == "offline" else "ai",
                               version=next_ver, parent_menu_id=prev_menu.id if prev_menu else None))
    db.session.commit()
    return jsonify(ok=True, stats=stats, html=render_template("partials/menu_card.html", **_menu_ctx(me), stats=stats,
                                                              editable=True))


@bp.post("/nutrition/swap")
@member_required
def nutrition_swap():
    row = today_menu(current_user.id)
    meal, idx = request.form.get("meal"), int_or(request.form.get("index"), -1)
    if not row or meal not in MEAL_LABELS:
        return jsonify(ok=False, error="Chưa có thực đơn hôm nay."), 400
    menu = json.loads(row.menu_data)
    if not 0 <= idx < len(menu.get(meal, [])):
        return jsonify(ok=False, error="Món không tồn tại."), 400
    prof = current_user.health_profile
    try:
        prefs = normalize_preferences(json.loads(prof.dietary_preferences or "[]")) if prof else ()
    except (ValueError, TypeError):
        prefs = ()
    cur = menu[meal][idx]
    new = similar_food(cur["ten_mon"], cur["calo"], dietary_preferences=prefs, food_notes=(prof.food_notes or "") if prof else "")
    if not new:
        return jsonify(ok=False, error="Chưa có món tương đương."), 400
    menu[meal][idx] = new
    row.menu_data = json.dumps(menu, ensure_ascii=False)
    db.session.commit()
    return jsonify(ok=True, html=render_template("partials/menu_card.html", **_menu_ctx(current_user), stats=None,
                                                 editable=True))


@bp.post("/nutrition/followed")
@member_required
def nutrition_followed():
    meal = request.form.get("meal")
    if meal not in MEAL_LABELS:
        abort(400)
    log = MealLog.query.filter_by(user_id=current_user.id, day=date.today(), meal_key=meal).first()
    if not log:
        log = MealLog(user_id=current_user.id, day=date.today(), meal_key=meal)
        db.session.add(log)
    gained = 0
    if not log.followed_ai:
        log.followed_ai = True
        current_user.bonus_points = (current_user.bonus_points or 0) + 5
        gained = 5
    db.session.commit()
    return jsonify(ok=True, gained=gained)


@bp.post("/nutrition/photo")
@member_required
def nutrition_photo():
    from models import Message
    meal = request.form.get("meal", "bua_trua")
    url = save_image(request.files.get("image"))
    if meal not in MEAL_LABELS or not url:
        flash("Vui lòng chọn ảnh hợp lệ.", "error")
        return redirect(url_for("member.nutrition"))
    log = MealLog.query.filter_by(user_id=current_user.id, day=date.today(), meal_key=meal).first()
    if not log:
        log = MealLog(user_id=current_user.id, day=date.today(), meal_key=meal)
        db.session.add(log)
    log.photo_url = url
    if current_user.coach_id and current_user.coach_share_consent:
        db.session.add(Message(sender_id=current_user.id, recipient_id=current_user.coach_id, image_url=url,
                               channel="private",
                               body=f"Em gửi Coach mâm cơm {MEAL_LABELS[meal].lower()} hôm nay ạ 🍚"))
        notify(current_user.coach_id, f"{current_user.full_name} gửi ảnh {MEAL_LABELS[meal].lower()} để chấm điểm",
               f"/coach/nutrition?peer={current_user.id}", "photo_camera")
    if request.form.get("share"):
        db.session.add(Post(user_id=current_user.id, kind="meal", image_url=url,
                            body=f"{MEAL_LABELS[meal]} hôm nay theo thực đơn AI 🥗"))
    db.session.commit()
    flash("Đã gửi ảnh cho Coach!" if current_user.coach_id else "Đã lưu ảnh bữa ăn.", "success")
    if request.form.get("back") == "ai_suggest":
        return redirect(url_for("member.ai_suggest"))
    return redirect(url_for("member.nutrition"))



# ======================================================================= Tập luyện AI (luồng độc lập, không nhồi vào thực đơn)
_WEEKDAY_LABELS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật")
_WEEKDAY_SHORT = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")


def _load_exercises_for(session_type, focus_area=None, location=None):
    """Lọc tối đa 4 bài tập phù hợp từ data/exercise_catalog.json."""
    from pathlib import Path
    cat_path = Path(current_app.root_path) / "data" / "exercise_catalog.json"
    if not cat_path.is_file():
        return []
    try:
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    is_gym = (location or "").lower() in ("gym", "phòng tập", "phong tap")
    pool = (cat.get("gym_strength", []) if is_gym and session_type == "strength"
            else cat.get("home_bodyweight_cardio_mobility", []) + cat.get("gym_strength", []))
    matched = [e for e in pool if e.get("type") == session_type and (not focus_area or e.get("focus") == focus_area)]
    if not matched:
        matched = [e for e in pool if e.get("type") == session_type]
    return [{"name": e["name"], "sets": e.get("sets", ""), "caution": e.get("caution", "")} for e in matched[:4]]


@bp.route("/training")
@member_required
def training():
    """Xem kế hoạch tập luyện tuần & hôm nay (luồng tập, riêng biệt khỏi dinh dưỡng)."""
    me = current_user
    from models import TrainingSession
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)

    sessions = TrainingSession.query.filter_by(user_id=me.id, day=today).order_by(TrainingSession.id.desc()).all()
    week_sessions = (TrainingSession.query
                     .filter(TrainingSession.user_id == me.id, TrainingSession.day.between(monday, sunday))
                     .order_by(TrainingSession.id.desc()).all())
    week_bookings = (Booking.query
                     .filter(Booking.user_id == me.id, Booking.day.between(monday, sunday), Booking.status == "booked")
                     .all())

    by_day_ts = {}
    for ts in week_sessions:
        by_day_ts.setdefault(ts.day, []).append(ts)
    by_day_bk = {}
    for bk in week_bookings:
        by_day_bk.setdefault(bk.day, []).append(bk)

    week_days, tools_days = [], []
    for i in range(7):
        d = monday + timedelta(days=i)
        day_ts = by_day_ts.get(d, [])
        day_bk = by_day_bk.get(d, [])
        week_days.append({
            "day": d,
            "label": _WEEKDAY_LABELS[i],
            "is_today": d == today,
            "sessions": day_ts,
            "bookings": day_bk,
        })
        first_ts = day_ts[0] if day_ts else None
        ex_list = parse_training_exercises(first_ts) or (
            _load_exercises_for(first_ts.session_type, first_ts.focus_area, first_ts.location) if first_ts else []
        )
        tools_days.append({
            "label": _WEEKDAY_LABELS[i],
            "short": _WEEKDAY_SHORT[i],
            "dateStr": d.strftime("%d/%m"),
            "isToday": d == today,
            "title": (f"{first_ts.session_type.upper()}" + (f" · {first_ts.focus_area}" if first_ts.focus_area else ""))
            if first_ts else (day_bk[0].shift.name if day_bk else "Chưa có buổi tập"),
            "duration": first_ts.duration_minutes if first_ts else 0,
            "location": first_ts.location if first_ts else "",
            "exercises": ex_list,
        })

    last_body = body_summary(me.id)["last"]
    latest_notes = sessions[0].notes if sessions else ""
    body_map = {}
    if last_body:
        body_map = {
            "weight_kg": last_body.weight_kg,
            "height_cm": last_body.height_cm or (me.health_profile.height_cm if me.health_profile else None),
            "bust_cm": last_body.bust_cm,
            "waist_cm": last_body.waist_cm,
            "hip_cm": last_body.hip_cm,
            "body_fat": last_body.body_fat,
            "source": last_body.source,
        }
    t_hints = body_metrics.training_hints(body_metrics.summarize(body_map), notes=latest_notes)
    tools_data = {
        "weekDays": tools_days,
        "water": {"ml": water_today(me.id), "goal": current_app.config["WATER_GOAL_ML"]},
        "aiConsent": bool(me.ai_consent),
        "hints": t_hints.get("hints", []),
    }
    return render_template("member/training.html", sessions=sessions, week_days=week_days,
                           week_start=monday, week_end=sunday, last_body=last_body,
                           body_disclaimer=body_metrics.DISCLAIMER, training_hints=t_hints,
                           tools_data=tools_data, status=sub_status(me), ai_consent=bool(me.ai_consent))


@bp.post("/training/generate")
@member_required
def training_generate():
    """Tao ke hoach tap luyen moi (luong tap, doc lap khoi thuc don).
    Ton tai ai_consent: neu False -> bat buoc dung offline fallback.
    Luon tao phien ban moi, khong xoa lich su cu.
    """
    f, me = request.form, current_user
    session_type = f.get("session_type", "strength")
    focus_area = f.get("focus_area", "") or None
    duration_minutes = int_or(f.get("duration_minutes"), 45) or 45
    equipment = f.get("equipment", "") or None
    location = f.get("location", "") or None
    notes = f.get("notes", "") or None
    allow_ai = bool(me.ai_consent)

    try:
        plan, meta = generate_training_plan(
            user_id=me.id,
            session_type=session_type,
            focus_area=focus_area,
            duration_minutes=duration_minutes,
            equipment=equipment,
            location=location,
            notes=notes,
            allow_ai=allow_ai,
        )
    except Exception as exc:
        current_app.logger.exception("Loi tao ke hoach tap")
        return jsonify(ok=False, error=getattr(exc, "user_message", "Khong tao duoc ke hoach tap luc nay.")), 502

    prev_ts = TrainingSession.query.filter_by(user_id=me.id, day=date.today()).order_by(TrainingSession.id.desc()).first()
    next_ver = (prev_ts.version + 1) if prev_ts else 1
    ts = TrainingSession(
        user_id=me.id,
        day=date.today(),
        session_type=plan.get("session_type", session_type),
        focus_area=plan.get("focus_area") or focus_area,
        duration_minutes=plan.get("duration_minutes", duration_minutes),
        equipment=equipment,
        location=location,
        notes=notes,
        plan_data=json.dumps(plan, ensure_ascii=False),
        source="offline" if meta.get("model") == "offline" else "ai",
        version=next_ver,
    )
    db.session.add(ts)
    db.session.commit()

    return jsonify(ok=True, plan=plan, meta=meta, session_id=ts.id, version=ts.version)


# ======================================================================= Trung tâm AI Gợi Ý (Form 4 hàng chuẩn + Thực đơn + Lịch tập 7 ngày)
@bp.route("/ai-suggest")
@member_required
def ai_suggest():
    ctx = ai_coach_context(current_user)
    return render_template("member/ai_suggest.html", role_mode="member", **ctx)


@bp.post("/ai-suggest/analyze")
@member_required
def ai_suggest_analyze():
    ok, msg = run_personal_ai_coach(current_user, request.form)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify(ok=ok, message=msg), (200 if ok else 400)
    flash(msg, "success" if ok else "error")
    return redirect(url_for("member.ai_suggest"))


@bp.post("/ai-suggest/regenerate")
@member_required
def ai_suggest_regenerate():
    me = current_user
    prof = me.health_profile
    allow_ai = bool(me.ai_consent)
    stream = request.form.get("stream", "both")  # both | training | nutrition

    if stream in ("both", "training"):
        prev_ts = today_training(me.id)
        s_type = request.form.get("session_type") or (prev_ts.session_type if prev_ts else "strength")
        f_area = request.form.get("focus_area") or (prev_ts.focus_area if prev_ts else "lower_body")
        dur = int_or(request.form.get("duration_minutes"), prev_ts.duration_minutes if prev_ts else 45) or 45
        plan, meta_t = generate_training_plan(
            user_id=me.id, session_type=s_type, focus_area=f_area,
            duration_minutes=dur, location=(prev_ts.location if prev_ts else "gym"),
            notes=(prev_ts.notes if prev_ts else None), allow_ai=allow_ai,
        )
        next_tver = (prev_ts.version + 1) if prev_ts else 1
        db.session.add(TrainingSession(
            user_id=me.id, day=date.today(),
            session_type=plan.get("session_type", s_type),
            focus_area=plan.get("focus_area") or f_area,
            duration_minutes=plan.get("duration_minutes", dur),
            location=(prev_ts.location if prev_ts else "gym"),
            notes=(prev_ts.notes if prev_ts else None),
            plan_data=json.dumps(plan, ensure_ascii=False),
            source="offline" if meta_t.get("model") == "offline" else "ai",
            version=next_tver,
        ))

    if stream in ("both", "nutrition"):
        stats = None
        dietary_prefs = ()
        if prof:
            try:
                dietary_prefs = normalize_preferences(json.loads(prof.dietary_preferences or "[]"))
            except (ValueError, TypeError):
                dietary_prefs = ()
            if prof.formula_parameter and prof.age and prof.weight_kg and prof.height_cm:
                try:
                    stats = nutrition_stats(prof.age, prof.weight_kg, prof.height_cm,
                                            prof.activity_level or "vua", prof.fitness_goal or "giam_can",
                                            prof.formula_parameter)
                except ValueError:
                    stats = None
        seed = f"{me.id}-{date.today()}-{_time.time()}"
        menu, meta_m = generate_menu(stats, dietary_prefs, seed=seed, fresh=True, allow_ai=allow_ai,
                                     food_notes=(prof.food_notes or "") if prof else "")
        prev_menu = today_menu(me.id)
        next_mver = (prev_menu.version + 1) if prev_menu else 1
        total_calo = (stats["calo_muc_tieu"] if stats else
                      sum(item["calo"] for meal in menu.values() for item in meal))
        db.session.add(MenuHistory(
            user_id=me.id, title=f"Thực đơn ngày {date.today():%d/%m/%Y} (v{next_mver})",
            total_calo=round(total_calo), menu_data=json.dumps(menu, ensure_ascii=False),
            source="offline" if meta_m.get("model") == "offline" else "ai",
            version=next_mver, parent_menu_id=prev_menu.id if prev_menu else None,
        ))

    db.session.commit()
    flash("Đã tạo phiên bản gợi ý mới cho hôm nay (lịch sử cũ được giữ nguyên).", "success")
    return redirect(url_for("member.ai_suggest"))


# ======================================================================= QR ca nhan & diem danh qua QR ca

# ======================================================================= QR cá nhân & điểm danh qua QR ca
@bp.route("/qr")
@member_required
def qr():
    me = current_user
    tok = member_token(me)
    today_ck = Checkin.query.filter_by(user_id=me.id, day=date.today()).order_by(Checkin.at.desc()).first()
    recent_reqs = ReceptionRequest.query.filter_by(user_id=me.id).order_by(ReceptionRequest.id.desc()).limit(4).all()
    prev_url = url_for("member.feed")
    if request.referrer:
        ref = urlsplit(request.referrer)
        host = urlsplit(request.host_url)
        if ref.netloc == host.netloc and ref.path.startswith("/app") and not ref.path.startswith("/app/qr"):
            prev_url = ref.path + (f"?{ref.query}" if ref.query else "")
    return render_template("member/qr.html", svg=qr_svg(tok, scale=7), token=tok, status=sub_status(me),
                           today_ck=today_ck, cur_shift=current_shift(me.branch_id), recent_reqs=recent_reqs,
                           reception_labels=RECEPTION_LABELS, prev_url=prev_url)


@bp.get("/qr/svg")
@member_required
def qr_svg_download():
    tok = member_token(current_user)
    svg = qr_svg(tok, scale=10)
    code = (current_user.member_code or f"HV-{current_user.id}").lower()
    return Response(svg, mimetype="image/svg+xml",
                    headers={"Content-Disposition": f'attachment; filename="vitaflow-qr-{code}.svg"'})


@bp.post("/qr/request")
@member_required
def qr_request():
    kind = request.form.get("kind", "towel")
    if kind not in RECEPTION_LABELS:
        abort(400)
    note = (request.form.get("note") or "").strip()[:200]
    req = ReceptionRequest(user_id=current_user.id, branch_id=current_user.branch_id, kind=kind, note=note)
    db.session.add(req)
    label = RECEPTION_LABELS[kind]
    for mgr in User.query.filter_by(role="manager", active=True).all():
        notify(mgr.id, f"{current_user.full_name} ({current_user.member_code or 'HV'}): {label}", "/manager/", "room_service")
    if current_user.coach_id:
        notify(current_user.coach_id, f"{current_user.full_name}: {label}", "/coach/checkin", "room_service")
    db.session.commit()
    flash(f"Đã gửi yêu cầu «{label}» tới quầy lễ tân!", "success")
    return redirect(url_for("member.qr"))


@bp.route("/checkin/shift/<token>")
@member_required
def shift_checkin(token):
    wants_json = (request.headers.get("X-Requested-With") == "XMLHttpRequest"
                  or request.accept_mimetypes.best == "application/json")
    shift = parse_shift_token(token)
    if not shift:
        err_msg = "Mã QR của ca đã hết hạn. Hãy quét lại mã đang hiển thị ở quầy."
        if wants_json:
            return jsonify(ok=False, expired_qr=True, message=err_msg), 400
        flash(err_msg, "warning")
        return redirect(url_for("member.qr"))
    ok, msg, ck = register_checkin(current_user, shift.id, method="qr")
    back_target = safe_next(request.args.get("back"), fallback=url_for("member.feed"))
    dest = back_target if ok else url_for("member.membership")
    if wants_json:
        return jsonify(
            ok=ok,
            message=msg,
            shift_name=shift.label,
            time=ck.at.strftime("%H:%M:%S") if ck else "",
            streak=current_user.streak or 0,
            redirect_url=dest,
        ), (200 if ok else 400)
    flash(msg, "success" if ok else "error")
    return redirect(dest)


# ======================================================================= Tin nhắn
@bp.route("/messages")
@member_required
def messages():
    contacts = contacts_for(current_user)
    groups = groups_for(current_user)
    peer_id = request.args.get("peer", type=int) or 0
    peer = db.session.get(User, peer_id) if peer_id else None
    group = db.session.get(Shift, request.args.get("shift", type=int) or 0)
    consent_needed_coach = None
    if peer and peer.role == "coach" and current_user.coach_id == peer.id and not current_user.coach_share_consent:
        consent_needed_coach = peer
        peer = None
    elif peer and not can_chat(current_user, peer):
        abort(403)
    if group and not can_group(current_user, group):
        abort(403)
    if not peer and not group and not consent_needed_coach and contacts and not is_mobile():
        peer = next((c["user"] for c in contacts if c["user"].id == current_user.coach_id), contacts[0]["user"])
    return render_template("member/messages.html", contacts=contacts, groups=groups, peer=peer, group=group,
                           assigned_coach=current_user.coach, consent_needed_coach=consent_needed_coach)


# ======================================================================= Xếp hạng & ví quà
@bp.route("/rewards")
@member_required
def rewards():
    me = current_user
    mine = rank_info(me)
    board = ranked_members(User.query.filter_by(role="member", active=True, branch_id=me.branch_id).all())
    board.sort(key=lambda r: -r["score"])
    position = next((i + 1 for i, r in enumerate(board) if r["user"].id == me.id), None)
    thresholds = dict(current_app.config["RANK_THRESHOLDS"])
    idx = RANK_ORDER.index(mine["name"])
    nxt = RANK_ORDER[idx - 1] if idx > 0 else None
    vouchers = Voucher.query.filter_by(owner_id=me.id).order_by(Voucher.id.desc()).all()
    return render_template("member/rewards.html", mine=mine, board=board[:10], position=position, nxt=nxt,
                           need=(thresholds[nxt] - mine["score"]) if nxt else 0,
                           nxt_total=thresholds[nxt] if nxt else mine["score"], vouchers=vouchers)


def _shop_context(me):
    plans = Plan.query.filter_by(active=True).order_by(Plan.kind, Plan.price).all()
    branches = Branch.query.all()
    data = {
        "branches": {b.id: {"shifts": [{"id": s.id, "label": s.label, "title": s.title or ""} for s in
                                       Shift.query.filter_by(branch_id=b.id).order_by(Shift.start)],
                            "coaches": [{"id": c.id, "name": c.full_name, "spec": c.specialty or ""} for c in
                                        User.query.filter_by(role="coach", active=True, branch_id=b.id)]}
                     for b in branches},
        "plans": {p.id: {"kind": p.kind, "price": p.price, "name": p.name, "days": p.days} for p in plans},
        "vouchers": [{"id": v.id, "title": v.title, "percent": v.percent}
                     for v in Voucher.query.filter_by(owner_id=me.id) if v.usable],
    }
    return plans, branches, data


# ======================================================================= Gói tập & Dịch vụ (gộp nạp nhanh VietQR)
@bp.route("/membership")
@member_required
def membership():
    me = current_user
    orders = Order.query.filter_by(user_id=me.id).order_by(Order.id.desc()).limit(10).all()
    freezes = FreezeRequest.query.filter_by(user_id=me.id).order_by(FreezeRequest.id.desc()).limit(5).all()
    plans, branches, data = _shop_context(me)
    return render_template("member/membership.html", status=sub_status(me), orders=orders, freezes=freezes,
                           plans=plans, branches=branches, data=data,
                           pre_plan=request.args.get("plan", type=int),
                           pending_freeze=any(f.status == "pending" for f in freezes))


@bp.post("/membership/freeze")
@member_required
def freeze():
    days, reason = int_or(request.form.get("days"), 0), request.form.get("reason", "").strip()[:300]
    if not sub_status(current_user)["gym"]["days"] > 0:
        flash("Bạn cần có gói tập còn hiệu lực để xin bảo lưu.", "warning")
    elif not 7 <= days <= 60:
        flash("Thời gian bảo lưu từ 7 đến 60 ngày.", "error")
    elif FreezeRequest.query.filter_by(user_id=current_user.id, status="pending").first():
        flash("Bạn đang có một yêu cầu bảo lưu chờ duyệt.", "warning")
    else:
        db.session.add(FreezeRequest(user_id=current_user.id, days=days, reason=reason))
        for mgr in User.query.filter_by(role="manager", active=True).all():
            notify(mgr.id, f"{current_user.full_name} xin bảo lưu thẻ {days} ngày", "/manager/rewards?tab=freeze", "pause_circle")
        db.session.commit()
        flash("Đã gửi yêu cầu bảo lưu tới Quản lý.", "success")
    return redirect(url_for("member.membership"))


# ======================================================================= Cửa hàng nạp gói
@bp.route("/shop")
@member_required
def shop():
    me = current_user
    plans, branches, data = _shop_context(me)
    return render_template("member/shop.html", plans=plans, branches=branches, data=data, status=sub_status(me),
                           pre_plan=request.args.get("plan", type=int))


@bp.post("/shop/checkout")
@member_required
def checkout():
    f, me = request.form, current_user
    plan = db.session.get(Plan, int_or(f.get("plan_id"), 0))
    if not plan or not plan.active:
        flash("Vui lòng chọn gói dịch vụ.", "error")
        return redirect(url_for("member.shop"))
    branch_id, shift_id, coach_id = int_or(f.get("branch_id")), int_or(f.get("shift_id")), int_or(f.get("coach_id"))
    shift = db.session.get(Shift, shift_id) if shift_id else None
    coach = db.session.get(User, coach_id) if coach_id else None
    if not db.session.get(Branch, branch_id or 0) or (shift and shift.branch_id != branch_id):
        flash("Vui lòng chọn cơ sở và ca tập hợp lệ.", "error")
        return redirect(url_for("member.shop"))
    if plan.kind in ("coach", "combo") and (not coach or coach.role != "coach" or not coach.active):
        flash("Gói có Coach cần chọn Coach phụ trách.", "error")
        return redirect(url_for("member.shop"))
    voucher = db.session.get(Voucher, int_or(f.get("voucher_id"), 0)) if f.get("voucher_id") else None
    if voucher and (voucher.owner_id != me.id or not voucher.usable):
        flash("Voucher không còn hiệu lực.", "error")
        return redirect(url_for("member.shop"))
    amount = round(plan.price * (1 - (voucher.percent if voucher else 0) / 100) / 1000) * 1000
    Order.query.filter_by(user_id=me.id, status="pending").delete()
    o = Order(user_id=me.id, plan_id=plan.id, branch_id=branch_id, shift_id=shift.id if shift else None,
              coach_id=coach.id if coach else None, voucher_id=voucher.id if voucher else None, amount=amount,
              transfer_code=transfer_code(me, plan))
    db.session.add(o)
    db.session.commit()
    return redirect(url_for("member.order", oid=o.id))


@bp.route("/shop/order/<int:oid>")
@member_required
@owned_record(Order, "oid", owner_field="user_id", as_kwarg="o")
def order(oid, o):
    c = current_app.config
    qr_url = (f"https://img.vietqr.io/image/{c['BANK_ID']}-{c['BANK_ACCOUNT']}-compact2.png"
              f"?amount={o.amount}&addInfo={quote(o.transfer_code)}&accountName={quote(c['BANK_ACCOUNT_NAME'])}")
    return render_template("member/order.html", o=o, qr_url=qr_url, cfg=c)


@bp.post("/shop/order/<int:oid>/claim")
@member_required
@owned_record(Order, "oid", owner_field="user_id", as_kwarg="o")
def order_claim(oid, o):
    if o.status == "pending":
        o.status = "claimed"
        for mgr in User.query.filter_by(role="manager", active=True).all():
            notify(mgr.id, f"{current_user.full_name} báo đã chuyển khoản {o.transfer_code}", "/manager/rewards?tab=orders", "payments")
        db.session.commit()
        flash("Đã ghi nhận! Quản lý sẽ xác nhận và cộng ngày tập cho bạn sớm nhất.", "success")
    return redirect(url_for("member.membership"))


# ======================================================================= An toàn nội dung & tài khoản (bắt buộc với Apple/Google)
def _notify_managers(text):
    for mgr in User.query.filter_by(role="manager", active=True).all():
        notify(mgr.id, text, "/manager/reports", "shield")


@bp.post("/post/<int:pid>/report")
@member_required
def post_report(pid):
    p = db.session.get(Post, pid) or abort(404)
    if p.user_id == current_user.id:
        return jsonify(ok=False, error="Bạn không thể báo cáo bài của chính mình."), 400
    if not Report.query.filter_by(reporter_id=current_user.id, post_id=pid, status="open").first():
        db.session.add(Report(reporter_id=current_user.id, target_user_id=p.user_id, post_id=pid,
                              reason=(request.form.get("reason") or "Nội dung không phù hợp").strip()[:300]))
        _notify_managers("Có báo cáo vi phạm mới về một bài viết")
        db.session.commit()
    return jsonify(ok=True, message="Đã gửi báo cáo. Quản lý sẽ xem xét trong vòng 24 giờ.")


@bp.post("/comment/<int:cid>/report")
@member_required
def comment_report(cid):
    c = db.session.get(PostComment, cid) or abort(404)
    if c.user_id == current_user.id:
        return jsonify(ok=False, error="Bạn không thể báo cáo bình luận của chính mình."), 400
    if not Report.query.filter_by(reporter_id=current_user.id, comment_id=cid, status="open").first():
        db.session.add(Report(reporter_id=current_user.id, target_user_id=c.user_id, comment_id=cid,
                              reason=(request.form.get("reason") or "Nội dung không phù hợp").strip()[:300]))
        _notify_managers("Có báo cáo vi phạm mới về một bình luận")
        db.session.commit()
    return jsonify(ok=True, message="Đã gửi báo cáo. Quản lý sẽ xem xét trong vòng 24 giờ.")


@bp.post("/user/<int:uid>/block")
@member_required
def user_block(uid):
    target = db.session.get(User, uid)
    if not target or uid == current_user.id or target.role != "member":
        return jsonify(ok=False, error="Không thể chặn người dùng này."), 400
    if not UserBlock.query.filter_by(user_id=current_user.id, blocked_id=uid).first():
        db.session.add(UserBlock(user_id=current_user.id, blocked_id=uid))
        db.session.commit()
    return jsonify(ok=True)


@bp.post("/user/<int:uid>/unblock")
@member_required
def user_unblock(uid):
    UserBlock.query.filter_by(user_id=current_user.id, blocked_id=uid).delete()
    db.session.commit()
    flash("Đã bỏ chặn.", "success")
    return redirect(url_for("member.profile"))


@bp.post("/account/delete")
@member_required
def account_delete():
    """Hội viên tự xoá tài khoản và toàn bộ dữ liệu cá nhân (Apple 5.1.1(v), Google Play account deletion)."""
    key = key_for("acct_delete", current_user.id)
    if locked_for(key):
        flash("Bạn đã thử quá nhiều lần. Vui lòng thử lại sau ít phút.", "error")
        return redirect(url_for("member.profile"))
    if not current_user.check_password(request.form.get("password", "")) or not request.form.get("confirm"):
        register(key, 5, 900, 900)
        flash("Cần nhập đúng mật khẩu và tích xác nhận để xoá tài khoản.", "error")
        return redirect(url_for("member.profile"))
    clear(key)
    u = db.session.get(User, current_user.id)
    logout_user()
    session.clear()
    delete_user(u)
    flash("Tài khoản và dữ liệu của bạn đã được xoá vĩnh viễn.", "success")
    return redirect(url_for("public.landing"))
