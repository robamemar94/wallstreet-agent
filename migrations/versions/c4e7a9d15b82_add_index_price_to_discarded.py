"""discarded_companies.index_price: cierre del S&P 500 el día de descartar

Revision ID: c4e7a9d15b82
Revises: b2d5f9a31c64
Create Date: 2026-10-28 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4e7a9d15b82'
down_revision: Union[str, Sequence[str], None] = 'b2d5f9a31c64'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('discarded_companies', sa.Column('index_price', sa.Float(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('discarded_companies', 'index_price')
