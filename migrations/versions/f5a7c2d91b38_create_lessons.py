"""create lessons y lesson_examples (Diario → Lecciones), con unas lecciones de partida por validar

Revision ID: f5a7c2d91b38
Revises: e3b9c41d7a52
Create Date: 2026-10-28 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f5a7c2d91b38'
down_revision: Union[str, Sequence[str], None] = 'e3b9c41d7a52'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NOW = "2026-10-28T12:00:00"

# (título, explicación, fuente, nombre, origen, estado, fija, ejemplos [(ticker, nota)])
SEED = [
    ("Un múltiplo absurdo acaba bajando, aunque la empresa sea excelente",
     "Si el PER va muy por encima de su propia media y de lo que crece, el negocio puede ir bien y el precio caer igual: "
     "basta con que el múltiplo vuelva a lo normal.",
     "mia", None, "error", "confirmada", True,
     [("RMS.PA", "Cotizaba a más de 60 veces beneficios con el negocio sano."),
      ("MIPS.ST", "Múltiplo de empresa de crecimiento eterno y, al normalizarse, se hundió.")]),
    ("Crecimiento extraordinario no es crecimiento permanente",
     "Cuando el empuje es pasajero (pandemia, moda, ciclo) y el mercado lo paga como si fuera a durar, "
     "el recorte del múltiplo llega con el primer trimestre normal.",
     "mia", None, "error", "hipotesis", True,
     [("MIPS.ST", "Crecimiento ligado a una moda, valorado como estructural.")]),
    ("Si no entiendo su ventaja competitiva, no entro",
     "No entrar en lo que no entiendes también es una decisión, y a menudo acertada. Se apunta como acierto.",
     "inversor", "Buffett", "acierto", "hipotesis", True,
     [("ADYEN.AS", "No entendí su ventaja frente al resto del sector de pagos."),
      ("214150.KQ", "Barata y con crecimiento, pero no me encaja el moat.")]),
    ("Invertir al revés: ¿qué haría que esta compra salga mal?",
     "Antes de comprar, escribir las dos o tres razones por las que podría fallar. Si no se te ocurren, no la conoces.",
     "inversor", "Munger", "acierto", "hipotesis", False, []),
    ("No vender demasiado pronto a las que van bien",
     "Los grandes resultados salen de dejar correr a pocas ganadoras. Vender por «ya ha subido mucho» "
     "no es una razón: hace falta que cambie la tesis o el precio.",
     "inversor", "Lynch y Fisher", "error", "hipotesis", False, []),
]


def upgrade() -> None:
    """Upgrade schema."""
    lessons = op.create_table(
        'lessons',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('title', sa.String(), nullable=False),
        sa.Column('body', sa.String(), nullable=True),
        sa.Column('source', sa.String(), nullable=False, server_default='mia'),
        sa.Column('source_name', sa.String(), nullable=True),
        sa.Column('origin', sa.String(), nullable=False, server_default='error'),
        sa.Column('status', sa.String(), nullable=False, server_default='hipotesis'),
        sa.Column('pinned', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.Column('updated_at', sa.String(), nullable=True),
    )
    op.create_index('ix_lessons_id', 'lessons', ['id'])
    examples = op.create_table(
        'lesson_examples',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('lesson_id', sa.Integer(), sa.ForeignKey('lessons.id', ondelete='CASCADE'), nullable=False),
        sa.Column('ticker', sa.String(), nullable=False),
        sa.Column('note', sa.String(), nullable=True),
        sa.Column('created_at', sa.String(), nullable=False),
    )
    op.create_index('ix_lesson_examples_id', 'lesson_examples', ['id'])
    op.create_index('ix_lesson_examples_lesson_id', 'lesson_examples', ['lesson_id'])
    op.create_index('ix_lesson_examples_ticker', 'lesson_examples', ['ticker'])

    op.bulk_insert(lessons, [
        {"id": i, "title": t, "body": b, "source": src, "source_name": name, "origin": origin, "status": status,
         "pinned": pinned, "created_at": NOW} for i, (t, b, src, name, origin, status, pinned, _) in enumerate(SEED, 1)])
    op.bulk_insert(examples, [
        {"lesson_id": i, "ticker": tk, "note": n, "created_at": NOW}
        for i, (*_, exs) in enumerate(SEED, 1) for tk, n in exs])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_lesson_examples_ticker', table_name='lesson_examples')
    op.drop_index('ix_lesson_examples_lesson_id', table_name='lesson_examples')
    op.drop_index('ix_lesson_examples_id', table_name='lesson_examples')
    op.drop_table('lesson_examples')
    op.drop_index('ix_lessons_id', table_name='lessons')
    op.drop_table('lessons')
