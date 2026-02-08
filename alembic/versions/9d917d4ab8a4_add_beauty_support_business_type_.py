"""add beauty support: business_type, nullable pet_id, flat price, rename phone

Revision ID: 9d917d4ab8a4
Revises: 0ad7f087754c
Create Date: 2026-02-08 16:29:35.818902

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9d917d4ab8a4'
down_revision: Union[str, Sequence[str], None] = '0ad7f087754c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    clinic_columns = {col["name"] for col in inspector.get_columns("clinics")}

    # Preserve existing data by renaming the column instead of drop+add.
    if "twilio_phone_number" in clinic_columns and "phone_number" not in clinic_columns:
        with op.batch_alter_table("clinics", schema=None) as batch_op:
            batch_op.alter_column(
                "twilio_phone_number",
                existing_type=sa.String(),
                new_column_name="phone_number",
                existing_nullable=False,
            )

    if "business_type" not in clinic_columns:
        with op.batch_alter_table("clinics", schema=None) as batch_op:
            batch_op.add_column(sa.Column("business_type", sa.String(), server_default="vet", nullable=False))

    clinic_service_price_columns = {col["name"] for col in inspector.get_columns("clinic_service_prices")}
    if "price" not in clinic_service_price_columns:
        with op.batch_alter_table("clinic_service_prices", schema=None) as batch_op:
            batch_op.add_column(sa.Column("price", sa.String(), nullable=True))

    with op.batch_alter_table("appointments", schema=None) as batch_op:
        batch_op.alter_column("pet_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    """Downgrade schema."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    clinic_columns = {col["name"] for col in inspector.get_columns("clinics")}

    with op.batch_alter_table("appointments", schema=None) as batch_op:
        batch_op.alter_column("pet_id", existing_type=sa.Integer(), nullable=False)

    clinic_service_price_columns = {col["name"] for col in inspector.get_columns("clinic_service_prices")}
    if "price" in clinic_service_price_columns:
        with op.batch_alter_table("clinic_service_prices", schema=None) as batch_op:
            batch_op.drop_column("price")

    if "business_type" in clinic_columns:
        with op.batch_alter_table("clinics", schema=None) as batch_op:
            batch_op.drop_column("business_type")

    if "phone_number" in clinic_columns and "twilio_phone_number" not in clinic_columns:
        with op.batch_alter_table("clinics", schema=None) as batch_op:
            batch_op.alter_column(
                "phone_number",
                existing_type=sa.String(),
                new_column_name="twilio_phone_number",
                existing_nullable=False,
            )
