"""Usuarios, identidades SSO, proyectos, miembros, invitaciones y auditoría.

Revision ID: 0001
Revises:
Create Date: 2026-10-11
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

FECHA = sa.DateTime(timezone=True)
JSON_DOC = sa.JSON().with_variant(JSONB(), "postgresql")
ID_SECUENCIAL = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
ROLES = "'owner', 'editor', 'viewer'"
ESTADOS = "'pendiente', 'aceptada', 'rechazada', 'cancelada', 'expirada'"


def upgrade() -> None:
    op.create_table(
        "usuario",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=True),
        sa.Column("creado_en", FECHA, nullable=False),
    )
    op.create_table(
        "identidad_externa",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("usuario_id", sa.Uuid(), sa.ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False),
        sa.Column("proveedor", sa.String(30), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("creado_en", FECHA, nullable=False),
        sa.UniqueConstraint("proveedor", "subject", name="uq_identidad_proveedor_subject"),
    )
    op.create_index("ix_identidad_externa_usuario_id", "identidad_externa", ["usuario_id"])
    op.create_table(
        "proyecto",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("idea_inicial", sa.Text(), nullable=False),
        sa.Column("creado_por", sa.Uuid(), sa.ForeignKey("usuario.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("creado_en", FECHA, nullable=False),
        sa.Column("actualizado_en", FECHA, nullable=False),
    )
    op.create_table(
        "miembro_proyecto",
        sa.Column("proyecto_id", sa.Uuid(), sa.ForeignKey("proyecto.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("usuario_id", sa.Uuid(), sa.ForeignKey("usuario.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("rol", sa.String(10), nullable=False),
        sa.Column("invitado_por", sa.Uuid(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
        sa.Column("creado_en", FECHA, nullable=False),
        sa.CheckConstraint(f"rol IN ({ROLES})", name="ck_miembro_rol"),
    )
    op.create_index("ix_miembro_proyecto_usuario_id", "miembro_proyecto", ["usuario_id"])
    op.create_table(
        "invitacion",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("proyecto_id", sa.Uuid(), sa.ForeignKey("proyecto.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("rol", sa.String(10), nullable=False),
        sa.Column("estado", sa.String(12), nullable=False),
        sa.Column("invitado_por", sa.Uuid(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
        sa.Column("creado_en", FECHA, nullable=False),
        sa.Column("expira_en", FECHA, nullable=False),
        sa.Column("respondida_en", FECHA, nullable=True),
        sa.CheckConstraint(f"rol IN ({ROLES})", name="ck_invitacion_rol"),
        sa.CheckConstraint(f"estado IN ({ESTADOS})", name="ck_invitacion_estado"),
    )
    op.create_index(
        "uq_invitacion_pendiente",
        "invitacion",
        ["proyecto_id", "email"],
        unique=True,
        postgresql_where=sa.text("estado = 'pendiente'"),
        sqlite_where=sa.text("estado = 'pendiente'"),
    )
    op.create_index("ix_invitacion_email_estado", "invitacion", ["email", "estado"])
    op.create_table(
        "registro_auditoria",
        sa.Column("id", ID_SECUENCIAL, primary_key=True, autoincrement=True),
        sa.Column("proyecto_id", sa.Uuid(), sa.ForeignKey("proyecto.id", ondelete="CASCADE"), nullable=True),
        sa.Column("usuario_id", sa.Uuid(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
        sa.Column("accion", sa.String(50), nullable=False),
        sa.Column("entidad", sa.String(40), nullable=False),
        sa.Column("entidad_id", sa.String(64), nullable=True),
        sa.Column("detalle", JSON_DOC, nullable=False),
        sa.Column("creado_en", FECHA, nullable=False),
    )
    op.create_index("ix_auditoria_proyecto_fecha", "registro_auditoria", ["proyecto_id", "creado_en"])


def downgrade() -> None:
    op.drop_table("registro_auditoria")
    op.drop_table("invitacion")
    op.drop_table("miembro_proyecto")
    op.drop_table("proyecto")
    op.drop_table("identidad_externa")
    op.drop_table("usuario")
