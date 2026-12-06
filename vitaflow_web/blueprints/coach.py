"""Cổng Coach (Huấn luyện viên) - tông Coral Orange. Chỉ thấy học viên được phân công."""
import json
from datetime import date, datetime

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, request, url_for
from flask_login import current_user

from blueprints.manager import member_card_ctx
from extensions import db
from models import (BodyRecord, Booking, Checkin, CoachShiftRequest, Escalation, MealLog, Message, Post, PostLike,
                    ProgressPhoto, Shift, TrainingSession, User, Voucher)
from services import (ESCALATION_CATEGORIES, MEAL_LABELS, ai_coach_context, body_records, body_summary, build_7day_workout_plan,
                      can_chat, can_group, checked_in_ids, community_posts,
                      contacts_for, current_shift, expiring_members, generate_training_plan, grant_voucher,
                      groups_for, notify, parse_member_token, parse_training_exercises, personal_gallery_for, progress_photos_for, qr_svg, rank_info,
                      ranked_members, register_checkin, run_personal_ai_coach, shift_state, shift_token,
                       students_of, sub_status, today_menu, today_training, unread_count, user_avatar_url, review_menu)
from utils import coach_required, int_or, is_mobile, render_template, save_image
from security import ensure_member_access, ensure_member_health_access, shift_access, student_access

bp = Blueprint("coach", __name__, url_prefix="/coach")


def _my_shifts():
    return sorted(current_user.shifts, key=lambda s: (s.branch_id, s.start))


def _student_or_404(uid):
    m = db.session.get(User, uid) or abort(404)
    if m.role != "member" or m.coach_id != current_user.id:
        abort(403)
    return m


@bp.route("/")
@coach_required
def dashboard():
    students = students_of(current_user)
    shifts = _my_shifts()
    live = next((s for s in shifts if shift_state(s) == "live"), None)
    upcoming = next((s for s in shifts if shift_state(s) == "upcoming"), None)
    focus = live or upcoming or (shifts[-1] if shifts else None)
    ck = checked_in_ids(focus.id) if focus else {}
    today = date.today()
    today_ck = {c.user_id for c in Checkin.query.filter_by(day=today).all()}
    rows = []
    remind_list = []
    for s in students:
        st = sub_status(s)
        days_absent = (today - s.last_checkin_day).days if s.last_checkin_day else 99
        row = {"user": s, "rank": rank_info(s), "status": st, "in": s.id in ck, "today": s.id in today_ck,
               "days_absent": days_absent}
        rows.append(row)
        if s.id not in today_ck and (days_absent >= 3 or st["state"] in ("expiring", "expired")):
            remind_list.append(row)
    kpi = {"students": len(students), "present": sum(1 for r in rows if r["today"]),
           "expiring": len(expiring_members(students)), "unread": unread_count(current_user),
           "shifts_today": len(shifts)}
    feed_posts = community_posts(current_user, filter_kind="students", limit=12)
    liked = {l.post_id for l in PostLike.query.filter_by(user_id=current_user.id).all()}
    my_shift_requests = (CoachShiftRequest.query.filter_by(coach_id=current_user.id)
                         .order_by(CoachShiftRequest.id.desc()).limit(8).all())
    other_coaches = (User.query.filter(User.role == "coach", User.active.is_(True), User.id != current_user.id)
                     .order_by(User.full_name).all())
    return render_template("coach/dashboard.html", rows=rows, remind_list=remind_list[:6],
                           focus=focus, focus_state=shift_state(focus) if focus else None,
                           shifts=shifts, kpi=kpi, states={s.id: shift_state(s) for s in shifts},
                           feed_posts=feed_posts, liked=liked, my_shift_requests=my_shift_requests,
                           other_coaches=other_coaches)


