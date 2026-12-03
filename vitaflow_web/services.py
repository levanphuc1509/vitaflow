"""Lớp nghiệp vụ: hạng, streak, điểm danh, gia hạn, chat, thực đơn AI."""
import json
import random
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import current_app
from sqlalchemy import and_, func, or_

from extensions import db
from models import (ConsultationLead, DeviceToken, ReceptionRequest, Report, ShiftOverride, TrainingSession, UserBlock,
                    Booking, BodyRecord, Checkin, Escalation, FreezeRequest, HealthProfile, MealLog,
                    Message, MenuHistory, Notification, Order, Post, PostComment, PostLike, ProgressPhoto,
                    Shift, User, Voucher, WaterLog, shift_coaches)

RANK_ORDER = ["Diamond", "Gold", "Silver", "Bronze"]
MEAL_LABELS = {"bua_sang": "Bữa sáng", "bua_trua": "Bữa trưa", "bua_toi": "Bữa tối"}
ESCALATION_CATEGORIES = {
    "freeze": "Bảo lưu gói tập",
    "schedule": "Đổi lịch / Đổi ca tập",
    "coach_change": "Đề xuất đổi Coach phụ trách",
    "membership": "Gia hạn / Đối soát gói tập",
    "facility": "Cơ sở vật chất & Tiện ích",
    "support": "Hỗ trợ vận hành khác",
}
RECEPTION_LABELS = {
    "towel": "Cần khăn tập / Hỗ trợ tủ đồ",
    "locker": "Mở khóa / Hỗ trợ tủ đồ cá nhân",
    "water": "Nhận bình nước Detox tại quầy",
    "camera_help": "Báo lỗi quét QR tại Kiosk",
}


# ------------------------------------------------------------------ thông báo
def notify(user_id, text, url=None, icon="notifications"):
    """Tạo thông báo trong app và xếp hàng gửi push (gửi sau khi request kết thúc)."""
    db.session.add(Notification(user_id=user_id, text=text, url=url, icon=icon))
    from flask import g, has_request_context
    if has_request_context():
        g.setdefault("pending_push", []).append((user_id, text, url))


# ------------------------------------------------------------------ body
def body_records(user_id):
    return BodyRecord.query.filter_by(user_id=user_id).order_by(BodyRecord.day, BodyRecord.id).all()


def body_summary(user_id, known_source_only=False):
    recs = body_records(user_id)
    if known_source_only:
        recs = [record for record in recs if record.source in ("manual", "device")]
    if not recs:
        return {"first": None, "last": None, "d_weight": 0, "d_waist": 0, "count": 0}
    first, last = recs[0], recs[-1]
    d = lambda a, b: round((b or 0) - (a or 0), 1) if a is not None and b is not None else 0
    return {"first": first, "last": last, "count": len(recs),
            "d_weight": d(first.weight_kg, last.weight_kg), "d_waist": d(first.waist_cm, last.waist_cm)}


# ------------------------------------------------------------------ hạng
def rank_info(user):
    """Điểm vận hành = chuyên cần 30 ngày + streak + thưởng."""
    since = date.today() - timedelta(days=30)
    sessions = Checkin.query.filter(Checkin.user_id == user.id, Checkin.day >= since).count()
    score = int(sessions * 10 + (user.streak or 0) * 8 + (user.bonus_points or 0))
    name = "Bronze"
    for rname, threshold in current_app.config["RANK_THRESHOLDS"]:
        if score >= threshold:
            name = rname
            break
    return {"name": name, "score": score, "sessions": sessions}


def ranked_members(members):
    data = [{"user": m, **rank_info(m)} for m in members]
    data.sort(key=lambda r: (RANK_ORDER.index(r["name"]), -r["score"]))
    return data


# ------------------------------------------------------------------ gói tập
def sub_status(user):
    """Trạng thái gói Gym & Coach: số ngày còn lại + mức cảnh báo."""
    today = date.today()

    def one(expires):
        if not expires:
            return {"days": 0, "state": "none", "expires": None}
        days = (expires - today).days
        state = "expired" if days < 0 else "expiring" if days <= 7 else "active"
        return {"days": days, "state": state, "expires": expires}

    gym, coach = one(user.gym_expires), one(user.coach_expires)
    worst = "expired" if gym["state"] in ("expired", "none") else gym["state"]
    return {"gym": gym, "coach": coach, "state": worst}


def extend_subscription(user, plan):
    """Cộng dồn ngày: gói còn hạn thì cộng tiếp vào ngày hết hạn."""
    today = date.today()
    if plan.kind in ("gym", "combo"):
        user.gym_expires = max(user.gym_expires or today, today) + timedelta(days=plan.days)
    if plan.kind in ("coach", "combo"):
        user.coach_expires = max(user.coach_expires or today, today) + timedelta(days=plan.days)


# ------------------------------------------------------------------ ca tập / điểm danh
def current_shift(branch_id=None, now=None):
    now = now or datetime.now()
    q = Shift.query
    if branch_id:
        q = q.filter_by(branch_id=branch_id)
    for s in q.order_by(Shift.start).all():
        if s.start <= now.time() < s.end:
            return s
    return None


