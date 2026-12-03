"""Bổ sung dữ liệu demo vào DB đã có (chỉ THÊM, không xoá/ghi đè, chạy lại không nhân đôi).

    python scripts/enrich_demo_data.py --db PATH            # dry-run: chạy rồi ROLLBACK
    python scripts/enrich_demo_data.py --db PATH --apply    # sao lưu vào backups/ rồi COMMIT

Nguyên tắc: không ALTER schema (DB phải ở Alembic head), không bật consent hộ người dùng,
Body Fat/LBM chỉ ghi khi nguồn = thiết bị đo; WHR/WHtR chỉ tính khi đủ số đo.
"""
import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

TAG = "[VF-ENRICH]"
REQUIRED = {
    "plan": {"code", "name", "kind", "days", "price"},
    "voucher": {"owner_id", "title", "percent"},
    "body_record": {"user_id", "day", "weight_kg", "waist_cm", "hip_cm", "bust_cm", "source", "measured_at",
                    "whr", "whtr", "body_fat", "body_fat_source", "lbm_kg", "note"},
    "menu_history": {"user_id", "day", "menu_data", "version", "parent_menu_id", "source", "title"},
    "training_session": {"user_id", "day", "session_type", "notes"},
    "water_log": {"user_id", "day", "ml"},
}
PLANS = [  # code <= 10 ký tự, kind ∈ gym|coach|combo
    ("G1T", "Gói Gym 1 tháng", "gym", 30, 550000), ("G6T", "Gói Gym 6 tháng", "gym", 180, 2650000),
    ("G12T", "Gói Gym 12 tháng", "gym", 365, 4600000), ("C1T", "Kèm Coach 1-1 · 30 ngày", "coach", 30, 1800000),
]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()


def check_schema(cur):
    missing = []
    for t, cols in REQUIRED.items():
        have = {r[1] for r in cur.execute(f'PRAGMA table_info("{t}")')}
        if not have:
            missing.append(f"{t} (thiếu bảng)")
        elif cols - have:
            missing.append(f"{t}: {sorted(cols - have)}")
    return missing


def ins(cur, table, row):
    cols = ", ".join(f'"{k}"' for k in row)
    cur.execute(f'INSERT INTO "{table}" ({cols}) VALUES ({", ".join("?" * len(row))})', list(row.values()))
    return cur.lastrowid


def ratio(a, b):
    return round(a / b, 3) if a and b else None


