"""load canonical foods (adds tinned sweetcorn with its liquid, and tinned pineapple in juice)

Revision ID: 8e4b2f6a1c93
Revises: 5c1e8d2b7a40
Create Date: 2026-11-30 12:00:00.000000

Data migration: reloads the reviewed app/canonical_foods/canonical_foods_en_gb.csv
through app.canonical_foods.loader, as 5c1e8d2b7a40 did. This revision's
file adds 3 canonicals, signed off 2026-11-30: sweetcorn canned with its
liquid, and pineapple canned in juice, drained (the default) and with its
juice. It changes no existing canonical, so the load creates those 3 and
leaves the other 158 unchanged.

Pinned to the file's sha256; see 348add18915d for the pattern. Skipped on
a database with no FDC catalogue rows.

downgrade() removes exactly the 3 canonicals this revision added (and
their aliases, members and typical values), which is the state
5c1e8d2b7a40 left.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.orm import Session


# revision identifiers, used by Alembic.
revision: str = '8e4b2f6a1c93'
down_revision: Union[str, None] = '5c1e8d2b7a40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CSV_SHA256 = "301ac26fd30db464886ef304a4388409328526e852feb418cec14519d1c80b30"
ADDED_KEYS = (
    'pineapple_canned_juice.canned_drained', 'pineapple_canned_juice.canned_with_liquid',
    'sweetcorn.canned_with_liquid',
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