def shifts_today(branch_id=None):
    q = Shift.query
    if branch_id:
        q = q.filter_by(branch_id=branch_id)
    return q.order_by(Shift.start).all()


def shift_state(shift, now=None):
    now = now or datetime.now()
    if shift.start <= now.time() < shift.end:
        return "live"
    return "done" if now.time() >= shift.end else "upcoming"


def shift_extra_slots(shift_id, day=None):
    day = day or date.today()
    ov = ShiftOverride.query.filter_by(shift_id=shift_id, day=day).first()
    return ov.extra_slots if ov else 0


def effective_shift_capacity(shift, day=None):
    if not shift:
        return 0
    return (shift.capacity or 0) + shift_extra_slots(shift.id, day)


def community_posts(viewer, filter_kind="all", limit=30):
    """Bảng tin Nhịp Sống & Cộng Đồng theo quyền xem:
    - Mọi bài viết do thành viên/coach/quản lý tự nguyện đăng lên bảng tin đều hiển thị,
      TRỪ bài kind='meal' đối với Quản lý (bảo vệ dữ liệu dinh dưỡng cá nhân).
    """
    blocked = {b.blocked_id for b in UserBlock.query.filter_by(user_id=viewer.id)}
    q = Post.query
    if blocked:
        q = q.filter(~Post.user_id.in_(blocked))
    if viewer.role == "manager":
        q = q.filter(Post.kind != "meal")
    if filter_kind == "notice":
        q = q.filter(Post.kind.in_(["notice", "event"]))
    elif filter_kind == "coach":
        coach_ids = db.session.query(User.id).filter_by(role="coach")
        q = q.filter(or_(Post.user_id.in_(coach_ids), Post.kind == "praise"))
    elif filter_kind == "member":
        member_ids = db.session.query(User.id).filter_by(role="member")
        q = q.filter(Post.user_id.in_(member_ids))
    elif filter_kind == "students" and viewer.role == "coach":
        student_ids = db.session.query(User.id).filter_by(role="member", coach_id=viewer.id)
        mgr_ids = db.session.query(User.id).filter_by(role="manager")
        q = q.filter(or_(Post.user_id.in_(student_ids), Post.user_id == viewer.id, Post.user_id.in_(mgr_ids)))
    return q.order_by(Post.created_at.desc(), Post.id.desc()).limit(limit).all()


def register_checkin(user, shift_id=None, method="qr"):
    """Điểm danh + cập nhật streak. Trả (ok, message, checkin)."""
    today = date.today()
    st = sub_status(user)
    if st["gym"]["state"] in ("expired", "none"):
        return False, f"Gói tập của {user.full_name} đã hết hạn. Vui lòng gia hạn.", None
    existing = Checkin.query.filter_by(user_id=user.id, day=today, shift_id=shift_id).first()
    if existing:
        return True, f"{user.full_name} đã điểm danh lúc {existing.at:%H:%M}.", existing
    ck = Checkin(user_id=user.id, shift_id=shift_id, day=today, method=method)
    db.session.add(ck)
    last = user.last_checkin_day
    if last == today:
        pass
    elif last == today - timedelta(days=1) or (user.period_mode and last and (today - last).days <= 14):
        user.streak = (user.streak or 0) + 1
    else:
        user.streak = 1
    user.last_checkin_day = today
    user.best_streak = max(user.best_streak or 0, user.streak or 0)
    db.session.commit()
    return True, f"Điểm danh thành công: {user.full_name}.", ck


def checked_in_ids(shift_id, day=None):
    day = day or date.today()
    return {c.user_id: c for c in Checkin.query.filter_by(shift_id=shift_id, day=day).all()}


def students_of(coach):
    return User.query.filter_by(role="member", coach_id=coach.id, active=True).order_by(User.full_name).all()


def expiring_members(members, within=7):
    out = []
    for m in members:
        st = sub_status(m)
        if st["state"] in ("expired", "expiring", "none") or st["coach"]["state"] in ("expired", "expiring"):
            out.append((m, st))
    return out


# ------------------------------------------------------------------ chat
def can_chat(me, peer):
    if not peer or me.id == peer.id or not peer.active:
        return False
    if me.role == "manager":
        return peer.role in ("coach", "member")
    if me.role == "coach":
        return peer.role == "manager" or (
            peer.role == "member" and peer.coach_id == me.id and peer.coach_share_consent
        )
    return peer.role == "manager" or (
        peer.role == "coach" and me.coach_id == peer.id and me.coach_share_consent
    )


def can_group(me, shift):
    if me.role == "manager":
        return True
    if me.role == "coach":
        return me in shift.coaches
    return (Booking.query.filter_by(user_id=me.id, shift_id=shift.id).first() is not None
            or Checkin.query.filter_by(user_id=me.id, shift_id=shift.id).first() is not None)


def thread_filter(me, peer_id=None, shift_id=None):
    if shift_id:
        return Message.shift_id == shift_id
    return or_(and_(Message.sender_id == me.id, Message.recipient_id == peer_id),
               and_(Message.sender_id == peer_id, Message.recipient_id == me.id))


