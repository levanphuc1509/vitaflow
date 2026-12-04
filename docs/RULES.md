# Quy tắc Rule tập trung (Rule)

## 1. Phân quyền & Xem chỉ số cơ thể

- **Member ↔ Member**: Tôn trọng cài đặt `private` của từng thành viên. Không ai được xem số đo của người khác khi `private` bật.
- **Coach ↔ Thành viên trong nhóm được phân công**: Được xem chỉ số cơ thể **miễn là** học viên nằm trong nhóm/ca tập đang phụ trách của Coach đó, **không bị chặn** bởi trạng thái `private` của học viên. Tuy nhiên, vẫn phải kiểm tra quyền chặt ở server (ownership/foreign key), không truy cập chéo nhóm của Coach khác.
- **Quản lý ↔ Thành viên**: Manager **không** được xem dữ liệu sức khỏe/thực đơn nhạy cảm của member. Phân quyền này khác với Coach - Manager chỉ quản lý vận hành (ca, gói, doanh thu), không xem dữ liệu sức khỏe cá nhân.
- **Quyết định ở server**: Tất cả quyết định quyền xem dựa trên database/session phía server, không phụ thuộc User-Agent hoặc client.

## 2. Consent & AI

- **Tách riêng 2 cờ**:
  - `ai_consent`: Cho phép AI Coach gửi gợi ý (mặc định **TẮT** khi tạo tài khoản mới).
  - `coach_share_consent`: Cho phép Coach xem số đo cơ thể (mặc định **TẮT** khi tạo tài khoản mới).
- **Payload gửi AI**: Chỉ gửi dữ liệu tối thiểu cần thiết cho gợi ý (tuổi, cân nặng, chiều cao, mục tiêu, dietary preferences dạng allowlist). **Không bao giờ gửi**: tên, email, số điện thoại, ID user, hoặc bất kỳ thông tin định danh cá nhân nào.
- **Validate đầu ra**: Kiểm tra kết quả AI ở server trước khi hiển thị cho người dùng.
- **Fallback offline**: Khi `ai_consent` hoặc `coach_share_consent` tắt, hoặc AI lỗi (502/timeout), tự động chuyển sang gợi ý offline có sẵn (food catalog + training plans từ database), không hiển thị lỗi AI cho user.
- **Không tự động đổi mục tiêu calo**: Gợi ý cá nhân hóa chỉ là hỗ trợ để user lựa chọn/bỏ qua, **không tự động chỉnh sửa** mục tiêu calo hoặc dữ liệu diet trong database khi chưa có xác nhận rõ ràng từ user.

## 3. Công thức & versioning

- **Không suy diễn giới tính mặc định**: Khi thiếu tham số cần thiết, hệ thống **không tính** WHR/WHtR hoặc Body Fat %, không hiển thị kết quả thiếu tham số.
- **Chỉ tính khi đủ tham số**: `age` (18-100), `weight` (25-300kg), `height` (100-250cm) là bắt buộc để tính BMR/TDEE.
- **Gắn nhãn tham khảo**: WHR (Viêu - Hü) và WHtR (Viêu - Chiều cao) chỉ mang tính **tham khảo kèm giải thích**, **không chẩn đoán y khoa**.
- **Tách 2 luồng**: Luồng **Dinh dưỡng** và **Tập luyện** độc lập, có lịch sử phiên bản riêng. Khi tạo phiên bản mới, **không xóa hoặc đè** bản cũ - luôn tạo phiên bản mới (versioning), giữ toàn bộ lịch sử.

## 4. An toàn DB & vận hành

- **Tuyệt đối**: Không chạy test/migration lên database thật `vitaflow_web/instance/vitaflow.db`.
- **Chỉ dùng SQLite tạm**: Biến môi trường `DATABASE_URL`, `AUTO_CREATE_DB=0`, `SEED_DEMO=0`.
- **Kiểm tra hash DB thật**: Trước và sau khi chạy test, hash SHA256 của `instance/vitaflow.db` phải **không đổi**. Code có kiểm tự động như `test_conftest_isolation.py` sẽ báo lỗi nếu DB thay đổi.
- **Migration qua Alembic**: Thay đổi schema chỉ thông qua `flask db migrate` / `flask db upgrade`, test trên database tạm trước khi áp dụng.