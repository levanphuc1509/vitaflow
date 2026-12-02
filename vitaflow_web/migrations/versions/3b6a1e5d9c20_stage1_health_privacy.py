"""Stage 1 health data consent and measurement metadata.

Revision ID: 3b6a1e5d9c20
Revises: 93ea6a3be5fc
Create Date: 2026-11-16
"""
from alembic import op
import sqlalchemy as sa


def _has_table(bind, table_name):
    return table_name in sa.inspect(bind).get_table_names()


def _has_column(bind, table_name, column_name):
    return _has_table(bind, table_name) and any(
        column["name"] == column_name
        for column in sa.inspect(bind).get_columns(table_name)
    )


def _add_missing_columns(table_name, columns):
    bind = op.get_bind()
    if not _has_table(bind, table_name):
        raise sa.exc.NoSuchTableError(
            f"Revision {revision} requires existing table '{table_name}'."
        )
    missing = [column for column in columns if not _has_column(bind, table_name, column.name)]
    if missing:
        with op.batch_alter_table(table_name) as batch_op:
            for column in missing:
                batch_op.add_column(column)


revision = "3b6a1e5d9c20"
down_revision = "93ea6a3be5fc"
branch_labels = None
depends_on = None


def upgrade():
    _add_missing_columns("user", [
        sa.Column("ai_consent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("coach_share_consent", sa.Boolean(), nullable=False, server_default=sa.false()),
    ])
    _add_missing_columns("body_record", [
        sa.Column("source", sa.String(length=10), nullable=True),
        sa.Column("measured_at", sa.DateTime(), nullable=True),
    ])
    _add_missing_columns("health_profile", [
        sa.Column("formula_parameter", sa.String(length=12), nullable=True),
        sa.Column("dietary_preferences", sa.String(length=200), nullable=False, server_default="[]"),
    ])
    _add_missing_columns("message", [
        sa.Column("channel", sa.String(length=20), nullable=True),
        sa.Column("topic", sa.String(length=30), nullable=True),
    ])


def downgrade():
    for table_name, column_names in (
        ("message", ("topic", "channel")),
        ("health_profile", ("dietary_preferences", "formula_parameter")),
        ("body_record", ("measured_at", "source")),
        ("user", ("coach_share_consent", "ai_consent")),
    ):
        bind = op.get_bind()
        existing = [name for name in column_names if _has_column(bind, table_name, name)]
        if existing:
            with op.batch_alter_table(table_name) as batch_op:
                for name in existing:
                    batch_op.drop_column(name)
