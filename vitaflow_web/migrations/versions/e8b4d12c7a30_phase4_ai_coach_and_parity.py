"""Phase 4: AI Coach food_notes, pinned promo posts, template workouts, and coach shift requests.

Revision ID: e8b4d12c7a30
Revises: d7a3c91f5e12
Create Date: 2026-12-04
"""

from alembic import op
import sqlalchemy as sa


revision = "e8b4d12c7a30"
down_revision = "d7a3c91f5e12"
branch_labels = None
depends_on = None


def _has_table(bind, table_name: str) -> bool:
    return table_name in sa.inspect(bind).get_table_names()


def _has_column(bind, table_name: str, col_name: str) -> bool:
    insp = sa.inspect(bind)
    if table_name not in insp.get_table_names():
        return False
    return any(c["name"] == col_name for c in insp.get_columns(table_name))


def upgrade():
    bind = op.get_bind()

    if _has_table(bind, "post"):
        with op.batch_alter_table("post") as batch_op:
            if not _has_column(bind, "post", "pinned"):
                batch_op.add_column(
                    sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false())
                )
            if not _has_column(bind, "post", "cta_label"):
                batch_op.add_column(sa.Column("cta_label", sa.String(length=80), nullable=True))
            if not _has_column(bind, "post", "cta_url"):
                batch_op.add_column(sa.Column("cta_url", sa.String(length=200), nullable=True))

    if _has_table(bind, "health_profile") and not _has_column(bind, "health_profile", "food_notes"):
        with op.batch_alter_table("health_profile") as batch_op:
            batch_op.add_column(
                sa.Column("food_notes", sa.String(length=600), nullable=True, server_default="")
            )

    if _has_table(bind, "training_session") and not _has_column(bind, "training_session", "is_template"):
        with op.batch_alter_table("training_session") as batch_op:
            batch_op.add_column(
                sa.Column("is_template", sa.Boolean(), nullable=False, server_default=sa.false())
            )

    if not _has_table(bind, "coach_shift_request"):
        op.create_table(
            "coach_shift_request",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("coach_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("shift_id", sa.Integer(), sa.ForeignKey("shift.id"), nullable=False),
            sa.Column("day", sa.Date(), nullable=False),
            sa.Column("req_type", sa.String(length=12), nullable=False, server_default="leave"),
            sa.Column("substitute_coach_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=True),
            sa.Column("reason", sa.String(length=300), nullable=True),
            sa.Column("status", sa.String(length=12), nullable=False, server_default="pending"),
            sa.Column("handled_by_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=True),
            sa.Column("manager_note", sa.String(length=300), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_coach_shift_request_coach_id", "coach_shift_request", ["coach_id"])
        op.create_index("ix_coach_shift_request_shift_id", "coach_shift_request", ["shift_id"])
        op.create_index("ix_coach_shift_request_day", "coach_shift_request", ["day"])
        op.create_index("ix_coach_shift_request_status", "coach_shift_request", ["status"])


def downgrade():
    bind = op.get_bind()
    if _has_table(bind, "coach_shift_request"):
        op.drop_table("coach_shift_request")
    if _has_table(bind, "training_session") and _has_column(bind, "training_session", "is_template"):
        with op.batch_alter_table("training_session") as batch_op:
            batch_op.drop_column("is_template")
    if _has_table(bind, "health_profile") and _has_column(bind, "health_profile", "food_notes"):
        with op.batch_alter_table("health_profile") as batch_op:
            batch_op.drop_column("food_notes")
    if _has_table(bind, "post"):
        with op.batch_alter_table("post") as batch_op:
            for col in ("cta_url", "cta_label", "pinned"):
                if _has_column(bind, "post", col):
                    batch_op.drop_column(col)
