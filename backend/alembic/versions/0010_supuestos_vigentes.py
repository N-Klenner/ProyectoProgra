"""Supuestos con vigencia y decisión de cada pregunta (T180).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-08

- `supuesto.vigente` y `supuesto.reemplazado_por`: un supuesto se retira (la IA lo da por obsoleto, el equipo lo
  descarta, otro lo reemplaza o una propuesta completa rehace la etapa). Antes solo crecían: en el caso Salud
  Familiar quedaron 192, algunos repetidos 3 o 4 veces y contradiciendo al cuerpo del documento.
- `pregunta.decision`: lo decidido en una frase, para la sección 16 de la especificación (sin las palabras del chat).

Los supuestos existentes quedan vigentes y las preguntas existentes sin decisión (se usa su respuesta).
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("supuesto", sa.Column("vigente", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("supuesto", sa.Column("reemplazado_por", sa.String(10), nullable=True))
    op.add_column("pregunta", sa.Column("decision", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("pregunta", "decision")
    op.drop_column("supuesto", "reemplazado_por")
    op.drop_column("supuesto", "vigente")
