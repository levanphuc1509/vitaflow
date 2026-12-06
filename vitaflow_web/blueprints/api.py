"""API JSON dùng chung: chat Messenger vận hành, thông báo và thiết bị.

Bảo mật (Object-level Authorization):
  - Mọi endpoint dùng @api_login_required: chưa đăng nhập -> JSON 401 (không redirect), tài khoản bị khoá -> 403.
  - Chat: thread luôn được dựng từ current_user + can_chat()/can_group() + thread_filter();
    người dùng không bao giờ chỉ định được "người gửi" hay đọc thread của người khác.
  - Notification / Device: luôn ràng buộc user_id = current_user.id.
  - Giới hạn tần suất cho các endpoint ghi (chống spam/brute-force).
  - Mọi lỗi abort() trong blueprint này trả JSON để app mobile xử lý thống nhất.
"""
import re
from datetime import datetime

from flask import Blueprint, abort, jsonify, request
from flask_login import current_user
from werkzeug.exceptions import HTTPException

from api_guard import api_login_required, json_error, json_http_error
from extensions import db
from models import DeviceToken, Message, Notification, Post, PostComment, PostLike, Shift, User, UserBlock
from services import (can_chat, can_group, member_token, message_channel_filter, notify, qr_svg, serialize_message, supplemental_demo_messages, thread_filter)
from throttle import rate_limit
from utils import save_image

bp = Blueprint("api", __name__, url_prefix="/api")
bp.register_error_handler(HTTPException, json_http_error)

_TOKEN_RE = re.compile(r"^[A-Za-z0-9:_\-\.]{20,400}$")      # FCM / APNs
_PLATFORMS = {"android", "ios", "web"}
_OPERATIONS_TOPICS = {
    "membership": ("Yêu cầu hỗ trợ về gói tập", "Phản hồi hỗ trợ về gói tập"),
    "schedule": ("Yêu cầu hỗ trợ về lịch ca", "Phản hồi hỗ trợ về lịch ca"),
    "freeze": ("Yêu cầu hỗ trợ về bảo lưu gói tập", "Phản hồi hỗ trợ về bảo lưu gói tập"),
    "support": ("Yêu cầu hỗ trợ vận hành", "Phản hồi hỗ trợ vận hành"),
}


def _resolve(args):
    """Xác định thread: 1-1 (peer) hoặc nhóm ca (shift). Trả (peer_id, shift_id).
    Không tồn tại và không đủ quyền đều trả 403 (không để dò ID có tồn tại hay không)."""
    peer_id, shift_id = args.get("peer", type=int), args.get("shift", type=int)
    if shift_id:
        shift = db.session.get(Shift, shift_id)
        if shift is None or not can_group(current_user, shift):
            abort(403)
        return None, shift_id
    peer = db.session.get(User, peer_id or 0)
    if peer is None or peer.id == current_user.id or not can_chat(current_user, peer):
        abort(403)
    return peer.id, None


# ---------------------------------------------------------------- Chat
@bp.get("/chat/messages")
@api_login_required()
def chat_messages():
    peer_id, shift_id = _resolve(request.args)
    after = request.args.get("after", 0, type=int)
    q = Message.query.filter(thread_filter(current_user, peer_id, shift_id),
                             message_channel_filter(current_user, peer_id, shift_id), Message.id > after)
    if shift_id:  # chat nhóm: ẩn tin của người mình đã chặn
        blocked = [b.blocked_id for b in UserBlock.query.filter_by(user_id=current_user.id)]
        if blocked:
            q = q.filter(~Message.sender_id.in_(blocked))
    msgs = q.order_by(Message.id).limit(200).all()
    if peer_id:
        for m in msgs:
            if m.recipient_id == current_user.id and not m.read_at:
                m.read_at = datetime.now()
        db.session.commit()
    serialized = [serialize_message(m, current_user) for m in msgs]
    if after == 0:
        extra = supplemental_demo_messages(current_user, peer_id, shift_id, msgs)
        if extra:
            serialized = extra + serialized
    return jsonify(ok=True, messages=serialized)


