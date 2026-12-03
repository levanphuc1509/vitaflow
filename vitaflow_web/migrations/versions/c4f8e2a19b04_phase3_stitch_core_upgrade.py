"""Phase 3: Stitch UI core models, shift overrides, escalations, leads, training versioning.

Revision ID: c4f8e2a19b04
Revises: aa0bb1cce2d3
Create Date: 2026-12-03
"""

from alembic import op
import sqlalchemy as sa


revision = "c4f8e2a19b04"
down_revision = "aa0bb1cce2d3"
branch_labels = None
depends_on = None


def _has_table(bind, table_name: str) -> bool:
    return table_name in sa.inspect(bind).get_table_names()


def _has_column(bind, table_name: str, col_name: str) -> bool:
    insp = sa.inspect(bind)
    if table_name not in insp.get_table_names():
        return False
    return any(c["name"] == col_name for c in insp.get_columns(table_name))


def _has_index(bind, table_name: str, index_name: str) -> bool:
    if not _has_table(bind, table_name):
        return False
    return any(index["name"] == index_name for index in sa.inspect(bind).get_indexes(table_name))


def _add_missing_columns(table_name: str, columns, *, require_table: bool = True) -> None:
    bind = op.get_bind()
    if not _has_table(bind, table_name):
        if require_table:
            raise sa.exc.NoSuchTableError(
                f"Revision {revision} requires existing table '{table_name}'."
            )
        return
    missing = [
        (name, column_type, nullable, server_default)
        for name, column_type, nullable, server_default in columns
        if not _has_column(bind, table_name, name)
    ]
    if missing:
        with op.batch_alter_table(table_name) as batch_op:
            for name, column_type, nullable, server_default in missing:
                batch_op.add_column(
                    sa.Column(name, column_type, nullable=nullable, server_default=server_default)
                )


def upgrade():
    bind = op.get_bind()
    if not _has_table(bind, "user"):
        raise sa.exc.NoSuchTableError(f"Revision {revision} requires existing table 'user'.")

    _add_missing_columns("user", [
        ("coach_code", sa.String(length=20), True, None),
        ("bio", sa.String(length=500), True, None),
    ])

    _add_missing_columns("training_session", [
        ("updated_at", sa.DateTime(), True, None),
        ("plan_data", sa.Text(), True, None),
        ("source", sa.String(length=12), True, "offline"),
        ("version", sa.Integer(), False, "1"),
        ("coach_feedback", sa.String(length=500), True, None),
        ("reviewed_by_id", sa.Integer(), True, None),
        ("reviewed_at", sa.DateTime(), True, None),
    ])

    _add_missing_columns("post", [
        ("event_title", sa.String(length=160), True, None),
        ("event_date", sa.String(length=80), True, None),
    ], require_table=False)

    _add_missing_columns("escalation", [
        ("category", sa.String(length=30), True, "support"),
        ("title", sa.String(length=200), True, None),
        ("manager_note", sa.String(length=500), True, None),
        ("handled_by_id", sa.Integer(), True, None),
        ("updated_at", sa.DateTime(), True, None),
    ], require_table=False)

    if not _has_table(bind, "shift_override"):
        op.create_table(
            "shift_override",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("shift_id", sa.Integer(), nullable=False),
            sa.Column("day", sa.Date(), nullable=False),
            sa.Column("extra_slots", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("reason", sa.String(length=200), nullable=True),
            sa.Column("approved_by_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), default=sa.func.now()),
            sa.ForeignKeyConstraint(["shift_id"], ["shift.id"], name="fk_shift_override_shift_id"),
            sa.ForeignKeyConstraint(["approved_by_id"], ["user.id"], name="fk_shift_override_approved_by_id"),
            sa.UniqueConstraint("shift_id", "day", name="uq_shift_override_shift_day"),
        )
    for idx_name, cols in (
        ("ix_shift_override_shift_id", ["shift_id"]),
        ("ix_shift_override_day", ["day"]),
    ):
        if not _has_index(bind, "shift_override", op.f(idx_name)):
            op.create_index(op.f(idx_name), "shift_override", cols)

    if not _has_table(bind, "consultation_lead"):
        op.create_table(
            "consultation_lead",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("full_name", sa.String(length=120), nullable=False),
            sa.Column("phone", sa.String(length=30), nullable=False),
            sa.Column("branch_id", sa.Integer(), nullable=True),
            sa.Column("goal_topic", sa.String(length=160), nullable=True),
            sa.Column("preferred_time", sa.String(length=100), nullable=True),
            sa.Column("status", sa.String(length=15), nullable=True, server_default="new"),
            sa.Column("created_at", sa.DateTime(), default=sa.func.now()),
            sa.ForeignKeyConstraint(["branch_id"], ["branch.id"], name="fk_consultation_lead_branch_id"),
        )
    if not _has_index(bind, "consultation_lead", op.f("ix_consultation_lead_status")):
        op.create_index(op.f("ix_consultation_lead_status"), "consultation_lead", ["status"])

    if not _has_table(bind, "reception_request"):
        op.create_table(
            "reception_request",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("branch_id", sa.Integer(), nullable=True),
            sa.Column("kind", sa.String(length=20), nullable=False),
            sa.Column("note", sa.String(length=200), nullable=True),
            sa.Column("status", sa.String(length=12), nullable=True, server_default="pending"),
            sa.Column("created_at", sa.DateTime(), default=sa.func.now()),
            sa.ForeignKeyConstraint(["user_id"], ["user.id"], name="fk_reception_request_user_id"),
            sa.ForeignKeyConstraint(["branch_id"], ["branch.id"], name="fk_reception_request_branch_id"),
        )
    for idx_name, cols in (
        ("ix_reception_request_user_id", ["user_id"]),
        ("ix_reception_request_status", ["status"]),
    ):
        if not _has_index(bind, "reception_request", op.f(idx_name)):
            op.create_index(op.f(idx_name), "reception_request", cols)


def downgrade():
    bind = op.get_bind()
    for tbl in ("reception_request", "consultation_lead", "shift_override"):
        if _has_table(bind, tbl):
            op.drop_table(tbl)

    for tbl, removable in (
        ("escalation", ["updated_at", "handled_by_id", "manager_note", "title", "category"]),
        ("post", ["event_date", "event_title"]),
        ("training_session", ["reviewed_at", "reviewed_by_id", "coach_feedback", "version", "source", "plan_data"]),
        ("user", ["bio", "coach_code"]),
    ):
        if _has_table(bind, tbl):
            cols = {c["name"] for c in sa.inspect(bind).get_columns(tbl)}
            if any(name in cols for name in removable):
                with op.batch_alter_table(tbl) as batch_op:
                    for name in removable:
                        if name in cols:
                            batch_op.drop_column(name)
