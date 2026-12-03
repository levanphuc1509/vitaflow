"""Kiểm tra conftest thật sự cô lập DB test khỏi DB thật."""
import os
from pathlib import Path

from conftest import REAL_DB


def test_env_points_to_temp_db():
    # Test khác có thể tự đặt DB tạm riêng; điều bắt buộc là KHÔNG bao giờ trỏ vào DB thật.
    url = os.environ["DATABASE_URL"].replace("\\", "/")
    assert url.startswith("sqlite:///")
    assert Path(REAL_DB).as_posix() not in url and "instance/vitaflow.db" not in url


def test_config_never_resolves_to_real_db():
    from config import Config
    assert "instance/vitaflow.db" not in Config.SQLALCHEMY_DATABASE_URI.replace("\\", "/")
    assert Config.SEED_DEMO is False
