"""add callback requests and clinic owner phone

Revision ID: c4e2d7f9a1b3
Revises: 9d917d4ab8a4
Create Date: 2026-02-08 21:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c4e2d7f9a1b3"
down_revision: Union[str, Sequence[str], None] = "9d917d4ab8a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    clinic_columns = {col["name"] for col in inspector.get_columns("clinics")}
    if "owner_phone" not in clinic_columns:
        with op.batch_alter_table("clinics", schema=None) as batch_op:
            batch_op.add_column(sa.Column("owner_phone", sa.String(), nullable=True))

    table_names = set(inspector.get_table_names())
    if "callback_requests" not in table_names:
        op.create_table(
            "callback_requests",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("clinic_id", sa.Integer(), nullable=False),
            sa.Column("caller_phone", sa.String(), nullable=True),
            sa.Column("caller_name", sa.String(), nullable=True),
            sa.Column("reason", sa.String(), nullable=True),
            sa.Column("status", sa.String(), nullable=False, server_default="pending"),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=True),
            sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_callback_requests_id"), "callback_requests", ["id"], unique=False)
        op.create_index(op.f("ix_callback_requests_clinic_id"), "callback_requests", ["clinic_id"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    table_names = set(inspector.get_table_names())
    if "callback_requests" in table_names:
        index_names = {idx["name"] for idx in inspector.get_indexes("callback_requests")}
        if op.f("ix_callback_requests_clinic_id") in index_names:
            op.drop_index(op.f("ix_callback_requests_clinic_id"), table_name="callback_requests")
        if op.f("ix_callback_requests_id") in index_names:
            op.drop_index(op.f("ix_callback_requests_id"), table_name="callback_requests")
        op.drop_table("callback_requests")

    clinic_columns = {col["name"] for col in inspector.get_columns("clinics")}
    if "owner_phone" in clinic_columns:
        with op.batch_alter_table("clinics", schema=None) as batch_op:
            batch_op.drop_column("owner_phone")