@bp.post("/shift-request")
@coach_required
def shift_request_create():
    f = request.form
    s = db.session.get(Shift, int_or(f.get("shift_id"), 0)) or abort(404)
    if current_user not in s.coaches:
        abort(403)
    try:
        req_day = date.fromisoformat(f.get("day") or date.today().isoformat())
    except ValueError:
        req_day = date.today()
    req_type = f.get("req_type", "leave")
    if req_type not in ("leave", "swap"):
        req_type = "leave"
    sub_id = int_or(f.get("substitute_coach_id")) or None
    reason = (f.get("reason") or "").strip()[:300] or "Xin điều chỉnh lịch dạy ca"
    db.session.add(CoachShiftRequest(
        coach_id=current_user.id, shift_id=s.id, day=req_day,
        req_type=req_type, substitute_coach_id=sub_id, reason=reason, status="pending",
    ))
    label = "xin nghỉ ca" if req_type == "leave" else "xin đổi ca"
    for mgr in User.query.filter_by(role="manager", active=True).all():
        notify(mgr.id, f"Coach {current_user.full_name} gửi đơn {label} ({s.name} · {req_day:%d/%m})", "/manager/shifts", "event_busy")
    db.session.commit()
    flash(f"Đã gửi đơn {label} {s.name} ngày {req_day:%d/%m} lên Ban Quản Lý.", "success")
    return redirect(url_for("coach.dashboard"))


@bp.route("/community")
@coach_required
def community():
    f_kind = request.args.get("kind", "all")
    posts = community_posts(current_user, filter_kind=f_kind, limit=30)
    liked = {l.post_id for l in PostLike.query.filter_by(user_id=current_user.id).all()}
    ranks = {}
    for p in posts:
        if p.user_id not in ranks:
            ranks[p.user_id] = rank_info(p.user)["name"] if p.user.role == "member" else ROLE_TAG(p.user.role)
    events = Post.query.filter(Post.kind.in_(["event", "promo", "notice"])).order_by(Post.pinned.desc(), Post.id.desc()).limit(4).all()
    return render_template("coach/community.html", posts=posts, liked=liked, ranks=ranks,
                           f_kind=f_kind, events=events)


def ROLE_TAG(role):
    return {"coach": "COACH", "manager": "QUẢN LÝ"}.get(role, "MEMBER")


@bp.route("/ai-coach")
@coach_required
def ai_coach():
    ctx = ai_coach_context(current_user)
    saved_templates = (TrainingSession.query.filter_by(user_id=current_user.id, is_template=True)
                       .order_by(TrainingSession.id.desc()).limit(6).all())
    return render_template("coach/ai_coach.html", role_mode="coach", saved_templates=saved_templates, **ctx)


@bp.post("/ai-coach/analyze")
@coach_required
def ai_coach_analyze():
    ok, msg = run_personal_ai_coach(current_user, request.form)
    if request.form.get("save_as_template") == "1" and ok:
        msg = "Đã cập nhật lộ trình cá nhân & lưu vào thư viện lịch mẫu tham khảo cho học viên!"
    flash(msg, "success" if ok else "error")
    return redirect(url_for("coach.ai_coach"))


@bp.post("/ai-coach/photo")
@coach_required
def ai_coach_photo():
    meal = request.form.get("meal", "bua_trua")
    url = save_image(request.files.get("image"))
    if meal not in MEAL_LABELS or not url:
        flash("Vui lòng chọn ảnh bữa ăn hợp lệ.", "error")
        return redirect(url_for("coach.ai_coach"))
    log = MealLog.query.filter_by(user_id=current_user.id, day=date.today(), meal_key=meal).first()
    if not log:
        log = MealLog(user_id=current_user.id, day=date.today(), meal_key=meal)
        db.session.add(log)
    log.photo_url = url
    if request.form.get("share"):
        db.session.add(Post(user_id=current_user.id, kind="tip", image_url=url,
                            body=f"Thực đơn giữ dáng của Coach ({MEAL_LABELS[meal]}) 🥗"))
    db.session.commit()
    flash("Đã lưu ảnh bữa ăn vào nhật ký AI Coach!", "success")
    return redirect(url_for("coach.ai_coach"))


