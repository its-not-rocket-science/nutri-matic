"""backfill Foundation Foods energy and folate (canonical foods plan 1.3)

Revision ID: 868a02252a15
Revises: cf2908ff260e
Create Date: 2026-11-28 00:00:00.000000

Data migration: adds the energy (from Atwater 958/957) and folate (from
total folate 417, minus the owner-reviewed fortified exclusions) values in
app/foundation_nutrients_2026_04_30.csv to Foundation rows that lack them,
through app.foundation_nutrients.apply. ingest_fdc.py applies the same
fallbacks from now on; this brings databases ingested before that up to
date.

Only inserts a missing (food, nutrient) row; never changes an existing
one. A food that is absent, or present under a different name (another
FDC release), is skipped and counted. Pinned to the extract's sha256;
skipped on a database with no FDC catalogue rows. Nutrient rows are not
part of the catalogue checksum, so phytate stable ids are unaffected.

Each row it inserts is recorded in foundation_nutrient_backfill (id,
food, nutrient, amount). downgrade() deletes only those rows, and only
while they still hold the recorded values, then drops the log. A value
that was already present (from a newer ingest or a manual
`python -m app.foundation_nutrients load`) was not added here, so it is
never removed.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.orm import Session


# revision identifiers, used by Alembic.
revision: str = '868a02252a15'
down_revision: Union[str, None] = 'cf2908ff260e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EXTRACT_SHA256 = "c7347c34dfaf8eaee4e7736edc51394e18a8b969eab078346a1267c0ab72e11d"
LOG_TABLE = "foundation_nutrient_backfill"


def upgrade() -> None:
    from app.foundation_nutrients import apply, file_sha256, load_extract

    log = op.create_table(
        LOG_TABLE,
        # no FK: the log must not block a re-ingest that replaces food_nutrients
        sa.Column("food_nutrient_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("food_id", sa.Integer, nullable=False),
        sa.Column("nutrient_key", sa.String, nullable=False),
        sa.Column("amount_per_100g", sa.Float, nullable=False),
    )
    current = file_sha256()
    if current != EXTRACT_SHA256:
        print(f"foundation nutrients: extract sha256 {current} is not this revision's pin; a later revision loads it")
        return
    db = Session(bind=op.get_bind())
    result = apply(db, load_extract())
    db.flush()
    if result.inserted_rows:
        op.bulk_insert(log, [{"food_nutrient_id": i, "food_id": f, "nutrient_key": k, "amount_per_100g": a}
                             for i, f, k, a in result.inserted_rows])
    print(result.summary())
    for line in result.name_mismatch[:20]:
        print(f"  name mismatch: {line}")


def downgrade() -> None:
    op.execute(sa.text(
        f"DELETE FROM food_nutrients WHERE EXISTS (SELECT 1 FROM {LOG_TABLE} l "
        "WHERE l.food_nutrient_id = food_nutrients.id AND l.food_id = food_nutrients.food_id "
        "AND l.nutrient_key = food_nutrients.nutrient_key AND l.amount_per_100g = food_nutrients.amount_per_100g)"
    ))
    op.drop_table(LOG_TABLE)
