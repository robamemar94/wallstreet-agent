"""create discarded_companies (empresas descartadas, con su precio de ese día)

Revision ID: a1c8e4b72d09
Revises: f5a7c2d91b38
Create Date: 2026-10-28 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1c8e4b72d09'
down_revision: Union[str, Sequence[str], None] = 'f5a7c2d91b38'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'discarded_companies',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('ticker', sa.String(), nullable=False),
        sa.Column('date', sa.String(), nullable=False),
        sa.Column('price', sa.Float(), nullable=False),
        sa.Column('currency', sa.String(), nullable=True),
        sa.Column('reason', sa.String(), nullable=True),
        sa.Column('created_at', sa.String(), nullable=False),
    )
    op.create_index('ix_discarded_companies_id', 'discarded_companies', ['id'])
    op.create_index('ix_discarded_companies_ticker', 'discarded_companies', ['ticker'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_discarded_companies_ticker', table_name='discarded_companies')
    op.drop_index('ix_discarded_companies_id', table_name='discarded_companies')
    op.drop_table('discarded_companies')