@bp.post("/remind/<int:uid>")
@coach_required
def remind_student(uid):
    m = _student_or_404(uid)
    msg = (request.form.get("message") or f"Coach {current_user.first_name} nhắn: Hẹn gặp bạn ở buổi tập hôm nay nhé! 💪").strip()[:240]
    notify(m.id, msg, "/app/schedule", "notifications_active")
    db.session.commit()
    flash(f"Đã gửi lời nhắc lịch tới {m.full_name}.", "success")
    return redirect(request.referrer or url_for("coach.dashboard"))


@bp.post("/post")
@coach_required
def coach_post():
    body = (request.form.get("body") or "").strip()[:1500]
    kind = request.form.get("kind", "praise")
    if kind not in ("general", "tip", "praise"):
        kind = "praise"
    img = save_image(request.files.get("image"))
    if not body and not img:
        flash("Hãy nhập nội dung chia sẻ hoặc chọn ảnh đính kèm.", "warning")
    else:
        db.session.add(Post(user_id=current_user.id, kind=kind, body=body, image_url=img))
        db.session.commit()
        flash("Đã đăng bài lên Nhịp Sống Cộng Đồng!", "success")
    if request.form.get("back") == "dashboard":
        return redirect(url_for("coach.dashboard"))
    return redirect(url_for("coach.community"))


@bp.route("/progress")
@coach_required
def progress():
    students = students_of(current_user)
    ranked = ranked_members(students)
    for r in ranked:
        r["health_shared"] = r["user"].coach_share_consent
        r["body"] = body_summary(r["user"].id)
        r["status"] = sub_status(r["user"])
    sel_uid = request.args.get("uid", type=int)
    tab = request.args.get("tab", "metrics")
    sel_student = None
    if sel_uid:
        sel_student = _student_or_404(sel_uid)
    elif ranked:
        sel_student = ranked[0]["user"]

    saved_templates = (TrainingSession.query.filter_by(user_id=current_user.id, is_template=True)
                       .order_by(TrainingSession.id.desc()).limit(6).all())
    detail = None
    if sel_student:
        today = date.today()
        bk = Booking.query.filter_by(user_id=sel_student.id, day=today, status="booked").first()
        ts = today_training(sel_student.id)
        week_days = []
        if ts and ts.plan_data:
            try:
                week_days = json.loads(ts.plan_data).get("week_days") or []
            except (ValueError, TypeError):
                week_days = []
        if not week_days:
            fallback_plan, _ = build_7day_workout_plan(sel_student, allow_ai=False)
            week_days = fallback_plan["week_days"]
        show_photos = bool(sel_student.coach_share_consent and sel_student.photo_visibility != "only_me")
        photos = progress_photos_for(sel_student) if show_photos else {}
        if False and show_photos:
            for pkind in ("before", "after"):
                photos[pkind] = (ProgressPhoto.query.filter_by(user_id=sel_student.id, kind=pkind)
                                 .order_by(ProgressPhoto.id.desc()).first())
        menu_row = today_menu(sel_student.id) if sel_student.coach_share_consent else None
        recs = list(reversed(body_records(sel_student.id)))
        detail = {
            "shared": True,
            "sensitive_shared": bool(sel_student.coach_share_consent),
            "photos_shared": show_photos,
            "booking": bk,
            "ts": ts,
            "exercises": parse_training_exercises(ts),
            "week_days": week_days,
            "menu": menu_row,
            "menu_data": json.loads(menu_row.menu_data) if menu_row and menu_row.menu_data else None,
            "meals": {m.meal_key: m for m in MealLog.query.filter_by(user_id=sel_student.id, day=today).all()} if sel_student.coach_share_consent else {},
            "body": body_summary(sel_student.id),
            "recs": recs[:8],
            "photos": photos, "personal_gallery": personal_gallery_for(sel_student, current_user),
            "status": sub_status(sel_student),
            "rank": rank_info(sel_student),
        }
    return render_template("coach/progress.html", ranked=ranked, sel_student=sel_student,
                           detail=detail, tab=tab, saved_templates=saved_templates)


