"""Phase 2: Nutrition & Training stream separation, versioning, physical indices.

Revision ID: aa0bb1cce2d3
Revises: 3b6a1e5d9c20
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa


revision = "aa0bb1cce2d3"
down_revision = "3b6a1e5d9c20"
branch_labels = None
depends_on = None


def upgrade():
    # --- Physical indices for BodyRecord (WHR, WHtR, source tracking) ---
    with op.batch_alter_table("body_record") as batch_op:
        batch_op.add_column(
            sa.Column("waist_cm", sa.Float(), nullable=True)
        )  # already exists but ensure
        batch_op.add_column(
            sa.Column("hip_cm", sa.Float(), nullable=True)
        )  # already exists but ensure
        batch_op.add_column(
            sa.Column("whr", sa.Float(), nullable=True)
        )  # Waist-to-Hip Ratio
        batch_op.add_column(
            sa.Column("whtr", sa.Float(), nullable=True)
        )  # Waist-to-Height Ratio
        batch_op.add_column(
            sa.Column("body_fat_source", sa.String(length=10), nullable=True)
        )  # 'device' or None
        batch_op.add_column(
            sa.Column("lbm_kg", sa.Float(), nullable=True)
        )  # Lean Body Mass estimate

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
    with op.batch_alter_table("training_session") as batch_op:
        # Table may not exist yet; create if needed
        pass

    # Create training_session table if not exists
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