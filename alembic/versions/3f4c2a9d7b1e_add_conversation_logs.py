"""Add conversation_logs table

Revision ID: 3f4c2a9d7b1e
Revises: b58b3ce27d19
Create Date: 2025-12-26

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "3f4c2a9d7b1e"
down_revision: Union[str, Sequence[str], None] = "b58b3ce27d19"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "conversation_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("call_sid", sa.String(), nullable=True),
        sa.Column("summary", sa.String(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    with op.batch_alter_table("conversation_logs", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_conversation_logs_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_conversation_logs_clinic_id"), ["clinic_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_conversation_logs_user_id"), ["user_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_conversation_logs_call_sid"), ["call_sid"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("conversation_logs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_conversation_logs_call_sid"))
        batch_op.drop_index(batch_op.f("ix_conversation_logs_user_id"))
        batch_op.drop_index(batch_op.f("ix_conversation_logs_clinic_id"))
        batch_op.drop_index(batch_op.f("ix_conversation_logs_id"))

    op.drop_table("conversation_logs")