@bp.post("/student/<int:uid>/evaluate-body")
@coach_required
def student_evaluate_body(uid):
    """Coach đánh giá sự thay đổi chỉ số cơ thể của học viên đang phụ trách (không cần chờ hỏi quyền)."""
    m = _student_or_404(uid)
    rating = request.form.get("coach_rating", "good")
    if rating not in ("excellent", "good", "adjust"):
        rating = "good"
    comment = (request.form.get("coach_comment") or "").strip()[:400]
    if not comment:
        flash("Vui lòng nhập nhận xét đánh giá tiến độ cơ thể.", "warning")
        return redirect(url_for("coach.progress", uid=m.id, tab="metrics"))
    rec = BodyRecord.query.filter_by(user_id=m.id).order_by(BodyRecord.day.desc(), BodyRecord.id.desc()).first()
    if not rec:
        hp = m.health_profile
        rec = BodyRecord(
            user_id=m.id, day=date.today(),
            weight_kg=(hp.weight_kg if hp else None),
            height_cm=(hp.height_cm if hp else None),
            source="manual", note="Khởi tạo khi Coach đánh giá tiến độ",
        )
        db.session.add(rec)
    rec.coach_rating = rating
    rec.coach_comment = comment
    rec.evaluated_by_id = current_user.id
    rec.evaluated_at = datetime.now()
    rating_lbl = {"excellent": "Tiến bộ vượt bậc 🌟", "good": "Đúng lộ trình 👍", "adjust": "Cần điều chỉnh chỉ số ⚠️"}[rating]
    notify(m.id, f"Coach {current_user.first_name} vừa đánh giá chỉ số cơ thể của bạn ({rating_lbl})", "/app/nutrition", "monitoring")
    db.session.commit()
    flash(f"Đã lưu đánh giá tiến độ cơ thể cho {m.full_name}!", "success")
    return redirect(url_for("coach.progress", uid=m.id, tab="metrics"))


@bp.post("/student/<int:uid>/apply-plan")
@coach_required
def student_apply_plan(uid):
    m = _student_or_404(uid)
    f = request.form
    tpl_id = int_or(f.get("template_id"))
    focus_area = f.get("focus_area") or None
    duration = int_or(f.get("duration_minutes"), 45) or 45
    note = (f.get("coach_feedback") or "").strip()[:500]
    if tpl_id:
        tpl = TrainingSession.query.filter_by(id=tpl_id, user_id=current_user.id, is_template=True).first()
        plan = json.loads(tpl.plan_data) if tpl and tpl.plan_data else None
    else:
        plan = None
    if not plan:
        plan, _ = build_7day_workout_plan(m, focus_area=focus_area, duration_minutes=duration, notes=note, allow_ai=bool(m.ai_consent))
    prev_ts = today_training(m.id)
    next_ver = (prev_ts.version + 1) if prev_ts else 1
    ts = TrainingSession(
        user_id=m.id, day=date.today(),
        session_type=plan.get("session_type", "strength"),
        focus_area=focus_area or plan.get("focus_area", "lower_body"),
        duration_minutes=duration,
        location="gym",
        notes=note or None,
        plan_data=json.dumps(plan, ensure_ascii=False),
        source="offline",
        version=next_ver,
        coach_feedback=note or f"Coach {current_user.first_name} đã duyệt & cập nhật lịch tập 7 ngày cho bạn.",
        reviewed_by_id=current_user.id,
        reviewed_at=datetime.now(),
    )
    db.session.add(ts)
    notify(m.id, f"Coach {current_user.first_name} vừa duyệt & cập nhật lịch tập 7 ngày cho bạn!", "/app/ai-suggest", "fitness_center")
    db.session.commit()
    flash(f"Đã duyệt và cập nhật lịch tập 7 ngày cho {m.full_name}.", "success")
    return redirect(url_for("coach.progress", uid=m.id, tab="workout"))


