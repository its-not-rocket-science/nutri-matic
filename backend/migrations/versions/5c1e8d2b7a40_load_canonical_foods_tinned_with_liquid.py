"""load canonical foods (adds tinned chickpeas and kidney beans with their liquid)

Revision ID: 5c1e8d2b7a40
Revises: a93f306823a1
Create Date: 2026-11-30 00:00:00.000000

Data migration: reloads the reviewed app/canonical_foods/canonical_foods_en_gb.csv
through app.canonical_foods.loader, as a93f306823a1 did. This revision's
file adds 2 canonicals, signed off 2026-11-30: chickpeas and kidney beans
canned with their liquid (SR "solids and liquids" rows), for a recipe tin
line that isn't drained. It changes no existing canonical, so the load
creates those 2 and leaves the other 156 unchanged.

Pinned to the file's sha256; see 348add18915d for the pattern. Skipped on
a database with no FDC catalogue rows.

downgrade() removes exactly the 2 canonicals this revision added (and
their aliases, members and typical values), which is the state
a93f306823a1 left.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.orm import Session


# revision identifiers, used by Alembic.
revision: str = '5c1e8d2b7a40'
down_revision: Union[str, None] = 'a93f306823a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CSV_SHA256 = "9d199e90bbf987eb329e2ab24e5be40972d9cf7c76da1ab7d35193776256e113"
ADDED_KEYS = ('chickpeas.canned_with_liquid', 'kidney_beans.canned_with_liquid')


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
