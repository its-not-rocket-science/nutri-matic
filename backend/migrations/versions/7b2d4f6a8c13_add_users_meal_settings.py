"""add users.meal_settings

Revision ID: 7b2d4f6a8c13
Revises: 5c1e8a2d9b47
Create Date: 2026-12-30 18:00:00.000000

Custom meal categories and the order meals are shown in, stored per
account as JSON (see app/meal_categories.py). Null, the value every
existing row gets, means the four built-in meals in their usual order,
so nothing changes for existing users.

Schema only. downgrade() drops the column; any custom meal keys already
used by diary, meal-plan or template entries stay in those rows.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7b2d4f6a8c13'
down_revision: Union[str, None] = '5c1e8a2d9b47'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('meal_settings', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'meal_settings')
