"""add a trigram index on generic (non-branded) food names

Revision ID: 3d7a9c5e1f20
Revises: 8e4b2f6a1c93
Create Date: 2026-11-30 18:00:00.000000

search_foods_by_name_hits fetches a generic pool and a branded pool per
query. The generic pool filters `data_type IS NULL OR data_type <>
'branded_food'`, but through ix_foods_name_trgm a common word visits every
branded match only to discard it ("biscuit" -> "cookie": 59,000 branded
rows). This partial index covers the ~8,000 generic rows with the query's
exact predicate. On a full-catalogue copy it cut the 34 golden queries'
total time by about a third with identical results (see the PR).

Schema only; no data changes. downgrade() drops the index.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3d7a9c5e1f20'
down_revision: Union[str, None] = '8e4b2f6a1c93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        'ix_foods_name_trgm_generic', 'foods', ['name'], unique=False,
        postgresql_using='gin', postgresql_ops={'name': 'gin_trgm_ops'},
        postgresql_where=sa.text("data_type IS NULL OR data_type <> 'branded_food'"),
    )


def downgrade() -> None:
    op.drop_index(
        'ix_foods_name_trgm_generic', table_name='foods',
        postgresql_using='gin', postgresql_ops={'name': 'gin_trgm_ops'},
        postgresql_where=sa.text("data_type IS NULL OR data_type <> 'branded_food'"),
    )
