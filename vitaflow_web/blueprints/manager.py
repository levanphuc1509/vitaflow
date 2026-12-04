"""Cổng Quản lý (Manager Portal) - tông Emerald & Champagne Gold."""
from datetime import date, datetime, time, timedelta

from flask_login import current_user
from flask import Blueprint, abort, current_app, flash, jsonify, redirect, request, session, url_for
from sqlalchemy import func

from extensions import db
from models import (CoachShiftRequest, ConsultationLead, Escalation, MealLog, Plan, PostLike, ReceptionRequest, Report, Post, PostComment,
                    Booking, Branch, Checkin, FreezeRequest, Message, Order, Shift, ShiftOverride, User, Voucher)
from services import (ESCALATION_CATEGORIES, MEAL_LABELS, RECEPTION_LABELS, RANK_ORDER, ai_coach_context, body_summary,
                      can_chat, can_group, checked_in_ids, community_posts, contacts_for, current_shift, delete_user,
                      effective_shift_capacity, expiring_members, extend_subscription, grant_voucher, groups_for,
                      next_coach_code, next_member_code, notify, rank_info, ranked_members, run_personal_ai_coach,
                      shift_extra_slots, shift_state, students_of, sub_status, transfer_code)
from utils import render_template, float_or, int_or, manager_required, save_image
from security import student_access, shift_access, owned_record

bp = Blueprint("manager", __name__, url_prefix="/manager")


def _branch_id():
    """Bộ lọc cơ sở lưu trong session (0 = tất cả)."""
    if "branch" in request.args:
        session["branch"] = request.args.get("branch", type=int) or 0
    return session.get("branch") or None


def _members(branch_id=None, q=""):
    qs = User.query.filter_by(role="member", active=True)
    if branch_id:
        qs = qs.filter_by(branch_id=branch_id)
    if q:
        like = f"%{q}%"
        qs = qs.filter(User.full_name.ilike(like) | User.member_code.ilike(like) | User.email.ilike(like))
    return qs.order_by(User.full_name).all()


# ------------------------------------------------------------ Tổng quan
@bp.route("/")
@manager_required
def dashboard():
    bid = _branch_id()
    branch = db.session.get(Branch, bid) if bid else Branch.query.first()
    shift = current_shift(bid)
    today = date.today()
    members = _members(bid)
    present = []
    if shift:
        ids = checked_in_ids(shift.id)
        present = [m for m in members if m.id in ids]
    coaches_q = User.query.filter_by(role="coach", active=True)
    if bid:
        coaches_q = coaches_q.filter_by(branch_id=bid)
    coaches = coaches_q.order_by(User.full_name).all()
    on_duty = list(shift.coaches) if shift else []
    shifts = Shift.query.filter_by(branch_id=bid).order_by(Shift.start).all() if bid else \
        Shift.query.filter_by(branch_id=branch.id).order_by(Shift.start).all()
    shift_rows = [{"shift": s, "state": shift_state(s), "count": len(checked_in_ids(s.id)),
                   "capacity": effective_shift_capacity(s)} for s in shifts]
    pending_reqs = ReceptionRequest.query.filter_by(status="pending").order_by(ReceptionRequest.id.desc()).limit(6).all()
    new_leads = ConsultationLead.query.filter_by(status="new").order_by(ConsultationLead.id.desc()).limit(6).all()
    month_start = datetime(today.year, today.month, 1)
    rev_q = db.session.query(func.coalesce(func.sum(Order.amount), 0)).filter(Order.status == "confirmed")
    if bid:
        rev_q = rev_q.filter(Order.branch_id == bid)
    revenue_total = int(rev_q.scalar() or 0)
    revenue_month = int(rev_q.filter(Order.confirmed_at >= month_start).scalar() or 0)
    total_cap = sum(r["capacity"] for r in shift_rows) or 1
    total_booked = sum(Booking.query.filter_by(shift_id=r["shift"].id, day=today, status="booked").count() for r in shift_rows)
    occupancy_pct = min(100, round(max(total_booked, sum(r["count"] for r in shift_rows)) * 100 / total_cap)) if shift_rows else 0
    kpi = {
        "members": len(members), "coaches": len(coaches),
        "expiring": len(expiring_members(members)),
        "orders": Order.query.filter(Order.status.in_(["claimed", "pending"])).count(),
        "reports": Report.query.filter_by(status="open").count(),
        "checkins_today": Checkin.query.filter_by(day=today).count(),
        "escalations": Escalation.query.filter(Escalation.status.in_(["open", "in_progress"])).count(),
        "revenue_month": revenue_month,
        "revenue_total": revenue_total,
        "occupancy_pct": occupancy_pct,
        "shift_requests": CoachShiftRequest.query.filter_by(status="pending").count(),
    }
    return render_template("manager/dashboard.html", branch=branch, shift=shift, present=present, coaches=coaches,
                           on_duty=on_duty, shift_rows=shift_rows, kpi=kpi, sel_branch=bid,
                           pending_reqs=pending_reqs, new_leads=new_leads, reception_labels=RECEPTION_LABELS)


@bp.post("/reception/<int:rid>/done")
@manager_required
def reception_done(rid):
    req = db.session.get(ReceptionRequest, rid) or abort(404)
    req.status = "done"
    notify(req.user_id, f"Lễ tân đã hoàn tất hỗ trợ: {RECEPTION_LABELS.get(req.kind, 'Yêu cầu của bạn')}", "/app/qr", "check_circle")
    db.session.commit()
    flash("Đã đánh dấu hoàn tất yêu cầu lễ tân.", "success")
    return redirect(request.referrer or url_for("manager.dashboard"))


