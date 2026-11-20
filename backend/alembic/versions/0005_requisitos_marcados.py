"""Requisitos de "Para aprobar" que el owner marca a mano como cumplidos.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-16

Va después de 0004 (T45-T47 agrega la sugerencia de las preguntas). 0003 queda sin usar.
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

ETAPAS = "'producto', 'datos', 'api', 'frontend', 'arquitectura', 'revision'"


def upgrade() -> None:
    op.create_table(
        "requisito_marcado",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("proyecto_id", sa.Uuid(), sa.ForeignKey("proyecto.id", ondelete="CASCADE"), nullable=False),
        sa.Column("etapa", sa.String(20), nullable=False),
        sa.Column("clave", sa.String(64), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("marcado_por", sa.Uuid(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
        sa.Column("marcado_en", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("proyecto_id", "etapa", "clave", name="uq_requisito_marcado"),
        sa.CheckConstraint(f"etapa IN ({ETAPAS})", name="ck_requisito_marcado_etapa"),
    )


def downgrade() -> None:
    op.drop_table("requisito_marcado")