@bp.post("/student/<int:uid>/feedback")
@coach_required
def student_feedback(uid):
    m = _student_or_404(uid)
    note = (request.form.get("feedback") or "").strip()[:500]
    if not note:
        flash("Vui lòng nhập nội dung góp ý hoặc chọn gợi ý nhanh.", "warning")
        return redirect(url_for("coach.progress", uid=m.id))
    ts = today_training(m.id)
    if not ts:
        ts = TrainingSession(user_id=m.id, day=date.today(), session_type="strength", duration_minutes=45, source="offline", version=1)
        db.session.add(ts)
    ts.coach_feedback = note
    ts.reviewed_by_id = current_user.id
    ts.reviewed_at = datetime.now()
    db.session.add(Message(sender_id=current_user.id, recipient_id=m.id, channel="private",
                           body=f"📋 Góp ý 1:1 từ Coach {current_user.first_name}: {note}"))
    notify(m.id, f"Coach {current_user.first_name} vừa gửi góp ý điều chỉnh 1:1 cho bạn", "/app/ai-suggest", "edit_note")
    db.session.commit()
    flash(f"Đã gửi góp ý 1:1 cho {m.full_name}.", "success")
    return redirect(url_for("coach.progress", uid=m.id))


@bp.route("/students/<int:uid>/card")
@coach_required
def student_card(uid):
    m = _student_or_404(uid)
    return render_template("partials/member_card.html", m=m, **member_card_ctx(m, viewer="coach"))


# ---------------------------------------------------------- Ca tập & Quét QR
@bp.route("/checkin")
@coach_required
def checkin():
    shifts = _my_shifts()
    sel = next((s for s in shifts if s.id == request.args.get("shift", type=int)), None) or \
        next((s for s in shifts if shift_state(s) == "live"), None) or (shifts[0] if shifts else None)
    done, alerts, stats = [], [], {"in": 0, "expected": 0}
    if sel:
        ck = checked_in_ids(sel.id)
        done = sorted(ck.values(), key=lambda c: c.at, reverse=True)
        mine = students_of(current_user)
        alerts = expiring_members(mine)
        stats = {"in": len(done), "expected": sel.capacity, "mine_in": sum(1 for m in mine if m.id in ck)}
    return render_template("coach/checkin.html", shifts=shifts, sel=sel, done=done, alerts=alerts, stats=stats,
                           states={s.id: shift_state(s) for s in shifts})


def _shift_url(shift):
    return url_for("member.shift_checkin", token=shift_token(shift), _external=True)


@bp.get("/checkin/qr/<int:sid>")
@coach_required
@shift_access("sid", as_kwarg="s")
def shift_qr(sid, s):
    url = _shift_url(s)
    return jsonify(ok=True, svg=qr_svg(url, scale=8), url=url, ttl=150)


@bp.get("/checkin/status/<int:sid>")
@coach_required
@shift_access("sid", as_kwarg="s")
def shift_checkin_status(sid, s):
    ck = checked_in_ids(s.id)
    done = sorted(ck.values(), key=lambda c: c.at, reverse=True)
    mine_ids = {m.id for m in students_of(current_user)}
    items = [{
        "id": c.id,
        "user_id": c.user_id,
        "name": c.user.full_name,
        "code": c.user.member_code or f"HV-{c.user_id}",
        "initials": c.user.initials,
        "avatar_url": user_avatar_url(c.user) or "",
        "time": c.at.strftime("%H:%M:%S"),
        "method_label": "quét camera" if c.method == "scan" else "QR ca",
    } for c in done]
    return jsonify(ok=True, in_count=len(done), expected=s.capacity,
                   mine_in=sum(1 for uid in ck if uid in mine_ids), items=items)


@bp.post("/checkin/scan")
@coach_required
def scan():
    s = db.session.get(Shift, request.form.get("shift_id", type=int) or 0) or abort(404)
    if current_user not in s.coaches:
        abort(403)
    m = parse_member_token(request.form.get("code"))
    if not m or m.role != "member":
        return jsonify(ok=False, message="Mã không hợp lệ hoặc không tìm thấy hội viên."), 404
    ok, msg, ck = register_checkin(m, s.id, method="scan")
    st = sub_status(m)
    return jsonify(ok=ok, message=msg, name=m.full_name, code=m.member_code,
                   time=ck.at.strftime("%H:%M:%S") if ck else "", state=st["gym"]["state"],
                   days=st["gym"]["days"])


