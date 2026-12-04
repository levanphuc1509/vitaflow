# Triển khai máy chủ VitaFlow Web

VitaFlow Web phục vụ giao diện PC, Mobile Web responsive và backend Flask. Nếu sau này có native app riêng, phải đánh giá lại bảo mật API, xác thực, quyền truy cập và chính sách dữ liệu trước khi triển khai client đó.

## 1. Chọn nơi chạy
Bất kỳ nơi nào chạy được Docker/Python và có HTTPS: VPS (Ubuntu + nginx + certbot), Render, Fly.io, Railway… Cần tên miền và **ổ đĩa bền vững** cho thư mục `frontend/static/uploads` (ảnh hội viên); nếu dùng nền tảng có đĩa tạm, hãy gắn volume hoặc chuyển ảnh sang object storage trước khi chạy thật. SQLite là cấu hình mặc định trong local; chọn database production và kế hoạch backup/restore trước khi có dữ liệu thật.

## 2. Biến môi trường
Sao chép `.env.example`, điền đủ. Tối thiểu: `APP_ENV=production`, `SECRET_KEY`, `DATABASE_URL`, `BEHIND_PROXY=1`, thông tin `COMPANY_NAME/SUPPORT_EMAIL/SUPPORT_PHONE`, tài khoản ngân hàng VietQR.
Nếu thiếu `SECRET_KEY`, ứng dụng **từ chối khởi động** (cố ý) khi `APP_ENV=production`.

## 3. Chạy
```bash
docker build -t vitaflow .
docker run -d --name vitaflow --env-file .env -p 8000:8000 -v vitaflow_uploads:/app/frontend/static/uploads vitaflow
```
Đặt nginx/Caddy phía trước, trỏ domain → cổng 8000 và bật HTTPS (Let's Encrypt). Kiểm tra `https://domain/login`.

## 4. Tạo dữ liệu thật (KHÔNG có tài khoản demo khi production)
```bash
docker exec -it vitaflow python manage.py create-branch --name "Cơ sở 1" --address "Địa chỉ"
docker exec -it vitaflow python manage.py create-manager --email quanly@tencongty.vn --name "Họ tên"
```
Quản lý đăng nhập → thêm Coach (Nhân sự & Cơ sở), tạo ca tập, gói. Hội viên tự đăng ký trong app.
Quên mật khẩu: `python manage.py reset-password --email ...`.

## 5. Native app riêng (nếu được phát triển sau này)
Repository hiện không có client native. Trước khi phát hành một ứng dụng native, cần xác định endpoint/API contract, cơ chế xác thực và refresh token, RBAC theo đối tượng, rate limits, versioning, logging không lộ dữ liệu sức khỏe và quy trình review trên thiết bị thật. Không coi các endpoint hiện tại là `/api/v1/` nếu chưa thiết kế và kiểm thử phiên bản đó.

## 6. Thông báo đẩy (tuỳ chọn)
Backend có phần gửi push qua FCM/APNs nhưng repository hiện không chứa native client. Chỉ cấu hình credentials và bật tính năng này khi có client thực tế đã đăng ký token, consent phù hợp và kiểm thử end-to-end. Không commit service-account JSON hoặc khóa APNs.

## 7. Việc cần làm trước khi có dữ liệu thật
- **Migration CSDL:** dự án có Flask-Migrate/Alembic và `scripts/db_safe_upgrade.py`. Tạo migration, kiểm tra kế hoạch upgrade/downgrade trên database tạm và backup database đúng môi trường trước khi áp dụng. Không dùng `db.create_all()` thay migration cho bảng hiện có.
- Sao lưu PostgreSQL hằng ngày + sao lưu thư mục uploads.
- Kiểm tra cấu hình rate limit, HTTPS, `SECRET_KEY`, quyền file và logging.
- Giám sát lỗi (Sentry) và uptime.
- Nhờ luật sư rà soát **Chính sách quyền riêng tư & Điều khoản** (`frontend/templates/public/legal.html`) — đây là bản mẫu theo đúng luồng dữ liệu của app, chưa phải tư vấn pháp lý.
