# PROJECT CONTEXT: VITAFLOW WEB

## 1. CẤU TRÚC THƯ MỤC CHUẨN (Ổ D)
- **Thư mục gốc:** `D:\DevWorkspace\Projects\vitaflow`
- **`vitaflow_web/`:** Codebase duy nhất: backend Flask, giao diện Web PC + Mobile responsive và các API hiện có.
- **Database đích:** `vitaflow_web/instance/vitaflow.db`, cấu hình mặc định trong `vitaflow_web/config.py`; không đổi tên, reset hay trỏ sang database khác nếu chưa được duyệt.
- **Trạng thái database (2026-12-02):** Đã nâng cấp DB demo lên Alembic revision `aa0bb1cce2d3`; các hàng dữ liệu hiện có được giữ nguyên. Backup trước migration nằm tại `D:\DevWorkspace\Temp\vitaflow_pre_migration_20261202_145758.db`. `pytest -q tests` đạt 35 passed trên SQLite tạm trong `%TEMP%`; SQLite integrity và foreign-key checks trên DB demo đều sạch.
- **Migration khi khởi động:** DB trống được khởi tạo và stamp Alembic head; DB đã có schema chạy `flask db upgrade`, lỗi migration được hiển thị thay vì bị che bởi `create_all()`. Chỉ seed DB mới/trống; nâng cấp DB hiện có không seed lại.
- **Native app:** Chưa có trong codebase này. Nếu xây sau, đó sẽ là ứng dụng riêng gọi API; không giả định đã có `/api/v1/`.
- Database cũ của `vitaflow/` được lưu riêng tại `D:\DevWorkspace\Projects\_Archive_Cu\vitaflow_old_db\vitaflow.db`; không gộp tự động với database đích.

## 2. TỔNG QUAN & PHÂN QUYỀN (RBAC)
- **Nền tảng:** Phòng tập nhóm hiện đại, năng động cho cả nam và nữ (tập theo ca), kết hợp AI Coach dinh dưỡng & mạng xã hội nội bộ.
- **Tech Stack:** Python Flask (Backend), SQLAlchemy + Flask-Migrate/Alembic (Database), Tailwind CSS + Material Symbols (Frontend).
- **3 Tài khoản & Bảng màu bắt buộc:**
  1. **Manager (Quản lý):** Rolex Emerald Green (`#006039`) + Champagne Gold (`#C5A059`), nền `#F4F6F5`.
  2. **Coach (Huấn luyện viên):** Energetic Coral Orange (`#FF5A36`), nền `#FAF9F6`.
  3. **Member (Thành viên):** Soft Pastel Pink (`#F472B6`) + Lavender (`#A78BFA`), nền `#FAF5F5`.

## 3. NGUYÊN TẮC CODE BẤT BIẾN (DÀNH CHO CLAUDE / CHATGPT / DEEPSEEK / CLINE)
- Không nhồi nhét bảng biểu dày đặc; ưu tiên Clean Grid (Avatar + Tên) + Pop-up/Hover chi tiết.
- Chính sách dữ liệu sức khỏe đã chốt: Member xem dữ liệu của mình; chỉ Coach được phân công và có `coach_share_consent` mới được xem dữ liệu phù hợp; Manager không được xem dữ liệu sức khỏe nhạy cảm.
- Trạng thái hiện tại: RBAC cho dữ liệu sức khỏe chưa được triển khai/kiểm chứng đầy đủ; các route dinh dưỡng của Manager hiện vẫn trả về 200 trong smoke test. Không coi đây là quyền đã bị khóa; cần hoàn tất rà soát và thay đổi quyền ở bước bảo mật riêng trước khi bật dữ liệu sức khỏe mới.
- Khi trả về code, luôn ghi rõ đường dẫn file tương đối (ví dụ: `vitaflow_web/models.py` hoặc `vitaflow_web/blueprints/api.py`).
- Ảnh từ ComfyUI/Figma lưu tại `static/images/`, không dùng link ảnh chết bên ngoài.

## 4. AN TOÀN DỮ LIỆU
- Không dùng dữ liệu sức khỏe thật trong test; test phải trỏ tới database tạm trong `%TEMP%`.
- Mọi thay đổi schema cần migration Alembic, sao lưu và thử trên database tạm trước. DB demo hiện đã ở revision `aa0bb1cce2d3`; không chạy lại migration/pytest trỏ vào DB thật để kiểm thử.
- Khi kiểm thử, đặt `AUTO_CREATE_DB=0` và `SEED_DEMO=0` khi cần xác minh migration độc lập; không dùng `db.create_all()` để thay migration trên DB hiện hữu.
- Không dùng `User.period_mode` để suy luận chu kỳ hoặc tình trạng sức khỏe.
- Nội dung `ui_test/` và các ZIP chỉ là mockup tham khảo, không phải cam kết chức năng sản phẩm.