def message_channel_filter(me, peer_id=None, shift_id=None):
    if me.role == "manager":
        return and_(Message.channel == "operations", Message.image_url.is_(None))
    if shift_id:
        if me.role == "coach":
            shared_members = db.session.query(User.id).filter(
                User.role == "member",
                User.coach_id == me.id,
                User.coach_share_consent.is_(True),
            )
            return or_(Message.image_url.is_(None), Message.sender_id.in_(shared_members))
        return True
    peer = db.session.get(User, peer_id) if peer_id else None
    if peer and peer.role == "manager":
        return Message.channel == "operations"
    return or_(Message.channel == "private", Message.channel.is_(None))


def unread_count(me, from_id=None):
    q = Message.query.filter(Message.recipient_id == me.id, Message.read_at.is_(None))
    if me.role == "manager":
        q = q.filter(Message.channel == "operations", Message.image_url.is_(None))
    if from_id:
        q = q.filter(Message.sender_id == from_id)
        sender = db.session.get(User, from_id)
        if sender and sender.role == "manager":
            q = q.filter(Message.channel == "operations")
    return q.count()


def contacts_for(me):
    """Danh sách người có thể chat + tin cuối + số tin chưa đọc."""
    if me.role == "manager":
        users = User.query.filter(User.role.in_(["coach", "member"]), User.active.is_(True)).all()
    elif me.role == "coach":
        users = [u for u in students_of(me) if u.coach_share_consent] + User.query.filter_by(role="manager").all()
    else:
        users = User.query.filter_by(role="manager").all() + (
            [me.coach] if me.coach and me.coach.active and me.coach_share_consent else []
        )
    out = []
    for u in users:
        last = (Message.query.filter(thread_filter(me, u.id), message_channel_filter(me, u.id))
                .order_by(Message.id.desc()).first())
        out.append({"user": u, "last": last, "unread": unread_count(me, u.id)})
    out.sort(key=lambda c: (c["last"].created_at if c["last"] else datetime.min), reverse=True)
    return out


def groups_for(me):
    if me.role == "manager":
        return Shift.query.order_by(Shift.branch_id, Shift.start).all()
    if me.role == "coach":
        return list(me.shifts)
    ids = {b.shift_id for b in Booking.query.filter_by(user_id=me.id).all()}
    ids |= {c.shift_id for c in Checkin.query.filter_by(user_id=me.id).all() if c.shift_id}
    return Shift.query.filter(Shift.id.in_(ids)).all() if ids else []


def serialize_message(m, me):
    return {"id": m.id, "mine": m.sender_id == me.id, "sender": m.sender.full_name,
            "initials": m.sender.initials, "body": m.body or "", "image": m.image_url,
            "time": m.created_at.strftime("%H:%M · %d/%m")}


# ------------------------------------------------------------------ dữ liệu xoá user
def delete_user(u):
    uid = u.id
    upload_root = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    media_urls = set(
        value for (value,) in db.session.query(ProgressPhoto.url).filter_by(user_id=uid)
        if value
    )
    media_urls.update(value for (value,) in db.session.query(MealLog.photo_url).filter_by(user_id=uid) if value)
    media_urls.update(value for (value,) in db.session.query(Post.image_url).filter_by(user_id=uid) if value)
    media_urls.update(value for (value,) in db.session.query(Message.image_url).filter(
        or_(Message.sender_id == uid, Message.recipient_id == uid)
    ) if value)
    if u.avatar_url:
        media_urls.add(u.avatar_url)
    for media_url in media_urls:
        marker = "/static/uploads/"
        if not media_url.startswith(marker):
            continue
        filename = media_url[len(marker):]
        if not filename or Path(filename).name != filename:
            continue
        path = (upload_root / filename).resolve()
        if upload_root in path.parents and path.is_file():
            path.unlink()
    for s in User.query.filter_by(coach_id=uid).all():
        s.coach_id = None
    Voucher.query.filter_by(granted_by_id=uid).update({"granted_by_id": None})
    Order.query.filter_by(coach_id=uid).update({"coach_id": None})
    ShiftOverride.query.filter_by(approved_by_id=uid).update({"approved_by_id": None})
    Escalation.query.filter_by(handled_by_id=uid).update({"handled_by_id": None})
    TrainingSession.query.filter_by(reviewed_by_id=uid).update({"reviewed_by_id": None})
    db.session.execute(shift_coaches.delete().where(shift_coaches.c.coach_id == uid))
    Message.query.filter(or_(Message.sender_id == uid, Message.recipient_id == uid)).delete(synchronize_session=False)
    Escalation.query.filter(or_(Escalation.coach_id == uid, Escalation.member_id == uid)).delete(synchronize_session=False)
    post_ids = [p.id for p in Post.query.filter_by(user_id=uid)]
    comment_ids = [c.id for c in PostComment.query.filter_by(user_id=uid)]
    Report.query.filter(or_(Report.reporter_id == uid, Report.target_user_id == uid, Report.post_id.in_(post_ids or [0]),
                            Report.comment_id.in_(comment_ids or [0]))).delete(synchronize_session=False)
    UserBlock.query.filter(or_(UserBlock.user_id == uid, UserBlock.blocked_id == uid)).delete(synchronize_session=False)
    DeviceToken.query.filter_by(user_id=uid).delete(synchronize_session=False)
    for p in Post.query.filter_by(user_id=uid).all():
        db.session.delete(p)
    for model in (PostLike, PostComment, Notification, Voucher, Order, Booking, Checkin, BodyRecord,
                  ProgressPhoto, WaterLog, MealLog, HealthProfile, MenuHistory, FreezeRequest,
                  TrainingSession, ReceptionRequest):
        col = model.owner_id if model is Voucher else model.user_id
        model.query.filter(col == uid).delete(synchronize_session=False)
    db.session.delete(u)
    db.session.commit()


