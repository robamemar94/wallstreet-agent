"""lessons.proposed: lecciones propuestas por la IA, pendientes de aceptar

Revision ID: b2d5f9a31c64
Revises: a1c8e4b72d09
Create Date: 2026-10-28 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2d5f9a31c64'
down_revision: Union[str, Sequence[str], None] = 'a1c8e4b72d09'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('lessons', sa.Column('proposed', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('lessons', 'proposed')