@bp.post("/chat/send")
@api_login_required()
@rate_limit("chat_send", config_key="RATE_CHAT_SEND", default=(30, 60))
def chat_send():
    peer_id, shift_id = _resolve(request.form)
    operation_thread = bool(shift_id) or current_user.role == "manager"
    peer = db.session.get(User, peer_id) if peer_id else None
    operation_thread = operation_thread or bool(peer and peer.role == "manager")
    topic = request.form.get("topic", "")
    if operation_thread:
        if topic not in _OPERATIONS_TOPICS:
            return json_error(400, "Chọn một chủ đề trao đổi vận hành.")
        if request.files.get("image") and request.files["image"].filename:
            return json_error(400, "Trao đổi vận hành không nhận ảnh hoặc tệp đính kèm.")
        body = _OPERATIONS_TOPICS[topic][1 if current_user.role == "manager" else 0]
        image = None
        channel = "operations"
    else:
        body = (request.form.get("body") or "").strip()[:2000]
        image = save_image(request.files.get("image"))
        if not body and not image:
            return json_error(400, "Tin nhắn trống.")
        channel = "private"
    # sender_id luôn là người đang đăng nhập - không nhận từ client
    m = Message(sender_id=current_user.id, recipient_id=peer_id, shift_id=shift_id, body=body,
                image_url=image, channel=channel, topic=topic if operation_thread else None)
    db.session.add(m)
    if peer_id:
        notify(peer_id, f"{current_user.full_name}: {body[:60] or '[Hình ảnh]'}", icon="chat")
    db.session.commit()
    return jsonify(ok=True, message=serialize_message(m, current_user))


# ---------------------------------------------------------------- Thông báo
@bp.post("/notifications/read")
@api_login_required()
def notifications_read():
    Notification.query.filter_by(user_id=current_user.id, read=False).update({"read": True})
    db.session.commit()
    return jsonify(ok=True)


# ---------------------------------------------------------------- Thiết bị (push)
@bp.post("/device/register")
@api_login_required()
@rate_limit("device_register", config_key="RATE_DEVICE", default=(10, 60))
def device_register():
    """App native gửi token FCM/APNs sau khi người dùng cho phép nhận thông báo.
    Token luôn gắn với current_user: đổi tài khoản trên cùng thiết bị thì token chuyển sang người mới."""
    token = (request.form.get("token") or "").strip()
    platform = (request.form.get("platform") or "").strip().lower()
    if not _TOKEN_RE.match(token):
        return json_error(400, "Token không hợp lệ.")
    if platform not in _PLATFORMS:
        return json_error(400, "Nền tảng không hợp lệ.")
    d = DeviceToken.query.filter_by(token=token).first()
    if d:
        d.user_id, d.last_seen = current_user.id, datetime.now()
    else:
        d = DeviceToken(user_id=current_user.id, token=token)
        db.session.add(d)
    d.platform = platform
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/device/unregister")
@api_login_required()
def device_unregister():
    token = (request.form.get("token") or "").strip()
    DeviceToken.query.filter_by(token=token, user_id=current_user.id).delete()   # chỉ xoá token của chính mình
    db.session.commit()
    return jsonify(ok=True)


# ---------------------------------------------------------------- Bảng tin cộng đồng dùng chung (3 vai trò)
@bp.post("/feed/<int:pid>/like")
@api_login_required()
def feed_like(pid):
    p = db.session.get(Post, pid) or abort(404)
    if current_user.role == "manager" and p.kind == "meal":
        abort(403)
    like = PostLike.query.filter_by(post_id=pid, user_id=current_user.id).first()
    if like:
        db.session.delete(like)
        state = False
    else:
        db.session.add(PostLike(post_id=pid, user_id=current_user.id))
        state = True
        if p.user_id != current_user.id:
            target_url = "/app/" if p.user.role == "member" else ("/coach/" if p.user.role == "coach" else "/manager/community")
            notify(p.user_id, f"{current_user.full_name} đã thả tim bài viết của bạn", target_url, "favorite")
    db.session.commit()
    return jsonify(ok=True, liked=state, count=PostLike.query.filter_by(post_id=pid).count())


@bp.post("/feed/<int:pid>/comment")
@api_login_required()
def feed_comment(pid):
    p = db.session.get(Post, pid) or abort(404)
    if current_user.role == "manager" and p.kind == "meal":
        abort(403)
    body = (request.form.get("body") or "").strip()[:500]
    if not body:
        return json_error(400, "Bình luận không được để trống.")
    c = PostComment(post_id=pid, user_id=current_user.id, body=body)
    db.session.add(c)
    if p.user_id != current_user.id:
        target_url = "/app/" if p.user.role == "member" else ("/coach/" if p.user.role == "coach" else "/manager/community")
        notify(p.user_id, f"{current_user.full_name} đã bình luận bài viết của bạn", target_url, "chat_bubble")
    db.session.commit()
    return jsonify(ok=True, id=c.id, author=current_user.full_name, body=c.body)