@bp.post("/checkin/unlock")
@coach_required
def kiosk_unlock():
    """Thoát Chế độ chỉ hiện QR: yêu cầu nhập lại mật khẩu của Coach."""
    return jsonify(ok=current_user.check_password(request.form.get("password", "")))


# ---------------------------------------------------------- Dinh dưỡng AI & Chat
@bp.route("/nutrition")
@coach_required
def nutrition():
    peer = db.session.get(User, request.args.get("peer", type=int) or 0)
    group = db.session.get(Shift, request.args.get("shift", type=int) or 0)
    if peer and not can_chat(current_user, peer):
        abort(403)
    side = None
    if peer and peer.role == "member":
        _student_or_404(peer.id)
        ensure_member_health_access(peer)
        if group and not can_group(current_user, group):
            abort(403)
        menu_row = today_menu(peer.id)
        side = {"menu": menu_row, "menu_data": json.loads(menu_row.menu_data) if menu_row else None,
                "meals": {m.meal_key: m for m in MealLog.query.filter_by(user_id=peer.id, day=date.today()).all()},
                "status": sub_status(peer), "rank": rank_info(peer),
                "body": body_summary(peer.id, known_source_only=True)}
    return render_template("coach/nutrition.html", contacts=contacts_for(current_user), groups=groups_for(current_user),
                            peer=peer, group=group, side=side)


@bp.post("/nutrition/<int:menu_id>/review")
@coach_required
def nutrition_review(menu_id):
    action = (request.form.get("action") or "").strip().lower()
    menu, result = review_menu(menu_id, current_user, action)
    if result != "ok":
        abort(403 if result in ("forbidden", "consent_off") else 404)
    flash(f"Da {action} ke hoach dinh duong.", "success")
    peer_id = request.form.get("peer", type=int)
    if peer_id:
        return redirect(url_for("coach.nutrition", peer=peer_id))
    return redirect(url_for("coach.nutrition"))


@bp.post("/meal/<int:uid>/<meal_key>/score")
@coach_required
def meal_score(uid, meal_key):
    m = _student_or_404(uid)
    ensure_member_health_access(m)
    if meal_key not in ("bua_sang", "bua_trua", "bua_toi"):
        abort(404)
    score = int_or(request.form.get("score"), 0)
    if not 1 <= score <= 10:
        flash("Điểm mâm cơm từ 1 đến 10.", "error")
    else:
        log = MealLog.query.filter_by(user_id=m.id, day=date.today(), meal_key=meal_key).first()
        if not log:
            log = MealLog(user_id=m.id, day=date.today(), meal_key=meal_key)
            db.session.add(log)
        log.score, log.coach_note = score, request.form.get("note", "").strip()[:300]
        notify(m.id, f"Coach {current_user.first_name} chấm mâm cơm của bạn: {score}/10", "/app/nutrition", "restaurant")
        db.session.commit()
        flash(f"Đã chấm {score}/10 cho {m.full_name}.", "success")
    if request.form.get("back") == "progress":
        return redirect(url_for("coach.progress", uid=m.id))
    return redirect(url_for("coach.nutrition", peer=m.id))


