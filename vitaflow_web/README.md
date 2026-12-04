# VitaFlow – Web quản lý phòng tập

Flask + SQLite + Tailwind CSS (CDN) + Material Symbols. Một ứng dụng phục vụ giao diện PC và Mobile Web responsive theo vai trò:

| Vai trò | Màu | Khu vực |
|---|---|---|
| Quản lý | Emerald `#006039` + Champagne Gold `#C5A059`, nền `#F4F6F5` | `/manager` |
| Coach | Coral `#FF5A36`, nền `#FAF9F6` | `/coach` |
| Thành viên | Pink `#F472B6` + Lavender `#A78BFA`, nền `#FAF5F5` | `/app` |

## Giao diện PC + Mobile Web
Một backend chọn giao diện theo thiết bị: điện thoại dùng `frontend/templates/m/`, máy tính/tablet dùng giao diện PC. Có nút chuyển đổi thủ công (`/view/mobile`, `/view/desktop`). Chức năng, API và phân quyền dùng chung. Đối chiếu giao diện: `docs/UI_MOBILE_MAPPING.md`.
Kiểm thử: `python smoke_test.py` (PC) và `python smoke_test_mobile.py` (mobile).

## Native app
Không có Capacitor hoặc native app trong repository hiện tại. Có thể xây một ứng dụng native riêng sau này; trước khi công bố API cho client đó cần thiết kế và xác minh hợp đồng API, xác thực và phân quyền.

## Chạy trên máy (local)
```bash
python -m venv venv
venv\Scripts\activate          # Windows   |   source venv/bin/activate  (macOS/Linux)
pip install -r requirements.txt
copy .env.example .env         # (cp trên macOS/Linux) rồi điền khoá nếu cần
python app.py                  # mở http://127.0.0.1:5000
```
Để mở trên điện thoại cùng Wi-Fi, chạy `powershell -NoProfile -ExecutionPolicy Bypass -File .\CHAY_SERVER.ps1` (hoặc `CHAY_SERVER.bat`). Script tìm địa chỉ mạng, mở web trên PC và in URL LAN để mở bằng trình duyệt điện thoại. Nếu Windows Firewall hỏi, cho phép mạng Private.
Lần chạy đầu trên DB trống sẽ tạo schema và nạp dữ liệu demo. Khi chạy với DB đã tồn tại, ứng dụng dùng Alembic để nâng cấp schema và không seed lại dữ liệu. Không dùng `python seed.py --reset` với DB đang chứa dữ liệu cần giữ.
Kiểm thử toàn bộ route + phân quyền: `python smoke_test.py`.

**Tài khoản demo** chỉ dùng phát triển/test (có nút điền nhanh ở trang đăng nhập)
- Quản lý: `manager@vitaflow.vn` / `manager123`
- Coach: `mai.anh@vitaflow.vn` / `coach123` (còn `yen.vy@…`, `thuy.duong@…`)
- Thành viên: `mai.phuong@gmail.com` / `member123` (hạng cao, có dữ liệu); `ngoc.diep@gmail.com` là hội viên **hết hạn** để thử cảnh báo.

## Cấu trúc
```
app.py            app factory, nav theo vai trò, context chung
config.py · extensions.py · models.py · seed.py
backend/services.py   nghiệp vụ: hạng, streak, điểm danh, gia hạn cộng dồn, chat, thực đơn, QR
backend/utils.py      @role_required, CSRF, upload ảnh, filter
backend/security.py   an toàn, phân quyền truy cập
backend/api_guard.py  API JSON, xác thực
backend/throttle.py   giới hạn tần suất
backend/ai_engine/    calculator (BMR/TDEE) · llm (Gemini) · rag (catalog món Việt) – tái dùng từ GYMFlow
frontend/templates/   layout.html + manager/ coach/ member/ partials/   (PC)
                      m/ …                                              (mobile, cùng cấu trúc)
frontend/static/      css/app.css (theme theo vai trò) · css/mobile.css · js/*.js dùng chung PC & mobile
```