# ---------------------------------------------------------------- Làm mới mã QR chống chụp màn hình
@bp.get("/member/qr-refresh")
@api_login_required(roles=("member",))
def member_qr_refresh():
    tok = member_token(current_user)
    return jsonify(ok=True, token=tok, svg=qr_svg(tok, scale=7), ttl=30)


# ---------------------------------------------------------------- AI Coach dùng chung (cá nhân người đăng nhập)
@bp.post("/ai-coach/meal-swap")
@api_login_required()
def ai_coach_meal_swap():
    import json
    from ai_engine.dietary import normalize_preferences
    from services import MEAL_LABELS, similar_food, today_menu

    row = today_menu(current_user.id)
    meal = request.form.get("meal", "")
    idx = request.form.get("index", 0, type=int)
    if not row or meal not in MEAL_LABELS:
        return json_error(400, "Chưa có thực đơn hôm nay. Hãy bấm Phân tích & Tạo lộ trình trước.")
    menu = json.loads(row.menu_data)
    items = menu.get(meal, [])
    if not items:
        return json_error(400, "Bữa ăn chưa có món.")
    idx = idx if 0 <= idx < len(items) else 0
    prof = current_user.health_profile
    try:
        prefs = normalize_preferences(json.loads(prof.dietary_preferences or "[]")) if prof else ()
    except (ValueError, TypeError):
        prefs = ()
    food_notes = (prof.food_notes or "") if prof else ""
    cur = items[idx]
    new_item = similar_food(cur["ten_mon"], cur["calo"], dietary_preferences=prefs, food_notes=food_notes)
    if not new_item:
        return json_error(400, "Chưa tìm thấy món thay thế phù hợp với bộ lọc kiêng/dị ứng của bạn.")
    items[idx] = new_item
    row.menu_data = json.dumps(menu, ensure_ascii=False)
    db.session.commit()
    meal_calo = sum(it["calo"] for it in items)
    meal_summary = " + ".join(f"{it['ten_mon']} ({it['dinh_luong_g']}g)" for it in items)
    return jsonify(ok=True, item=new_item, meal_calo=meal_calo, meal_summary=meal_summary)


@bp.post("/ai-coach/meal-followed")
@api_login_required()
def ai_coach_meal_followed():
    from datetime import date
    from models import MealLog
    from services import MEAL_LABELS

    meal = request.form.get("meal", "")
    if meal not in MEAL_LABELS:
        return json_error(400, "Bữa ăn không hợp lệ.")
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
    return jsonify(ok=True, gained=gained, followed=True)


@bp.post("/ai-coach/exercise-toggle")
@api_login_required()
def ai_coach_exercise_toggle():
    from services import toggle_exercise_done
    ex_key = (request.form.get("key") or "").strip()[:40]
    if not ex_key:
        return json_error(400, "Thiếu mã bài tập.")
    done, total = toggle_exercise_done(current_user, ex_key)
    return jsonify(ok=True, done=done, completed_count=total)


@bp.post("/ai-coach/exercise-swap")
@api_login_required()
def ai_coach_exercise_swap():
    from services import swap_exercise_joint_safe
    ex_key = (request.form.get("key") or "").strip()[:40]
    if not ex_key:
        return json_error(400, "Thiếu mã bài tập.")
    swapped = swap_exercise_joint_safe(current_user, ex_key)
    if not swapped:
        return json_error(404, "Không tìm thấy bài tập cần đổi.")
    return jsonify(ok=True, exercise=swapped)


@bp.post("/ai-coach/quick-chat")
@api_login_required()
def ai_coach_quick_chat():
    from services import ai_coach_quick_adjust
    msg = (request.form.get("message") or "").strip()
    if not msg:
        return json_error(400, "Hãy nhập câu hỏi hoặc yêu cầu điều chỉnh.")
    reply = ai_coach_quick_adjust(current_user, msg)
    return jsonify(ok=True, reply=reply)