# ------------------------------------------------------------ Nhịp sống, Thông báo & Quảng bá
_CTA_OPTIONS = {
    "membership": ("Xem gói ưu đãi", "/app/membership"),
    "schedule": ("Đặt lịch tham gia", "/app/schedule"),
    "rewards": ("Nhận quà & Ưu đãi", "/app/rewards"),
}


@bp.route("/community")
@manager_required
def community():
    f_kind = request.args.get("kind", "all")
    tab = request.args.get("tab", "feed")
    posts = community_posts(current_user, filter_kind=f_kind, limit=30)
    liked = {l.post_id for l in PostLike.query.filter_by(user_id=current_user.id).all()}
    events = Post.query.filter(Post.kind.in_(["event", "promo", "notice"])).order_by(Post.pinned.desc(), Post.id.desc()).limit(6).all()
    open_reports = Report.query.filter_by(status="open").count()
    report_rows = []
    for r in Report.query.filter_by(status="open").order_by(Report.id.desc()).limit(30):
        p = db.session.get(Post, r.post_id) if r.post_id else None
        # Bảo vệ quyền riêng tư: Quản lý không đọc nội dung bài bữa ăn hoặc lý do nhạy cảm
        safe_excerpt = (p.body[:120] if p and p.kind != "meal" and p.body else "Nội dung cộng đồng cần kiểm duyệt")
        report_rows.append({
            "r": r,
            "target": db.session.get(User, r.target_user_id) if r.target_user_id else None,
            "reporter": db.session.get(User, r.reporter_id),
            "safe_excerpt": safe_excerpt,
        })
    return render_template("manager/community.html", posts=posts, liked=liked, f_kind=f_kind, tab=tab,
                           events=events, open_reports=open_reports, report_rows=report_rows,
                           cta_options=_CTA_OPTIONS, sel_branch=_branch_id())


@bp.post("/community/post")
@manager_required
def community_post():
    f = request.form
    kind = f.get("kind", "notice")
    if kind not in ("notice", "promo", "event", "general"):
        kind = "notice"
    body = (f.get("body") or "").strip()[:1500]
    event_title = (f.get("event_title") or "").strip()[:160] or None
    event_date = (f.get("event_date") or "").strip()[:80] or None
    pinned = bool(kind != "general" and f.get("pinned") in ("1", "on", "true"))
    cta_type = f.get("cta_type", "")
    cta_label, cta_url = _CTA_OPTIONS.get(cta_type, (None, None)) if kind != "general" else (None, None)
    img = save_image(request.files.get("image"))
    if not body and not event_title and not img:
        flash("Vui lòng nhập nội dung bài đăng, tiêu đề chiến dịch hoặc chọn ảnh.", "warning")
    else:
        db.session.add(Post(
            user_id=current_user.id, kind=kind, body=body or event_title,
            event_title=event_title if kind != "general" else None,
            event_date=event_date if kind != "general" else None,
            image_url=img, pinned=pinned, cta_label=cta_label, cta_url=cta_url,
        ))
        db.session.commit()
        flash("Đã đăng lên bảng tin Nhịp Sống Cộng Đồng!", "success")
    return redirect(url_for("manager.community"))


@bp.post("/community/post/<int:pid>/pin")
@manager_required
def community_pin(pid):
    p = db.session.get(Post, pid) or abort(404)
    if p.kind == "meal":
        abort(403)
    p.pinned = not bool(p.pinned)
    db.session.commit()
    flash("Đã ghim thông báo lên đầu bảng tin." if p.pinned else "Đã bỏ ghim bài viết.", "success")
    return redirect(url_for("manager.community"))


# ------------------------------------------------------------ AI Coach Cá Nhân (Quản lý)
@bp.route("/ai-coach")
@manager_required
def ai_coach():
    ctx = ai_coach_context(current_user)
    return render_template("manager/ai_coach.html", role_mode="manager", sel_branch=_branch_id(), **ctx)


@bp.post("/ai-coach/analyze")
@manager_required
def ai_coach_analyze():
    ok, msg = run_personal_ai_coach(current_user, request.form)
    flash(msg, "success" if ok else "error")
    return redirect(url_for("manager.ai_coach"))


@bp.post("/ai-coach/photo")
@manager_required
def ai_coach_photo():
    meal = request.form.get("meal", "bua_trua")
    url = save_image(request.files.get("image"))
    if meal not in MEAL_LABELS or not url:
        flash("Vui lòng chọn ảnh bữa ăn hợp lệ.", "error")
        return redirect(url_for("manager.ai_coach"))
    log = MealLog.query.filter_by(user_id=current_user.id, day=date.today(), meal_key=meal).first()
    if not log:
        log = MealLog(user_id=current_user.id, day=date.today(), meal_key=meal)
        db.session.add(log)
    log.photo_url = url
    db.session.commit()
    flash("Đã lưu ảnh bữa ăn cá nhân của bạn!", "success")
    return redirect(url_for("manager.ai_coach"))


