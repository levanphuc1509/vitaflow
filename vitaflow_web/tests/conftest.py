"""Cấu hình chung cho pytest: luôn dùng SQLite tạm trong %TEMP%, không bao giờ đụng DB thật.

Biến môi trường được đặt NGAY khi pytest nạp file này (trước khi test import `config`/`app`),
vì `Config` đọc DATABASE_URL/SEED_DEMO lúc import.
"""
import hashlib
import os
import shutil
import tempfile
from pathlib import Path

import pytest

BASE_DIR = Path(__file__).resolve().parent.parent
REAL_DB = BASE_DIR / "instance" / "vitaflow.db"

_TMP = tempfile.mkdtemp(prefix="vitaflow-pytest-")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TMP, 'default.db').as_posix()}"
os.environ.setdefault("SECRET_KEY", "pytest-secret")
os.environ["SEED_DEMO"] = "0"          # test cần demo thì tự truyền config riêng


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


@pytest.fixture(scope="session", autouse=True)
def real_db_guard():
    """Đánh lỗi cả phiên test nếu DB thật bị thay đổi."""
    before = _digest(REAL_DB)
    yield
    after = _digest(REAL_DB)
    shutil.rmtree(_TMP, ignore_errors=True)
    assert before == after, f"DB thật {REAL_DB} đã bị thay đổi trong lúc chạy test!"


@pytest.fixture
def temp_db_uri(tmp_path):
    """URI SQLite tạm cho từng test."""
    return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
