VITAFLOW - KHỞI ĐỘNG WEB PC / MOBILE RESPONSIVE

1. Mở thư mục D:\DevWorkspace\Projects\vitaflow\vitaflow_web.
2. Khởi động ứng dụng:
   - Nếu đã tạo môi trường ảo: .\.venv\Scripts\Activate.ps1
   - Chạy: python app.py
   - Hoặc dùng CHAY_SERVER.bat để mở web trên máy tính và truy cập bằng điện thoại cùng Wi-Fi.
3. Trên máy tính mở http://127.0.0.1:5000. Điện thoại dùng URL LAN được in trong terminal.

CHAY_SERVER.ps1 không build hoặc cấu hình ứng dụng native. Native mobile app riêng chưa nằm trong repository.

Database mặc định: vitaflow_web\instance\vitaflow.db. Không đổi tên hoặc reset.

Trạng thái database (2026-12-02): DB demo đã ở Alembic revision aa0bb1cce2d3. Ứng dụng tự nâng cấp DB hiện hữu khi khởi động; không chạy lệnh reset. Backup trước migration: D:\DevWorkspace\Temp\vitaflow_pre_migration_20261202_145758.db.
Mọi test/migration kiểm chứng phải dùng DB SQLite tạm trong %TEMP%. pytest -q tests gần nhất: 35 passed. Server chưa được smoke test sau migration.