# ------------------------------------------------------------ Nhân sự, Coach & Thành viên
@bp.route("/staff")
@manager_required
def staff():
    bid, q = _branch_id(), request.args.get("q", "").strip()
    tab = request.args.get("tab", "coaches")
    cq = User.query.filter_by(role="coach")
    if bid:
        cq = cq.filter_by(branch_id=bid)
    if q and tab == "coaches":
        cq = cq.filter(User.full_name.ilike(f"%{q}%") | User.email.ilike(f"%{q}%"))
    coaches = cq.order_by(User.full_name).all()
    all_members = User.query.filter_by(role="member", active=True).order_by(User.full_name).all()
    mq = User.query.filter_by(role="member")
    if bid:
        mq = mq.filter_by(branch_id=bid)
    if q and tab == "members":
        like = f"%{q}%"
        mq = mq.filter(User.full_name.ilike(like) | User.member_code.ilike(like) | User.email.ilike(like))
    filtered_members = mq.order_by(User.active.desc(), User.full_name).all()
    member_rows = [{"user": m, "rank": rank_info(m), "status": sub_status(m), "body": body_summary(m.id)} for m in filtered_members]
    plans = Plan.query.filter_by(active=True).order_by(Plan.price).all()
    return render_template("manager/staff.html", coaches=coaches, all_members=all_members,
                           member_rows=member_rows, plans=plans, tab=tab, q=q, sel_branch=bid)


@bp.post("/members/create")
@manager_required
def member_create_at_counter():
    f = request.form
    email = (f.get("email") or "").strip().lower()
    full_name = (f.get("full_name") or "").strip()
    pw = f.get("password") or ""
    role = f.get("role", "member")
    if role not in ("member", "coach"):
        role = "member"
    if not full_name or "@" not in email or len(pw) < 6:
        flash("Cần nhập họ tên, email hợp lệ và mật khẩu từ 6 ký tự.", "error")
        return redirect(url_for("manager.staff", tab="members" if role == "member" else "coaches"))
    if User.query.filter_by(email=email).first():
        flash("Email này đã tồn tại trong hệ thống.", "error")
        return redirect(url_for("manager.staff", tab="members"))
    branch_id = int_or(f.get("branch_id")) or _branch_id() or (Branch.query.first().id if Branch.query.first() else None)
    u = User(full_name=full_name, email=email, phone=(f.get("phone") or "").strip()[:30],
             hometown=(f.get("hometown") or "").strip()[:160] or None,
             role=role, branch_id=branch_id, active=True)
    if f.get("birth_date"):
        try:
            u.birth_date = date.fromisoformat(f.get("birth_date"))
        except ValueError:
            pass
    u.set_password(pw)
    if role == "coach":
        u.coach_code = next_coach_code()
        u.title = (f.get("title") or "Huấn luyện viên").strip()[:120]
        u.specialty = (f.get("specialty") or "Pilates & S-Line").strip()[:160]
        db.session.add(u)
        db.session.commit()
        flash(f"Đã tạo tài khoản Coach {u.full_name} ({u.coach_code}) tại quầy.", "success")
        return redirect(url_for("manager.staff", tab="coaches"))

    u.member_code = next_member_code()
    coach_id = int_or(f.get("coach_id")) or None
    if coach_id:
        c = db.session.get(User, coach_id)
        if c and c.role == "coach" and c.active:
            u.coach_id = c.id
    db.session.add(u)
    db.session.flush()
    plan = db.session.get(Plan, int_or(f.get("plan_id"), 0))
    if plan:
        extend_subscription(u, plan)
        db.session.add(Order(user_id=u.id, plan_id=plan.id, branch_id=branch_id, coach_id=u.coach_id,
                             amount=plan.price, transfer_code=transfer_code(u, plan),
                             status="confirmed", confirmed_at=datetime.now()))
    db.session.commit()
    flash(f"Đã tạo hội viên {u.full_name} ({u.member_code}) tại quầy!", "success")
    return redirect(url_for("manager.staff", tab="members"))


@bp.post("/members/<int:uid>/toggle")
@manager_required
def member_toggle(uid):
    m = db.session.get(User, uid) or abort(404)
    if m.role != "member":
        abort(403)
    m.active = not m.active
    db.session.commit()
    flash(f"Tài khoản hội viên {m.full_name} đã được {'mở khoá' if m.active else 'tạm khoá'}.", "success")
    return redirect(url_for("manager.staff", tab="members"))


@bp.post("/members/<int:uid>/update")
@manager_required
def member_update_assignment(uid):
    m = db.session.get(User, uid) or abort(404)
    if m.role != "member":
        abort(403)
    f = request.form
    if f.get("branch_id"):
        b = db.session.get(Branch, int_or(f.get("branch_id"), 0))
        if b:
            m.branch_id = b.id
    cid = int_or(f.get("coach_id"), 0)
    if cid == 0:
        m.coach_id = None
    else:
        c = db.session.get(User, cid)
        if c and c.role == "coach" and c.active:
            m.coach_id = c.id
            notify(m.id, f"Quản lý đã phân công Coach {c.full_name} đồng hành cùng bạn.", "/app/messages", "groups")
    db.session.commit()
    flash(f"Đã cập nhật Coach / Cơ sở cho {m.full_name}.", "success")
    return redirect(url_for("manager.staff", tab="members"))


def _fill_coach(u, f, creating=False):
    u.full_name = f.get("full_name", "").strip()
    u.phone = f.get("phone", "").strip()
    u.title = f.get("title", "").strip()
    u.specialty = f.get("specialty", "").strip()
    u.branch_id = int_or(f.get("branch_id"))
    if creating and not u.coach_code:
        u.coach_code = next_coach_code()
    if f.get("password"):
        u.set_password(f["password"])


@bp.post("/staff/add")
@manager_required
def staff_add():
    f = request.form
    email = f.get("email", "").strip().lower()
    if not f.get("full_name", "").strip() or "@" not in email or len(f.get("password", "")) < 6:
        flash("Cần họ tên, email hợp lệ và mật khẩu từ 6 ký tự.", "error")
    elif User.query.filter_by(email=email).first():
        flash("Email đã tồn tại trong hệ thống.", "error")
    else:
        u = User(email=email, role="coach", full_name="")
        _fill_coach(u, f, True)
        db.session.add(u)
        db.session.commit()
        flash(f"Đã thêm Coach {u.full_name}.", "success")
    return redirect(url_for("manager.staff"))