# ---------------------------------------------------------- Tin nhắn 1:1 & Chuyển tiếp Quản lý (Escalate vận hành)
@bp.route("/messages")
@coach_required
def messages():
    all_contacts = contacts_for(current_user)
    groups = groups_for(current_user)
    channel_tab = request.args.get("channel", "all")
    if channel_tab == "students":
        contacts = [c for c in all_contacts if c["user"].role == "member"]
    elif channel_tab == "manager":
        contacts = [c for c in all_contacts if c["user"].role == "manager"]
    else:
        contacts = all_contacts
    peer_id = request.args.get("peer", type=int) or 0
    peer = db.session.get(User, peer_id) if peer_id else None
    group = db.session.get(Shift, request.args.get("shift", type=int) or 0)
    consent_missing = False
    if peer and peer.role == "member" and peer.coach_id == current_user.id and not peer.coach_share_consent:
        consent_missing = True
    elif peer and not can_chat(current_user, peer):
        abort(403)
    if group and not can_group(current_user, group):
        abort(403)
    if not peer and not group and not consent_missing and channel_tab != "shifts" and contacts and not is_mobile():
        peer = contacts[0]["user"]
    elif not peer and not group and channel_tab == "shifts" and groups and not is_mobile():
        group = groups[0]
    my_escalations = (Escalation.query.filter_by(coach_id=current_user.id)
                      .order_by(Escalation.id.desc()).limit(10).all())
    return render_template("coach/messages.html", contacts=contacts, all_contacts=all_contacts, groups=groups,
                           channel_tab=channel_tab,
                           peer=None if consent_missing else peer, blocked_peer=peer if consent_missing else None,
                           group=group, students=students_of(current_user),
                           esc_categories=ESCALATION_CATEGORIES, my_escalations=my_escalations)


@bp.post("/escalate")
@coach_required
def escalate_create():
    f = request.form
    m = _student_or_404(int_or(f.get("member_id"), 0))
    category = f.get("category", "support")
    if category not in ESCALATION_CATEGORIES:
        category = "support"
    summary = (f.get("summary") or "").strip()[:300]
    cat_label = ESCALATION_CATEGORIES[category]
    title = f"{cat_label} — {m.member_code or m.full_name}"
    reason = f"[{cat_label}] {summary}" if summary else f"Đề nghị hỗ trợ {cat_label.lower()} cho hội viên {m.member_code or m.full_name}."
    esc = Escalation(coach_id=current_user.id, member_id=m.id, category=category, title=title, reason=reason, status="open")
    db.session.add(esc)
    for mgr in User.query.filter_by(role="manager", active=True).all():
        notify(mgr.id, f"Chuyển tiếp từ Coach {current_user.first_name}: {title}", "/manager/communications", "forward_to_inbox")
    db.session.commit()
    flash(f"Đã chuyển tiếp yêu cầu «{cat_label}» lên Ban Quản Lý.", "success")
    return redirect(url_for("coach.messages", peer=m.id if m.coach_share_consent else None))



# ---------------------------------------------------------- Tap luyen AI & Coach (luong doc lap)
@bp.route("/training")
@coach_required
def training():
    """Xem ke hoach tap cua hoc vien (theo RBAC + consent)."""
    peer = db.session.get(User, request.args.get("peer", type=int) or 0)
    if peer and not can_chat(current_user, peer):
        abort(403)
    side = None
    if peer and peer.role == "member":
        _student_or_404(peer.id)
        from models import TrainingSession
        today = date.today()
        sessions = TrainingSession.query.filter_by(user_id=peer.id, day=today).order_by(TrainingSession.id.desc()).all()
        side = {"sessions": sessions, "status": sub_status(peer), "rank": rank_info(peer)}
    return render_template("coach/training.html", contacts=contacts_for(current_user), groups=groups_for(current_user),
                           peer=peer, group=None, side=side)