def next_member_code():
    codes = [int(m.group(1)) for (c,) in db.session.query(User.member_code).filter(User.member_code.isnot(None))
             if (m := re.search(r"(\d+)$", c))]
    return f"HV-{(max(codes) + 1) if codes else 101}"


def next_coach_code():
    codes = [int(m.group(1)) for (c,) in db.session.query(User.coach_code).filter(User.coach_code.isnot(None))
             if (m := re.search(r"(\d+)$", c))]
    nxt = (max(codes) + 1) if codes else (User.query.filter_by(role="coach").count() + 1)
    return f"HLV-{nxt:02d}"


def transfer_code(user, plan):
    return f"VF {user.member_code.replace('-', '')} {plan.code}"


# ------------------------------------------------------------------ dinh dưỡng
GOAL_TO_CAL = {"giam_can": "giam_can", "tang_co": "tang_can", "can_bang": "giu_can"}
ACTIVITY = {"nhe": 1.375, "vua": 1.55, "nhieu": 1.725}


def nutrition_stats(age, weight, height, activity, goal, formula_parameter=None):
    if formula_parameter is None:
        return None
    from ai_engine import calculator
    result = calculator.tinh_tat_ca(tuoi=age, tham_so_cong_thuc=formula_parameter,
                                  can_nang=weight, chieu_cao=height,
                                  he_so_van_dong=ACTIVITY.get(activity, 1.55),
                                  muc_tieu=GOAL_TO_CAL.get(goal, "giu_can"), ti_le=goal)
    if not 1200 <= result["calo_muc_tieu"] <= 4500:
        raise ValueError("Mục tiêu năng lượng nằm ngoài giới hạn an toàn của công thức.")
    return result


def _grams(name):
    m = re.search(r"~?(\d+)\s*g", name)
    return int(m.group(1)) if m else 100


def offline_menu(stats, seed, dietary_preferences=()):
    """Thực đơn dự phòng (không cần API): chọn món theo nhóm thực phẩm, co giãn khẩu phần."""
    from ai_engine import rag
    from ai_engine.dietary import DIETARY_OPTIONS

    foods = rag.get_food_catalog()
    preferences = dietary_preferences
    allowed_categories = None
    if "vegetarian" in preferences:
        allowed_categories = DIETARY_OPTIONS["vegetarian"]["categories"]
    by_cat = {}
    for f in foods:
        if allowed_categories is not None and f["TheLoai"] not in allowed_categories:
            continue
        by_cat.setdefault(f["TheLoai"], []).append(f)
    rnd = random.Random(seed)
    plan = {"bua_sang": (0.28, ["Món nước", "Trái cây"]),
            "bua_trua": (0.40, ["Tinh bột", "Mặn", "Rau củ"]),
            "bua_toi": (0.32, ["Tinh bột", "Hải sản", "Rau củ"])}
    if allowed_categories is not None:
        plan = {"bua_sang": (0.28, ["Chay", "Tinh bột", "Trái cây"]),
                "bua_trua": (0.40, ["Tinh bột", "Chay", "Rau củ"]),
                "bua_toi": (0.32, ["Tinh bột", "Chay", "Rau củ"])}
    target = stats["calo_muc_tieu"] if stats else None
    menu = {}
    for key, (share, cats) in plan.items():
        picks = [rnd.choice(by_cat[c]) for c in cats if by_cat.get(c)]
        base = sum(float(p["Calo"]) for p in picks) or 1
        k = max(0.6, min(1.5, target * share / base)) if target else 1.0
        menu[key] = [{"ten_mon": p["TenMon"], "dinh_luong_g": round(_grams(p["TenMon"]) * k),
                      "calo": round(float(p["Calo"]) * k)} for p in picks]
    return menu


