"""Bổ sung idempotent lịch tập mẫu vào bảng training_session (chỉ THÊM, không sửa/xoá dữ liệu cũ).

    python scripts/seed_training_sessions.py --db %TEMP%\\vitaflow_test.db          # dry-run trên DB tạm
    python scripts/seed_training_sessions.py --db %TEMP%\\vitaflow_test.db --apply  # ghi vào DB tạm
    # KHÔNG chạy vào instance/vitaflow.db (database thật)
"""
import argparse
import hashlib
import shutil
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

TAG = "[VF-TRAIN]"

# Mẫu lịch tuần 4 buổi (offset từ Thứ Hai tuần hiện tại: 0=T2, 1=T3, 3=T5, 5=T7)
WEEKLY_TEMPLATE = [
    (0, "strength", "lower_body", 50, "tạ đòn, ghế tập, tạ đơn", "gym",
     f"{TAG} Mông & Đùi: Hip Thrust 4x12, Leg Press 3x12, Cable Kickback 3x15. Bảo vệ gối: không khóa khớp."),
    (1, "strength", "upper_body", 45, "máy kéo xô, máy kéo cáp, tạ đơn", "gym",
     f"{TAG} Thân trên & Core: Lat Pulldown 3x12, Seated Cable Row 3x12, Face Pull 3x15, Pallof Press 3x12."),
    (3, "cardio", "full_body", 35, "giày thể thao, thảm", "home",
     f"{TAG} Cardio Zone 2 & Core ổn định: Đi bộ nhanh 25p + Dead Bug 3x10 + Bird-Dog 3x10 (thân thiện gối/lưng)."),
    (5, "mobility", "full_body", 30, "thảm, con lăn foam", "home",
     f"{TAG} Phục hồi & Giãn cơ: Cat-Cow, Hip Flexor Stretch, Open Book, Foam Roll 10p."),
]


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest().upper()


def seed_sessions(cur: sqlite3.Cursor, today: date | None = None) -> int:
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    members = [r[0] for r in cur.execute("SELECT id FROM user WHERE role='member' AND active=1 ORDER BY id")]
    added = 0
    now_str = datetime.now().isoformat(sep=" ", timespec="seconds")
    for uid in members[:6]:
        for offset, s_type, focus, dur, equip, loc, notes in WEEKLY_TEMPLATE:
            day_str = (monday + timedelta(days=offset)).isoformat()
            exists = cur.execute(
                "SELECT 1 FROM training_session WHERE user_id=? AND day=? AND session_type=? AND notes LIKE ?",
                (uid, day_str, s_type, TAG + "%"),
            ).fetchone()
            if exists:
                continue
            cur.execute(
                """INSERT INTO training_session
                   (user_id, day, session_type, focus_area, duration_minutes, equipment, location, notes, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (uid, day_str, s_type, focus, dur, equip, loc, notes, now_str),
            )
            added += 1
    return added


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    db_path = Path(args.db)
    if not db_path.is_file():
        sys.exit(f"Không tìm thấy DB: {db_path}")

    before_hash = sha256(db_path)
    backup_path = None
    if args.apply:
        bdir = Path(__file__).resolve().parent.parent / "backups"
        bdir.mkdir(exist_ok=True)
        backup_path = bdir / f"vitaflow_before_training_{datetime.now():%Y%m%d_%H%M%S}.db"
        shutil.copy2(db_path, backup_path)
        if sha256(backup_path) != before_hash:
            sys.exit("Hash backup không khớp, dừng lại.")

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    cur = conn.cursor()
    before_cnt = cur.execute("SELECT COUNT(*) FROM training_session").fetchone()[0]
    try:
        cur.execute("BEGIN")
        added = seed_sessions(cur)
        fk_issues = cur.execute("PRAGMA foreign_key_check").fetchall()
        if fk_issues:
            raise RuntimeError(f"foreign_key_check lỗi: {fk_issues[:5]}")
        if args.apply:
            conn.commit()
        else:
            conn.rollback()
    except Exception:
        conn.rollback()
        raise
    finally:
        after_cnt = cur.execute("SELECT COUNT(*) FROM training_session").fetchone()[0]
        integrity = cur.execute("PRAGMA integrity_check").fetchone()[0]
        conn.close()

    mode = "APPLIED" if args.apply else "DRY-RUN"
    print(f"[{mode}] training_session: {before_cnt} -> {after_cnt} (+{added}) | integrity={integrity} | fk_issues=0")
    if backup_path:
        print(f"backup={backup_path} | after_sha256={sha256(db_path)}")


if __name__ == "__main__":
    main()
