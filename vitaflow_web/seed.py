"""Dữ liệu demo cho VITAFLOW. Chạy `python seed.py --reset` để tạo lại từ đầu."""
import json
import random
import sys
from datetime import date, datetime, time, timedelta

from extensions import db
from backend.media_sync import FEED_SHOWCASE_ITEMS, HV102_PROGRESS_MILESTONES, media_asset_url, user_avatar_url, user_cover_url
from models import (Booking, BodyRecord, Branch, Checkin, FreezeRequest, HealthProfile, MealLog,
                    Message, MenuHistory, Notification, Order, Plan, Post, PostComment, PostLike,
                    ProgressPhoto, Shift, User, Voucher, WaterLog)

DEMO_ACCOUNTS = [
    ("Quản lý", "manager@vitaflow.vn", "manager123"),
    ("Coach", "mai.anh@vitaflow.vn", "coach123"),
    ("Thành viên", "mai.phuong@gmail.com", "member123"),
]

BRANCHES = [("Thảo Điền Premier", "Quận 2, TP. Hồ Chí Minh", 10.8031, 106.7403),
            ("Landmark Plus", "Bình Thạnh, TP. Hồ Chí Minh", 10.7950, 106.7218),
            ("Phú Mỹ Hưng", "Quận 7, TP. Hồ Chí Minh", 10.7290, 106.7190)]

SHIFTS = [("Ca 1", "Khởi động sáng · Pilates", time(5), time(6)),
          ("Ca 2", "Yoga & giãn cơ", time(6), time(7)),
          ("Ca 3", "Tăng cơ giảm mỡ chuyên sâu (Glutes & Core)", time(17), time(18)),
          ("Ca 4", "Cardio nhẹ & Siết eo S-Line", time(18), time(19))]

PLANS = [("G1T", "Gym 1 tháng", "gym", 30, 700_000, "Tập tự do tại mọi cơ sở"),
         ("G3T", "Gym 3 tháng", "gym", 90, 1_800_000, "Tiết kiệm 14% · khoá tủ riêng"),
         ("G6T", "Gym 6 tháng", "gym", 180, 3_200_000, "Tiết kiệm 24% · 1 buổi InBody/tháng"),
         ("C1T", "Coach 1:1 – 1 tháng", "coach", 30, 2_400_000, "Coach riêng + thực đơn AI"),
         ("C3T", "Coach 1:1 – 3 tháng", "coach", 90, 6_300_000, "Lộ trình độ body 12 tuần"),
         ("CB3T", "Combo Gym + Coach 3 tháng", "combo", 90, 7_200_000, "Gói phổ biến nhất"),
         ("CB6T", "Combo Gym + Coach 6 tháng", "combo", 180, 12_500_000, "Hạng Diamond ưu tiên")]

COACHES = [("Mai Anh", "mai.anh@vitaflow.vn", "Trưởng bộ phận Dinh dưỡng", "Siết eo & S-Line"),
           ("Yến Vy", "yen.vy@vitaflow.vn", "Huấn luyện viên Pilates", "Pilates Reformer"),
           ("Thùy Dương", "thuy.duong@vitaflow.vn", "Huấn luyện viên Yoga", "Yoga phục hồi")]

MEMBERS = [("Trần Mai Phương", "mai.phuong@gmail.com", 54.2, 160), ("Hoàng Lan Chi", "lan.chi@gmail.com", 57.4, 163),
           ("Nguyễn Minh Thư", "minh.thu@gmail.com", 52.0, 158), ("Lê Ngọc Diệp", "ngoc.diep@gmail.com", 61.5, 165),
           ("Phạm Thanh Trúc", "thanh.truc@gmail.com", 58.0, 162), ("Vũ Quỳnh Nga", "quynh.nga@gmail.com", 63.2, 166),
           ("Nguyễn Thị Thảo", "thi.thao@gmail.com", 55.0, 159), ("Hoàng Thùy Linh", "thuy.linh@gmail.com", 50.8, 157),
           ("Đỗ Khánh Vy", "khanh.vy@gmail.com", 59.9, 164), ("Bùi Diễm My", "diem.my@gmail.com", 56.3, 161),
           ("Trương Bảo Ngọc", "bao.ngoc@gmail.com", 60.4, 167), ("Lý Yến Nhi", "yen.nhi@gmail.com", 53.6, 158)]


def reset_db():
    db.drop_all()
    db.create_all()