def generate_menu(stats, dietary_preferences, seed, fresh=False, allow_ai=False):
    """Gọi Gemini nếu có key; lỗi/không có key thì dùng thực đơn offline. Trả (menu, meta)."""
    import os
    from ai_engine.dietary import normalize_preferences

    preferences = normalize_preferences(dietary_preferences)
    if allow_ai and stats and (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip():
        try:
            from ai_engine import llm, rag
            ctx, allowed = rag.get_prompt_catalog()
            return llm.generate_menu(stats, ctx, preferences, allowed_food_names=allowed, fresh=fresh, return_meta=True)
        except Exception as exc:  # noqa: BLE001
            current_app.logger.warning("Gemini lỗi, dùng thực đơn offline: %s", exc)
    menu = offline_menu(stats, seed, preferences)
    return menu, {"cached": False, "model": "offline", "seconds": 0.0}


def similar_food(name, calo):
    """Món tương đương: cùng nhóm, calo gần nhất, khác tên."""
    from ai_engine import rag
    foods = rag.get_food_catalog()
    cur = next((f for f in foods if f["TenMon"] == name), None)
    pool = [f for f in foods if f["TenMon"] != name and (not cur or f["TheLoai"] == cur["TheLoai"])]
    if not pool:
        return None
    pool.sort(key=lambda f: abs(float(f["Calo"]) - float(calo)))
    f = random.choice(pool[:3])
    return {"ten_mon": f["TenMon"], "dinh_luong_g": _grams(f["TenMon"]), "calo": round(float(f["Calo"]))}


def today_menu(user_id):
    return MenuHistory.query.filter_by(user_id=user_id, day=date.today()).order_by(MenuHistory.id.desc()).first()


def today_training(user_id):
    return TrainingSession.query.filter_by(user_id=user_id, day=date.today()).order_by(TrainingSession.id.desc()).first()


def parse_training_exercises(ts):
    """Trích xuất danh sách bài tập từ TrainingSession.plan_data (nếu có)."""
    if not ts or not ts.plan_data:
        return []
    try:
        data = json.loads(ts.plan_data)
    except (ValueError, TypeError):
        return []
    items = data.get("main_exercises") or []
    if not items and data.get("sessions"):
        items = data["sessions"][0].get("exercises") or []
    out = []
    for ex in items[:6]:
        sets = ex.get("sets", "")
        reps = ex.get("reps") or ex.get("duration") or ""
        sets_str = f"{sets} hiệp × {reps}".strip(" ×") if sets or reps else ""
        out.append({
            "name": ex.get("name", "Bài tập"),
            "sets": sets_str,
            "caution": ex.get("caution") or ex.get("focus") or "Giữ nhịp thở đều, kiểm soát chuyển động.",
        })
    return out


def water_today(user_id):
    w = WaterLog.query.filter_by(user_id=user_id, day=date.today()).first()
    return w.ml if w else 0


def calculate_physical_indices(user_id):
    """Tính WHR, WHtR và ước lượng LBM từ BodyRecord.

    Quy tắc:
    - Chỉ tính khi source là 'device' hoặc 'manual' có đủ dữ liệu
    - WHR = waist_cm / hip_cm (chỉ đánh giá nếu hip_cm > 0)
    - WHtR = waist_cm / height_cm
    - LBM ước tính: (1 - body_fat/100) * weight_kg (chỉ khi body_fat từ device)
    - Trả None cho các chỉ số không thể tính do dữ liệu thiếu
    """
    from models import BodyRecord
    recs = BodyRecord.query.filter_by(user_id=user_id).order_by(BodyRecord.day, BodyRecord.id).all()
    if not recs:
        return {"first": None, "last": None, "whr": None, "whtr": None, "lbm_kg": None, "count": 0}

    # Lấy bản ghi cuối cùng (mới nhất)
    last = recs[-1]

    # Tính WHR (Waist-to-Hip Ratio)
    whr = None
    if last.waist_cm is not None and last.hip_cm is not None and last.hip_cm > 0:
        whr = round(last.waist_cm / last.hip_cm, 3)

    # Tính WHtR (Waist-to-Height Ratio)
    whtr = None
    owner = db.session.get(User, user_id)
    height = last.height_cm or (owner.health_profile.height_cm if owner and owner.health_profile else None)
    if last.waist_cm is not None and height is not None and height > 0:
        whtr = round(last.waist_cm / height, 3)

    # Ưc tính LBM (Lean Body Mass)
    lbm_kg = None
    if last.body_fat is not None and last.body_fat > 0 and last.body_fat <= 100 and last.source == "device":
        lbm_kg = round((1 - last.body_fat / 100) * (last.weight_kg or 0), 1)
    elif last.body_fat is not None and last.source == "manual":
        # Manual entries không tính LBM tự động - giữ None
        lbm_kg = None

    first = recs[0] if recs else None

    return {
        "first": first,
        "last": last,
        "whr": whr,
        "whtr": whtr,
        "lbm_kg": lbm_kg,
        "count": len(recs),
        "body_fat_source": last.source,
    }


def generate_training_plan(user_id, session_type="strength", focus_area=None,
                           duration_minutes=None, equipment=None, location=None,
                           notes=None, allow_ai=True):
    """Tao ke hoach tap le doi cho tung hoc vien.

    Luon luu phien ban moi, khong xoa luist cu.
    Kiem tra ai_consent truoc khi goi AI.
    Co fallback tao ke hoach offline neu can.

    Returns: (plan_dict, meta) where meta includes model, cached, seconds
    """
    from models import User
    from datetime import date, timedelta
    from sqlalchemy import func

    user = db.session.get(User, user_id)
    if not user:
        return {}, {"error": "User not found"}

    # Kiem tra ai_consent - neu khong co consent, bat buoc dung offline
    if not getattr(user, "ai_consent", False):
        allow_ai = False
        current_app.logger.info(
            f"Member {user_id} has ai_consent=False, using offline training plan"
        )

    # Lay du lieu the tu tu bang ghi mo dai nhat
    from services import calculate_physical_indices
    body_stats = calculate_physical_indices(user_id)

    # Xay dung thong tin co ban cho ke hoach
    today = date.today()

    # Neu allow_AI va co du lieu, cố gắng tao ke hoach AI
    if allow_ai:
        try:
            from ai_engine import llm, rag
            from ai_engine.dietary import normalize_preferences
            import json

            # Lay ho so dinh duong
            prof = user.health_profile
            dietary_prefs = []
            if prof and prof.dietary_preferences:
                try:
                    dietary_prefs = normalize_preferences(json.loads(prof.dietary_preferences))
                except (ValueError, TypeError):
                    dietary_prefs = ()

            # Lay catalog mon an cho context (chi dung cho tham khao)
            ctx, allowed_food_names = rag.get_prompt_catalog()

            # Tao prompt gioi han - chi gui aggregate info, khong gui user_id/name
            stats = None
            from services import nutrition_stats
            if prof and prof.formula_parameter and prof.bmr:
                stats = nutrition_stats(
                    age=prof.age,
                    weight=prof.weight_kg,
                    height=prof.height_cm,
                    activity=prof.activity_level or "vua",
                    goal=prof.fitness_goal or "giam_can",
                    formula_parameter=prof.formula_parameter,
                )

            if stats:
                # Giới hạn payload: chỉ gửi calories/macro, khong gui danh tinh
                prompt_context = f"""
Bạn là trợ lý kế hoạch tập luyện cho VitaFlow.
Hãy tạo một lịch tập luyện an toàn cho người dùng có mục tiêu: {prof.fitness_goal if prof else 'giam_can'}.
Thông số: {stats['calo_muc_tieu']} kcal/day, Protein {stats['macro']['protein_g']}g, Carb {stats['macro']['carb_g']}g, Fat {stats['macro']['fat_g']}g.
Chỉ số cơ thể: WHR={body_stats.get('whr')}, WHtR={body_stats.get('whtr')}.
Danh mục món ăn (chọn từ danh mục này): {', '.join(allowed_food_names) if allowed_food_names else 'Không có limitation'}.

QUY TẮC:
1. Tạo lịch tập có {session_type} (lực strengthened/cardio/mobility)
2. Tập {focus_area or 'toàn thân'} trong {duration_minutes or 60} phút
3. Sử dụng dụng cụ: {equipment or 'không bắt buộc'}
4. Địa điểm: {location or 'cơ sở tập'}
5. Lưu ý chấn thương/bệnh lý: {notes or 'Không có'}
6. Trả về JSON hợp lệ chỉ gồm: session_type, focus_area, duration_minutes,
   equipment (list), location, notes, suggested_frequency (số buổi/tuần),
   calorie_burn_estimate, warmup, main_exercises (list), cooldown
7. Không bao gồm thông tin định danh (tên, email, user_id).
8. Đây là gợi ý tham khảo, không thay thế tư vấn y tế.
"""

                try:
                    # Chỉ gọi model với payload tối thiểu
                    menu, meta = llm.generate_menu(
                        stats, ctx, dietary_prefs,
                        allowed_food_names=allowed_food_names,
                        fresh=True,
                        return_meta=True,
                    )
                    # Trích xuất training plan từ kết quả hoặc tạo cơ bản
                    plan = _build_training_plan_from_stats(
                        stats,
                        session_type,
                        focus_area,
                        duration_minutes,
                        equipment,
                        location,
                        notes,
                        menu,
                    )
                    return plan, meta
                except Exception as e:
                    current_app.logger.warning(f"AI training plan lỗi: {e}, fallback offline")
                    allow_ai = False
            else:
                current_app.logger.info(
                    f"Thiếu stats cho training plan user {user_id}, offline"
                )
                allow_ai = False

        except Exception as e:
            current_app.logger.error(f"Lỗi tạo training plan AI: {e}")
            allow_ai = False

    # Fallback: tạo kế hoạch offline cơ bản (tránh circular import: gọi trực tiếp)
    # Mapping từ tham số generate_training_plan sang signature _build_offline_training_plan
    freq_map = {"strength": 3, "cardio": 3, "mobility": 4}
    sessions_per_week = freq_map.get(session_type, 3)
    goal = (user.health_profile.fitness_goal if user.health_profile else "can_bang") or "can_bang"
    plan = _build_offline_training_plan(
        goal=goal,
        sessions_per_week=sessions_per_week,
        session_minutes=duration_minutes or 45,
        seed=user_id,
    )
    return plan, {"model": "offline", "cached": False, "seconds": 0.0}


def _build_training_plan_from_stats(stats, session_type, focus_area, duration_minutes,
                                    equipment, location, notes, menu):
    """Xây dựng kế hoạch tập dựa trên stats đã có."""
    import json

    # Xác định frequency tuần
    freq_map = {
        "strength": 3,
        "cardio": 3,
        "mobility": 4,
    }
    frequency = freq_map.get(session_type, 3)

    # Xác định các động tác dựa trên focus_area
    focus_lower = (focus_area or "").lower() if focus_area else ""

    if focus_lower in ("legs", "lower_body", "legs_lower"):
        main_exercises = [
            {"name": "Squat", "sets": 3, "reps": "10-12", "focus": "lower body strength"},
            {"name": "Lunges", "sets": 3, "reps": "10-12 per leg", "focus": "unilateral leg strength"},
            {"name": "Leg Press", "sets": 3, "reps": "10-12", "focus": "quadriceps"},
        ]
    elif focus_lower in ("core", "abs", "core_stability"):
        main_exercises = [
            {"name": "Plank", "sets": 3, "duration": "30-60 seconds", "focus": "core stability"},
            {"name": "Crunches", "sets": 3, "reps": "15-20", "focus": "abdominal strength"},
            {"name": "Russian Twists", "sets": 3, "reps": "15-20 per side", "focus": "oblique strength"},
        ]
    elif focus_lower in ("upper_body", "arms", "upper"):
        main_exercises = [
            {"name": "Push-ups", "sets": 3, "reps": "10-15", "focus": "chest/triceps"},
            {"name": "Rows", "sets": 3, "reps": "10-12", "focus": "back/biceps"},
            {"name": "Overhead Press", "sets": 3, "reps": "8-10", "focus": "shoulders"},
        ]
    else:
        # Full body default
        main_exercises = [
            {"name": "Squat", "sets": 3, "reps": "10-12", "focus": "lower body"},
            {"name": "Push-ups", "sets": 3, "reps": "10-15", "focus": "upper body push"},
            {"name": "Rows", "sets": 3, "reps": "10-12", "focus": "upper body pull"},
            {"name": "Plank", "sets": 3, "duration": "30-45 seconds", "focus": "core"},
        ]

    # Xử lý equipment
    equip_list = equipment.split(",") if equipment else []
    if "không có" in [e.strip().lower() for e in equip_list]:
        equip_list = []

    # Tính calorie burn estimate (rough estimate based on TDEE)
    calorie_burn = None
    if stats and "calo_muc_tieu" in stats:
        # Giả định 30% calo mục tiêu bị tiêu thụ trong 1 giờ tập
        calorie_burn = round(stats["calo_muc_tieu"] * 0.3)

    # Warmup và cool down cơ bản
    warmup = {"name": "Dynamic stretching", "duration": "5-10 minutes"}
    cooldown = {"name": "Static stretching", "duration": "5-10 minutes"}

    plan = {
        "session_type": session_type,
        "focus_area": focus_area,
        "duration_minutes": duration_minutes or 60,
        "frequency_per_week": frequency,
        "equipment": [e.strip() for e in equip_list if e.strip()],
        "location": location or "gym",
        "notes": notes or "",
        "suggested_frequency": f"{frequency} buổi/tuần",
        "calorie_burn_estimate": calorie_burn,
        "warmup": warmup,
        "main_exercises": main_exercises,
        "cooldown": cooldown,
    }

    # Thêm thông tin diet reference nếu có
    if stats:
        plan["target_calories"] = stats["calo_muc_tieu"]
        plan["macro_guide"] = {
            "protein_g": stats["macro"]["protein_g"],
            "carb_g": stats["macro"]["carb_g"],
            "fat_g": stats["macro"]["fat_g"],
        }

    return plan


def _build_offline_training_plan(goal="can_bang", sessions_per_week=3, session_minutes=45, seed=0):
    """Tạo kế hoạch tập luyện tập thể (offline, không gọi AI), độc lập với thực đơn dinh dưỡng.

    Trả về dict mô tả chuỗi bài tập trong tuần với cấu trúc:
    {
        "goal": str,
        "sessions_per_week": int,
        "session_minutes": int,
        "seed": int,
        "sessions": [  # một bản ghi cho mỗi buổi trong tuần
            {
                "session_index": int,   # 1..sessions_per_week
                "focus_area": str,      # "full_body" | "upper_body" | "lower_body" | "core"
                "exercises": [          # danh sách bài tập
                    {"name": str, "sets": int, "reps": str, "rest_seconds": int}
                ],
                "warmup": str,
                "cooldown": str,
                "notes": str,
            }
        ],
        "generated_by": "offline_fallback",
    }

    Không có circular import: chỉ dùng stdlib + models constants (nếu có sẵn).
    """
    import random

    # Xác định loop tập trung theo goal
    goal_focus_cycle = {
        "giam_can": ["full_body", "cardio_full_body", "core", "full_body", "cardio_full_body"],
        "tang_co": ["upper_body", "lower_body", "full_body", "upper_body", "lower_body"],
        "can_bang": ["full_body", "upper_body", "lower_body", "core", "full_body"],
    }.get(goal, ["full_body"] * sessions_per_week)

    # Đảm bảo đủ số buổi
    focus_areas = []
    for i in range(sessions_per_week):
        focus_areas.append(goal_focus_cycle[i % len(goal_focus_cycle)])

    # Bài tập mẫu theo focus area (không phụ thuộc thực phẩm/dinh dưỡng)
    exercise_pool = {
        "full_body": [
            {"name": "Squat", "sets": 3, "reps": "10-12", "rest_seconds": 60},
            {"name": "Push-up", "sets": 3, "reps": "8-12", "rest_seconds": 60},
            {"name": "Row (đèn/tầm cỔ)", "sets": 3, "reps": "10-12", "rest_seconds": 60},
            {"name": "Plank", "sets": 3, "reps": "30-45 giây", "rest_seconds": 45},
        ],
        "upper_body": [
            {"name": "Push-up", "sets": 3, "reps": "10-15", "rest_seconds": 60},
            {"name": "Dip (ghế)", "sets": 3, "reps": "8-12", "rest_seconds": 60},
            {"name": "Bicep curl (chai nước)", "sets": 3, "reps": "12-15", "rest_seconds": 45},
            {"name": "Shoulder press", "sets": 3, "reps": "10-12", "rest_seconds": 60},
        ],
        "lower_body": [
            {"name": "Squat", "sets": 4, "reps": "12-15", "rest_seconds": 60},
            {"name": "Lunge", "sets": 3, "reps": "10 mỗi chân", "rest_seconds": 60},
            {"name": "Glute bridge", "sets": 3, "reps": "15-20", "rest_seconds": 45},
            {"name": "Calf raise", "sets": 3, "reps": "15-20", "rest_seconds": 45},
        ],
        "core": [
            {"name": "Plank", "sets": 3, "reps": "45-60 giây", "rest_seconds": 45},
            {"name": "Crunch", "sets": 3, "reps": "15-20", "rest_seconds": 45},
            {"name": "Leg raise", "sets": 3, "reps": "10-15", "rest_seconds": 45},
            {"name": "Bird-dog", "sets": 3, "reps": "10 mỗi bên", "rest_seconds": 45},
        ],
        "cardio_full_body": [
            {"name": "Jumping jack", "sets": 3, "reps": "30 giây", "rest_seconds": 30},
            {"name": "Mountain climber", "sets": 3, "reps": "20-30", "rest_seconds": 45},
            {"name": "Burpee (tuỳ chọn)", "sets": 3, "reps": "6-10", "rest_seconds": 60},
            {"name": "High knees", "sets": 3, "reps": "30 giây", "rest_seconds": 45},
        ],
    }

    rng = random.Random(seed)
    sessions = []
    for idx, focus in enumerate(focus_areas, start=1):
        pool = exercise_pool.get(focus, exercise_pool["full_body"])
        # Lấy deterministically theo seed: chọn hết pool, xoay nhẹ theo seed
        order = list(range(len(pool)))
        rng.shuffle(order)
        exercises = [pool[i] for i in order[: min(4, len(pool))]]
        sessions.append(
            {
                "session_index": idx,
                "focus_area": focus,
                "exercises": exercises,
                "warmup": "Đi bộ nhẹ + kéo giãn các khớp 5-7 phút",
                "cooldown": "Kéo giãn statis 5 phút, hít thở sâu",
                "notes": "Tập theo sức khả năng, ngừng nếu đau không thường.",
            }
        )

    return {
        "goal": goal,
        "sessions_per_week": sessions_per_week,
        "session_minutes": session_minutes,
        "seed": seed,
        "sessions": sessions,
        "generated_by": "offline_fallback",
    }


# ------------------------------------------------------------------ QR & token
def _ser(salt):
    from itsdangerous import URLSafeTimedSerializer
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=salt)