## Phân quyền
`@manager_required`, `@coach_required`, `@member_required` (trong `backend/utils.py`) chặn theo `role`; vào nhầm cổng sẽ được đưa về trang của mình.
Quản lý chỉ xem dữ liệu vận hành; không đọc số đo, thực đơn, nhật ký ăn hay ảnh sức khỏe. Coach chỉ xem dữ liệu sức khỏe của học viên được phân công khi hội viên bật `coach_share_consent`; hội viên có thể rút quyền ngay. `ai_consent` là lựa chọn riêng để gửi payload ẩn danh gồm mục tiêu năng lượng, macro, lựa chọn ăn uống và danh mục món ăn tới Gemini. Không có consent, không chọn tham số công thức hoặc khi AI lỗi thì dùng gợi ý offline. Mọi POST có CSRF token.

## Luồng nghiệp vụ chính
- **Điểm danh:** Coach hiển thị QR ca (tự đổi mỗi 60 giây, ký bằng `itsdangerous`) → hội viên quét bằng camera điện thoại; hoặc Coach quét QR cá nhân của hội viên (camera) / nhập mã `HV-102`. Gói hết hạn sẽ bị từ chối và hiện ở danh sách cảnh báo. *Privacy Mode* che mọi thông tin, chỉ còn QR; thoát cần nhập lại mật khẩu Coach.
- **Streak & hạng:** điểm = 10/buổi (30 ngày) + 8/ngày streak + điểm “ăn chuẩn AI”. Diamond ≥ 400, Gold ≥ 250, Silver ≥ 120, còn lại Bronze (chỉnh ở `config.py`). Bật “chế độ nghỉ giữ streak” thì streak không bị ngắt khi nghỉ.
- **Nạp gói:** chọn gói/cơ sở/ca/Coach/voucher → mã VietQR + nội dung `VF HV102 G3T` → “Tôi đã chuyển khoản” → Quản lý xác nhận → **cộng dồn** ngày vào hạn hiện tại, gán Coach, đánh dấu voucher đã dùng.
- **Bảo lưu thẻ:** hội viên xin → Quản lý duyệt → hạn gói được cộng bù.
- **AI dinh dưỡng:** tham số công thức BMR/TDEE do hội viên tự chọn; có thể bỏ qua. WHR/WHtR (nếu được hiển thị) chỉ là chỉ số tham khảo. Gemini chỉ được gọi khi có `ai_consent`; không có API key vẫn chạy bằng thực đơn gợi ý offline.

## Cấu hình `.env`
`SECRET_KEY`, `GEMINI_API_KEY` (tuỳ chọn), `BANK_ID`/`BANK_ACCOUNT`/`BANK_ACCOUNT_NAME` (QR chuyển khoản), `DATABASE_URL` (mặc định `instance/vitaflow.db`). Không đổi hoặc reset database hiện có. Dùng database SQLite tạm trong `%TEMP%` cho mọi test và migration kiểm chứng. Có thể đặt `AUTO_CREATE_DB=0` và `SEED_DEMO=0` khi cần kiểm tra migration độc lập; không chạy pytest trỏ vào `instance/vitaflow.db`.

**Trạng thái DB demo (2026-12-02):** Đã ở Alembic revision `aa0bb1cce2d3`. Backup trước migration được lưu ngoài repository tại `D:\DevWorkspace\Temp\vitaflow_pre_migration_20261202_145758.db`. Test cuối trên DB tạm: `pytest -q tests` — 82 passed.

## Lưu ý
- Tailwind, font, icon, Chart.js, thời tiết (Open-Meteo), VietQR và thư viện quét QR đều tải qua internet.
- Một số tính năng camera cần HTTPS hoặc `localhost`; URL LAN HTTP có thể bị trình duyệt hạn chế.
- Khi đưa lên môi trường thật: đặt `SECRET_KEY` mạnh, chạy bằng gunicorn/waitress, `debug=False`, cân nhắc PostgreSQL.
