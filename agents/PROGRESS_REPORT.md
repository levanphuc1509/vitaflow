# Báo cáo tiến độ — AI Coach VitaFlow

## Trạng thái hiện tại — 2026-12-02

- **Database demo:** Đã nâng cấp `vitaflow_web/instance/vitaflow.db` lên Alembic revision `aa0bb1cce2d3`.
- **Bảo toàn dữ liệu:** Số dòng trước/sau không đổi: `user` 16, `body_record` 96, `health_profile` 12, `menu_history` 2, `training_session` 0. `PRAGMA integrity_check` trả `ok`; `PRAGMA foreign_key_check` không có lỗi.
- **Backup:** `D:\DevWorkspace\Temp\vitaflow_pre_migration_20261202_145758.db`.
- **Test:** `pytest -q tests` đạt **35 passed** trên SQLite tạm trong `%TEMP%`; có 8 deprecation warnings trong Alembic env, không ảnh hưởng kết quả.
- **Migration startup:** DB trống được bootstrap rồi stamp Alembic head; DB hiện hữu được nâng bằng Alembic và lỗi không bị fallback `db.create_all()` che đi. DB hiện hữu không bị seed lại.
- **Server:** Chưa khởi chạy/smoke test sau migration. Bước vận hành kế tiếp là khởi động server và kiểm tra đăng nhập/trang chính; không cần chạy migration thủ công lần nữa nếu DB đã ở head.
- Các mục “bàn giao Giai đoạn 2 cho Cline” bên dưới là ghi chép lịch sử, không còn phản ánh trạng thái hiện tại.

## Giai đoạn 1: Hoàn thành

Giai đoạn 1 trên codebase hợp nhất `vitaflow_web/` đã hoàn tất và được commit:

- Commit: `19a883f` — `Bước 1: Giai đoạn 1 đã hoàn thành`
- `pytest -q tests`: **26/26 passed**.
- Smoke test PC: **đạt toàn bộ kiểm tra**.
- Smoke test mobile: **đạt toàn bộ kiểm tra**.
- `git diff --check`: sạch tại thời điểm kiểm tra/commit.
- Migration Alembic SQLite batch mode đã được nâng cấp trên DB SQLite tạm trong `%TEMP%`. Fixture có dữ liệu BodyRecord cũ; sau nâng cấp, dữ liệu đo được bảo toàn, `source` và `measured_at` vẫn `NULL`, consent mặc định tắt và revision đạt `3b6a1e5d9c20`.
- Không chạy test hoặc migration trên database thật `vitaflow_web/instance/vitaflow.db`.

## Phạm vi thay đổi đã commit

- **Dữ liệu và migration:** consent `ai_consent`/`coach_share_consent`, nguồn và thời điểm BodyRecord, tham số công thức, lựa chọn ăn uống có cấu trúc, metadata trao đổi vận hành; thêm migration `3b6a1e5d9c20_stage1_health_privacy.py`.
- **RBAC và quyền riêng tư:** chặn Manager khỏi dữ liệu sức khỏe nhạy cảm; Coach cần đúng học viên được phân công và consent; kiểm soát ảnh sức khỏe, chat và dữ liệu landing; giữ dữ liệu lịch sử cho Member khi rút consent.
- **AI và dinh dưỡng:** bỏ mặc định công thức ngầm, cho phép bỏ qua phép tính BMR/TDEE, giới hạn body-fat cho nguồn thiết bị, giảm thiểu payload Gemini và dùng fallback offline.
- **Giao diện/tài liệu:** cập nhật trải nghiệm Member/Coach/Manager PC và mobile, chính sách quyền riêng tư, nhãn nguồn số đo và nội dung trao đổi vận hành; giữ đúng màu theo vai trò.
- **Test và smoke:** bổ sung/cập nhật kiểm thử RBAC, consent, payload, ảnh và hành vi ứng dụng PC/mobile.
- **File mới chính:** migration Giai đoạn 1, `ai_engine/dietary.py`, template trao đổi vận hành cho Manager và partial thẻ hội viên Manager. Template dinh dưỡng của Manager đã bị gỡ để tránh lộ dữ liệu sức khỏe.

## Bàn giao

Codebase sản phẩm duy nhất là `vitaflow_web/`. Giai đoạn 1 đã hoàn thành; dừng công việc tại đây để bàn giao Giai đoạn 2 cho Cline. Không đụng database thật, không chạy migration trên DB thật và không tự bắt đầu Giai đoạn 2.
