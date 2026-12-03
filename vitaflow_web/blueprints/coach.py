"""Cổng Coach (Huấn luyện viên) - tông Coral Orange. Chỉ thấy học viên được phân công."""
import json
from datetime import date, datetime

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, request, url_for
from flask_login import current_user

from blueprints.manager import member_card_ctx
from extensions import db
from models import Booking, Checkin, Escalation, MealLog, Message, Post, PostLike, Shift, TrainingSession, User, Voucher
from services import (ESCALATION_CATEGORIES, body_summary, can_chat, can_group, checked_in_ids, community_posts,
                      contacts_for, current_shift, expiring_members, generate_training_plan, grant_voucher,
                      groups_for, notify, parse_member_token, parse_training_exercises, qr_svg, rank_info,
                      ranked_members, register_checkin, shift_state, shift_token, students_of, sub_status,
                      today_menu, today_training, unread_count)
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
    feed_posts = community_posts(current_user, filter_kind="students", limit=20)
    liked = {l.post_id for l in PostLike.query.filter_by(user_id=current_user.id).all()}
    return render_template("coach/dashboard.html", rows=rows, remind_list=remind_list[:6],
                           focus=focus, focus_state=shift_state(focus) if focus else None,
                           shifts=shifts, kpi=kpi, states={s.id: shift_state(s) for s in shifts},
                           feed_posts=feed_posts, liked=liked)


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
    img = save_image(request.files.get("image"))
    if not body and not img:
        flash("Hãy nhập lời khích lệ hoặc chọn ảnh đăng lên Nhịp Sống.", "warning")
    else:
        db.session.add(Post(user_id=current_user.id, kind="praise", body=body, image_url=img))
        db.session.commit()
        flash("Đã đăng bài khích lệ học viên!", "success")
    return redirect(url_for("coach.dashboard"))


@bp.route("/progress")
@coach_required
def progress():
    students = students_of(current_user)
    ranked = ranked_members(students)
    for r in ranked:
        r["health_shared"] = r["user"].coach_share_consent
        r["body"] = body_summary(r["user"].id, known_source_only=True) if r["health_shared"] else None
        r["status"] = sub_status(r["user"])
    sel_uid = request.args.get("uid", type=int)
    sel_student = None
    if sel_uid:
        sel_student = _student_or_404(sel_uid)
    elif ranked:
        sel_student = ranked[0]["user"]

    detail = None
    if sel_student:
        today = date.today()
        bk = Booking.query.filter_by(user_id=sel_student.id, day=today, status="booked").first()
        if sel_student.coach_share_consent:
            ts = today_training(sel_student.id)
            menu_row = today_menu(sel_student.id)
            detail = {
                "shared": True,
                "booking": bk,
                "ts": ts,
                "exercises": parse_training_exercises(ts),
                "menu": menu_row,
                "menu_data": json.loads(menu_row.menu_data) if menu_row and menu_row.menu_data else None,
                "meals": {m.meal_key: m for m in MealLog.query.filter_by(user_id=sel_student.id, day=today).all()},
                "body": body_summary(sel_student.id, known_source_only=True),
                "status": sub_status(sel_student),
                "rank": rank_info(sel_student),
            }
        else:
            detail = {"shared": False, "booking": bk, "status": sub_status(sel_student), "rank": rank_info(sel_student)}
    return render_template("coach/progress.html", ranked=ranked, sel_student=sel_student, detail=detail)


@bp.post("/student/<int:uid>/feedback")
@coach_required
def student_feedback(uid):
    m = _student_or_404(uid)
    ensure_member_health_access(m)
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
    contacts = contacts_for(current_user)
    groups = groups_for(current_user)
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
    if not peer and not group and not consent_missing and contacts and not is_mobile():
        peer = contacts[0]["user"]
    my_escalations = (Escalation.query.filter_by(coach_id=current_user.id)
                      .order_by(Escalation.id.desc()).limit(10).all())
    return render_template("coach/messages.html", contacts=contacts, groups=groups,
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
    return render_template("coach/rewards.html", ranked=ranked, sent=sent)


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
    current_user.title = (f.get("title") or current_user.title or "").strip()[:120]
    current_user.specialty = (f.get("specialty") or current_user.specialty or "").strip()[:160]
    current_user.phone = (f.get("phone") or current_user.phone or "").strip()[:30]
    current_user.bio = (f.get("bio") or "").strip()[:500]
    img = save_image(request.files.get("avatar"))
    if img:
        current_user.avatar_url = img
    db.session.commit()
    flash("Đã cập nhật hồ sơ cá nhân Coach.", "success")
    return redirect(url_for("coach.rewards"))
