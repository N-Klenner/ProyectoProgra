"""Nota del turno guardada con el mensaje de ThinkIT (T137).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-22

- `mensaje.nota`: lo que quedó guardado (y lo que no) en el turno que respondió ese mensaje. Antes la nota solo
  vivía en la respuesta HTTP del turno: al recargar la página, o si Vercel cortaba la espera a los 120 s, se perdía
  y el mensaje «Corregí…» quedaba sin aviso de lo que no se guardó.

Los mensajes anteriores quedan con nota NULL (no se muestra nada bajo ellos, como hasta ahora).
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mensaje", sa.Column("nota", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=True))


def downgrade() -> None:
    op.drop_column("mensaje", "nota")
