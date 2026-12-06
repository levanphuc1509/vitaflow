import os
from datetime import timedelta
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent


class Config:
    APP_ENV = os.getenv("APP_ENV", "development")          # production -> bật các ràng buộc an toàn
    AUTO_CREATE_DB = os.getenv("AUTO_CREATE_DB", "1") == "1"
    SEED_DEMO = os.getenv("SEED_DEMO", "1" if APP_ENV != "production" else "0") == "1"
    DEFAULT_SECRET = "dev-only-doi-secret-key-truoc-khi-deploy"
    SECRET_KEY = os.getenv("SECRET_KEY", DEFAULT_SECRET)
    SESSION_COOKIE_SECURE = os.getenv("APP_ENV") == "production"
    BEHIND_PROXY = os.getenv("BEHIND_PROXY", "0") == "1"   # đứng sau nginx/Render/Fly: tin X-Forwarded-*
    COMPANY_NAME = os.getenv("COMPANY_NAME", "VitaFlow")
    SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", "support@vitaflow.vn")
    SUPPORT_PHONE = os.getenv("SUPPORT_PHONE", "1900 8888")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'instance' / 'vitaflow.db'}")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 6 * 1024 * 1024
    UPLOAD_FOLDER = str(BASE_DIR / "frontend" / "static" / "uploads")
    STATIC_MEDIA_FOLDER = str(BASE_DIR / "frontend" / "static" / "images" / "media")
    DESIGN_ASSETS_DIR = os.getenv("DESIGN_ASSETS_DIR", r"D:\DevWorkspace\Design_Assets\ảnh vitaflow")
    ALLOWED_IMAGE_EXT = {"png", "jpg", "jpeg", "webp", "gif"}
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(days=14)
    # VietQR (chuyển khoản)
    BANK_ID = os.getenv("BANK_ID", "MB")
    BANK_ACCOUNT = os.getenv("BANK_ACCOUNT", "0000000000")
    BANK_ACCOUNT_NAME = os.getenv("BANK_ACCOUNT_NAME", "CONG TY VITAFLOW")
    # Điểm chuyên cần -> hạng
    RANK_THRESHOLDS = (("Diamond", 400), ("Gold", 250), ("Silver", 120), ("Bronze", 0))
    WATER_GOAL_ML = 2000
