"""Legacy baseline (no-op)

Revision ID: b79a79f6782e
Revises:
Create Date: 2026-01-01

This revision exists to bridge older databases that were stamped with
`b79a79f6782e` but do not have the corresponding migration file in the repo.

It intentionally performs no DDL.
"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b79a79f6782e"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # no-op
    return


def downgrade() -> None:
    # no-op
    return