@bp.post("/staff/<int:uid>/edit")
@manager_required
def staff_edit(uid):
    u = db.session.get(User, uid) or abort(404)
    if u.role != "coach":
        abort(403)
    email = request.form.get("email", "").strip().lower()
    if email and email != u.email:
        if User.query.filter(User.email == email, User.id != u.id).first():
            flash("Email đã tồn tại.", "error")
            return redirect(url_for("manager.staff"))
        u.email = email
    _fill_coach(u, request.form)
    db.session.commit()
    flash("Đã cập nhật thông tin Coach.", "success")
    return redirect(url_for("manager.staff"))


@bp.post("/staff/<int:uid>/toggle")
@manager_required
def staff_toggle(uid):
    u = db.session.get(User, uid) or abort(404)
    if u.role != "coach":
        abort(403)
    u.active = not u.active
    db.session.commit()
    flash(f"Coach {u.full_name} đã được {'bật' if u.active else 'tắt'}.", "success")
    return redirect(url_for("manager.staff"))


@bp.post("/staff/<int:uid>/delete")
@manager_required
def staff_delete(uid):
    u = db.session.get(User, uid) or abort(404)
    if u.role != "coach":
        abort(403)
    name = u.full_name
    delete_user(u)
    flash(f"Đã xoá Coach {name}. Học viên của Coach này đang chờ được gán lại.", "success")
    return redirect(url_for("manager.staff"))


@bp.post("/staff/<int:uid>/assign")
@manager_required
def staff_assign(uid):
    coach = db.session.get(User, uid) or abort(404)
    if coach.role != "coach":
        abort(403)
    chosen = {int(x) for x in request.form.getlist("member_ids") if x.isdigit()}
    for m in User.query.filter_by(role="member").all():
        if m.id in chosen:
            m.coach_id = coach.id
        elif m.coach_id == coach.id:
            m.coach_id = None
    db.session.commit()
    flash(f"Đã cập nhật danh sách học viên của Coach {coach.full_name}.", "success")
    return redirect(url_for("manager.staff"))


@bp.post("/staff/promote")
@manager_required
def staff_promote():
    f = request.form
    m = db.session.get(User, int_or(f.get("member_id"), 0))
    if not m or m.role != "member":
        flash("Vui lòng chọn một thành viên hợp lệ để bổ nhiệm lên Coach.", "error")
        return redirect(url_for("manager.staff"))
    m.role = "coach"
    m.coach_id = None
    m.coach_code = m.coach_code or next_coach_code()
    m.title = (f.get("title") or "Huấn luyện viên").strip()[:120]
    m.specialty = (f.get("specialty") or "Pilates & Độ Body").strip()[:160]
    notify(m.id, f"Chúc mừng! Bạn đã được bổ nhiệm làm Coach ({m.coach_code}).", "/coach/", "workspace_premium")
    db.session.commit()
    flash(f"Đã bổ nhiệm {m.full_name} thành Coach ({m.coach_code}).", "success")
    return redirect(url_for("manager.staff"))


@bp.post("/staff/<int:uid>/handover")
@manager_required
def staff_handover(uid):
    src = db.session.get(User, uid) or abort(404)
    dst = db.session.get(User, int_or(request.form.get("target_coach_id"), 0))
    if src.role != "coach" or not dst or dst.role != "coach" or dst.id == src.id or not dst.active:
        flash("Vui lòng chọn một Coach đang hoạt động để nhận bàn giao.", "error")
        return redirect(url_for("manager.staff"))
    students = User.query.filter_by(role="member", coach_id=src.id).all()
    for st in students:
        st.coach_id = dst.id
        notify(st.id, f"Coach {dst.full_name} sẽ đồng hành cùng bạn trong thời gian tới.", "/app/messages", "groups")
    db.session.commit()
    flash(f"Đã bàn giao {len(students)} học viên từ {src.full_name} sang {dst.full_name}.", "success")
    return redirect(url_for("manager.staff"))


# ------------------------------------------------------------ Tiến độ & Hồ sơ Body
@bp.route("/members")
@manager_required
def members():
    bid, q = _branch_id(), request.args.get("q", "").strip()
    rank_f, coach_f = request.args.get("rank", ""), request.args.get("coach", type=int)
    ms = _members(bid, q)
    if coach_f:
        ms = [m for m in ms if m.coach_id == coach_f]
    ranked = ranked_members(ms)
    if rank_f in RANK_ORDER:
        ranked = [r for r in ranked if r["name"] == rank_f]
    groups = {r: [x for x in ranked if x["name"] == r] for r in RANK_ORDER}
    coaches = User.query.filter_by(role="coach", active=True).all()
    return render_template("manager/members.html", groups=groups, coaches=coaches, q=q, rank_f=rank_f,
                           coach_f=coach_f, sel_branch=bid, total=len(ranked))


@bp.route("/members/<int:uid>/card")
@manager_required
@student_access("uid", as_kwarg="m")
def member_card(uid, m):
    return render_template("partials/manager_member_card.html", m=m, status=sub_status(m), summary=body_summary(m.id))


