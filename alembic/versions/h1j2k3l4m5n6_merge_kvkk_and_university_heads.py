"""Merge KVKK and university migration heads.

Revision ID: h1j2k3l4m5n6
Revises: d12f8c4a6b9e, g7h8i9j0k1l2
Create Date: 2026-04-22 12:30:00.000000

This is a no-op merge revision that unifies the KVKK/users branch and the
university launch-hardening branch so deploy commands can safely use
`alembic upgrade head`.
"""

from __future__ import annotations

from typing import Sequence, Union


revision: str = "h1j2k3l4m5n6"
down_revision: Union[str, Sequence[str], None] = ("d12f8c4a6b9e", "g7h8i9j0k1l2")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
