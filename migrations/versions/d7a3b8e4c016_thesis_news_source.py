"""thesis_news.source: medio de la noticia (Reuters, Seeking Alpha…)

Revision ID: d7a3b8e4c016
Revises: c4e7a9d15b82
Create Date: 2026-11-02 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd7a3b8e4c016'
down_revision: Union[str, Sequence[str], None] = 'c4e7a9d15b82'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('thesis_news', sa.Column('source', sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('thesis_news', 'source')