def member_card_ctx(m, viewer):
    from models import ProgressPhoto
    # Chỉ số cơ thể hiện tại & thông tin cơ bản luôn hiển thị cho Coach phụ trách & Quản lý;
    # chỉ Kho ảnh Before/After riêng tư mới phụ thuộc quyền chia sẻ nhạy cảm.
    s = body_summary(m.id)
    show_photos = viewer == "self" or (viewer == "coach" and m.coach_share_consent and m.photo_visibility != "only_me")
    photos = {}
    if show_photos:
        for kind in ("before", "after"):
            photos[kind] = (ProgressPhoto.query.filter_by(user_id=m.id, kind=kind)
                            .order_by(ProgressPhoto.id.desc()).first())
    return {"summary": s, "rank": rank_info(m), "status": sub_status(m), "photos": photos,
            "photos_hidden": not show_photos, "health_shared": True}


# ------------------------------------------------------------ Ca tập & Giám sát điểm danh
@bp.route("/shifts")
@manager_required
def shifts():
    bid = _branch_id() or Branch.query.first().id
    session["branch"] = bid
    shift_list = Shift.query.filter_by(branch_id=bid).order_by(Shift.start).all()
    sel = db.session.get(Shift, request.args.get("shift", type=int) or 0) or current_shift(bid) or \
        (shift_list[0] if shift_list else None)
    monitor = []
    if sel:
        ck = checked_in_ids(sel.id)
        booked = {b.user_id: b for b in Booking.query.filter_by(shift_id=sel.id, day=date.today()).all()}
        for c in sel.coaches:
            rows = []
            for st in students_of(c):
                rows.append({"user": st, "checkin": ck.get(st.id), "booking": booked.get(st.id), "status": sub_status(st)})
            monitor.append({"coach": c, "rows": rows, "present": sum(1 for r in rows if r["checkin"])})
    coaches = User.query.filter_by(role="coach", active=True).all()
    extra_map = {s.id: shift_extra_slots(s.id) for s in shift_list}
    cap_map = {s.id: effective_shift_capacity(s) for s in shift_list}
    booked_counts = {s.id: Booking.query.filter_by(shift_id=s.id, day=date.today(), status="booked").count() for s in shift_list}
    shift_requests = (CoachShiftRequest.query
                      .order_by(CoachShiftRequest.status.desc(), CoachShiftRequest.id.desc()).limit(20).all())
    return render_template("manager/shifts.html", shift_list=shift_list, sel=sel, monitor=monitor, coaches=coaches,
                           states={s.id: shift_state(s) for s in shift_list}, sel_branch=bid,
                           extra_map=extra_map, cap_map=cap_map, booked_counts=booked_counts,
                           shift_requests=shift_requests)


@bp.post("/shifts/requests/<int:rid>/<action>")
@manager_required
def shift_request_action(rid, action):
    req = db.session.get(CoachShiftRequest, rid) or abort(404)
    if action not in ("approve", "reject") or req.status != "pending":
        flash("Đơn này đã được xử lý trước đó.", "warning")
        return redirect(url_for("manager.shifts"))
    sub_id = int_or(request.form.get("substitute_coach_id")) or req.substitute_coach_id
    note = (request.form.get("manager_note") or "").strip()[:300]
    req.handled_by_id = current_user.id
    req.manager_note = note
    if action == "approve":
        req.status = "approved"
        if sub_id:
            sub_coach = db.session.get(User, sub_id)
            if sub_coach and sub_coach.role == "coach" and sub_coach.active:
                req.substitute_coach_id = sub_coach.id
                if sub_coach not in req.shift.coaches:
                    req.shift.coaches.append(sub_coach)
                notify(sub_coach.id, f"Quản lý phân công bạn dạy thay {req.shift.name} ngày {req.day:%d/%m}.", "/coach/", "event_available")
        notify(req.coach_id, f"Đơn {'xin nghỉ' if req.req_type == 'leave' else 'đổi ca'} {req.shift.name} ({req.day:%d/%m}) đã được duyệt.", "/coach/", "verified")
        flash(f"Đã duyệt đơn ca {req.shift.name} của Coach {req.coach.full_name}.", "success")
    else:
        req.status = "rejected"
        notify(req.coach_id, f"Đơn ca {req.shift.name} ({req.day:%d/%m}) chưa được duyệt. {note}", "/coach/", "error")
        flash("Đã từ chối đơn xin nghỉ/đổi ca.", "success")
    db.session.commit()
    return redirect(url_for("manager.shifts"))


@bp.post("/shifts/<int:sid>/override")
@manager_required
@shift_access("sid", as_kwarg="s")
def shift_override(sid, s):
    extra = max(0, min(20, int_or(request.form.get("extra_slots"), 1)))
    reason = (request.form.get("reason") or "Duyệt vượt sĩ số đặc biệt trong ngày").strip()[:200]
    ov = ShiftOverride.query.filter_by(shift_id=s.id, day=date.today()).first()
    if extra == 0:
        if ov:
            db.session.delete(ov)
        msg = f"Đã đưa sĩ số {s.name} về mức chuẩn ({s.capacity} chỗ)."
    else:
        if not ov:
            ov = ShiftOverride(shift_id=s.id, day=date.today(), extra_slots=extra, reason=reason, approved_by_id=current_user.id)
            db.session.add(ov)
        else:
            ov.extra_slots = extra
            ov.reason = reason
            ov.approved_by_id = current_user.id
        msg = f"Đã duyệt mở thêm +{extra} chỗ cho {s.name} hôm nay (tổng {s.capacity + extra} chỗ)."
    db.session.commit()
    flash(msg, "success")
    return redirect(url_for("manager.shifts", shift=s.id))


def _parse_time(v, default):
    try:
        h, m = v.split(":")
        return time(int(h), int(m))
    except (ValueError, AttributeError):
        return default