def enrich(cur, today=None):
    today = today or date.today()
    stats = dict.fromkeys(REQUIRED, 0)
    members = [r[0] for r in cur.execute("SELECT id FROM user WHERE role='member' AND active=1 ORDER BY id")]
    managers = [r[0] for r in cur.execute("SELECT id FROM user WHERE role='manager' ORDER BY id")]

    have = {r[0] for r in cur.execute("SELECT code FROM plan")}
    for code, name, kind, days, price in PLANS:
        if code not in have:
            ins(cur, "plan", {"code": code, "name": name, "kind": kind, "days": days, "price": price,
                              "perks": f"{TAG} gói bổ sung", "active": 1}); stats["plan"] += 1

    for uid in members[:3]:  # voucher cá nhân, % giảm
        if not cur.execute("SELECT 1 FROM voucher WHERE owner_id=? AND message LIKE ?", (uid, TAG + "%")).fetchone():
            ins(cur, "voucher", {"owner_id": uid, "granted_by_id": managers[0] if managers else None,
                                 "title": "Giảm 10% gia hạn", "percent": 10, "message": f"{TAG} ưu đãi gia hạn",
                                 "expires_on": (today + timedelta(days=30)).isoformat(),
                                 "created_at": datetime.now().isoformat(sep=" ")}); stats["voucher"] += 1

    for i, uid in enumerate(members[:6]):
        if cur.execute("SELECT 1 FROM body_record WHERE user_id=? AND note LIKE ?", (uid, TAG + "%")).fetchone():
            continue
        h = cur.execute("SELECT height_cm FROM health_profile WHERE user_id=?", (uid,)).fetchone()
        height = h[0] if h and h[0] else None              # không bịa chiều cao
        w, bust, waist, hip = 52.0 + i * 3, 82.0 + (i % 3) * 3, 64.0 + (i % 4) * 3, 90.0 + (i % 3) * 3
        device = i % 2 == 0                                 # một nửa đo bằng thiết bị -> có body fat thật
        bf = round(24.0 + i, 1) if device else None
        ins(cur, "body_record", {
            "user_id": uid, "day": (today - timedelta(days=i)).isoformat(), "weight_kg": w,
            "height_cm": height, "bust_cm": bust, "waist_cm": waist, "hip_cm": hip,
            "source": "device" if device else "manual",
            "measured_at": datetime.combine(today - timedelta(days=i), datetime.min.time()).replace(hour=7).isoformat(sep=" "),
            "whr": ratio(waist, hip), "whtr": ratio(waist, height),
            "body_fat": bf, "body_fat_source": "device" if device else None,
            "lbm_kg": round(w * (1 - bf / 100), 1) if bf else None,
            "note": f"{TAG} số đo 3 vòng ({'thiết bị' if device else 'tự đo'}); WHR/WHtR chỉ tham khảo"})
        stats["body_record"] += 1

    for uid in members[:3]:  # thực đơn v1 -> v2 (giữ v1, v2 trỏ parent)
        if cur.execute("SELECT 1 FROM menu_history WHERE user_id=? AND title LIKE ?", (uid, TAG + "%")).fetchone():
            continue
        base = cur.execute("SELECT COALESCE(MAX(version),0) FROM menu_history WHERE user_id=? AND day=?",
                           (uid, today.isoformat())).fetchone()[0]
        parent = None
        for v, meals in ((1, ["Yến mạch + trứng luộc", "Cơm gạo lứt + ức gà", "Cá hồi + salad"]),
                         (2, ["Bánh mì nguyên cám + sữa chua", "Bò nạc xào bông cải", "Tôm hấp + khoai lang"])):
            data = {"meals": dict(zip(("bua_sang", "bua_trua", "bua_toi"), meals)), "note": "dữ liệu demo"}
            parent = ins(cur, "menu_history", {
                "user_id": uid, "day": today.isoformat(), "title": f"{TAG} Thực đơn mẫu v{base + v}",
                "total_calo": None, "menu_data": json.dumps(data, ensure_ascii=False), "source": "offline",
                "version": base + v, "parent_menu_id": parent, "created_at": datetime.now().isoformat(sep=" ")})
            stats["menu_history"] += 1

    for uid in members[:3]:
        if not cur.execute("SELECT 1 FROM training_session WHERE user_id=? AND notes LIKE ?", (uid, TAG + "%")).fetchone():
            ins(cur, "training_session", {"user_id": uid, "day": today.isoformat(), "session_type": "strength",
                                          "focus_area": "lower_body", "duration_minutes": 45, "location": "gym",
                                          "equipment": "ta_don,tham", "created_at": datetime.now().isoformat(sep=" "),
                                          "notes": f"{TAG} khởi động 7 phút, nghỉ 60-90s giữa hiệp"})
            stats["training_session"] += 1

    for uid in members[:6]:  # UNIQUE(user_id, day) -> chỉ thêm khi chưa có
        if not cur.execute("SELECT 1 FROM water_log WHERE user_id=? AND day=?", (uid, today.isoformat())).fetchone():
            ins(cur, "water_log", {"user_id": uid, "day": today.isoformat(), "ml": 1250}); stats["water_log"] += 1
    return stats


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    db = Path(a.db)
    if not db.is_file():
        sys.exit(f"Không thấy DB: {db}")
    before = sha(db)
    conn = sqlite3.connect(db); conn.execute("PRAGMA foreign_keys=ON"); cur = conn.cursor()
    missing = check_schema(cur)
    if missing:
        conn.close(); sys.exit("Schema chưa ở Alembic head, hãy chạy migration trước (đã thử trên DB tạm):\n  " + "\n  ".join(missing))
    backup = None
    if a.apply:
        bdir = Path(__file__).resolve().parent.parent / "backups"; bdir.mkdir(exist_ok=True)
        backup = bdir / f"vitaflow_before_enrich_{datetime.now():%Y%m%d_%H%M%S}.db"
        conn.close(); shutil.copy2(db, backup)
        if sha(backup) != before:
            sys.exit("Backup không khớp hash, dừng lại.")
        conn = sqlite3.connect(db); conn.execute("PRAGMA foreign_keys=ON"); cur = conn.cursor()
    try:
        cur.execute("BEGIN")
        stats = enrich(cur)
        fk = cur.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            raise RuntimeError(f"foreign_key_check lỗi: {fk[:5]}")
        conn.commit() if a.apply else conn.rollback()
    except Exception:
        conn.rollback(); raise
    finally:
        integ = conn.execute("PRAGMA integrity_check").fetchone()[0]; conn.close()
    print(("ĐÃ GHI" if a.apply else "DRY-RUN (đã rollback)"), json.dumps(stats, ensure_ascii=False))
    print("integrity_check:", integ, "| backup:", backup or "-", "| DB đổi:", sha(db) != before)
    return stats


if __name__ == "__main__":
    main()
