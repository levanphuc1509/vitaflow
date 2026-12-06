"""Lớp nghiệp vụ: hạng, streak, điểm danh, gia hạn, chat, thực đơn AI."""
import json
import random
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import current_app
from sqlalchemy import and_, func, or_

from extensions import db
from backend.media_sync import (
    FEED_SHOWCASE_ITEMS,
    HV102_PROGRESS_MILESTONES,
    PROGRESS_SLOT_LABELS,
    USER_MEDIA_ASSETS,
    enrich_legacy_posts_for_view,
    media_asset_url,
    personal_gallery_for,
    progress_photos_for,
    resolve_external_or_static_path,
    resolve_user_media_key,
    supplemental_demo_messages,
    user_avatar_url,
    user_cover_url,
)
from models import (CoachShiftRequest, ConsultationLead, DeviceToken, ReceptionRequest, Report, ShiftOverride, TrainingSession, UserBlock,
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


def body_trend_series(user_id, source=None):
    """Chuỗi số đo theo thời gian, giữ nguyên lịch sử (không ghi đè).

    Trả về list dict đã sắp xếp theo (day, id). source=None trả mọi nguồn;
    source='manual'/'device'/'estimate' lọc theo nguồn đo.
    """
    q = BodyRecord.query.filter_by(user_id=user_id)
    if source:
        q = q.filter_by(source=source)
    recs = q.order_by(BodyRecord.day, BodyRecord.id).all()
    return [
        {
            "id": r.id,
            "day": r.day,
            "measured_at": r.measured_at,
            "weight_kg": r.weight_kg,
            "bust_cm": r.bust_cm,
            "waist_cm": r.waist_cm,
            "hip_cm": r.hip_cm,
            "source": r.source,
            "whr": r.whr,
            "whtr": r.whtr,
            "body_fat": r.body_fat,
            "lbm_kg": r.lbm_kg,
        }
        for r in recs
    ]


# ------------------------------------------------------------------ hạng
def body_trend_hints(user_id, source=None, goal=None, ai_consent=True):
    """Goi y co giai thich tu chuoi xu huong so do.

    - Khong tu dong doi muc tieu calo (calorie_target_change=None).
    - Khong suy dien gioi tinh mac dinh.
    - Fallback an toan khi thieu du lieu hoac tat consent.
    """
    if not ai_consent:
        return {"hints": [{"key": "consent_off", "text": "Bat consent de nhan goi y AI.",
                           "applies_when": "ai_consent=False"}],
                "calorie_target_change": None, "requires_confirmation": True,
                "note": "Fallback offline: khong gui du lieu."}
    series = body_trend_series(user_id, source=source)
    hints = []
    if len(series) < 2:
        hints.append({"key": "need_more_data",
                      "text": "Can it nhat 2 ban ghi so do de xem xu huong.",
                      "applies_when": "Thieu du lieu lich su"})
        return {"hints": hints, "calorie_target_change": None,
                "requires_confirmation": True,
                "note": "Tham khao, khong chan doan y khoa."}
    first, last = series[0], series[-1]
    if first.get("weight_kg") and last.get("weight_kg"):
        dw = round(last["weight_kg"] - first["weight_kg"], 1)
        if dw <= -1:
            hints.append({"key": "weight_down", "text": f"Can nang giam {abs(dw)} kg trong ky.",
                          "applies_when": "So sanh ban ghi dau/cuoi"})
        elif dw >= 1:
            hints.append({"key": "weight_up", "text": f"Can nang tang {dw} kg trong ky.",
                          "applies_when": "So sanh ban ghi dau/cuoi"})
    if last.get("source") == "device" and last.get("body_fat") is not None:
        hints.append({"key": "composition_ok",
                      "text": "Co du lieu ty le mo tu thiet bi do (tham khao).",
                      "applies_when": "source=device"})
    if goal == "tang_co":
        hints.append({"key": "protein_spread", "text": "Chia deu dam 3-4 bua, co bua phu sau tap.",
                      "applies_when": "Muc tieu tang co do nguoi dung chon"})
    if not hints:
        hints.append({"key": "stable", "text": "Chi so on dinh; tiep tuc theo doi.",
                      "applies_when": "Khong co thay doi dang ke"})
    return {"hints": hints, "calorie_target_change": None,
            "requires_confirmation": True,
            "note": "Tham khao, khong chan doan y khoa."}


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
        q = q.filter(Post.kind.in_(["notice", "event", "promo"]))
    elif filter_kind == "coach":
        coach_ids = db.session.query(User.id).filter_by(role="coach")
        q = q.filter(or_(Post.user_id.in_(coach_ids), Post.kind.in_(["praise", "tip"])))
    elif filter_kind == "member":
        member_ids = db.session.query(User.id).filter_by(role="member")
        q = q.filter(Post.user_id.in_(member_ids))
    elif filter_kind == "students" and viewer.role == "coach":
        student_ids = db.session.query(User.id).filter_by(role="member", coach_id=viewer.id)
        mgr_ids = db.session.query(User.id).filter_by(role="manager")
        q = q.filter(or_(Post.user_id.in_(student_ids), Post.user_id == viewer.id, Post.user_id.in_(mgr_ids)))
    posts = q.order_by(Post.pinned.desc(), Post.created_at.desc(), Post.id.desc()).limit(limit).all()
    enriched = enrich_legacy_posts_for_view(posts, viewer)
    enriched.sort(key=lambda p: (1 if getattr(p, "pinned", False) else 0, getattr(p, "created_at", datetime.min), getattr(p, "id", 0)), reverse=True)
    return enriched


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
            "role": m.sender.role, "initials": m.sender.initials,
            "avatar": user_avatar_url(m.sender) or "",
            "body": m.body or "", "image": m.image_url,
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
    if u.cover_url:
        media_urls.add(u.cover_url)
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
    BodyRecord.query.filter_by(evaluated_by_id=uid).update({"evaluated_by_id": None})
    CoachShiftRequest.query.filter_by(handled_by_id=uid).update({"handled_by_id": None})
    CoachShiftRequest.query.filter_by(substitute_coach_id=uid).update({"substitute_coach_id": None})
    CoachShiftRequest.query.filter_by(coach_id=uid).delete(synchronize_session=False)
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


_NEG_TRIGGERS = ("dị ứng", "kiêng", "không ăn", "không dùng", "không ", "tránh", "bỏ ", "hạn chế", "cữ ", "ghét", "ít ")
_POS_TRIGGERS = ("thích", "ưa", "ưu tiên", "muốn ăn", "muốn ", "thèm", "hay ăn")
_FOOD_SYNONYMS = {
    "hải sản": ("hải sản", "tôm", "cua", "cá", "mực", "nghêu", "ngao", "sò", "hàu", "bạch tuộc", "ốc"),
    "đậu phộng": ("đậu phộng", "lạc"),
    "lạc": ("đậu phộng", "lạc"),
    "sữa": ("sữa", "phô mai", "sữa chua", "bơ sữa"),
    "lactose": ("sữa", "phô mai", "sữa chua"),
    "trứng": ("trứng", "ốp la"),
    "bò": ("bò",),
    "heo": ("heo", "lợn", "sườn", "thịt ba chỉ", "giò", "chả lụa"),
    "lợn": ("heo", "lợn", "sườn"),
    "gà": ("gà",),
    "cay": ("cay", "ớt", "sa tế", "thái", "tiêu"),
    "dầu mỡ": ("chiên", "rán", "quay", "xào"),
    "chiên": ("chiên", "rán"),
    "đậu nành": ("đậu hũ", "đậu phụ", "đậu nành", "tàu hũ"),
}


def parse_food_notes(food_notes):
    """Phân tích ghi chú ăn uống (dị ứng / kiêng / sở thích cá nhân) thành từ khóa lọc thực đơn."""
    raw = (food_notes or "").strip().lower()
    if not raw:
        return {"exclude_terms": set(), "exclude_cats": set(), "prefer_terms": set()}
    clauses = [c.strip(" +•-") for c in re.split(r"[,;.\n/]+", raw) if c.strip(" +•-")]
    exclude_terms, exclude_cats, prefer_terms = set(), set(), set()
    mode = "prefer"  # mặc định nếu người dùng gõ tên món (VD chip '+ Khoai lang') là sở thích
    for clause in clauses:
        has_neg = any(t in clause for t in _NEG_TRIGGERS)
        has_pos = any(t in clause for t in _POS_TRIGGERS)
        if has_neg:
            mode = "exclude"
        elif has_pos:
            mode = "prefer"
        cleaned = clause
        for trig in (*_NEG_TRIGGERS, *_POS_TRIGGERS, "ăn", "món", "đồ", "thực phẩm", "với", "bị"):
            cleaned = cleaned.replace(trig, " ")
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:
            continue
        target_set = exclude_terms if mode == "exclude" else prefer_terms
        matched_syn = False
        for key, syns in _FOOD_SYNONYMS.items():
            if key in clause or key in cleaned:
                matched_syn = True
                if mode == "exclude" and key == "hải sản":
                    exclude_cats.add("Hải sản")
                target_set.update(syns)
        if not matched_syn and len(cleaned) >= 2:
            target_set.add(cleaned)
    prefer_terms -= exclude_terms
    return {"exclude_terms": exclude_terms, "exclude_cats": exclude_cats, "prefer_terms": prefer_terms}


def _filter_catalog_foods(foods, dietary_preferences=(), food_notes=""):
    from ai_engine.dietary import DIETARY_OPTIONS
    allowed_categories = DIETARY_OPTIONS["vegetarian"]["categories"] if "vegetarian" in dietary_preferences else None
    parsed = parse_food_notes(food_notes)
    ex_terms, ex_cats, pref_terms = parsed["exclude_terms"], parsed["exclude_cats"], parsed["prefer_terms"]

    filtered = []
    for f in foods:
        cat = f.get("TheLoai", "")
        name_l = f.get("TenMon", "").lower()
        if allowed_categories is not None and cat not in allowed_categories:
            continue
        if cat in ex_cats:
            continue
        if ex_terms and any(term in name_l for term in ex_terms):
            continue
        filtered.append(f)

    # Nếu bộ lọc quá chặt làm rỗng toàn bộ danh mục, giữ lại nhóm rau củ / tinh bột an toàn
    if not filtered:
        filtered = [f for f in foods if allowed_categories is None or f.get("TheLoai") in allowed_categories] or list(foods)
    return filtered, pref_terms


def offline_menu(stats, seed, dietary_preferences=(), food_notes=""):
    """Thực đơn dự phòng (không cần API): chọn món theo nhóm thực phẩm, lọc dị ứng/kiêng & ưu tiên sở thích."""
    from ai_engine import rag
    from ai_engine.dietary import DIETARY_OPTIONS

    foods = rag.get_food_catalog()
    filtered_foods, pref_terms = _filter_catalog_foods(foods, dietary_preferences, food_notes)
    allowed_categories = DIETARY_OPTIONS["vegetarian"]["categories"] if "vegetarian" in dietary_preferences else None

    by_cat = {}
    for f in filtered_foods:
        by_cat.setdefault(f["TheLoai"], []).append(f)
    rnd = random.Random(seed)
    plan = {"bua_sang": (0.28, ["Món nước", "Trái cây"]),
            "bua_trua": (0.40, ["Tinh bột", "Mặn", "Rau củ"]),
            "bua_toi": (0.32, ["Tinh bột", "Hải sản" if by_cat.get("Hải sản") else "Mặn", "Rau củ"])}
    if allowed_categories is not None:
        plan = {"bua_sang": (0.28, ["Chay", "Tinh bột", "Trái cây"]),
                "bua_trua": (0.40, ["Tinh bột", "Chay", "Rau củ"]),
                "bua_toi": (0.32, ["Tinh bột", "Chay", "Rau củ"])}
    target = stats["calo_muc_tieu"] if stats else None
    menu = {}
    used_names = set()
    for key, (share, cats) in plan.items():
        picks = []
        for c in cats:
            pool = [item for item in by_cat.get(c, []) if item["TenMon"] not in used_names] or by_cat.get(c, [])
            if not pool:
                continue
            pref_pool = [item for item in pool if pref_terms and any(pt in item["TenMon"].lower() for pt in pref_terms)]
            chosen = rnd.choice(pref_pool) if (pref_pool and rnd.random() < 0.75) else rnd.choice(pool)
            used_names.add(chosen["TenMon"])
            picks.append(chosen)
        if not picks and filtered_foods:
            picks = [rnd.choice(filtered_foods)]
        base = sum(float(p["Calo"]) for p in picks) or 1
        k = max(0.6, min(1.5, target * share / base)) if target else 1.0
        menu[key] = [{"ten_mon": p["TenMon"], "dinh_luong_g": round(_grams(p["TenMon"]) * k),
                      "calo": round(float(p["Calo"]) * k)} for p in picks]
    return menu


def generate_menu(stats, dietary_preferences, seed, fresh=False, allow_ai=False, food_notes=""):
    """Gọi Gemini nếu có key; lỗi/không có key thì dùng thực đơn offline. Trả (menu, meta)."""
    import os
    from ai_engine.dietary import normalize_preferences

    preferences = normalize_preferences(dietary_preferences)
    if allow_ai and stats and (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip():
        try:
            from ai_engine import llm, rag
            if food_notes and food_notes.strip():
                foods = rag.get_food_catalog()
                filtered_foods, pref_terms = _filter_catalog_foods(foods, preferences, food_notes)
                allowed = {f["TenMon"] for f in filtered_foods}
                lines = []
                for f in filtered_foods:
                    star = " [ƯU TIÊN SỞ THÍCH]" if pref_terms and any(pt in f["TenMon"].lower() for pt in pref_terms) else ""
                    lines.append(
                        f"- {f['TenMon']} | nhóm={f['TheLoai']} | {f['Calo']} kcal | "
                        f"P={f['Protein']}g C={f['Carb']}g F={f['Fat']}g{star}"
                    )
                ctx = "\n".join(lines)
            else:
                ctx, allowed = rag.get_prompt_catalog()
            return llm.generate_menu(stats, ctx, preferences, allowed_food_names=allowed, fresh=fresh, return_meta=True)
        except Exception as exc:  # noqa: BLE001
            current_app.logger.warning("Gemini lỗi, dùng thực đơn offline: %s", exc)
    menu = offline_menu(stats, seed, preferences, food_notes=food_notes)
    return menu, {"cached": False, "model": "offline", "seconds": 0.0}


def similar_food(name, calo, dietary_preferences=(), food_notes=""):
    """Món tương đương: cùng nhóm, calo gần nhất, khác tên, tôn trọng ăn chay & đồ kiêng/dị ứng."""
    from ai_engine import rag
    foods = rag.get_food_catalog()
    filtered_foods, pref_terms = _filter_catalog_foods(foods, dietary_preferences, food_notes)
    cur = next((f for f in foods if f["TenMon"] == name), None)
    pool = [f for f in filtered_foods if f["TenMon"] != name and (not cur or f["TheLoai"] == cur["TheLoai"])]
    if not pool:
        pool = [f for f in filtered_foods if f["TenMon"] != name]
    if not pool:
        return None
    pool.sort(key=lambda f: (
        0 if (pref_terms and any(pt in f["TenMon"].lower() for pt in pref_terms)) else 1,
        abs(float(f["Calo"]) - float(calo)),
    ))
    f = random.choice(pool[:3])
    return {"ten_mon": f["TenMon"], "dinh_luong_g": _grams(f["TenMon"]), "calo": round(float(f["Calo"]))}


def today_menu(user_id):
    return MenuHistory.query.filter_by(user_id=user_id, day=date.today()).order_by(MenuHistory.id.desc()).first()


def today_training(user_id):
    return TrainingSession.query.filter_by(user_id=user_id, day=date.today()).order_by(TrainingSession.id.desc()).first()


def review_menu(menu_id, coach, action, note=None):
    """Coach duyet/tra lai/bo qua ke hoach dinh duong.

    Chi cho phep neu hoc vien thuoc Coach phu trach va co coach_share_consent.
    Khong xoa/ghi de lich su; tao audit qua Notification.
    """
    from models import MenuHistory, User
    menu = MenuHistory.query.get(menu_id)
    if not menu:
        return None, "not_found"
    member = User.query.get(menu.user_id)
    if not member or member.coach_id != coach.id or member.role != "member":
        return None, "forbidden"
    if not member.coach_share_consent:
        return None, "consent_off"
    if action not in ("approve", "reject", "skip"):
        return None, "bad_action"
    menu.status = {"approve": "approved", "reject": "rejected", "skip": "skipped"}[action]
    menu.reviewed_by_id = coach.id
    menu.reviewed_at = datetime.now()
    menu.version = (menu.version or 1) + 0
    db.session.commit()
    # audit notification to member
    try:
        notify(member.id, f"Coach da {action} ke hoach dinh duong.", url="/app/nutrition")
    except Exception:
        pass
    return menu, "ok"


def parse_training_exercises(ts, day_idx=None):
    """Trích xuất danh sách bài tập từ TrainingSession.plan_data (hỗ trợ cả lịch 7 ngày week_days)."""
    if not ts or not ts.plan_data:
        return []
    try:
        data = json.loads(ts.plan_data)
    except (ValueError, TypeError):
        return []
    items = []
    if isinstance(data.get("week_days"), list) and data["week_days"]:
        idx = day_idx if day_idx is not None else (ts.day.weekday() if ts.day else date.today().weekday())
        day_obj = next((d for d in data["week_days"] if d.get("day_index") == idx), None) or data["week_days"][idx % len(data["week_days"])]
        items = day_obj.get("exercises") or []
    if not items:
        items = data.get("main_exercises") or []
    if not items and data.get("sessions"):
        items = data["sessions"][0].get("exercises") or []
    completed_set = set(data.get("completed") or [])
    out = []
    for i, ex in enumerate(items[:6]):
        sets = ex.get("sets", "")
        reps = ex.get("reps") or ex.get("duration") or ""
        sets_str = f"{sets} hiệp × {reps}".strip(" ×") if (reps and "×" not in str(sets)) else str(sets or reps)
        ex_key = ex.get("key") or f"d{ts.day.weekday() if ts.day else 0}_e{i}"
        out.append({
            "key": ex_key,
            "name": ex.get("name", "Bài tập"),
            "sets": sets_str,
            "caution": ex.get("caution") or ex.get("cue") or ex.get("focus") or "Giữ nhịp thở đều, kiểm soát chuyển động.",
            "alt_name": ex.get("alt_name") or "Glute Bridge / Cat-Cow nhẹ khớp",
            "alt_sets": ex.get("alt_sets") or "3×12-15",
            "done": bool(ex.get("done") or ex_key in completed_set),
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


WEEKDAY_FULL = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ Nhật")
WEEKDAY_SHORT = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")


def _load_exercise_catalog():
    cat_path = Path(current_app.root_path) / "data" / "exercise_catalog.json"
    if not cat_path.is_file():
        return [], []
    try:
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        return cat.get("gym_strength", []), cat.get("home_bodyweight_cardio_mobility", [])
    except (OSError, ValueError):
        return [], []


def build_7day_workout_plan(user, session_type="strength", focus_area=None, duration_minutes=45,
                            equipment=None, location="gym", notes="", allow_ai=False, fresh=False):
    """Xây dựng lịch tập 7 ngày (Thứ 2 -> Chủ Nhật) cá nhân hoá trực tiếp từ:
    - Độ tuổi, Cân nặng, Chiều cao (BMI)
    - Số đo 3 vòng Ngực - Eo - Mông (WHR, WHtR) & Giới tính (formula_parameter)
    - Mục tiêu, Mức vận động, Chế độ ăn chay & Lưu ý bữa ăn/khớp.
    Trả (plan_dict, meta).
    """
    import os
    from ai_engine import body_metrics

    prof = user.health_profile
    body_stats = calculate_physical_indices(user.id)
    last_body = body_stats.get("last")
    age = (prof.age if prof and prof.age else 28)
    weight = (last_body.weight_kg if last_body and last_body.weight_kg else (prof.weight_kg if prof else 55.0))
    height = (last_body.height_cm if last_body and last_body.height_cm else (prof.height_cm if prof else 160.0))
    sex_param = "male" if (prof and prof.formula_parameter == "plus_5") else ("female" if (prof and prof.formula_parameter == "minus_161") else None)
    goal = (prof.fitness_goal if prof and prof.fitness_goal else "giam_can")
    activity = (prof.activity_level if prof and prof.activity_level else "vua")
    veg = False
    if prof and prof.dietary_preferences:
        try:
            veg = "vegetarian" in json.loads(prof.dietary_preferences)
        except (TypeError, ValueError):
            veg = False

    bmi_val = round(weight / ((height / 100.0) ** 2), 1) if (weight and height) else None
    whr_val = body_stats.get("whr")
    whtr_val = body_stats.get("whtr")
    high_waist = bool((whtr_val and whtr_val >= 0.5) or (whr_val and sex_param == "female" and whr_val >= 0.85) or (whr_val and sex_param == "male" and whr_val >= 0.90))
    protect_joints = bool(age >= 45 or (bmi_val and bmi_val >= 27.5) or (notes and any(k in notes.lower() for k in ("gối", "lưng", "vai", "khớp", "cổ tay"))))

    gym_pool, home_pool = _load_exercise_catalog()
    is_gym = (location or "gym").lower() in ("gym", "phòng tập", "phong tap")
    all_ex = (gym_pool + home_pool) if is_gym else (home_pool + gym_pool)
    safe_alts = [e for e in home_pool if e.get("knee_friendly") and e.get("back_friendly")]

    # Lựa chọn khung lịch 7 ngày theo Giới tính + Số đo 3 vòng + Mục tiêu + Mức vận động
    base_min = duration_minutes or (35 if activity == "nhe" else 50 if activity == "nhieu" else 45)
    if age >= 50:
        base_min = min(base_min, 40)

    if high_waist or goal == "giam_can":
        day_templates = [
            ("lower_body", "strength", "Mông Đùi & Siết Eo Trọng Tâm", base_min),
            ("full_body", "cardio", "Đốt Mỡ Zone 2 & Tim Mạch Nhẹ Khớp", max(30, base_min - 5)),
            ("upper_body", "strength", "Lưng Vai Thon Gọn & Tư Thế", base_min - 5),
            ("core", "mobility", "Phục Hồi Cột Sống & Giãn Cơ Sâu", 30),
            ("lower_body", "strength", "Mông Căng Tròn & Bụng Dưới", base_min),
            ("full_body", "cardio", "Toàn Thân Đốt Mỡ S-Line" if sex_param != "male" else "Toàn Thân Đốt Mỡ & Core", base_min + 5),
            ("full_body", "mobility", "Nghỉ Ngơi Chủ Động & Đi Bộ Nhẹ", 25),
        ]
    elif goal == "tang_co":
        day_templates = [
            ("lower_body" if sex_param != "male" else "upper_body", "strength",
             "Thân Dưới Sức Mạnh (Mông - Đùi)" if sex_param != "male" else "Thân Trên Đẩy - Kéo (Ngực - Lưng)", base_min + 5),
            ("upper_body" if sex_param != "male" else "lower_body", "strength",
             "Lưng Vai Săn Chắc & Core" if sex_param != "male" else "Chân - Đùi Sau & Core", base_min),
            ("full_body", "mobility", "Giãn Cơ Linh Hoạt & Phục Hồi Khớp", 30),
            ("lower_body", "strength", "Cô Lập Cơ Mông & Đùi Sau", base_min + 5),
            ("upper_body", "strength", "Thân Trên Săn Chắc & Tay Vai", base_min),
            ("core", "strength", "Ổn Định Core & Thể Lực Chung", max(35, base_min - 5)),
            ("full_body", "mobility", "Nghỉ Phục Hồi Cơ & Hít Thở Sâu", 25),
        ]
    else:
        day_templates = [
            ("lower_body", "strength", "Thân Dưới Cân Bằng & Vòng 3", base_min),
            ("upper_body", "strength", "Mở Vai Lưng Thẳng & Core", max(35, base_min - 5)),
            ("core", "mobility", "Giãn Cơ Pilates & Linh Hoạt Hông", 35),
            ("full_body", "cardio", "Tim Mạch Bền Bỉ Zone 2", max(30, base_min - 5)),
            ("lower_body", "strength", "Săn Chắc Đùi - Eo - Hông", base_min),
            ("upper_body", "strength", "Toàn Thân Linh Hoạt & Core", base_min),
            ("full_body", "mobility", "Thư Giãn Phục Hồi Cuối Tuần", 25),
        ]

    if activity == "nhe":
        # Giảm tải ngày Thứ 3 và Thứ 6 thành phục hồi nhẹ cho người mới / ít buổi
        day_templates[1] = ("core", "mobility", "Vận Động Nhẹ & Giãn Cơ Văn Phòng", 25)
        day_templates[5] = ("full_body", "cardio", "Đi Bộ Nhịp Đều Đốt Năng Lượng", 30)

    def _pick_day_exercises(d_idx, f_area, s_type):
        candidates = [
            e for e in all_ex
            if e.get("type") == s_type and (e.get("focus") == f_area or f_area == "full_body")
            and (not protect_joints or (e.get("knee_friendly", True) and e.get("back_friendly", True)))
        ]
        if len(candidates) < 3:
            candidates = [e for e in all_ex if e.get("type") == s_type] + [e for e in all_ex if e.get("focus") == f_area]
        if not candidates:
            candidates = list(all_ex)
        # Xoay danh sách theo ngày để 7 ngày đa dạng không lặp y hệt nhau
        rot = (d_idx * 2 + (user.id or 0)) % max(1, len(candidates))
        ordered = candidates[rot:] + candidates[:rot]
        seen, picked = set(), []
        for ex in ordered:
            if ex["name"] in seen:
                continue
            seen.add(ex["name"])
            alt = next((a for a in safe_alts if a["name"] != ex["name"] and a.get("focus") == ex.get("focus")), None) or (safe_alts[d_idx % len(safe_alts)] if safe_alts else ex)
            caution = ex.get("caution") or ex.get("cue") or "Giữ nhịp thở đều."
            if veg and s_type == "strength" and len(picked) == 0:
                caution = f"{caution} • Bổ sung đạm thực vật sau tập."
            picked.append({
                "key": f"d{d_idx}_e{len(picked)}",
                "name": ex["name"],
                "sets": ex.get("sets", "3×12"),
                "caution": caution,
                "alt_name": alt["name"],
                "alt_sets": alt.get("sets", "3×12-15"),
                "done": False,
            })
            if len(picked) == 3:
                break
        return picked

    week_days = []
    for idx, (f_area, s_type, subtitle, mins) in enumerate(day_templates):
        week_days.append({
            "day_index": idx,
            "short": WEEKDAY_SHORT[idx],
            "label": WEEKDAY_FULL[idx],
            "title": f"{WEEKDAY_FULL[idx]} • {subtitle} ({mins} phút)",
            "subtitle": subtitle,
            "session_type": s_type,
            "focus_area": f_area,
            "duration_minutes": mins,
            "exercises": _pick_day_exercises(idx, f_area, s_type),
        })

    meta = {"model": "offline", "cached": False, "seconds": 0.0}
    if allow_ai and getattr(user, "ai_consent", False) and (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip():
        try:
            from ai_engine import llm
            t_hints = body_metrics.training_hints(
                {"whtr": {"level": "tăng" if high_waist else "trong ngưỡng"}, "whr": None},
                notes=notes or "",
            )
            age_band = "18-34" if age < 35 else "35-49" if age < 50 else "50+"
            ai_res, ai_meta = llm.generate_weekly_workout(
                {
                    "age_band": age_band,
                    "sex_label": sex_param or "unspecified",
                    "goal": goal,
                    "activity": activity,
                    "bmi": bmi_val,
                    "whr": whr_val,
                    "whtr": whtr_val,
                    "vegetarian": veg,
                    "joints": t_hints.get("joints", []),
                },
                all_ex,
                fresh=fresh,
            )
            for d_item in ai_res.get("days", []):
                di = int(d_item.get("day_index", -1))
                if 0 <= di < 7 and d_item.get("exercises"):
                    target_day = week_days[di]
                    if d_item.get("title"):
                        target_day["title"] = str(d_item["title"])[:120]
                    new_exs = []
                    for ei, raw_ex in enumerate(d_item["exercises"][:4]):
                        alt = safe_alts[(di + ei) % len(safe_alts)] if safe_alts else {"name": "Glute Bridge", "sets": "3×15"}
                        new_exs.append({
                            "key": f"d{di}_e{ei}",
                            "name": str(raw_ex.get("name") or "Bài tập"),
                            "sets": str(raw_ex.get("sets") or "3×12"),
                            "caution": str(raw_ex.get("caution") or "Kiểm soát nhịp độ an toàn."),
                            "alt_name": alt["name"],
                            "alt_sets": alt.get("sets", "3×12-15"),
                            "done": False,
                        })
                    if new_exs:
                        target_day["exercises"] = new_exs
            meta = ai_meta
        except Exception as exc:  # noqa: BLE001
            current_app.logger.warning("Gemini weekly workout lỗi, dùng lịch 7 ngày chuẩn: %s", exc)

    today_idx = date.today().weekday()
    today_plan = week_days[today_idx]
    if focus_area:
        matched_day = next((d for d in week_days if d["focus_area"] == focus_area), None)
        if matched_day:
            today_plan = matched_day

    plan = {
        "session_type": today_plan["session_type"] if not session_type else session_type,
        "focus_area": focus_area or today_plan["focus_area"],
        "duration_minutes": duration_minutes or today_plan["duration_minutes"],
        "frequency_per_week": 3 if activity == "nhe" else 6 if activity == "nhieu" else 5,
        "equipment": [e.strip() for e in (equipment or "").split(",") if e.strip()],
        "location": location or "gym",
        "notes": notes or "",
        "warmup": {"name": "Khởi động khớp động & mở hông vai", "duration": "6-8 phút"},
        "main_exercises": today_plan["exercises"],
        "cooldown": {"name": "Giãn cơ tĩnh & điều hoà nhịp thở", "duration": "5 phút"},
        "week_days": week_days,
        "completed": [],
        "personalization_summary": {
            "age": age,
            "sex": sex_param,
            "bmi": bmi_val,
            "whr": whr_val,
            "whtr": whtr_val,
            "high_waist_focus": high_waist,
            "joint_protected": protect_joints,
            "vegetarian": veg,
        },
    }
    return plan, meta


def generate_training_plan(user_id, session_type="strength", focus_area=None,
                           duration_minutes=None, equipment=None, location=None,
                           notes=None, allow_ai=True):
    """Tạo kế hoạch tập luyện cá nhân hoá 7 ngày độc lập thực đơn (kiểm tra ai_consent, có fallback offline)."""
    user = db.session.get(User, user_id)
    if not user:
        return {}, {"error": "User not found"}
    if not getattr(user, "ai_consent", False):
        allow_ai = False
    return build_7day_workout_plan(
        user=user,
        session_type=session_type or "strength",
        focus_area=focus_area,
        duration_minutes=duration_minutes or 45,
        equipment=equipment,
        location=location or "gym",
        notes=notes or "",
        allow_ai=allow_ai,
        fresh=True,
    )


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


def ai_coach_context(user):
    """Dựng đầy đủ dữ liệu hiển thị cho màn AI Coach Cá Nhân (dùng chung cho Member, Coach, Manager)."""
    from ai_engine import body_metrics
    from ai_engine.dietary import DIETARY_OPTIONS, normalize_preferences

    prof = user.health_profile
    last_body = body_summary(user.id)["last"]
    if not prof:
        prof = HealthProfile(
            age=26,
            height_cm=(last_body.height_cm if last_body and last_body.height_cm else 160.0),
            weight_kg=(last_body.weight_kg if last_body and last_body.weight_kg else 54.0),
            activity_level="vua",
            fitness_goal="giam_can",
            formula_parameter="minus_161",
            food_notes="",
        )
    sex_param = "male" if prof.formula_parameter == "plus_5" else ("female" if prof.formula_parameter == "minus_161" else None)
    body_map = {}
    if last_body:
        body_map = {
            "weight_kg": last_body.weight_kg,
            "height_cm": last_body.height_cm or prof.height_cm,
            "bust_cm": last_body.bust_cm,
            "waist_cm": last_body.waist_cm,
            "hip_cm": last_body.hip_cm,
            "body_fat": last_body.body_fat,
            "source": last_body.source,
        }
    elif prof.weight_kg and prof.height_cm:
        body_map = {"weight_kg": prof.weight_kg, "height_cm": prof.height_cm, "source": "manual"}

    bm_summary = body_metrics.summarize(body_map, sex_param=sex_param) if body_map else {
        "bmi": None, "whr": None, "whtr": None, "composition": None, "measurements": {}
    }
    stats = None
    if prof.formula_parameter and prof.bmr:
        stats = {
            "bmr": prof.bmr,
            "tdee": prof.tdee,
            "calo_muc_tieu": prof.target_calories,
            "macro": {"protein_g": prof.protein_g, "carb_g": prof.carb_g, "fat_g": prof.fat_g},
        }
    try:
        dietary_prefs = normalize_preferences(json.loads(prof.dietary_preferences or "[]"))
    except (ValueError, TypeError):
        dietary_prefs = ()

    ts = today_training(user.id)
    plan_json = {}
    if ts and ts.plan_data:
        try:
            plan_json = json.loads(ts.plan_data)
        except (ValueError, TypeError):
            plan_json = {}
    week_days = plan_json.get("week_days")
    if not week_days or len(week_days) != 7:
        default_plan, _ = build_7day_workout_plan(user, allow_ai=False)
        week_days = default_plan["week_days"]
    completed_set = set(plan_json.get("completed") or [])
    for d in week_days:
        for ex in d.get("exercises", []):
            ex["done"] = bool(ex.get("done") or ex.get("key") in completed_set)

    today_idx = date.today().weekday()
    exercises = week_days[today_idx]["exercises"]
    menu_row = today_menu(user.id)
    menu = json.loads(menu_row.menu_data) if menu_row and menu_row.menu_data else None
    logs = {l.meal_key: l for l in MealLog.query.filter_by(user_id=user.id, day=date.today()).all()}
    t_hints = body_metrics.training_hints(bm_summary, notes=ts.notes if ts else "")
    n_hints = body_metrics.nutrition_hints(bm_summary, goal=(prof.fitness_goal or "giam_can"))

    return {
        "prof": prof,
        "sex_choice": "male" if prof.formula_parameter == "plus_5" else "female",
        "stats": stats,
        "last_body": last_body,
        "bm_summary": bm_summary,
        "dietary_preferences": dietary_prefs,
        "dietary_options": DIETARY_OPTIONS,
        "is_vegetarian": "vegetarian" in dietary_prefs,
        "food_notes": prof.food_notes or "",
        "ts": ts,
        "week_days": week_days,
        "today_idx": today_idx,
        "exercises": exercises,
        "menu_row": menu_row,
        "menu": menu,
        "logs": logs,
        "training_hints": t_hints,
        "nutrition_hints": n_hints,
        "body_disclaimer": body_metrics.DISCLAIMER,
        "water": water_today(user.id),
        "goal": current_app.config["WATER_GOAL_ML"],
        "ai_consent": bool(user.ai_consent),
    }


def run_personal_ai_coach(user, form_data):
    """Xử lý form 4 hàng chuẩn của AI Coach:
    Hàng 1: age, weight, height
    Hàng 2: bust_cm, waist_cm, hip_cm (+ source)
    Hàng 3: sex (female/male -> Mifflin-St Jeor + WHO WHR) + goal + activity
    Hàng 4: vegetarian + food_notes (dị ứng / kiêng / sở thích)
    Cập nhật đồng bộ HealthProfile + BodyRecord + Thực đơn 3 bữa + Lịch tập 7 ngày.
    Trả (ok, message_or_error).
    """
    import time as _time
    from ai_engine import body_metrics
    from ai_engine.dietary import normalize_preferences
    from utils import float_or, int_or

    age = int_or(form_data.get("age"))
    weight = float_or(form_data.get("weight") or form_data.get("weight_kg"))
    height = float_or(form_data.get("height") or form_data.get("height_cm"))
    if not (age and 18 <= age <= 100 and weight and 25 <= weight <= 300 and height and 100 <= height <= 250):
        return False, "Vui lòng kiểm tra Độ tuổi (18–100), Cân nặng (25–300 kg) và Chiều cao (100–250 cm)."

    sex_raw = (form_data.get("sex") or "").strip().lower()
    f_param = form_data.get("formula_parameter")
    if sex_raw in ("male", "nam", "plus_5"):
        formula_parameter = "plus_5"
    elif sex_raw in ("female", "nu", "nữ", "minus_161"):
        formula_parameter = "minus_161"
    elif f_param in ("plus_5", "minus_161"):
        formula_parameter = f_param
    else:
        formula_parameter = "minus_161"

    goal_map = {"cut": "giam_can", "bulk": "tang_co", "keep": "can_bang"}
    act_map = {"light": "nhe", "mod": "vua", "high": "nhieu"}
    goal = goal_map.get(form_data.get("goal"), form_data.get("goal") or "giam_can")
    if goal not in ("giam_can", "tang_co", "can_bang"):
        goal = "giam_can"
    activity = act_map.get(form_data.get("activity"), form_data.get("activity") or "vua")
    if activity not in ("nhe", "vua", "nhieu"):
        activity = "vua"

    veg_checked = form_data.get("vegetarian") in ("1", "on", "true") or ("vegetarian" in form_data.getlist("dietary"))
    dietary_prefs = normalize_preferences(["vegetarian"] if veg_checked else [])
    food_notes = (form_data.get("food_notes") or "").strip()[:600]

    # Toggles consent nếu có gửi từ form
    if form_data.get("has_consent_toggles") == "1":
        new_ai = form_data.get("ai_consent") in ("1", "on", "true")
        if user.ai_consent and not new_ai:
            from ai_engine.llm import clear_cache
            clear_cache()
        user.ai_consent = new_ai
        if user.role == "member" and "coach_share_present" in form_data:
            user.coach_share_consent = form_data.get("coach_share_consent") in ("1", "on", "true")

    # Lưu BodyRecord với cân nặng, chiều cao và số đo 3 vòng
    source = (form_data.get("source") or "manual").strip().lower()
    if source not in ("manual", "device"):
        source = "manual"
    m_payload = {
        "weight_kg": weight,
        "height_cm": height,
        "bust_cm": form_data.get("bust_cm"),
        "waist_cm": form_data.get("waist_cm"),
        "hip_cm": form_data.get("hip_cm"),
        "source": source,
    }
    if source == "device" and form_data.get("body_fat"):
        m_payload["body_fat"] = form_data.get("body_fat")
    clean_m, m_errors = body_metrics.validate_measurements(m_payload)
    if m_errors:
        return False, next(iter(m_errors.values()))

    sex_p = "male" if formula_parameter == "plus_5" else "female"
    whr_res = body_metrics.whr(clean_m.get("waist_cm"), clean_m.get("hip_cm"), sex_p)
    whtr_res = body_metrics.whtr(clean_m.get("waist_cm"), height)
    comp_res = body_metrics.composition(clean_m["weight_kg"], height, clean_m.get("body_fat"), source)
    db.session.add(BodyRecord(
        user_id=user.id,
        day=date.today(),
        weight_kg=clean_m["weight_kg"],
        height_cm=height,
        bust_cm=clean_m.get("bust_cm"),
        waist_cm=clean_m.get("waist_cm"),
        hip_cm=clean_m.get("hip_cm"),
        body_fat=clean_m.get("body_fat"),
        body_fat_source="device" if comp_res else None,
        lbm_kg=comp_res["value"]["lbm_kg"] if comp_res else None,
        whr=whr_res["value"] if whr_res else None,
        whtr=whtr_res["value"] if whtr_res else None,
        source=source,
        measured_at=clean_m["measured_at"],
        note="Cập nhật từ AI Coach",
    ))

    # Tính toán dinh dưỡng theo chuẩn Mifflin-St Jeor
    try:
        stats = nutrition_stats(age, weight, height, activity, goal, formula_parameter)
    except ValueError as exc:
        return False, str(exc)

    prof = user.health_profile or HealthProfile(user_id=user.id)
    prof.age, prof.weight_kg, prof.height_cm = age, weight, height
    prof.activity_level, prof.fitness_goal = activity, goal
    prof.formula_parameter = formula_parameter
    prof.dietary_preferences = json.dumps(dietary_prefs)
    prof.food_notes = food_notes
    if stats:
        prof.bmr, prof.tdee, prof.target_calories = stats["bmr"], stats["tdee"], stats["calo_muc_tieu"]
        prof.protein_g, prof.carb_g, prof.fat_g = (stats["macro"][k] for k in ("protein_g", "carb_g", "fat_g"))
    if whr_res:
        prof.last_whr_calculation = str(whr_res["value"])
    if whtr_res:
        prof.last_whtr_calculation = str(whtr_res["value"])
    db.session.add(prof)
    db.session.flush()

    # Sinh Thực đơn 3 bữa (có lọc ăn chay + dị ứng/kiêng + ưu tiên sở thích)
    seed = f"{user.id}-{date.today()}-{_time.time()}"
    menu, meta_m = generate_menu(
        stats, dietary_prefs, seed=seed, fresh=True,
        allow_ai=bool(user.ai_consent), food_notes=food_notes,
    )
    prev_menu = today_menu(user.id)
    next_mver = (prev_menu.version + 1) if prev_menu else 1
    total_calo = stats["calo_muc_tieu"] if stats else sum(it["calo"] for ml in menu.values() for it in ml)
    db.session.add(MenuHistory(
        user_id=user.id,
        day=date.today(),
        title=f"Thực đơn cá nhân {date.today():%d/%m/%Y} (v{next_mver})",
        total_calo=round(total_calo),
        menu_data=json.dumps(menu, ensure_ascii=False),
        source="offline" if meta_m.get("model") == "offline" else "ai",
        version=next_mver,
        parent_menu_id=prev_menu.id if prev_menu else None,
    ))

    # Sinh Lịch tập 7 ngày trong tuần đồng bộ sang cả các ngày T2..CN
    plan, meta_t = build_7day_workout_plan(
        user=user,
        location="gym",
        notes=form_data.get("joint_notes") or "",
        allow_ai=bool(user.ai_consent),
        fresh=True,
    )
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    t_source = "offline" if meta_t.get("model") == "offline" else "ai"
    for d_item in plan["week_days"]:
        d_date = monday + timedelta(days=d_item["day_index"])
        prev_ts = TrainingSession.query.filter_by(user_id=user.id, day=d_date).order_by(TrainingSession.id.desc()).first()
        n_ver = (prev_ts.version + 1) if prev_ts else 1
        day_payload = dict(plan)
        day_payload["main_exercises"] = d_item["exercises"]
        db.session.add(TrainingSession(
            user_id=user.id,
            day=d_date,
            session_type=d_item["session_type"],
            focus_area=d_item["focus_area"],
            duration_minutes=d_item["duration_minutes"],
            location="gym",
            notes=form_data.get("joint_notes") or None,
            plan_data=json.dumps(day_payload, ensure_ascii=False),
            source=t_source,
            version=n_ver,
            is_template=bool(form_data.get("save_as_template") == "1"),
        ))

    db.session.commit()
    return True, "Đã phân tích chỉ số & cập nhật Thực đơn 3 bữa + Lịch tập 7 ngày phù hợp!"


def toggle_exercise_done(user, ex_key):
    ts = today_training(user.id)
    if not ts:
        plan, _ = build_7day_workout_plan(user, allow_ai=False)
        ts = TrainingSession(user_id=user.id, day=date.today(), session_type="strength",
                             duration_minutes=45, plan_data=json.dumps(plan, ensure_ascii=False), source="offline", version=1)
        db.session.add(ts)
    try:
        data = json.loads(ts.plan_data or "{}")
    except (ValueError, TypeError):
        data = {}
    completed = set(data.get("completed") or [])
    if ex_key in completed:
        completed.remove(ex_key)
        state = False
    else:
        completed.add(ex_key)
        state = True
    data["completed"] = sorted(completed)
    ts.plan_data = json.dumps(data, ensure_ascii=False)
    db.session.commit()
    return state, len(completed)


def swap_exercise_joint_safe(user, ex_key):
    ts = today_training(user.id)
    if not ts:
        plan, _ = build_7day_workout_plan(user, allow_ai=False)
        ts = TrainingSession(user_id=user.id, day=date.today(), session_type="strength",
                             duration_minutes=45, plan_data=json.dumps(plan, ensure_ascii=False), source="offline", version=1)
        db.session.add(ts)
    try:
        data = json.loads(ts.plan_data or "{}")
    except (ValueError, TypeError):
        data = {}
    swapped_to = None
    for d in data.get("week_days", []):
        for ex in d.get("exercises", []):
            if ex.get("key") == ex_key:
                old_name, old_sets = ex.get("name"), ex.get("sets")
                ex["name"] = ex.get("alt_name") or "Glute Bridge nhẹ khớp"
                ex["sets"] = ex.get("alt_sets") or "3×15"
                ex["alt_name"], ex["alt_sets"] = old_name, old_sets
                ex["caution"] = "Biến thể giảm áp lực khớp — chuyển động chậm, kiểm soát nhịp thở."
                swapped_to = ex
    for ex in data.get("main_exercises", []):
        if ex.get("key") == ex_key and swapped_to:
            ex.update(swapped_to)
    ts.plan_data = json.dumps(data, ensure_ascii=False)
    db.session.commit()
    return swapped_to


def ai_coach_quick_adjust(user, raw_msg):
    """Phản hồi & điều chỉnh nhanh với AI Coach (hỗ trợ cả mỏi khớp, ngày đèn đỏ, đổi món ăn)."""
    msg = (raw_msg or "").strip()[:300]
    if not msg:
        return "Hãy nhập tình trạng hôm nay (ví dụ: mỏi gối, đau lưng, muốn giảm tinh bột bữa tối...)."
    low = msg.lower()
    ts = today_training(user.id)
    if any(k in low for k in ("gối", "lưng", "vai", "cổ tay", "cổ chân", "đau", "mỏi")):
        if not ts:
            plan, _ = build_7day_workout_plan(user, notes=msg, allow_ai=False)
            ts = TrainingSession(user_id=user.id, day=date.today(), session_type="mobility",
                                 duration_minutes=35, notes=msg, plan_data=json.dumps(plan, ensure_ascii=False), source="offline", version=1)
            db.session.add(ts)
        else:
            ts.notes = ((ts.notes or "") + f" | {msg}").strip(" |")[:400]
            try:
                data = json.loads(ts.plan_data or "{}")
            except (ValueError, TypeError):
                data = {}
            today_idx = date.today().weekday()
            for d in data.get("week_days", []):
                if d.get("day_index") == today_idx:
                    for ex in d.get("exercises", []):
                        if ex.get("alt_name"):
                            ex["name"], ex["sets"] = ex["alt_name"], ex.get("alt_sets", "3×15")
                            ex["caution"] = "Đã tự động chuyển sang biến thể bảo vệ khớp theo phản hồi của bạn."
            ts.plan_data = json.dumps(data, ensure_ascii=False)
        db.session.commit()
        return f"Đã ghi nhận «{msg}»: AI Coach đã chuyển các bài hôm nay sang biến thể giảm tải khớp và hạ nhịp độ an toàn cho bạn!"

    if any(k in low for k in ("đèn đỏ", "kinh nguyệt", "đau bụng", "mệt", "thiếu ngủ")):
        if user.role == "member":
            user.period_mode = True
            db.session.commit()
        return "AI Coach đã ưu tiên chế độ Phục hồi nhẹ (Cat-Cow, Giãn hông ấm & hít thở sâu 20 phút) và gợi ý uống nước ấm, bổ sung thực phẩm giàu sắt hôm nay nhé!"

    if any(k in low for k in ("ăn", "món", "bữa", "calo", "tinh bột", "chay", "dị ứng", "kiêng")):
        prof = user.health_profile
        if prof and any(k in low for k in ("dị ứng", "kiêng", "không ăn", "thích")):
            prof.food_notes = ((prof.food_notes or "") + (", " if prof.food_notes else "") + msg)[:600]
            db.session.commit()
        return f"AI Coach đã lưu lưu ý dinh dưỡng «{msg}» vào hồ sơ bữa ăn của bạn. Bạn có thể bấm «Đổi món» hoặc «Phân tích & Tạo lại» để cập nhật mâm cơm ngay!"

    return f"AI Coach đã ghi nhận «{msg}». Hãy giữ nhịp thở đều, uống đủ nước ({water_today(user.id)}ml hôm nay) và bấm tick từng bài khi hoàn thành nhé!"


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
    svg = segno.make(data, error="m").svg_inline(dark=dark, light="#ffffff", border=4, omitsize=True)
    m = re.match(r'^<svg viewBox="0 0 (\d+) \1"', svg)
    if m:
        px = int(m.group(1)) * scale
        svg = svg.replace("<svg ", f'<svg xmlns="http://www.w3.org/2000/svg" width="{px}" height="{px}" ', 1)
    return svg


def grant_voucher(owner, by, title, percent, message="", days=30):
    v = Voucher(owner_id=owner.id, granted_by_id=by.id, title=title, percent=percent, message=message[:300],
                expires_on=date.today() + timedelta(days=days))
    db.session.add(v)
    notify(owner.id, f"{by.full_name} gửi bạn quà: {title} (-{percent}%)", "/app/rewards", "redeem")
    return v
