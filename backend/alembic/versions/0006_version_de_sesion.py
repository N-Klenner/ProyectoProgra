"""Versión de sesión del usuario: cerrar sesión invalida los tokens ya emitidos (T84).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-17

Compatible con los datos existentes: la columna se agrega con valor 0 para todos los usuarios, y los
tokens emitidos antes de esta migración (sin versión) se leen como versión 0. Así nadie pierde la
sesión al actualizar; solo dejan de valer cuando ese usuario cierra sesión.
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usuario", sa.Column("sesion_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("usuario", "sesion_version")
