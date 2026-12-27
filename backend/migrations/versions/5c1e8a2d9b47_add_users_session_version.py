"""add users.session_version

Revision ID: 5c1e8a2d9b47
Revises: 3d7a9c5e1f20
Create Date: 2026-12-27 19:00:00.000000

Every access token now carries the account's session_version (`sv`).
Changing the password or "sign out other devices" increments it, which
ends every session holding an older token. Existing rows start at 0, the
same value a token without `sv` is read as, so nobody is signed out by
this migration.

Schema only; server default 0 fills existing rows. downgrade() drops the
column.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5c1e8a2d9b47'
down_revision: Union[str, None] = '3d7a9c5e1f20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('session_version', sa.Integer(), nullable=False, server_default='0'),
    )


def downgrade() -> None:
    op.drop_column('users', 'session_version')