@bp.post("/training/<int:uid>/generate")
@coach_required
def training_generate_for_student(uid):
    """Coach tao ke hoach tap cho hoc vien (theo RBAC + consent)."""
    m = _student_or_404(uid)
    ensure_member_health_access(m)
    f = request.form
    session_type = f.get("session_type", "strength")
    focus_area = f.get("focus_area", "") or None
    duration_minutes = int_or(f.get("duration_minutes"), 45) or 45
    equipment = f.get("equipment", "") or None
    location = f.get("location", "") or None
    notes = f.get("notes", "") or None
    allow_ai = bool(m.ai_consent)

    try:
        plan, meta = generate_training_plan(
            user_id=m.id,
            session_type=session_type,
            focus_area=focus_area,
            duration_minutes=duration_minutes,
            equipment=equipment,
            location=location,
            notes=notes,
            allow_ai=allow_ai,
        )
    except Exception as exc:
        current_app.logger.exception("Loi tao ke hoach tap cho hoc vien")
        flash("Khong tao duoc ke hoach tap luc nay.", "error")
        return redirect(url_for("coach.training", peer=m.id))

    prev_ts = TrainingSession.query.filter_by(user_id=m.id, day=date.today()).order_by(TrainingSession.id.desc()).first()
    next_ver = (prev_ts.version + 1) if prev_ts else 1
    ts = TrainingSession(
        user_id=m.id,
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
    flash(f"Da tao ke hoach tap cho {m.full_name}.", "success")
    if f.get("back") == "progress":
        return redirect(url_for("coach.progress", uid=m.id))
    return redirect(url_for("coach.training", peer=m.id))


# ---------------------------------------------------------- Phan hang & Gifting

# ---------------------------------------------------------- Phân hạng & Gifting
@bp.route("/rewards")
@coach_required
def rewards():
    ranked = ranked_members(students_of(current_user))
    for r in ranked:
        r["suggest"] = r["name"] in ("Diamond", "Gold") or (r["user"].streak or 0) >= 10
        r["status"] = sub_status(r["user"])
    sent = (Voucher.query.filter_by(granted_by_id=current_user.id).order_by(Voucher.id.desc()).limit(10).all())
    return render_template("coach/rewards.html", ranked=ranked, sent=sent, personal_gallery=personal_gallery_for(current_user, current_user))


@bp.post("/rewards/gift")
@coach_required
def gift():
    f = request.form
    m = _student_or_404(int_or(f.get("member_id"), 0))
    percent = int_or(f.get("percent"), 0)
    if not 1 <= percent <= 20:
        flash("Coach có thể tặng voucher từ 1% đến 20%.", "error")
    else:
        grant_voucher(m, current_user, f.get("title", "").strip() or "Thưởng chuyên cần", percent,
                      f.get("message", ""), int_or(f.get("days"), 30))
        db.session.commit()
        flash(f"Đã gửi voucher -{percent}% cho {m.full_name}.", "success")
    return redirect(url_for("coach.rewards"))


@bp.post("/profile")
@coach_required
def profile_update():
    f = request.form
    if f.get("full_name", "").strip():
        current_user.full_name = f.get("full_name").strip()[:120]
    current_user.title = (f.get("title") or current_user.title or "").strip()[:120]
    current_user.specialty = (f.get("specialty") or current_user.specialty or "").strip()[:160]
    current_user.phone = (f.get("phone") or current_user.phone or "").strip()[:30]
    current_user.hometown = (f.get("hometown") or "").strip()[:160] or None
    if "birth_date" in f:
        raw_bd = (f.get("birth_date") or "").strip()
        try:
            current_user.birth_date = date.fromisoformat(raw_bd) if raw_bd else None
        except ValueError:
            pass
    current_user.bio = (f.get("bio") or "").strip()[:500]
    img = save_image(request.files.get("avatar"))
    if img:
        current_user.avatar_url = img
    cov = save_image(request.files.get("cover"))
    if cov:
        current_user.cover_url = cov
    db.session.commit()
    flash("Đã cập nhật hồ sơ cá nhân Coach.", "success")
    return redirect(url_for("coach.rewards"))


@bp.post("/password")
@coach_required
def password_change():
    old_pw = request.form.get("old_password", "")
    new_pw = request.form.get("new_password", "")
    if not current_user.check_password(old_pw):
        flash("Mật khẩu hiện tại chưa chính xác.", "error")
    elif len(new_pw) < 6:
        flash("Mật khẩu mới cần tối thiểu 6 ký tự.", "error")
    else:
        current_user.set_password(new_pw)
        db.session.commit()
        flash("Đã đổi mật khẩu thành công!", "success")
    return redirect(url_for("coach.rewards"))
