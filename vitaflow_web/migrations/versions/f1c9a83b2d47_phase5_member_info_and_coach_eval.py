"""Phase 5: User birth_date, hometown & cover_url; BodyRecord coach progress evaluation.

Revision ID: f1c9a83b2d47
Revises: e8b4d12c7a30
Create Date: 2026-12-04
"""

from alembic import op
import sqlalchemy as sa


revision = "f1c9a83b2d47"
down_revision = "e8b4d12c7a30"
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

    if _has_table(bind, "user"):
        with op.batch_alter_table("user") as batch_op:
            if not _has_column(bind, "user", "birth_date"):
                batch_op.add_column(sa.Column("birth_date", sa.Date(), nullable=True))
            if not _has_column(bind, "user", "hometown"):
                batch_op.add_column(sa.Column("hometown", sa.String(length=160), nullable=True))
            if not _has_column(bind, "user", "cover_url"):
                batch_op.add_column(sa.Column("cover_url", sa.String(length=300), nullable=True))

    if _has_table(bind, "body_record"):
        with op.batch_alter_table("body_record") as batch_op:
            if not _has_column(bind, "body_record", "coach_rating"):
                batch_op.add_column(sa.Column("coach_rating", sa.String(length=20), nullable=True))
            if not _has_column(bind, "body_record", "coach_comment"):
                batch_op.add_column(sa.Column("coach_comment", sa.String(length=400), nullable=True))
            if not _has_column(bind, "body_record", "evaluated_by_id"):
                batch_op.add_column(
                    sa.Column(
                        "evaluated_by_id",
                        sa.Integer(),
                        sa.ForeignKey("user.id", name="fk_body_record_evaluated_by_id"),
                        nullable=True,
                    )
                )
            if not _has_column(bind, "body_record", "evaluated_at"):
                batch_op.add_column(sa.Column("evaluated_at", sa.DateTime(), nullable=True))


def downgrade():
    bind = op.get_bind()
    if _has_table(bind, "body_record"):
        with op.batch_alter_table("body_record") as batch_op:
            for col in ("evaluated_at", "evaluated_by_id", "coach_comment", "coach_rating"):
                if _has_column(bind, "body_record", col):
                    batch_op.drop_column(col)
    if _has_table(bind, "user"):
        with op.batch_alter_table("user") as batch_op:
            for col in ("cover_url", "hometown", "birth_date"):
                if _has_column(bind, "user", col):
                    batch_op.drop_column(col)
