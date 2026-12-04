# VitaFlow — Quy tắc chung cho AI Agents

## 1. Cấu trúc Workspace
- `agents/`: Trí nhớ & trạng thái dự án (`PROJECT_MEMORY.md`, `CONTEXT.md`, `PROGRESS_REPORT.md`, `NEXT_STEPS.txt`). Luôn đọc `agents/PROJECT_MEMORY.md` trước khi sửa code lớn.
- `docs/`: Tài liệu vận hành & quy định dự án (`HUONG_DAN_KHOI_DONG.md`, `HUONG_DAN_CHAY_SERVER.txt`, `DEPLOY.md`, `STORE_LISTING.md`, `UI_MOBILE_MAPPING.md`, `RULES.md`, quy tắc phân quyền, thiết kế).
- `shared/`: Tài nguyên dùng chung giữa Web và App (SQLite database, catalog tĩnh, migrations).
  - `shared/catalogs/`: Catalog dữ liệu tĩnh dùng chung.
  - `shared/database/`: SQLite database dùng chung.
  - `shared/database/migrations/`: Database migrations.
- `vitaflow_web/`: Ứng dụng Web chính (Python / Flask / SQLite / Alembic).
  - `backend/`: Lớp nghiệp vụ (`services.py`, `security.py`, `api_guard.py`, `throttle.py`, `utils.py`, `ai_engine/`, `data/food_data.csv`). Các file gốc còn lại ở root `vitaflow_web/` (`services.py`, `security.py`, `api_guard.py`, `throttle.py`, `utils.py`, `ai_engine/*`) là shim tương thích ngược re-export từ `backend/*`. `app.py` import trực tiếp từ `backend.*`.
  - `frontend/templates/`: 80 file template HTML (`auth/`, `coach/`, `manager/`, `member/`, `m/` mobile, `partials/`, `public/`).
  - `frontend/static/`: Tài nguyên tĩnh (`css/`, `js/`, `img/`, `uploads/`).
  - `app.py`: Flask app factory, cấu hình `template_folder="frontend/templates"`, `static_folder="frontend/static"`.
  - `config.py`: `UPLOAD_FOLDER = str(BASE_DIR / "frontend" / "static" / "uploads")`.
  - `instance/vitaflow.db`: Database thật, **được bảo vệ tuyệt đối**, không được chạy test/migration lên file này.
- `vitaflow_app/`: Ứng dụng App (Rust — đang chuẩn bị khởi tạo).

## 2. Quy tắc bắt buộc
1. **Bảo vệ Database thật:** Tuyệt đối không chạy test làm thay đổi hoặc xóa dữ liệu trên file DB chính (`vitaflow_web/instance/vitaflow.db` hoặc `shared/database/vitaflow.db`). Mọi bài test `pytest` / `cargo test` phải dùng SQLite tạm trong `%TEMP%` (biến môi trường `DATABASE_URL`, `AUTO_CREATE_DB=0`, `SEED_DEMO=0`).
2. **Quyền Migration:** Chỉ Alembic trong `vitaflow_web` được phép thay đổi schema database.
3. **Phân quyền cứng (RBAC):** Giữ nghiêm ranh giới 3 vai trò (`manager`, `coach`, `member`). Manager chỉ quản lý vận hành, không xem dữ liệu sức khỏe/thực đơn riêng tư của member.
4. **Kiểm thử trước khi chốt:** Mọi thay đổi ở `vitaflow_web` phải chạy qua `pytest` và báo cáo rõ số lượng test đạt.
5. ## Cảnh báo sớm & Quản trị giới hạn phiên (Token / Context / Thời gian)
- **Cảnh báo chủ động trước khi cạn tài nguyên:** Khi nhận thấy tác vụ quá lớn, ngữ cảnh/token/thời gian sắp chạm ngưỡng hoặc không đủ sức hoàn tất trọn vẹn trong lượt hiện tại, agent phải chủ động báo trước thay vì làm ẩu cho xong hoặc cố gắng dồn ép gây gãy luồng.
- **Báo cáo trung thực trạng thái:** Tách bạch rõ ràng mục nào đã hoàn tất (`done`), mục nào đang làm dở (`in_progress`) và mục nào chưa làm / hoãn sang lượt sau (`pending` / `deferred`) — tuyệt đối không báo hoàn thành khi chưa xong.
- **Bảo toàn baseline & DB thật:** Luôn nêu rõ kết quả test hiện tại (ví dụ trên SQLite tạm trong `%TEMP%` với `AUTO_CREATE_DB=0`, `SEED_DEMO=0`) và xác nhận database thật `vitaflow_web/instance/vitaflow.db` không bị đụng tới.
- **Bàn giao gọn cho lượt/agent tiếp theo:** Khi dừng giữa chừng hoặc sắp hết lượt, tóm tắt ngắn gọn các file đã đụng tới, điểm còn dang dở và lát cắt nhỏ nhất có thể chạy tiếp ngay ở lượt sau.