"""Stage 1 health data consent and measurement metadata.

Revision ID: 3b6a1e5d9c20
Revises: 93ea6a3be5fc
Create Date: 2026-11-16
"""
from alembic import op
import sqlalchemy as sa


revision = "3b6a1e5d9c20"
down_revision = "93ea6a3be5fc"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("user") as batch_op:
        batch_op.add_column(
            sa.Column("ai_consent", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(
            sa.Column("coach_share_consent", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    with op.batch_alter_table("body_record") as batch_op:
        batch_op.add_column(sa.Column("source", sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column("measured_at", sa.DateTime(), nullable=True))

    with op.batch_alter_table("health_profile") as batch_op:
        batch_op.add_column(sa.Column("formula_parameter", sa.String(length=12), nullable=True))
        batch_op.add_column(
            sa.Column("dietary_preferences", sa.String(length=200), nullable=False, server_default="[]")
        )

    with op.batch_alter_table("message") as batch_op:
        batch_op.add_column(sa.Column("channel", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("topic", sa.String(length=30), nullable=True))


def downgrade():
    with op.batch_alter_table("message") as batch_op:
        batch_op.drop_column("topic")
        batch_op.drop_column("channel")

    with op.batch_alter_table("health_profile") as batch_op:
        batch_op.drop_column("dietary_preferences")
        batch_op.drop_column("formula_parameter")

    with op.batch_alter_table("body_record") as batch_op:
        batch_op.drop_column("measured_at")
        batch_op.drop_column("source")

    with op.batch_alter_table("user") as batch_op:
        batch_op.drop_column("coach_share_consent")
        batch_op.drop_column("ai_consent")
