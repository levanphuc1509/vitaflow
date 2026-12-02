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


revision = "aa0bb1cce2d3"
down_revision = "3b6a1e5d9c20"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()

    # --- Physical indices for BodyRecord (WHR, WHtR, source tracking) ---
    body_cols = [
        ("waist_cm", sa.Float(), True),
        ("hip_cm", sa.Float(), True),
        ("whr", sa.Float(), True),
        ("whtr", sa.Float(), True),
        ("body_fat_source", sa.String(length=10), True),
        ("lbm_kg", sa.Float(), True),
    ]
    missing_body = [(n, t, nl) for n, t, nl in body_cols if not _has_column(bind, "body_record", n)]
    if missing_body:
        with op.batch_alter_table("body_record") as batch_op:
            for name, col_type, nullable in missing_body:
                batch_op.add_column(sa.Column(name, col_type, nullable=nullable))

    # --- Versioning for MenuHistory: track AI vs offline generation ---
    with op.batch_alter_table("menu_history") as batch_op:
        batch_op.add_column(
            sa.Column("version", sa.Integer(), nullable=False, server_default="1")
        )
        batch_op.add_column(
            sa.Column("parent_menu_id", sa.Integer(), nullable=True)
        )
        # Add foreign key reference
        batch_op.create_foreign_key(
            batch_op.f("fk_menu_history_parent_menu_id"),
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
        )

    # --- Index on training sessions for user queries ---
    op.create_index(
        op.f("ix_training_session_user_day"),
        "training_session",
        ["user_id", "day"],
    )

    # --- Store WHR/WHtR calculation metadata on HealthProfile ---
    with op.batch_alter_table("health_profile") as batch_op:
        batch_op.add_column(
            sa.Column("last_whr_calculation", sa.String(length=20), nullable=True)
        )
        batch_op.add_column(
            sa.Column("last_whtr_calculation", sa.String(length=20), nullable=True)
        )


def downgrade():
    # --- Remove training_session table ---
    op.drop_table("training_session")

    # --- Remove MenuHistory versioning ---
    with op.batch_alter_table("menu_history") as batch_op:
        batch_op.drop_constraint(
            batch_op.f("fk_menu_history_parent_menu_id"), type_="foreignkey"
        )
        batch_op.drop_column("parent_menu_id")
        batch_op.drop_column("version")

    # --- Remove physical indices from BodyRecord ---
    with op.batch_alter_table("body_record") as batch_op:
        batch_op.drop_column("lbm_kg")
        batch_op.drop_column("body_fat_source")
        batch_op.drop_column("whtr")
        batch_op.drop_column("whr")
        batch_op.drop_column("hip_cm")
        batch_op.drop_column("waist_cm")

    # --- Remove HealthProfile calculation metadata ---
    with op.batch_alter_table("health_profile") as batch_op:
        batch_op.drop_column("last_whtr_calculation")
        batch_op.drop_column("last_whr_calculation")