@bp.post("/shifts/save")
@manager_required
def shift_save():
    f = request.form
    sid = int_or(f.get("id"))
    s = db.session.get(Shift, sid) if sid else Shift(branch_id=int_or(f.get("branch_id")) or session.get("branch"))
    s.name = f.get("name", "").strip() or "Ca mới"
    s.title = f.get("title", "").strip()
    s.start, s.end = _parse_time(f.get("start"), time(17)), _parse_time(f.get("end"), time(18))
    s.capacity = max(1, int_or(f.get("capacity"), 15))
    if s.end <= s.start:
        flash("Giờ kết thúc phải sau giờ bắt đầu.", "error")
        return redirect(url_for("manager.shifts"))
    ids = {int(x) for x in f.getlist("coach_ids") if x.isdigit()}
    s.coaches = User.query.filter(User.id.in_(ids), User.role == "coach").all() if ids else []
    db.session.add(s)
    db.session.commit()
    flash("Đã lưu ca tập.", "success")
    return redirect(url_for("manager.shifts", shift=s.id))


@bp.post("/shifts/<int:sid>/delete")
@manager_required
@shift_access("sid", as_kwarg="s")
def shift_delete(sid, s):
    s = db.session.get(Shift, sid) or abort(404)
    if Booking.query.filter_by(shift_id=s.id).filter(Booking.day >= date.today()).count():
        flash("Ca này còn lịch đặt chỗ sắp tới, không thể xoá.", "error")
    else:
        Message.query.filter_by(shift_id=s.id).delete()
        Checkin.query.filter_by(shift_id=s.id).update({"shift_id": None})
        Booking.query.filter_by(shift_id=s.id).delete()
        s.coaches = []
        db.session.delete(s)
        db.session.commit()
        flash("Đã xoá ca tập.", "success")
    return redirect(url_for("manager.shifts"))


# ------------------------------------------------------------ Tin nhắn & Hàng chờ chuyển tiếp (Escalate)
@bp.route("/communications")
@manager_required
def communications():
    from models import Shift as S
    peer = db.session.get(User, request.args.get("peer", type=int) or 0)
    group = db.session.get(S, request.args.get("shift", type=int) or 0)
    if peer and not can_chat(current_user, peer):
        abort(403)
    if group and not can_group(current_user, group):
        abort(403)
    status_f = request.args.get("status", "open")
    tab = request.args.get("tab", "escalations")
    eq = Escalation.query
    if status_f in ("open", "in_progress", "resolved"):
        eq = eq.filter_by(status=status_f)
    escalations = eq.order_by(Escalation.id.desc()).limit(40).all()
    sel_esc_id = request.args.get("esc", type=int)
    sel_esc = db.session.get(Escalation, sel_esc_id) if sel_esc_id else (escalations[0] if escalations else None)
    esc_counts = {
        "open": Escalation.query.filter_by(status="open").count(),
        "in_progress": Escalation.query.filter_by(status="in_progress").count(),
        "resolved": Escalation.query.filter_by(status="resolved").count(),
    }
    leads = ConsultationLead.query.order_by(ConsultationLead.id.desc()).limit(30).all()
    coaches = User.query.filter_by(role="coach", active=True).order_by(User.full_name).all()
    return render_template("manager/communications.html", contacts=contacts_for(current_user), groups=groups_for(current_user),
                           peer=peer, group=group, operations_chat=True, tab=tab, status_f=status_f,
                           escalations=escalations, sel_esc=sel_esc, esc_counts=esc_counts,
                           esc_categories=ESCALATION_CATEGORIES, leads=leads, coaches=coaches)


@bp.post("/escalations/<int:eid>/<action>")
@manager_required
def escalation_action(eid, action):
    esc = db.session.get(Escalation, eid) or abort(404)
    note = (request.form.get("manager_note") or "").strip()[:500]
    if action == "claim":
        esc.status = "in_progress"
        esc.handled_by_id = current_user.id
        if note:
            esc.manager_note = note
        notify(esc.coach_id, f"Quản lý đã tiếp nhận hồ sơ chuyển tiếp #{esc.id} ({esc.member.full_name})", "/coach/messages", "task_alt")
        flash(f"Đã nhận xử lý hồ sơ #{esc.id}.", "success")
    elif action == "reply":
        if note:
            esc.manager_note = note
        esc.handled_by_id = current_user.id
        if esc.status == "open":
            esc.status = "in_progress"
        notify(esc.coach_id, f"Phản hồi từ Quản lý cho hồ sơ #{esc.id}: {note or 'Đã cập nhật hướng xử lý'}", "/coach/messages", "reply")
        flash("Đã gửi phản hồi xử lý cho Coach.", "success")
    elif action == "reassign":
        new_coach = db.session.get(User, int_or(request.form.get("coach_id"), 0))
        if new_coach and new_coach.role == "coach" and new_coach.active:
            esc.member.coach_id = new_coach.id
            esc.manager_note = note or f"Đã điều phối sang Coach {new_coach.full_name}."
            esc.status = "resolved"
            esc.handled_by_id = current_user.id
            notify(new_coach.id, f"Quản lý đã phân công học viên {esc.member.full_name} cho bạn.", "/coach/progress", "groups")
            notify(esc.member_id, f"Bạn đã được điều phối sang Coach {new_coach.full_name}.", "/app/messages", "groups")
            flash(f"Đã chuyển học viên sang Coach {new_coach.full_name} và hoàn tất hồ sơ.", "success")
        else:
            flash("Vui lòng chọn Coach hợp lệ.", "error")
    elif action == "resolve":
        esc.status = "resolved"
        esc.handled_by_id = current_user.id
        if note:
            esc.manager_note = note
        notify(esc.coach_id, f"Hồ sơ chuyển tiếp #{esc.id} ({esc.member.full_name}) đã hoàn tất.", "/coach/messages", "verified")
        notify(esc.member_id, f"Yêu cầu hỗ trợ vận hành của bạn đã được Ban Quản Lý giải quyết.", "/app/membership", "verified")
        flash(f"Đã hoàn tất hồ sơ #{esc.id}.", "success")
    else:
        abort(400)
    db.session.commit()
    return redirect(url_for("manager.communications", status=esc.status, esc=esc.id))


