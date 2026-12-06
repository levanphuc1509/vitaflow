"""Single Source of Truth đồng bộ Avatar, Ảnh bìa, Ảnh bài đăng Nhịp Sống, Tiến trình & Tin nhắn."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from flask import current_app, has_app_context

from config import BASE_DIR, Config

_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9_\-]+\.(?:jpg|jpeg|png|webp|svg)$", re.IGNORECASE)

# ---------------------------------------------------------------------------
# 1. Bảng ánh xạ chuẩn Single Source of Truth theo định danh nhân vật
# ---------------------------------------------------------------------------
USER_MEDIA_ASSETS: dict[str, dict[str, str]] = {
    "mgr": {"avatar": "avatar_mgr.jpg", "cover": "cover_mgr.jpg"},
    "coach_1": {"avatar": "avatar_coach_1.jpg", "cover": "cover_coach_1.jpg"},
    "coach_2": {"avatar": "avatar_coach_2.jpg", "cover": "cover_coach_1.jpg"},
    "coach_3": {"avatar": "avatar_coach_3.jpg", "cover": "cover_hv102.jpg"},
    "hv101": {"avatar": "avatar_hv101.jpg", "cover": "cover_hv101.jpg"},
    "hv102": {"avatar": "avatar_hv102.jpg", "cover": "cover_hv102.jpg"},
    "hv103": {"avatar": "avatar_hv103.jpg", "cover": "cover_hv103.jpg"},
    "hv104": {"avatar": "avatar_hv104.jpg", "cover": "cover_hv104.jpg"},
    "hv105": {"avatar": "avatar_hv105.jpg", "cover": "cover_hv105.jpg"},
}

EMAIL_TO_MEDIA_KEY: dict[str, str] = {
    "manager@vitaflow.vn": "mgr",
    "mai.anh@vitaflow.vn": "coach_1",
    "yen.vy@vitaflow.vn": "coach_2",
    "thuy.duong@vitaflow.vn": "coach_3",
    "linh.dan@gmail.com": "hv101",
    "mai.phuong@gmail.com": "hv102",
    "lan.chi@gmail.com": "hv103",
    "minh.thu@gmail.com": "hv104",
    "ngoc.diep@gmail.com": "hv105",
    # Trên DB demo cũ chưa có mã HV-101 riêng, gán hv101 cho Nguyễn Thị Thảo (học viên Coach Mai Anh)
    "thi.thao@gmail.com": "hv101",
}

HV102_PROGRESS_MILESTONES: tuple[tuple[str, str, str, int], ...] = (
    ("before", "Tuần 1 · Khởi đầu (58.2kg · Eo 73cm)", "progress_hv102_w1.jpg", 56),
    ("week4", "Tuần 4 · Vào form (56.0kg · Eo 68cm)", "progress_hv102_w4.jpg", 28),
    ("after", "Hiện tại · S-Line (54.2kg · Eo 63.5cm)", "progress_hv102_now.jpg", 0),
)

PROGRESS_SLOT_LABELS: tuple[tuple[str, str], ...] = (
    ("before", "Trước (Tuần 1)"),
    ("week4", "Giữa kỳ (Tuần 4)"),
    ("after", "Hiện tại"),
)

# Bộ bài viết Nhịp Sống chuẩn khớp 100% nội dung từng bức ảnh
FEED_SHOWCASE_ITEMS: tuple[dict, ...] = (
    {
        "key": "yoga_weekend",
        "author_key": "mgr",
        "kind": "event",
        "pinned": True,
        "image": "feed_yoga_1.jpg",
        "event_title": "Lớp Yoga & Pilates Giãn Cơ Phục Hồi Cuối Tuần",
        "event_date": "Thứ Bảy & Chủ Nhật · 06:00 – 07:30 · Toàn hệ thống",
        "cta_label": "Đặt lịch tham gia",
        "cta_url": "/app/schedule",
        "body": (
            "Không gian ngập tràn ánh nắng tự nhiên tại VitaFlow sáng cuối tuần ☀️ "
            "Dù ở độ tuổi 20 hay 50, chỉ cần 60 phút giãn cơ mở khớp & Pilates phục hồi "
            "cùng hội chị em là cơ thể dẻo dai, tinh thần sảng khoái tức thì!"
        ),
        "comment": ("hv105", "Nhìn nụ cười của các cô các chị ấm áp quá, em đăng ký lịch sáng thứ Bảy liền ạ! 🧘‍♀️"),
    },
    {
        "key": "meal_vn_tray",
        "author_key": "hv102",
        "kind": "meal",
        "pinned": False,
        "image": "feed_meal_1.jpg",
        "body": (
            "Mâm cơm trưa thuần Việt chuẩn gợi ý AI Coach: cá kho tộ đậm đà, một chén cơm gạo lứt dẻo, "
            "canh bí đao thịt bằm mộc nhĩ và đĩa rau muống luộc xanh giòn (~485 kcal) 🥢 "
            "Ăn ngon miệng không cần nhịn đói mà vòng eo vẫn xuống đều!"
        ),
        "comment": ("coach_1", "Mâm cơm cân bằng đạm - xơ xuất sắc quá Phương ơi! Giữ lượng nước kho vừa phải thế này là chuẩn 10/10 nhé 💚"),
    },
    {
        "key": "gym_birddog",
        "author_key": "coach_1",
        "kind": "tip",
        "pinned": False,
        "image": "feed_gym_1.jpg",
        "body": (
            "✨ Energize & Thrive — Nhịp tập Ca 3 rực lửa! Bí quyết để siết rãnh bụng & nâng mông tròn "
            "mà không mỏi thắt lưng là làm chủ động tác Bird-Dog giữ trục lưng - hông thật vững "
            "trước khi vào hiệp tạ ấm Kettlebell nhé các chị em 💪🔥"
        ),
        "comment": ("hv104", "Nhờ Coach Mai Anh chỉnh trục hông bài này mà hôm nay em tập mông không còn mỏi lưng dưới nữa ạ ❤️"),
    },
    {
        "key": "friends_highfive",
        "author_key": "hv104",
        "kind": "checkin",
        "pinned": False,
        "image": "feed_friends_1.jpg",
        "body": (
            "High-five hoàn thành trọn vẹn ca HIIT Burn 18h30 chiều tối cùng cạ cứng Trần Mai Phương 💜 "
            "Rủ nhau diện tone tím Lavender đi tập chung là hết sạch cơn lười, mồ hôi ướt đẫm mà vui hết nấc!"
        ),
        "comment": ("hv102", "Đập tay cái nhẹ mà đốt gần 400 kcal! Mai lại giữ lịch Ca 3 tiếp nha Thư ơi 🙌💕"),
    },
    {
        "key": "meal_poke_quinoa",
        "author_key": "hv103",
        "kind": "meal",
        "pinned": False,
        "image": "feed_meal_2.jpg",
        "body": (
            "Bữa trưa văn phòng gọn nhẹ trước giờ tập chiều: ức gà áp chảo rắc mè, bơ sáp, "
            "khoai lang mật nướng, cà chua bi và hạt quinoa rưới sốt mè rang 🥗 "
            "Đủ năng lượng bền bỉ cho ca tập 17h mà bụng nhẹ tênh!"
        ),
        "comment": ("hv102", "Nhìn tô ức gà bơ khoai lang hấp dẫn quá chị Chi ơi, mai em cũng đổi sang món này trên AI Gợi Ý 😍"),
    },
    {
        "key": "morning_running_story",
        "author_key": "hv101",
        "kind": "general",
        "pinned": False,
        "image": "feed_story_1.jpg",
        "body": (
            "Góc nhỏ mỗi sáng bên khung cửa sổ xanh mướt 🌿 Một trang sổ tay hành trình chạy bộ, "
            "bình nước đầy và đôi giày quen thuộc — thay đổi vóc dáng hóa ra bắt đầu từ việc "
            "yêu thương những thói quen nhỏ bé mỗi ngày."
        ),
        "comment": ("mgr", "Khoảnh khắc bình yên và truyền cảm hứng quá! Chúc bạn luôn giữ trọn nguồn năng lượng tươi mới này cùng VitaFlow 🌸"),
    },
    {
        "key": "pilates_reformer_class",
        "author_key": "coach_2",
        "kind": "praise",
        "pinned": False,
        "image": "cover_hv102.jpg",
        "body": (
            "Tự hào nhìn các chị em lớp Pilates sáng nay giữ nhịp thở sâu và kiểm soát cơ bụng Teaser "
            "vững vàng trên thảm ✨ Cơ lõi khỏe từ bên trong chính là nền tảng của vóc dáng S-Line bền vững!"
        ),
        "comment": ("hv103", "Tập xong 1 tiếng Pilates cùng Coach Yến Vy người nhẹ bẫng, lưng thẳng tắp luôn ạ! ✨"),
    },
    {
        "key": "detox_smoothie_lounge",
        "author_key": "hv105",
        "kind": "general",
        "pinned": False,
        "image": "cover_mgr.jpg",
        "body": (
            "Ghé sảnh Lounge VitaFlow Boutique & Clinic nhâm nhi tách trà thảo mộc ấm sau buổi tập chiều 🍵🌿 "
            "Không gian ánh sáng tự nhiên xanh mát làm mình chỉ muốn gắn bó với phòng tập mỗi ngày!"
        ),
        "comment": ("coach_1", "Thư giãn thả lỏng hệ thần kinh 10 phút sau ca tập rất tốt cho phục hồi cơ đó Diệp ơi 🌿💕"),
    },
)

_LEGACY_SEED_BODIES = {
    "Check-in Ca 3 ✨ Hôm nay tập mông & core, mồ hôi rơi đã đời!",
    "Mâm cơm tối nay theo AI: cá kho, canh bí, rau luộc 🥦",
    "Tuần 8 rồi, vòng eo giảm 10cm. Cảm ơn Coach Mai Anh ❤️",
    "Ai tập Ca 3 chiều nay cùng mình không? Rủ bạn tập cùng nè 💪",
}


def _static_media_dir() -> Path:
    if has_app_context() and current_app.config.get("STATIC_MEDIA_FOLDER"):
        return Path(current_app.config["STATIC_MEDIA_FOLDER"])
    return BASE_DIR / "frontend" / "static" / "images" / "media"


def _design_assets_dir() -> Path:
    if has_app_context() and current_app.config.get("DESIGN_ASSETS_DIR"):
        return Path(current_app.config["DESIGN_ASSETS_DIR"])
    return Path(Config.DESIGN_ASSETS_DIR)


def is_safe_media_filename(filename: Optional[str]) -> bool:
    if not filename or Path(filename).name != filename:
        return False
    return bool(_SAFE_FILENAME_RE.match(filename))


def resolve_external_or_static_path(filename: str) -> Optional[Path]:
    """Tìm file vật lý ưu tiên ở static/images/media, sau đó tới DESIGN_ASSETS_DIR."""
    if not is_safe_media_filename(filename):
        return None
    static_candidate = _static_media_dir() / filename
    if static_candidate.is_file():
        return static_candidate
    external_candidate = _design_assets_dir() / filename
    if external_candidate.is_file():
        return external_candidate
    return None


def media_asset_url(filename: Optional[str]) -> Optional[str]:
    """Trả về URL phục vụ ảnh nếu file thực sự tồn tại; ngược lại trả None để fallback."""
    if not filename or not is_safe_media_filename(filename):
        return None
    if (_static_media_dir() / filename).is_file():
        return f"/static/images/media/{filename}"
    if (_design_assets_dir() / filename).is_file():
        return f"/media-assets/{filename}"
    return None


def resolve_user_media_key(user) -> Optional[str]:
    """Xác định khóa định danh chuẩn (`mgr`, `coach_1`.., `hv101`..`hv105`) cho một User."""
    if user is None:
        return None
    if isinstance(user, str):
        return user if user in USER_MEDIA_ASSETS else None

    email = (getattr(user, "email", None) or "").strip().lower()
    if email in EMAIL_TO_MEDIA_KEY:
        return EMAIL_TO_MEDIA_KEY[email]

    role = getattr(user, "role", None)
    if role == "manager":
        return "mgr"
    if role == "coach":
        code = (getattr(user, "coach_code", None) or "").strip().upper()
        m = re.search(r"(\d+)$", code)
        if m:
            return f"coach_{int(m.group(1))}"
        return None
    if role == "member":
        code = (getattr(user, "member_code", None) or "").strip().upper()
        m = re.search(r"(\d+)$", code)
        if m:
            return f"hv{int(m.group(1))}"
    return None


def user_avatar_url(user) -> Optional[str]:
    """Single Source of Truth cho ảnh đại diện của mọi vai trò trên toàn hệ thống."""
    if user is None:
        return None
    explicit = getattr(user, "avatar_url", None)
    if explicit:
        return explicit
    key = resolve_user_media_key(user)
    if not key:
        return None
    mapped = USER_MEDIA_ASSETS.get(key, {}).get("avatar") or f"avatar_{key}.jpg"
    return media_asset_url(mapped)


def user_cover_url(user) -> Optional[str]:
    """Single Source of Truth cho ảnh bìa trang cá nhân & thẻ hội viên/coach/quản lý."""
    if user is None:
        return None
    explicit = getattr(user, "cover_url", None)
    if explicit:
        return explicit
    key = resolve_user_media_key(user)
    if not key:
        return None
    mapped = USER_MEDIA_ASSETS.get(key, {}).get("cover") or f"cover_{key}.jpg"
    return media_asset_url(mapped)


# ---------------------------------------------------------------------------
# 2. Kho ảnh tiến trình 3 mốc (Tuần 1 · Tuần 4 · Hiện tại) & Ảnh cá nhân
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ProgressPhotoView:
    kind: str
    url: str
    taken_on: date
    caption: str = ""


def progress_photos_for(user) -> dict[str, object]:
    """Lấy bộ ảnh tiến trình (`before`, `week4`, `after`) của hội viên.
    Ưu tiên ảnh do hội viên tự tải lên trong DB; với HV-102 bổ sung đủ 3 mốc chuẩn nếu trống.
    """
    from models import ProgressPhoto

    if user is None:
        return {}
    out: dict[str, object] = {}
    for slot, _ in PROGRESS_SLOT_LABELS:
        row = (
            ProgressPhoto.query.filter_by(user_id=user.id, kind=slot)
            .order_by(ProgressPhoto.id.desc())
            .first()
        )
        if row:
            out[slot] = row

    if resolve_user_media_key(user) == "hv102":
        today = date.today()
        for slot, caption, fname, days_ago in HV102_PROGRESS_MILESTONES:
            if slot not in out:
                url = media_asset_url(fname)
                if url:
                    out[slot] = ProgressPhotoView(
                        kind=slot,
                        url=url,
                        taken_on=today - timedelta(days=days_ago),
                        caption=caption,
                    )
    return out


def personal_gallery_for(user, viewer) -> list[dict]:
    """Tổng hợp album ảnh hoạt động cá nhân của `user` theo đúng phân quyền `viewer`:
    - Không bao giờ đưa ảnh `ProgressPhoto` nhạy cảm vào album công khai (đã có kho khóa riêng).
    - Ảnh bữa ăn (`meal` / `MealLog`) chỉ hiển thị cho chính chủ hoặc Coach phụ trách khi có `coach_share_consent`.
    - Quản lý chỉ thấy ảnh hoạt động cộng đồng phi dinh dưỡng (`kind != 'meal'`).
    """
    from models import MealLog, Post

    if user is None or viewer is None:
        return []

    can_see_meals = (
        viewer.id == user.id
        or (
            viewer.role == "coach"
            and getattr(user, "coach_id", None) == viewer.id
            and bool(getattr(user, "coach_share_consent", False))
        )
    )
    if viewer.role == "manager":
        can_see_meals = False

    items: list[dict] = []
    seen_urls: set[str] = set()

    # 1. Ảnh từ các bài đăng trên Nhịp Sống của user
    posts = Post.query.filter_by(user_id=user.id).order_by(Post.created_at.desc(), Post.id.desc()).limit(20).all()
    for p in enrich_legacy_posts_for_view(posts, viewer):
        if not p.image_url or p.image_url in seen_urls:
            continue
        if p.kind == "meal" and not can_see_meals:
            continue
        seen_urls.add(p.image_url)
        items.append({
            "url": p.image_url,
            "kind": p.kind,
            "label": "Bữa ăn lành mạnh" if p.kind == "meal" else "Khoảnh khắc Nhịp Sống",
            "caption": (p.body or "")[:110],
            "date": p.created_at.strftime("%d/%m/%Y") if p.created_at else "",
        })

    # 2. Nếu là bộ dữ liệu demo và user có bài mẫu đặc trưng trong FEED_SHOWCASE_ITEMS (phòng khi DB cũ chưa gán user đó)
    if is_demo_environment():
        ukey = resolve_user_media_key(user)
        for spec in FEED_SHOWCASE_ITEMS:
            if spec["author_key"] != ukey:
                continue
            if spec["kind"] == "meal" and not can_see_meals:
                continue
            url = media_asset_url(spec["image"])
            if url and url not in seen_urls:
                seen_urls.add(url)
                items.append({
                    "url": url,
                    "kind": spec["kind"],
                    "label": "Bữa ăn lành mạnh" if spec["kind"] == "meal" else "Khoảnh khắc CLB",
                    "caption": spec["body"][:110],
                    "date": date.today().strftime("%d/%m/%Y"),
                })

    # 3. Ảnh nhật ký bữa ăn riêng tư (MealLog) nếu có quyền xem
    if can_see_meals:
        meal_logs = (
            MealLog.query.filter(MealLog.user_id == user.id, MealLog.photo_url.isnot(None))
            .order_by(MealLog.day.desc(), MealLog.id.desc())
            .limit(8)
            .all()
        )
        for ml in meal_logs:
            if ml.photo_url and ml.photo_url not in seen_urls:
                seen_urls.add(ml.photo_url)
                items.append({
                    "url": ml.photo_url,
                    "kind": "meal",
                    "label": "Nhật ký mâm cơm",
                    "caption": ml.coach_note or "Đã lưu trong nhật ký dinh dưỡng",
                    "date": ml.day.strftime("%d/%m/%Y") if ml.day else "",
                })
    return items[:9]


# ---------------------------------------------------------------------------
# 3. Đồng bộ hiển thị Bài đăng Nhịp Sống & Tin nhắn cho cả DB mới lẫn DB demo cũ
# ---------------------------------------------------------------------------
def is_demo_environment() -> bool:
    """Chỉ bật lớp trình chiếu bổ trợ khi đang chạy trên bộ tài khoản demo VitaFlow."""
    from models import User

    if has_app_context() and current_app.config.get("APP_ENV") == "production":
        return False
    return User.query.filter_by(email="manager@vitaflow.vn").first() is not None


def find_demo_user_by_key(key: str):
    from models import User

    for email, mkey in EMAIL_TO_MEDIA_KEY.items():
        if mkey == key:
            u = User.query.filter_by(email=email).first()
            if u:
                return u
    if key == "mgr":
        return User.query.filter_by(role="manager").first()
    if key.startswith("coach_"):
        idx = int(key.split("_")[1])
        return User.query.filter_by(role="coach", coach_code=f"HLV-{idx:02d}").first()
    if key.startswith("hv"):
        num = int(key[2:])
        return User.query.filter_by(role="member", member_code=f"HV-{num}").first()
    return None


class PostViewProxy:
    """Proxy chỉ-đọc bọc đối tượng Post để đồng bộ ảnh/tác giả/nội dung trên DB demo cũ mà KHÔNG ghi xuống SQLite."""

    def __init__(self, post, **overrides):
        object.__setattr__(self, "_post", post)
        object.__setattr__(self, "_overrides", overrides)

    def __getattr__(self, name):
        overrides = object.__getattribute__(self, "_overrides")
        if name in overrides:
            return overrides[name]
        return getattr(object.__getattribute__(self, "_post"), name)


def enrich_legacy_posts_for_view(posts: list, viewer=None) -> list:
    """Nếu DB hiện hành chứa các bài seed thế hệ cũ (chưa gắn ảnh), ánh xạ sang bộ ảnh & nội dung chuẩn 100%."""
    if not posts or not is_demo_environment():
        return posts

    meal_specs = [s for s in FEED_SHOWCASE_ITEMS if s["kind"] == "meal"]
    public_specs = [s for s in FEED_SHOWCASE_ITEMS if s["kind"] != "meal"]
    meal_idx = 0
    pub_idx = 0
    enriched = []

    for p in posts:
        if getattr(p, "image_url", None) or (getattr(p, "body", "") or "").strip() not in _LEGACY_SEED_BODIES:
            enriched.append(p)
            continue

        if p.kind == "meal":
            spec = meal_specs[meal_idx % len(meal_specs)]
            meal_idx += 1
        else:
            spec = public_specs[pub_idx % len(public_specs)]
            pub_idx += 1

        img_url = media_asset_url(spec["image"])
        author = find_demo_user_by_key(spec["author_key"]) or p.user
        overrides = {
            "user": author,
            "user_id": author.id if author else p.user_id,
            "kind": spec["kind"] if p.kind != "meal" else "meal",
            "body": spec["body"],
            "image_url": img_url,
            "pinned": spec.get("pinned", False),
            "event_title": spec.get("event_title"),
            "event_date": spec.get("event_date"),
            "cta_label": spec.get("cta_label"),
            "cta_url": spec.get("cta_url"),
        }
        enriched.append(PostViewProxy(p, **overrides))
    return enriched


def supplemental_demo_messages(me, peer_id: Optional[int], shift_id: Optional[int], existing_msgs: list) -> list[dict]:
    """Bổ sung luồng tin nhắn mẫu tự nhiên (chỉ-đọc, không chạm DB thật) khi hội thoại demo cũ đang ít tin nhắn."""
    if not is_demo_environment():
        return []
    # Nếu cuộc trò chuyện đã có từ 4 tin nhắn thật trở lên (VD: DB vừa được seed mới), không cần bù thêm
    if len(existing_msgs) >= 4:
        return []

    now = datetime.now()
    out: list[dict] = []

    def _msg_dict(vid: int, sender, body: str, minutes_ago: int, image_file: Optional[str] = None) -> Optional[dict]:
        if sender is None:
            return None
        img_url = media_asset_url(image_file) if image_file else None
        # Tuân thủ nghiêm ngặt RBAC: Manager không bao giờ nhận ảnh đính kèm
        if me.role == "manager":
            img_url = None
        return {
            "id": vid,
            "mine": sender.id == me.id,
            "sender": sender.full_name,
            "role": sender.role,
            "initials": sender.initials,
            "avatar": user_avatar_url(sender) or "",
            "body": body,
            "image": img_url,
            "time": (now - timedelta(minutes=minutes_ago)).strftime("%H:%M · %d/%m"),
        }

    # 1. Nhóm chat theo ca (Member & Coach trao đổi sôi nổi; Manager chỉ xem tin vận hành)
    if shift_id and me.role in ("member", "coach"):
        c1 = find_demo_user_by_key("coach_1")
        hv101 = find_demo_user_by_key("hv101")
        hv102 = find_demo_user_by_key("hv102")
        hv103 = find_demo_user_by_key("hv103")
        hv104 = find_demo_user_by_key("hv104")
        rows = [
            _msg_dict(-105, c1, "Chào cả lớp! Chiều nay 17h Ca 3 mình tập trọng tâm Glutes & Core cùng bài khởi động Bird-Dog giữ trục lưng nhé 💪✨", 95),
            _msg_dict(-104, hv104, "Em với chị Mai Phương chuẩn bị sẵn set đồ tím Lavender qua phòng tập high-five rồi đây Coach ơi 🙌💜", 78),
            _msg_dict(-103, hv102, "Trưa nay em ăn mâm cơm cá kho gạo lứt chuẩn thực đơn rồi, chiều nay dư năng lượng giữ chuỗi streak 12 ngày luôn ạ 🔥", 64),
            _msg_dict(-102, hv103, "Em cũng vừa xong tô salad ức gà bơ hạt quinoa nhẹ bụng, hẹn cả nhà ở khu thảm nhé! 🥗💕", 45),
            _msg_dict(-101, hv101, "Tập xong mình ghé quầy Lounge uống sinh tố xanh Detox rồi đăng ký lớp Yoga sáng cuối tuần chung nha các chị 🌿🧘‍♀️", 22),
        ]
        return [r for r in rows if r is not None]

    # 2. Chat 1:1 riêng tư giữa Coach Mai Anh và HV-102 (Trần Mai Phương)
    if peer_id and me.role in ("member", "coach"):
        hv102 = find_demo_user_by_key("hv102")
        c1 = find_demo_user_by_key("coach_1")
        pair_ids = {me.id, peer_id}
        if hv102 and c1 and pair_ids == {hv102.id, c1.id}:
            can_share_img = bool(getattr(hv102, "coach_share_consent", False)) or me.id == hv102.id
            rows = [
                _msg_dict(
                    -203,
                    hv102,
                    "Coach Mai Anh ơi, trưa nay em chuẩn bị mẹt cơm cá kho tộ, gạo lứt với canh bí đao rau muống luộc đúng chuẩn AI gợi ý nè ạ 🥢",
                    55,
                    "feed_meal_1.jpg" if can_share_img else None,
                ),
                _msg_dict(
                    -202,
                    c1,
                    "Nhìn mâm cơm cân đối đẹp mắt quá Phương ơi, chị chấm 10/10 điểm nhé! 💚 Vòng eo tuần này xuống 63.5cm rất xuất sắc, chiều vào Ca 3 chị chỉnh thêm động tác Bird-Dog cho em nha.",
                    42,
                ),
            ]
            return [r for r in rows if r is not None]

        # Chat 1:1 giữa Coach và HV-103 / HV-104
        hv103 = find_demo_user_by_key("hv103")
        c2 = find_demo_user_by_key("coach_2")
        if hv103 and c2 and pair_ids == {hv103.id, c2.id}:
            can_share_img = bool(getattr(hv103, "coach_share_consent", False)) or me.id == hv103.id
            rows = [
                _msg_dict(-212, hv103, "Coach Yến Vy ơi, bữa trưa em ăn ức gà áp chảo, bơ sáp với khoai lang nướng quinoa trước ca tập chiều ạ 🥗", 50, "feed_meal_2.jpg" if can_share_img else None),
                _msg_dict(-211, c2, "Chuẩn chỉnh quá Lan Chi ơi! Hẹn em ở máy Pilates Reformer chiều nay nhé 🌸", 36),
            ]
            return [r for r in rows if r is not None]

    return []