def member_token(user):
    return "VFM." + _ser("member-qr").dumps({"u": user.id})


def parse_member_token(raw):
    """Nhận mã QR cá nhân hoặc mã hội viên gõ tay (HV-102). Trả User hoặc None."""
    raw = (raw or "").strip()
    _, separator, payload = raw.partition(".")
    if separator:
        from itsdangerous import BadSignature
        try:
            return db.session.get(User, _ser("member-qr").loads(payload)["u"])
        except (BadSignature, KeyError):
            return None
    code = raw.upper().replace(" ", "")
    if re.fullmatch(r"HV\d+", code):
        code = "HV-" + code[2:]
    return User.query.filter_by(member_code=code, role="member").first()


def shift_token(shift):
    return _ser("shift-qr").dumps({"s": shift.id, "d": date.today().isoformat()})


def parse_shift_token(token, max_age=180):
    from itsdangerous import BadSignature
    try:
        data = _ser("shift-qr").loads(token, max_age=max_age)
    except BadSignature:
        return None
    if data.get("d") != date.today().isoformat():
        return None
    return db.session.get(Shift, data["s"])


def qr_svg(data, scale=6, dark="#111827"):
    import segno
    return segno.make(data, error="m").svg_inline(scale=scale, dark=dark, light=None, border=1)


def grant_voucher(owner, by, title, percent, message="", days=30):
    v = Voucher(owner_id=owner.id, granted_by_id=by.id, title=title, percent=percent, message=message[:300],
                expires_on=date.today() + timedelta(days=days))
    db.session.add(v)
    notify(owner.id, f"{by.full_name} gửi bạn quà: {title} (-{percent}%)", "/app/rewards", "redeem")
    return v