@bp.post("/leads/<int:lid>/<action>")
@manager_required
def lead_action(lid, action):
    lead = db.session.get(ConsultationLead, lid) or abort(404)
    if action == "contact":
        lead.status = "contacted"
    elif action == "done":
        lead.status = "done"
    else:
        abort(400)
    db.session.commit()
    flash(f"Đã cập nhật trạng thái tư vấn của {lead.full_name}.", "success")
    return redirect(url_for("manager.communications", tab="leads"))


# ------------------------------------------------------------ Phân hạng, gia hạn, quà tặng
@bp.route("/rewards")
@manager_required
def rewards():
    tab = request.args.get("tab", "orders")
    bid = _branch_id()
    ms = _members(bid)
    ranked = ranked_members(ms)
    counts = {r: sum(1 for x in ranked if x["name"] == r) for r in RANK_ORDER}
    orders = Order.query.order_by(Order.status.desc(), Order.id.desc()).limit(40).all()
    freezes = FreezeRequest.query.order_by(FreezeRequest.status.desc(), FreezeRequest.id.desc()).limit(30).all()
    plans = Plan.query.filter_by(active=True).order_by(Plan.price).all()
    all_plans = Plan.query.order_by(Plan.active.desc(), Plan.price).all()
    all_branches = Branch.query.order_by(Branch.id).all()
    return render_template("manager/rewards.html", tab=tab, counts=counts, orders=orders, freezes=freezes,
                           expiring=expiring_members(ms), members=ms, ranked=ranked, sel_branch=bid,
                           plans=plans, all_plans=all_plans, all_branches=all_branches)


@bp.post("/plans/save")
@manager_required
def plan_save():
    f = request.form
    pid = int_or(f.get("id"))
    code = (f.get("code") or "").strip().upper()[:10]
    name = (f.get("name") or "").strip()[:100]
    kind = f.get("kind", "gym")
    if kind not in ("gym", "coach", "combo"):
        kind = "gym"
    days = max(1, int_or(f.get("days"), 30) or 30)
    price = max(0, int_or(f.get("price"), 500000) or 500000)
    perks = (f.get("perks") or "").strip()[:600]
    if not code or not name:
        flash("Vui lòng nhập Mã gói và Tên gói tập.", "error")
        return redirect(url_for("manager.rewards", tab="plans"))
    dup = Plan.query.filter(Plan.code == code, Plan.id != (pid or 0)).first()
    if dup:
        flash(f"Mã gói {code} đã tồn tại.", "error")
        return redirect(url_for("manager.rewards", tab="plans"))
    p = db.session.get(Plan, pid) if pid else Plan(code=code, active=True)
    p.code, p.name, p.kind, p.days, p.price, p.perks = code, name, kind, days, price, perks
    db.session.add(p)
    db.session.commit()
    flash(f"Đã lưu gói tập {p.name} ({p.code}).", "success")
    return redirect(url_for("manager.rewards", tab="plans"))


@bp.post("/plans/<int:pid>/toggle")
@manager_required
def plan_toggle(pid):
    p = db.session.get(Plan, pid) or abort(404)
    p.active = not bool(p.active)
    db.session.commit()
    flash(f"Gói {p.name} đã {'mở bán lại' if p.active else 'tạm ẩn'}.", "success")
    return redirect(url_for("manager.rewards", tab="plans"))


@bp.post("/branches/save")
@manager_required
def branch_save():
    f = request.form
    bid = int_or(f.get("id"))
    name = (f.get("name") or "").strip()[:120]
    address = (f.get("address") or "").strip()[:200]
    if not name:
        flash("Vui lòng nhập tên cơ sở / chi nhánh.", "error")
        return redirect(url_for("manager.rewards", tab="branches"))
    b = db.session.get(Branch, bid) if bid else Branch()
    b.name, b.address = name, address
    if f.get("lat"):
        b.lat = float_or(f.get("lat"), 10.80)
    if f.get("lng"):
        b.lng = float_or(f.get("lng"), 106.74)
    db.session.add(b)
    db.session.commit()
    flash(f"Đã lưu thông tin chi nhánh «{b.name}».", "success")
    return redirect(url_for("manager.rewards", tab="branches"))


@bp.post("/rewards/order/manual")
@manager_required
def order_manual():
    f = request.form
    m = db.session.get(User, int_or(f.get("member_id"), 0))
    plan = db.session.get(Plan, int_or(f.get("plan_id"), 0))
    if not m or m.role != "member" or not plan:
        flash("Vui lòng chọn hội viên và gói tập để đối soát tay.", "error")
        return redirect(url_for("manager.rewards", tab="orders"))
    code = (f.get("transfer_code") or transfer_code(m, plan)).strip()[:40]
    o = Order(user_id=m.id, plan_id=plan.id, branch_id=m.branch_id, coach_id=m.coach_id,
              amount=plan.price, transfer_code=code, status="confirmed", confirmed_at=datetime.now())
    db.session.add(o)
    extend_subscription(m, plan)
    notify(m.id, f"Quản lý đã đối soát và kích hoạt gói {plan.name}. Ngày tập đã được cộng dồn!", "/app/membership", "verified")
    db.session.commit()
    flash(f"Đã đối soát tay và cộng {plan.days} ngày gói {plan.name} cho {m.full_name}.", "success")
    return redirect(url_for("manager.rewards", tab="orders"))


