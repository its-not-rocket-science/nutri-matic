"""load canonical foods (adds cooked forms for potatoes, chicken breast, spinach; cabbage, bulgur, quinoa, rice noodles)

Revision ID: a93f306823a1
Revises: 868a02252a15
Create Date: 2026-11-29 00:00:00.000000

Data migration: reloads the reviewed app/canonical_foods/canonical_foods_en_gb.csv
through app.canonical_foods.loader, as cf2908ff260e did. This revision's
file adds 11 canonicals, signed off 2026-11-29: the boiled/grilled state of
potatoes, chicken breast and spinach, and raw-or-dry plus cooked canonicals
for cabbage, bulgur, quinoa and rice noodles. It changes no existing
canonical, so the load creates those 11 and leaves the other 145 unchanged.

Pinned to the file's sha256; see 348add18915d for the pattern. Skipped on
a database with no FDC catalogue rows.

downgrade() removes exactly the 11 canonicals this revision added (and
their aliases, members and typical values), which is the state
cf2908ff260e left.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.orm import Session


# revision identifiers, used by Alembic.
revision: str = 'a93f306823a1'
down_revision: Union[str, None] = '868a02252a15'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CSV_SHA256 = "6a529625a4ac423023b16b2a051c11df24f58147f557369ab601ca2040ab1f89"
ADDED_KEYS = (
    'bulgur.cooked_boiled', 'bulgur.dry', 'cabbage.cooked_boiled', 'cabbage.raw',
    'chicken_breast.cooked_boiled', 'potatoes.cooked_boiled', 'quinoa.cooked_boiled', 'quinoa.dry',
    'rice_noodles.cooked_boiled', 'rice_noodles.dry', 'spinach.cooked_boiled',
)


def upgrade() -> None:
    from app.canonical_foods.csv_schema import file_sha256, load_file
    from app.canonical_foods.loader import load

    current = file_sha256()
    if current != CSV_SHA256:
        print(f"canonical foods: file sha256 {current} is not this revision's pin; a later revision loads it")
        return
    db = Session(bind=op.get_bind())
    result = load(db, load_file())
    db.flush()
    print(result.summary())


def downgrade() -> None:
    keys = sa.bindparam("keys", value=list(ADDED_KEYS), expanding=True)
    ids = "(SELECT id FROM canonical_foods WHERE key IN :keys)"
    bind = op.get_bind()
    for table in ("canonical_typical_values", "canonical_members", "canonical_aliases"):
        bind.execute(sa.text(f"DELETE FROM {table} WHERE canonical_food_id IN {ids}").bindparams(keys))
    bind.execute(sa.text("DELETE FROM canonical_foods WHERE key IN :keys").bindparams(keys))
