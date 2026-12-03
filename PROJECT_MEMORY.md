# VITAFLOW — HỒ SƠ KIẾN TRÚC & TIẾN ĐỘ TỔNG HỢP

## CẬP NHẬT TRẠNG THÁI MỚI NHẤT (2026-12-02)
- Bản ghi bên dưới vẫn giữ lịch sử các giai đoạn trước; các dòng hướng dẫn “bàn giao Giai đoạn 2 cho Cline” không còn là trạng thái hiện tại.
- Đã sửa an toàn luồng khởi tạo/nâng cấp Alembic, đồng bộ model với schema hiện hành và thêm `vitaflow_web/tests/test_db_startup.py`.
- DB demo `vitaflow_web/instance/vitaflow.db` đã được nâng cấp thành công từ `93ea6a3be5fc` lên `aa0bb1cce2d3`. Consent columns hiện diện; số dòng `user` (16), `body_record` (96), `health_profile` (12), `menu_history` (2), `training_session` (0) không đổi. SQLite integrity và foreign-key checks đều sạch.
- Backup trước migration: `D:\DevWorkspace\Temp\vitaflow_pre_migration_20261202_145758.db`.
- Kiểm thử cuối: `pytest -q tests` — **35 passed** trên SQLite tạm trong `%TEMP%` (8 deprecation warnings từ `migrations/env.py`, không làm test thất bại).
- Không chạy server sau migration. Các thay đổi code/tài liệu đang ở worktree, chưa xác nhận commit.
- Việc tiếp theo: có thể khởi động app bằng `vitaflow_web\CHAY_SERVER.ps1`; nếu phát sinh lỗi runtime, ghi lại traceback để xử lý. Tiếp tục giữ test/migration trên DB tạm, không reset hoặc ghi đè DB demo.

## 1. CẤU TRÚC DỰ ÁN & MÔI TRƯỜNG
- **Thư mục gốc:** `D:\DevWorkspace\Projects\vitaflow`
- **Codebase sản phẩm duy nhất:** `vitaflow_web/` (Flask backend + giao diện responsive PC/mobile). Thư mục `vitaflow/` cũ và `mobile-app/` đã dọn dẹp; database cũ lưu dự phòng tại `D:\DevWorkspace\Projects\_Archive_Cu\vitaflow_old_db\vitaflow.db`.
- **Database & Bảo mật vận hành:**
  - Tuyệt đối không chạy test hoặc migration trực tiếp trên database thật `vitaflow_web/instance/vitaflow.db` (luôn dùng DB SQLite tạm trong `%TEMP%` khi test).
  - Không commit file `.db`, `.env`, hay credentials lên Git.
  - Khi chạy Alembic migration trên DB tạm, bỏ qua `db.create_all()` và `seed_demo()` để kiểm chứng nâng cấp schema thật.

## 2. QUY TẮC PHÂN QUYỀN (RBAC) & MÀU SẮC BẮT BUỘC
- **Manager (Quản lý):**
  - Màu: Emerald (`#006039`) + Champagne Gold (`#C5A059`), nền `#F4F6F5`.
  - Quyền: Chỉ quản lý vận hành, nhân sự Coach, ca tập, gói tập, điểm danh, doanh thu. **TUYỆT ĐỐI KHÔNG** đọc dữ liệu sức khỏe nhạy cảm (`BodyRecord`, `HealthProfile`, thực đơn, `MealLog`, ảnh bữa ăn/tiến trình, chat sức khỏe).
- **Coach (Huấn luyện viên):**
  - Màu: Coral (`#FF5A36`), nền `#FAF9F6`.
  - Quyền: Chỉ xem dữ liệu tối thiểu của học viên được phân công **KHI VÀ CHỈ KHI** học viên bật `coach_share_consent == True`.
- **Member (Hội viên):**
  - Màu: Pink (`#F472B6`) + Lavender (`#A78BFA`), nền `#FAF5F5`.
  - Quyền: Toàn quyền bật/tắt độc lập `ai_consent` và `coach_share_consent` bất cứ lúc nào.

## 3. QUY TẮC CÔNG THỨC Y TẾ & AI ENGINE
- **Công thức BMR/TDEE:** Không mặc định ngầm hệ số `"nu"`. Cho phép người dùng tự chọn "tham số công thức" kèm giải thích và nút "Bỏ qua" (nếu bỏ qua thì không tính/không hiển thị BMR/TDEE suy ra và không tái sử dụng số cũ).
- **Chỉ số hình thể:** WHR/WHtR hiển thị dạng chỉ số tham khảo tùy chọn có chú thích không chẩn đoán. Hoãn ước tính Body Fat % và LBM khỏi MVP; chỉ cho nhập `body_fat` khi nguồn là `device` (máy đo thật). `BodyRecord` cũ để `source` và `measured_at` là `NULL`.
- **AI Gemini & Offline Fallback:** Chỉ gửi payload tối thiểu theo allowlist (mục tiêu calo/macro, hạn chế ăn uống có cấu trúc, danh mục món) — không gửi tên, email, SĐT, `user_id` hay ghi chú tự do chưa lọc. Khi `ai_consent == False` hoặc API lỗi, bắt buộc dùng fallback offline.
- **Xu hướng cá nhân hóa:** Không tự động đổi mục tiêu calo trong MVP; chỉ đưa gợi ý có giải thích để người dùng tự xác nhận hoặc bỏ qua.