@bp.post("/rewards/order/<int:oid>/<action>")
@manager_required
@owned_record(Order, "oid", owner_field="user_id", as_kwarg="o")
def order_action(oid, action, o):
    o = db.session.get(Order, oid) or abort(404)
    if o.status in ("confirmed", "rejected") or action not in ("confirm", "reject"):
        flash("Đơn này đã được xử lý.", "warning")
    elif action == "confirm":
        extend_subscription(o.user, o.plan)
        if o.plan.kind in ("coach", "combo") and o.coach_id:
            o.user.coach_id = o.coach_id
        if o.branch_id:
            o.user.branch_id = o.branch_id
        if o.voucher:
            o.voucher.used_at = datetime.now()
        o.status, o.confirmed_at = "confirmed", datetime.now()
        notify(o.user_id, f"Đã xác nhận thanh toán {o.plan.name}. Ngày tập đã được cộng dồn!", "/app/membership", "verified")
        db.session.commit()
        flash(f"Đã xác nhận đơn {o.transfer_code}.", "success")
    else:
        o.status = "rejected"
        notify(o.user_id, f"Đơn {o.transfer_code} chưa được xác nhận. Vui lòng liên hệ Quản lý.", "/app/membership", "error")
        db.session.commit()
        flash("Đã từ chối đơn.", "success")
    return redirect(url_for("manager.rewards", tab="orders"))


@bp.post("/rewards/freeze/<int:fid>/<action>")
@manager_required
@owned_record(FreezeRequest, "fid", owner_field="user_id", as_kwarg="fr")
def freeze_action(fid, action, fr):
    r = db.session.get(FreezeRequest, fid) or abort(404)
    if r.status != "pending" or action not in ("approve", "reject"):
        flash("Yêu cầu này đã được xử lý.", "warning")
    elif action == "approve":
        for field in ("gym_expires", "coach_expires"):
            cur = getattr(r.user, field)
            if cur:
                setattr(r.user, field, cur + timedelta(days=r.days))
        r.status = "approved"
        notify(r.user_id, f"Yêu cầu bảo lưu {r.days} ngày đã được duyệt.", "/app/membership", "pause_circle")
        db.session.commit()
        flash("Đã duyệt bảo lưu và cộng bù ngày tập.", "success")
    else:
        r.status = "rejected"
        notify(r.user_id, "Yêu cầu bảo lưu chưa được duyệt.", "/app/membership", "error")
        db.session.commit()
        flash("Đã từ chối yêu cầu.", "success")
    return redirect(url_for("manager.rewards", tab="freeze"))


@bp.post("/rewards/gift")
@manager_required
@student_access("member_id", sources=("form",), as_kwarg="m", optional=True)
def gift(m):
    f = request.form
    percent = int_or(f.get("percent"), 0)
    if not m or m.role != "member" or not 1 <= percent <= 50:
        flash("Chọn hội viên và mức giảm từ 1% đến 50%.", "error")
    else:
        grant_voucher(m, current_user, f.get("title", "").strip() or f"Quà từ {current_app.config['COMPANY_NAME']}", percent,
                      f.get("message", ""), int_or(f.get("days"), 30))
        db.session.commit()
        flash(f"Đã gửi voucher -{percent}% cho {m.full_name}.", "success")
    return redirect(request.referrer or url_for("manager.rewards", tab="gift"))


# ------------------------------------------------------------ Kiểm duyệt nội dung (báo cáo vi phạm)
@bp.route("/reports")
@manager_required
def reports():
    status = request.args.get("status", "open")
    rows = []
    for r in Report.query.filter_by(status=status).order_by(Report.id.desc()).limit(60):
        rows.append({"r": r,
                     "target": db.session.get(User, r.target_user_id) if r.target_user_id else None,
                     "reporter": db.session.get(User, r.reporter_id)})
    return render_template("manager/reports.html", rows=rows, status=status,
                           open_count=Report.query.filter_by(status="open").count())


@bp.post("/reports/<int:rid>/<action>")
@manager_required
def report_action(rid, action):
    r = db.session.get(Report, rid) or abort(404)
    if action not in ("remove", "dismiss", "suspend") or r.status != "open":
        flash("Báo cáo này đã được xử lý.", "warning")
        return redirect(url_for("manager.reports"))
    if action == "dismiss":
        r.status = "dismissed"
    else:
        post = db.session.get(Post, r.post_id) if r.post_id else None
        comment = db.session.get(PostComment, r.comment_id) if r.comment_id else None
        if post:
            Report.query.filter(Report.post_id == post.id).update({"status": "removed"})
            db.session.delete(post)
        if comment:
            Report.query.filter(Report.comment_id == comment.id).update({"status": "removed"})
            db.session.delete(comment)
        r.status = "removed"
        target = db.session.get(User, r.target_user_id) if r.target_user_id else None
        if target:
            notify(target.id, "Nội dung của bạn đã bị gỡ do vi phạm Điều khoản sử dụng.", None, "gavel")
            if action == "suspend" and target.role == "member":
                target.active = False
    db.session.commit()
    flash({"remove": "Đã gỡ nội dung vi phạm.", "dismiss": "Đã bỏ qua báo cáo.", "suspend": "Đã gỡ nội dung và khoá tài khoản."}[action], "success")
    return redirect(url_for("manager.reports"))
