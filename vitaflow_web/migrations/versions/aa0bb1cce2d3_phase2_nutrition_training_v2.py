"""Phase 2: Nutrition & Training stream separation, versioning, physical indices.

Revision ID: aa0bb1cce2d3
Revises: 3b6a1e5d9c20
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa


def _has_column(bind, table_name: str, col_name: str) -> bool:
    insp = sa.inspect(bind)
    if table_name not in insp.get_table_names():
        return False
    return any(c["name"] == col_name for c in insp.get_columns(table_name))


def _has_table(bind, table_name: str) -> bool:
    return table_name in sa.inspect(bind).get_table_names()


def _has_index(bind, table_name: str, index_name: str) -> bool:
    if not _has_table(bind, table_name):
        return False
    return any(index["name"] == index_name for index in sa.inspect(bind).get_indexes(table_name))


def _has_foreign_key(bind, table_name: str, column_name: str, referred_table: str) -> bool:
    if not _has_table(bind, table_name):
        return False
    return any(
        fk.get("constrained_columns") == [column_name]
        and fk.get("referred_table") == referred_table
        for fk in sa.inspect(bind).get_foreign_keys(table_name)
    )


def _add_missing_columns(table_name: str, columns) -> None:
    bind = op.get_bind()
    if not _has_table(bind, table_name):
        raise sa.exc.NoSuchTableError(
            f"Revision {revision} requires existing table '{table_name}'."
        )
    missing = [(name, column_type, nullable, server_default)
               for name, column_type, nullable, server_default in columns
               if not _has_column(bind, table_name, name)]
    if missing:
        with op.batch_alter_table(table_name) as batch_op:
            for name, column_type, nullable, server_default in missing:
                batch_op.add_column(
                    sa.Column(name, column_type, nullable=nullable, server_default=server_default)
                )


revision = "aa0bb1cce2d3"
down_revision = "3b6a1e5d9c20"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()

    # --- Physical indices for BodyRecord (WHR, WHtR, source tracking) ---
    body_cols = [
        ("waist_cm", sa.Float(), True, None),
        ("hip_cm", sa.Float(), True, None),
        ("whr", sa.Float(), True, None),
        ("whtr", sa.Float(), True, None),
        ("body_fat_source", sa.String(length=10), True, None),
        ("lbm_kg", sa.Float(), True, None),
    ]
    _add_missing_columns("body_record", body_cols)

    # --- Versioning for MenuHistory: track AI vs offline generation ---
    _add_missing_columns("menu_history", [
        ("version", sa.Integer(), False, "1"),
        ("parent_menu_id", sa.Integer(), True, None),
    ])
    if not _has_foreign_key(bind, "menu_history", "parent_menu_id", "menu_history"):
        with op.batch_alter_table("menu_history") as batch_op:
            batch_op.create_foreign_key(
                "fk_menu_history_parent_menu_id",
                "menu_history",
                ["parent_menu_id"],
                ["id"],
            )

    # --- Training sessions table: independent from nutrition ---
    if not _has_table(bind, "training_session"):
        op.create_table(
            "training_session",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("day", sa.Date(), nullable=False),
            sa.Column("session_type", sa.String(length=50), nullable=False),  # e.g., "strength", "cardio", "mobility"
            sa.Column("focus_area", sa.String(length=200), nullable=True),  # e.g., "legs", "core"
            sa.Column("duration_minutes", sa.Integer(), nullable=True),
            sa.Column("equipment", sa.String(length=200), nullable=True),  # comma-separated
            sa.Column("location", sa.String(length=200), nullable=True),  # gym, home, outdoors
            sa.Column("notes", sa.Text(), nullable=True),  # injury/illness notes
            sa.Column("created_at", sa.DateTime(), default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), onupdate=sa.func.now()),
            sa.ForeignKeyConstraint(
                ["user_id"], ["user.id"], name="fk_training_session_user_id_user"
            ),
        )

    if not _has_foreign_key(bind, "training_session", "user_id", "user"):
        with op.batch_alter_table("training_session") as batch_op:
            batch_op.create_foreign_key(
                "fk_training_session_user_id_user", "user", ["user_id"], ["id"]
            )

    for index_name, columns in (
        ("ix_training_session_user_id", ["user_id"]),
        ("ix_training_session_day", ["day"]),
        ("ix_training_session_user_day", ["user_id", "day"]),
    ):
        index_name = op.f(index_name)
        if not _has_index(bind, "training_session", index_name):
            op.create_index(index_name, "training_session", columns)

    # --- Store WHR/WHtR calculation metadata on HealthProfile ---
    _add_missing_columns("health_profile", [
        ("last_whr_calculation", sa.String(length=20), True, None),
        ("last_whtr_calculation", sa.String(length=20), True, None),
    ])


def downgrade():
    # --- Remove training_session table ---
    bind = op.get_bind()
    if _has_table(bind, "training_session"):
        op.drop_table("training_session")

    # --- Remove MenuHistory versioning ---
    if _has_table(bind, "menu_history"):
        columns = {column["name"] for column in sa.inspect(bind).get_columns("menu_history")}
        has_parent_fk = _has_foreign_key(bind, "menu_history", "parent_menu_id", "menu_history")
        if has_parent_fk or {"parent_menu_id", "version"} & columns:
            with op.batch_alter_table("menu_history") as batch_op:
                if has_parent_fk:
                    batch_op.drop_constraint(
                        batch_op.f("fk_menu_history_parent_menu_id"), type_="foreignkey"
                    )
                if "parent_menu_id" in columns:
                    batch_op.drop_column("parent_menu_id")
                if "version" in columns:
                    batch_op.drop_column("version")

    # --- Remove physical indices from BodyRecord ---
    if _has_table(bind, "body_record"):
        body_columns = {
            column["name"] for column in sa.inspect(bind).get_columns("body_record")
        }
        removable = ["lbm_kg", "body_fat_source", "whtr", "whr"]
        if any(name in body_columns for name in removable):
            with op.batch_alter_table("body_record") as batch_op:
                for name in removable:
                    if name in body_columns:
                        batch_op.drop_column(name)

    # --- Remove HealthProfile calculation metadata ---
    if _has_table(bind, "health_profile"):
        profile_columns = {
            column["name"] for column in sa.inspect(bind).get_columns("health_profile")
        }
        removable = ["last_whtr_calculation", "last_whr_calculation"]
        if any(name in profile_columns for name in removable):
            with op.batch_alter_table("health_profile") as batch_op:
                for name in removable:
                    if name in profile_columns:
                        batch_op.drop_column(name)