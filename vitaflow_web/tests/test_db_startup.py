import os
import sys
import tempfile
from types import SimpleNamespace

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import NoSuchTableError

from app import _init_db, create_app
from extensions import db


def _temporary_database():
    fd, path = tempfile.mkstemp(prefix="vitaflow_db_startup_", suffix=".db", dir=os.environ["TEMP"])
    os.close(fd)
    return path, "sqlite:///" + path.replace("\\", "/")


def _dispose(app):
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


def _create_legacy_schema(path):
    import sqlite3

    statements = (
        "CREATE TABLE user (id INTEGER PRIMARY KEY, member_code VARCHAR(20), "
        "coach_id INTEGER REFERENCES user(id))",
        "CREATE TABLE device_token (id INTEGER PRIMARY KEY, token VARCHAR(400))",
        "CREATE TABLE health_profile (id INTEGER PRIMARY KEY, user_id INTEGER)",
        "CREATE TABLE meal_log (id INTEGER PRIMARY KEY, user_id INTEGER, day DATE, meal_key VARCHAR(10))",
        "CREATE TABLE plan (id INTEGER PRIMARY KEY, code VARCHAR(10))",
        "CREATE TABLE post_like (id INTEGER PRIMARY KEY, post_id INTEGER, user_id INTEGER)",
        "CREATE TABLE user_block (id INTEGER PRIMARY KEY, user_id INTEGER, blocked_id INTEGER)",
        "CREATE TABLE water_log (id INTEGER PRIMARY KEY, user_id INTEGER, day DATE)",
        "CREATE TABLE body_record (id INTEGER PRIMARY KEY, user_id INTEGER, day DATE, "
        "weight_kg FLOAT, height_cm FLOAT, waist_cm FLOAT, hip_cm FLOAT, bust_cm FLOAT, body_fat FLOAT)",
        "CREATE TABLE message (id INTEGER PRIMARY KEY, sender_id INTEGER, recipient_id INTEGER, "
        "shift_id INTEGER, body VARCHAR(2000))",
        "CREATE TABLE menu_history (id INTEGER PRIMARY KEY, user_id INTEGER, day DATE, "
        "title VARCHAR(150), total_calo INTEGER, menu_data TEXT, source VARCHAR(12), workout VARCHAR(300))",
        "CREATE TABLE auth_throttle (id INTEGER PRIMARY KEY, key VARCHAR(120), hits INTEGER, "
        "window_start DATETIME, locked_until DATETIME)",
        "ALTER TABLE user ADD COLUMN ai_consent BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE body_record ADD COLUMN source VARCHAR(10)",
        "ALTER TABLE body_record ADD COLUMN whr FLOAT",
        "ALTER TABLE menu_history ADD COLUMN version INTEGER NOT NULL DEFAULT 1",
        "INSERT INTO user (id, member_code) VALUES (1, 'HV-101')",
        "INSERT INTO body_record (id, user_id, day, weight_kg, waist_cm, hip_cm) "
        "VALUES (1, 1, '2026-01-01', 56.2, 71.0, 92.0)",
    )
    connection = sqlite3.connect(path)
    try:
        for statement in statements:
            connection.execute(statement)
        connection.commit()
    finally:
        connection.close()


def test_empty_database_bootstraps_to_head_and_restarts_cleanly():
    path, uri = _temporary_database()
    config = {
        "SQLALCHEMY_DATABASE_URI": uri,
        "AUTO_CREATE_DB": True,
        "SEED_DEMO": False,
        "TESTING": True,
    }
    apps = []
    try:
        for _ in range(2):
            app = create_app(config)
            apps.append(app)
            with app.app_context():
                inspector = inspect(db.engine)
                assert db.session.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one() == "f6edb68113a6"
                assert {
                    "ai_consent",
                    "coach_share_consent",
                }.issubset({column["name"] for column in inspector.get_columns("user")})
                assert {
                    "whr",
                    "whtr",
                    "body_fat_source",
                    "lbm_kg",
                }.issubset({column["name"] for column in inspector.get_columns("body_record")})
                assert {
                    "version",
                    "parent_menu_id",
                }.issubset({column["name"] for column in inspector.get_columns("menu_history")})
                assert {
                    "last_whr_calculation",
                    "last_whtr_calculation",
                }.issubset({column["name"] for column in inspector.get_columns("health_profile")})
                assert "updated_at" in {
                    column["name"] for column in inspector.get_columns("training_session")
                }
        response = apps[-1].test_client().get("/")
        assert response.status_code == 200
    finally:
        for app in apps:
            _dispose(app)
        if os.path.exists(path):
            os.remove(path)


def test_legacy_database_migrates_and_keeps_existing_measurements(monkeypatch):
    path, uri = _temporary_database()
    _create_legacy_schema(path)
    app = None
    try:
        monkeypatch.setitem(
            sys.modules,
            "seed",
            SimpleNamespace(seed_demo=lambda: pytest.fail("Existing DB upgrades must not seed demo data")),
        )
        app = create_app({
            "SQLALCHEMY_DATABASE_URI": uri,
            "AUTO_CREATE_DB": True,
            "SEED_DEMO": True,
            "TESTING": True,
        })
        with app.app_context():
            assert db.session.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one() == "f6edb68113a6"
            assert db.session.execute(
                text("SELECT ai_consent, coach_share_consent FROM user WHERE id = 1")
            ).one() == (0, 0)
            assert db.session.execute(
                text("SELECT weight_kg, waist_cm, hip_cm, source, measured_at "
                     "FROM body_record WHERE id = 1")
            ).one() == (56.2, 71.0, 92.0, None, None)
    finally:
        if app is not None:
            _dispose(app)
        if os.path.exists(path):
            os.remove(path)


def test_existing_incomplete_database_surfaces_migration_error(monkeypatch):
    path, uri = _temporary_database()
    app = None
    try:
        import sqlite3

        connection = sqlite3.connect(path)
        try:
            connection.execute("CREATE TABLE unrelated_marker (id INTEGER PRIMARY KEY)")
            connection.commit()
        finally:
            connection.close()

        app = create_app({
            "SQLALCHEMY_DATABASE_URI": uri,
            "AUTO_CREATE_DB": False,
            "SEED_DEMO": False,
            "TESTING": True,
        })
        monkeypatch.setattr(
            db,
            "create_all",
            lambda: pytest.fail("create_all must not hide an existing database migration error"),
        )
        app.config["AUTO_CREATE_DB"] = True
        with app.app_context(), pytest.raises(NoSuchTableError):
            _init_db(app)
    finally:
        if app is not None:
            _dispose(app)
        if os.path.exists(path):
            os.remove(path)
