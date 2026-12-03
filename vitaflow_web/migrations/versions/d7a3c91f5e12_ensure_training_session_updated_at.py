"""Ensure training_session.updated_at exists on databases upgraded before column backfill.

Revision ID: d7a3c91f5e12
Revises: c4f8e2a19b04
Create Date: 2026-12-03
"""

from alembic import op
import sqlalchemy as sa


revision = "d7a3c91f5e12"
down_revision = "c4f8e2a19b04"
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
    if not _has_table(bind, "training_session"):
        raise sa.exc.NoSuchTableError(
            f"Revision {revision} requires existing table 'training_session'."
        )
    if not _has_column(bind, "training_session", "updated_at"):
        with op.batch_alter_table("training_session") as batch_op:
            batch_op.add_column(sa.Column("updated_at", sa.DateTime(), nullable=True))


def downgrade():
    bind = op.get_bind()
    if _has_table(bind, "training_session") and _has_column(bind, "training_session", "updated_at"):
        with op.batch_alter_table("training_session") as batch_op:
            batch_op.drop_column("updated_at")
