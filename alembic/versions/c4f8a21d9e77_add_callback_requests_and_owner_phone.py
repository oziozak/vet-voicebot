"""add callback requests table and owner_phone column

Revision ID: c4f8a21d9e77
Revises: 9d917d4ab8a4
Create Date: 2026-02-08 22:25:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c4f8a21d9e77"
down_revision: Union[str, Sequence[str], None] = "9d917d4ab8a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = set(inspector.get_table_names())

    clinic_columns = {col["name"] for col in inspector.get_columns("clinics")}
    if "owner_phone" not in clinic_columns:
        with op.batch_alter_table("clinics", schema=None) as batch_op:
            batch_op.add_column(sa.Column("owner_phone", sa.String(), nullable=True))

    if "callback_requests" not in table_names:
        op.create_table(
            "callback_requests",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("clinic_id", sa.Integer(), nullable=False),
            sa.Column("caller_phone", sa.String(), nullable=True),
            sa.Column("caller_name", sa.String(), nullable=True),
            sa.Column("reason", sa.String(), nullable=True),
            sa.Column("status", sa.String(), server_default="pending", nullable=False),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=True),
            sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_callback_requests_clinic_id", "callback_requests", ["clinic_id"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = set(inspector.get_table_names())

    if "callback_requests" in table_names:
        op.drop_index("ix_callback_requests_clinic_id", table_name="callback_requests")
        op.drop_table("callback_requests")

    clinic_columns = {col["name"] for col in inspector.get_columns("clinics")}
    if "owner_phone" in clinic_columns:
        with op.batch_alter_table("clinics", schema=None) as batch_op:
            batch_op.drop_column("owner_phone")