def seed_demo():
    if User.query.first():
        return
    rnd = random.Random(2024)
    today = date.today()

    branches = [Branch(name=n, address=a, lat=la, lng=lo) for n, a, la, lo in BRANCHES]
    db.session.add_all(branches)
    db.session.flush()
    for p in PLANS:
        db.session.add(Plan(code=p[0], name=p[1], kind=p[2], days=p[3], price=p[4], perks=p[5]))

    shifts = []
    for b in branches:
        for name, title, s, e in SHIFTS:
            sh = Shift(branch_id=b.id, name=name, title=title, start=s, end=e, capacity=15)
            db.session.add(sh)
            shifts.append(sh)
    db.session.flush()

    mgr = User(full_name="Nguyễn Lan Hương", email="manager@vitaflow.vn", role="manager",
               phone="0900000001", title="Quản lý chuỗi", branch_id=branches[0].id)
    mgr.set_password("manager123")
    mgr.avatar_url = user_avatar_url(mgr)
    mgr.cover_url = user_cover_url(mgr)
    db.session.add(mgr)

    coaches = []
    HOMETOWNS = ["TP. Vinh, Nghệ An", "Đô Lương, Nghệ An", "Quận 2, TP. HCM", "Đà Nẵng", "Hà Nội", "Huế"]
    for idx, (name, email, title, spec) in enumerate(COACHES, start=1):
        c = User(full_name=name, email=email, role="coach", coach_code=f"HLV-{idx:02d}", title=title, specialty=spec,
                 birth_date=date(1996 + idx, 5, 10 + idx), hometown=HOMETOWNS[idx % len(HOMETOWNS)],
                 bio="Đồng hành chuẩn hóa form tập, siết eo S-Line và cân bằng dinh dưỡng bền vững.",
                 phone="09" + str(rnd.randint(10000000, 99999999)), branch_id=branches[0].id)
        c.set_password("coach123")
        c.avatar_url = user_avatar_url(c)
        c.cover_url = user_cover_url(c)
        db.session.add(c)
        coaches.append(c)
    db.session.flush()

    b0 = [s for s in shifts if s.branch_id == branches[0].id]
    b0[0].coaches.append(coaches[0]); b0[1].coaches.append(coaches[1]); b0[3].coaches.append(coaches[2])
    b0[2].coaches.extend(coaches)

    members = []
    for i, (name, email, weight, height) in enumerate(MEMBERS):
        coach = coaches[i % 3]
        m = User(full_name=name, email=email, role="member", member_code=f"HV-{102 + i}",
                 birth_date=date(1995 + (i % 8), (i % 12) + 1, (i % 25) + 1),
                 hometown=HOMETOWNS[i % len(HOMETOWNS)],
                 bio="Yêu thích Pilates & giữ gìn vóc dáng khỏe đẹp mỗi ngày ✨",
                 phone="09" + str(rnd.randint(10000000, 99999999)), branch_id=branches[0].id, coach_id=coach.id,
                 goal=rnd.choice(["Siết eo S-Line", "Giảm mỡ bụng", "Săn chắc đùi", "Tăng cơ mông"]))
        m.set_password("member123")
        m.gym_expires = today + timedelta(days=[78, 45, 21, -3, 2, 60, 3, 120, 33, 15, 90, 9][i])
        m.coach_expires = today + timedelta(days=[78, 45, 21, -3, 2, 60, 3, 0, 33, 15, 90, 9][i]) if i != 7 else None
        m.streak = [12, 9, 6, 0, 3, 14, 4, 21, 7, 5, 11, 2][i]
        m.best_streak = m.streak + rnd.randint(0, 6)
        m.bonus_points = rnd.choice([0, 20, 60, 120, 200])
        m.photo_visibility = "me_coach"
        m.avatar_url = user_avatar_url(m)
        m.cover_url = user_cover_url(m)
        db.session.add(m)
        members.append(m)

    # Thêm HV-101 ở cuối danh sách (id=17) để giữ nguyên id=1..16 cho các bài smoke test hiện hành
    hv101 = User(
        full_name="Đặng Linh Đan", email="linh.dan@gmail.com", role="member", member_code="HV-101",
        birth_date=date(1998, 4, 18), hometown="Quận 2, TP. HCM",
        bio="Mỗi sáng chạy bộ, ghi sổ tay hành trình và tập Pilates chiều ✨🌿",
        phone="0912345101", branch_id=branches[0].id, coach_id=coaches[0].id,
        goal="Dẻo dai & Giữ dáng cân bằng",
        gym_expires=today + timedelta(days=65), coach_expires=today + timedelta(days=65),
        streak=15, best_streak=18, bonus_points=120, photo_visibility="me_coach",
    )
    hv101.set_password("member123")
    hv101.avatar_url = user_avatar_url(hv101)
    hv101.cover_url = user_cover_url(hv101)
    db.session.add(hv101)
    db.session.flush()

    # Số đo 8 tuần
    all_seed_members = members + [hv101]
    specs = MEMBERS + [("Đặng Linh Đan", "linh.dan@gmail.com", 51.8, 161)]
    for i, m in enumerate(all_seed_members):
        w0, h = specs[i][2] + rnd.uniform(2, 4.5), specs[i][3]
        waist0 = 73.0 if i == 0 else rnd.uniform(70, 80)
        target_waist = 63.5 if i == 0 else (waist0 - 9)
        for wk in range(8):
            f = wk / 7
            db.session.add(BodyRecord(user_id=m.id, day=today - timedelta(days=7 * (7 - wk)),
                                      weight_kg=round(w0 - (w0 - specs[i][2]) * f, 1), height_cm=h,
                                      waist_cm=round(waist0 - (waist0 - target_waist) * f, 1),
                                      hip_cm=round(95 - 2 * f + rnd.uniform(-.5, .5), 1),
                                      bust_cm=round(86 + rnd.uniform(-.5, .5), 1),
                                      source="manual"))
        db.session.add(HealthProfile(user_id=m.id, age=rnd.randint(25, 42), height_cm=h, weight_kg=specs[i][2],
                                     activity_level="vua", fitness_goal="giam_can"))

    # Kho tiến trình 3 mốc của HV-102 (Trần Mai Phương)
    for slot, _caption, fname, days_ago in HV102_PROGRESS_MILESTONES:
        purl = media_asset_url(fname)
        if purl:
            db.session.add(ProgressPhoto(
                user_id=members[0].id, kind=slot, url=purl, taken_on=today - timedelta(days=days_ago)
            ))

    # Check-in 30 ngày
    ca3 = b0[2]
    for i, m in enumerate(members):
        for d in range(1, 31):
            if rnd.random() < 0.55:
                day = today - timedelta(days=d)
                db.session.add(Checkin(user_id=m.id, shift_id=ca3.id if rnd.random() < .6 else b0[3].id, day=day,
                                       at=datetime.combine(day, time(17, rnd.randint(0, 20)))))
    for i, m in enumerate(members[:9]):
        if i == 3:
            continue
        m.last_checkin_day = today
        db.session.add(Checkin(user_id=m.id, shift_id=ca3.id, day=today,
                               at=datetime.combine(today, time(16, 45 + i % 14)), method="qr"))
        db.session.add(Booking(user_id=m.id, shift_id=ca3.id, day=today))
    hv101.last_checkin_day = today
    db.session.add(Checkin(user_id=hv101.id, shift_id=ca3.id, day=today,
                           at=datetime.combine(today, time(16, 42)), method="qr"))
    db.session.add(Booking(user_id=hv101.id, shift_id=ca3.id, day=today))
    for m in members[9:]:
        db.session.add(Booking(user_id=m.id, shift_id=b0[3].id, day=today + timedelta(days=1)))

    # Bảng tin Nhịp Sống đồng bộ ảnh & nội dung 100%
    key_to_user = {
        "mgr": mgr,
        "coach_1": coaches[0],
        "coach_2": coaches[1],
        "coach_3": coaches[2],
        "hv101": hv101,
        "hv102": members[0],
        "hv103": members[1],
        "hv104": members[2],
        "hv105": members[3],
    }
    for idx, spec in enumerate(FEED_SHOWCASE_ITEMS):
        author = key_to_user.get(spec["author_key"], members[idx % len(members)])
        p = Post(
            user_id=author.id,
            kind=spec["kind"],
            body=spec["body"],
            image_url=media_asset_url(spec["image"]),
            shift_id=ca3.id if spec["kind"] in ("checkin", "tip") else None,
            pinned=spec.get("pinned", False),
            event_title=spec.get("event_title"),
            event_date=spec.get("event_date"),
            cta_label=spec.get("cta_label"),
            cta_url=spec.get("cta_url"),
            created_at=datetime.now() - timedelta(hours=2 * idx + 1),
        )
        db.session.add(p)
        db.session.flush()
        for lm in rnd.sample(members, rnd.randint(3, 6)):
            db.session.add(PostLike(post_id=p.id, user_id=lm.id))
        ckey, cbody = spec["comment"]
        c_author = key_to_user.get(ckey, members[(idx + 1) % len(members)])
        db.session.add(PostComment(post_id=p.id, user_id=c_author.id, body=cbody))

    # Tin nhắn 1:1 & Nhóm chat Ca 3 liên kết tự nhiên với bài đăng & thực đơn
    meal1_url = media_asset_url("feed_meal_1.jpg")
    meal2_url = media_asset_url("feed_meal_2.jpg")
    db.session.add_all([
        # 1:1 HV-102 (Trần Mai Phương) <-> Coach Mai Anh (coach_1)
        Message(sender_id=members[0].id, recipient_id=coaches[0].id, channel="private",
                image_url=meal1_url,
                body="Coach Mai Anh ơi, trưa nay em chuẩn bị mẹt cơm cá kho tộ, chén gạo lứt với canh bí đao rau muống luộc đúng thực đơn AI gợi ý nè ạ 🥢",
                created_at=datetime.now() - timedelta(minutes=38)),
        Message(sender_id=coaches[0].id, recipient_id=members[0].id, channel="private",
                body="Nhìn mẹt cơm cân đối xuất sắc quá Phương ơi, chị chấm 10/10 điểm nhé! 💚 Chiều 17h vào Ca 3 chị chỉnh thêm động tác Bird-Dog siết rãnh bụng nha.",
                created_at=datetime.now() - timedelta(minutes=31), read_at=datetime.now()),
        Message(sender_id=members[0].id, recipient_id=coaches[0].id, channel="private",
                body="Coach ơi, tối nay em đi sinh nhật ở nhà hàng Nhật, em có thể ăn sashimi cá hồi với salad không ạ?",
                created_at=datetime.now() - timedelta(minutes=9)),
        Message(sender_id=coaches[0].id, recipient_id=members[0].id, channel="private",
                body="Được nhé em, ưu tiên 150g cá hồi + salad, hạn chế sốt mayonnaise là giữ form cực chuẩn!",
                created_at=datetime.now() - timedelta(minutes=6), read_at=datetime.now()),
        Message(sender_id=members[0].id, recipient_id=coaches[0].id, channel="private",
                body="Dạ em cảm ơn Coach Mai Anh nhiều ạ ❤️",
                created_at=datetime.now() - timedelta(minutes=3)),

        # 1:1 HV-103 (Hoàng Lan Chi) <-> Coach Yến Vy (coach_2)
        Message(sender_id=members[1].id, recipient_id=coaches[1].id, channel="private",
                image_url=meal2_url,
                body="Coach Yến Vy ơi, bữa trưa văn phòng em ăn tô ức gà áp chảo, bơ tươi với khoai lang mật hạt quinoa như này đủ sức cho buổi chiều chưa ạ? 🥗",
                created_at=datetime.now() - timedelta(minutes=48)),
        Message(sender_id=coaches[1].id, recipient_id=members[1].id, channel="private",
                body="Đủ đạm sạch và tinh bột chậm luôn Lan Chi ơi! Chiều vào lớp giữ nhịp thở sâu nhé 🌸",
                created_at=datetime.now() - timedelta(minutes=40), read_at=datetime.now()),

        # Kênh vận hành có cấu trúc với Quản lý (tuân thủ nghiêm RBAC: channel='operations', không đính kèm ảnh)
        Message(sender_id=members[0].id, recipient_id=mgr.id, channel="operations", topic="schedule",
                body="Yêu cầu hỗ trợ về lịch ca", created_at=datetime.now() - timedelta(hours=5), read_at=datetime.now()),
        Message(sender_id=mgr.id, recipient_id=members[0].id, channel="operations", topic="schedule",
                body="Phản hồi hỗ trợ về lịch ca", created_at=datetime.now() - timedelta(hours=4, minutes=40), read_at=datetime.now()),
        Message(sender_id=members[3].id, recipient_id=mgr.id, channel="operations", topic="membership",
                body="Yêu cầu hỗ trợ về gói tập", created_at=datetime.now() - timedelta(hours=3)),
        Message(sender_id=mgr.id, recipient_id=members[3].id, channel="operations", topic="membership",
                body="Phản hồi hỗ trợ về gói tập", created_at=datetime.now() - timedelta(hours=2, minutes=45)),

        # Nhóm chat Ca 3 sôi nổi giữa Coach Mai Anh & hội chị em (HV-101..HV-104)
        Message(sender_id=coaches[0].id, shift_id=ca3.id,
                body="Chào cả lớp! Chiều nay 17h Ca 3 mình tập Glutes & Core kết hợp bài Bird-Dog giữ trục lưng - hông nhé 💪✨",
                created_at=datetime.now() - timedelta(hours=2, minutes=20)),
        Message(sender_id=members[1].id, shift_id=ca3.id,
                body="Chiều nay mình tập Ca 3 nha cả nhà 💕 Em vừa ăn trưa ức gà quinoa xong nhẹ bụng lắm!",
                created_at=datetime.now() - timedelta(hours=2)),
        Message(sender_id=members[2].id, shift_id=ca3.id,
                body="Em với chị Mai Phương chuẩn bị sẵn set đồ tím Lavender qua phòng tập đập tay high-five rồi đây ạ 🙌💜",
                created_at=datetime.now() - timedelta(hours=1, minutes=42)),
        Message(sender_id=members[0].id, shift_id=ca3.id,
                body="Hẹn cả nhà ở thảm tập nhé, nay quyết tâm giữ vững chuỗi streak 12 ngày liên tiếp! 🔥",
                created_at=datetime.now() - timedelta(hours=1, minutes=25)),
        Message(sender_id=hv101.id, shift_id=ca3.id,
                body="Tập xong mình ghé sảnh Lounge nhâm nhi trà thảo mộc rồi đặt lịch lớp Yoga sáng cuối tuần chung nha các chị 🌿🧘‍♀️",
                created_at=datetime.now() - timedelta(minutes=52)),
    ])

    # Voucher, đơn, bảo lưu, bữa ăn, nước
    db.session.add_all([
        Voucher(owner_id=members[0].id, granted_by_id=mgr.id, title="Quà Diamond tháng 10", percent=10,
                message="Cảm ơn chị đã đồng hành!", expires_on=today + timedelta(days=45)),
        Voucher(owner_id=members[5].id, granted_by_id=coaches[2].id, title="Thưởng chuyên cần", percent=5,
                expires_on=today + timedelta(days=30))])
    plan = Plan.query.filter_by(code="G3T").first()
    db.session.add(Order(user_id=members[4].id, plan_id=plan.id, branch_id=branches[0].id, shift_id=ca3.id,
                         coach_id=coaches[1].id, amount=plan.price, transfer_code="VF HV106 G3T", status="claimed"))
    db.session.add(FreezeRequest(user_id=members[6].id, days=14, reason="Đi công tác Hà Nội 2 tuần"))
    menu = {"bua_sang": [{"ten_mon": "Yến mạch sữa chua Hy Lạp & hạt chia (~180g)", "dinh_luong_g": 180, "calo": 310}],
            "bua_trua": [{"ten_mon": "Cá kho tộ + Cơm gạo lứt + Canh bí đao rau muống", "dinh_luong_g": 380, "calo": 485}],
            "bua_toi": [{"ten_mon": "Ức gà áp chảo mè rang + Bơ & Khoai lang nướng", "dinh_luong_g": 320, "calo": 445}]}
    db.session.add(MenuHistory(user_id=members[0].id, title="Thực đơn cân bằng S-Line hôm nay", total_calo=1240,
                               menu_data=json.dumps(menu, ensure_ascii=False), source="offline",
                               workout="Glutes & Core 35' + giãn cơ 10'"))
    db.session.add(MealLog(user_id=members[0].id, meal_key="bua_sang", followed_ai=True, score=9, coach_note="Bữa sáng rất chuẩn!"))
    db.session.add(MealLog(user_id=members[0].id, meal_key="bua_trua", followed_ai=True, photo_url=meal1_url, score=10,
                           coach_note="Mâm cơm cá kho gạo lứt rau xanh cân bằng đạm - xơ xuất sắc!"))
    db.session.add(MealLog(user_id=members[1].id, meal_key="bua_trua", followed_ai=True, photo_url=meal2_url, score=9,
                           coach_note="Salad ức gà bơ quinoa rất gọn nhẹ trước ca tập!"))
    db.session.add(WaterLog(user_id=members[0].id, ml=1250))
    db.session.add(Notification(user_id=members[0].id, text="Bạn nhận được voucher giảm 10% từ Quản lý", url="/app/rewards", icon="redeem"))
    db.session.commit()


if __name__ == "__main__":
    from app import create_app
    app = create_app()
    with app.app_context():
        if "--reset" in sys.argv:
            reset_db()
        seed_demo()
        print("Đã nạp dữ liệu demo.")