## 4. LỘ TRÌNH 5 GIAI ĐOẠN (AI COACH V2)
- **Giai đoạn 0 (Đã xong - commit `136f8f8`):** Hợp nhất `vitaflow_web/`, dọn file thừa, baseline 18/18 pytest + 3 smoke tests xanh.
- **Giai đoạn 1 (ĐÃ HOÀN THÀNH - commit `19a883f`):** Khóa quyền dữ liệu sức khỏe của Manager; Coach chỉ xem dữ liệu phù hợp khi được phân công và có `coach_share_consent`; gỡ dữ liệu cá nhân khỏi landing; tách consent AI/Coach; chuẩn hóa nguồn/thời điểm đo; bỏ mặc định công thức ngầm; payload Gemini tối thiểu, fallback offline và cập nhật chính sách quyền riêng tư. Kiểm thử: `pytest -q tests` đạt **26/26**; smoke PC và mobile đều đạt; Alembic upgrade trên SQLite tạm đạt và dữ liệu BodyRecord cũ được giữ với `source`/`measured_at` là `NULL`. Không chạy migration/test trên `vitaflow_web/instance/vitaflow.db`.
- **Trạng thái codebase:** `vitaflow_web/` là codebase sản phẩm duy nhất, Flask backend và giao diện responsive PC/mobile. Giai đoạn 1 đã commit; các cập nhật tài liệu bàn giao hiện được ghi trong `PROJECT_MEMORY.md`, `PROGRESS_REPORT.md` và `NEXT_STEPS.txt`.
- **Bàn giao:** Dừng tại đây; chuẩn bị bàn giao Giai đoạn 2 cho Cline. Không tự bắt đầu triển khai Giai đoạn 2.
- **Giai đoạn 2 (Chờ Cline triển khai theo phê duyệt):** Tách 2 luồng AI độc lập (Dinh dưỡng & Tập luyện), versioning không xóa lịch sử cũ, kiểm tra đầu ra AI ở server, fallback offline và chuẩn bị RESTful JSON API `/api/v1/...`. Mọi migration/test chỉ dùng SQLite tạm trong `%TEMP%`.
- **Giai đoạn 3:** Lịch sử, biểu đồ xu hướng (phân biệt nguồn đo) & lớp gợi ý có giải thích (không tự đổi calo).
- **Giai đoạn 4:** Coach Co-pilot (duyệt/trả lại/bỏ qua kế hoạch, lưu `reviewed_by`, `reviewed_at`, `version`, Audit Log đầy đủ).


## 5. TRIỂN KHAI GIAI ĐOẠN 2 (TỔNG QUAN)

- **Tách 2 luồng độc lập:** Dinh dưỡng (thực đơn/macro) và Tập luyện (lịch/bài tập theo nhu cầu, số buổi, dụng cụ/địa điểm, lưu ý chấn thương/bệnh lý) — không nhồi chung giáo án tập vào thực đơn.
- **Chỉ số & quy chuẩn y tế:** Phân biệt trường hợp cùng chiều cao/cân nặng nhưng khác thể trạng/3 vòng/tỷ lệ mỡ (WHR, WHtR, ước tính Body Fat, LBM khi có dữ liệu); giữ nguyên nguyên tắc không chẩn đoán y tế, không tự suy diễn giới tính mặc định khi thiếu tham số.
- **Versioning / lịch sử:** Khi tạo lại kế hoạch dinh dưỡng hoặc tập luyện (kể cả cùng ngày), giữ nguyên lịch sử phiên bản cũ, không xóa đè dữ liệu cũ.
- **Bảo mật & độ tin cậy AI:** Chỉ gọi AI theo allowlist tối thiểu (không gửi thông tin định danh) khi có `ai_consent`; kiểm tra/xác thực cấu trúc đầu ra AI ở phía server; luôn có fallback offline khi thiếu consent hoặc AI lỗi/không khả dụng.
- **Migration & kiểm thử:** Nếu đổi schema, tạo Alembic migration và kiểm thử toàn bộ (migration, pytest, smoke test) trên SQLite tạm trong `%TEMP%`, tuyệt đối không đụng DB thật `vitaflow_web/instance/vitaflow.db`. Không commit `.db`, `.env` hoặc credentials.
- **RBAC & consent:** Manager: chỉ dữ liệu vận hành; Coach: học viên được phân công và có `coach_share_consent == True`; Member: toàn quyền bật/tắt `ai_consent` và `coach_share_consent` bất cứ lúc nào; payload AI gửi tối thiểu, không định danh; duy trì RBAC hiện hành.

- **Kết quả kiểm thử Giai đoạn 2:**
  - `pytest -q tests/training_routes.py`: **6 passed** (route training mới, RBAC, consent, versioning, fallback offline).
  - `pytest -q tests/test_api_rbac_security.py`: **26/26 passed** (RBAC, consent, payload an toàn, an toàn dữ liệu).
  - Tất cả test trên SQLite tạm `%TEMP%`; `AUTO_CREATE_DB=0`; `SEED_DEMO=0`; `PYTHONPATH=vitaflow_web`.
  - **Kết quả:** Giai đoạn 2 hoàn thành, codebase sẵn sàng cho Giai đoạn 3 (Lịch sử & Biểu đồ xu hướng).

- **Kết quả `git log -2 --oneline`:**
  ```
  a741372 (HEAD -> main) Giai đoạn 2: Tách luồng Dinh dưỡng & Tập luyện, chỉ số y tế và versioning
  f62fae4 (origin/main, origin/HEAD) setup thành công, qua bước 2
  ```

- **Kết quả `git status --short`:**
  ```
  nothing to commit, working tree clean
  ```

- **Giai đoạn 3:** Lịch sử, biểu đồ xu hướng (phân biệt nguồn đo) & lớp gợi ý có giải thích (không tự đổi calo).
- **Giai đoạn 4:** Coach Co-pilot (duyệt/trả lại/bỏ qua kế hoạch, lưu `reviewed_by`, `reviewed_at`, `version`, Audit Log đầy đủ).
