"""Sugerencia (orientación opcional de la IA) en las preguntas.

La IA puede acompañar una pregunta técnica con una orientación breve: qué se hace habitualmente en
proyectos parecidos y por qué. Se muestra como guía; nunca se aplica sola.

Revision ID: 0004
Revises: 0002
Create Date: 2026-11-16
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pregunta", sa.Column("sugerencia", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("pregunta") as tabla:  # batch: SQLite no soporta DROP COLUMN en versiones antiguas
        tabla.drop_column("sugerencia")
