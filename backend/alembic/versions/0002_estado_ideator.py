"""Estado del proceso de Ideator: etapas, versiones aprobadas, preguntas, supuestos, mensajes y exportaciones.

Los proyectos que ya existían se inicializan solos la primera vez que se abren (ver estado_ideator.asegurar).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-03
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

FECHA = sa.DateTime(timezone=True)
JSON_DOC = sa.JSON().with_variant(JSONB(), "postgresql")
ID_SECUENCIAL = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
ETAPAS = "'producto', 'datos', 'api', 'frontend', 'arquitectura', 'revision'"


def _usuario(nombre: str) -> sa.Column:
    return sa.Column(nombre, sa.Uuid(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True)


def _proyecto() -> sa.Column:
    return sa.Column("proyecto_id", sa.Uuid(), sa.ForeignKey("proyecto.id", ondelete="CASCADE"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "estado_ideator",
        sa.Column("proyecto_id", sa.Uuid(), sa.ForeignKey("proyecto.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("etapa_actual", sa.String(20), nullable=False),
        sa.Column("version_contenido", sa.Integer(), nullable=False),
        sa.Column("preparacion_en_version", sa.Integer(), nullable=True),
        sa.Column("ocupado_desde", FECHA, nullable=True),
        _usuario("ocupado_por"),
        sa.Column("actualizado_en", FECHA, nullable=False),
        sa.CheckConstraint(f"etapa_actual IN ({ETAPAS})", name="ck_estado_etapa_actual"),
    )
    op.create_table(
        "etapa",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _proyecto(),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("estado", sa.String(20), nullable=False),
        sa.Column("artefacto", JSON_DOC, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("aprobada_en", FECHA, nullable=True),
        _usuario("aprobada_por"),
        sa.Column("actualizado_en", FECHA, nullable=False),
        sa.UniqueConstraint("proyecto_id", "tipo", name="uq_etapa_proyecto_tipo"),
        sa.CheckConstraint(f"tipo IN ({ETAPAS})", name="ck_etapa_tipo"),
        sa.CheckConstraint(
            "estado IN ('bloqueada', 'en_curso', 'desactualizada', 'aprobada')", name="ck_etapa_estado"
        ),
    )
    op.create_table(
        "etapa_version",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("etapa_id", sa.Uuid(), sa.ForeignKey("etapa.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("artefacto", JSON_DOC, nullable=False),
        _usuario("aprobada_por"),
        sa.Column("aprobada_en", FECHA, nullable=False),
        sa.UniqueConstraint("etapa_id", "version", name="uq_etapa_version"),
    )
    op.create_table(
        "pregunta",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _proyecto(),
        sa.Column("codigo", sa.String(10), nullable=False),
        sa.Column("etapa", sa.String(20), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("opciones", JSON_DOC, nullable=False),
        sa.Column("bloqueante", sa.Boolean(), nullable=False),
        sa.Column("campo_afectado", sa.String(200), nullable=True),
        sa.Column("motivo", sa.Text(), nullable=True),
        sa.Column("origen", sa.String(20), nullable=False),
        sa.Column("estado", sa.String(12), nullable=False),
        sa.Column("respuesta", sa.Text(), nullable=True),
        _usuario("respondida_por"),
        sa.Column("creada_en", FECHA, nullable=False),
        sa.Column("respondida_en", FECHA, nullable=True),
        sa.UniqueConstraint("proyecto_id", "codigo", name="uq_pregunta_codigo"),
        sa.CheckConstraint(f"etapa IN ({ETAPAS})", name="ck_pregunta_etapa"),
        sa.CheckConstraint("estado IN ('abierta', 'respondida', 'descartada')", name="ck_pregunta_estado"),
        sa.CheckConstraint("origen IN ('ia', 'contradiccion', 'preparacion')", name="ck_pregunta_origen"),
    )
    op.create_index("ix_pregunta_proyecto_estado", "pregunta", ["proyecto_id", "estado"])
    op.create_table(
        "supuesto",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _proyecto(),
        sa.Column("codigo", sa.String(10), nullable=False),
        sa.Column("etapa", sa.String(20), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        _usuario("creado_por"),
        sa.Column("creado_en", FECHA, nullable=False),
        sa.UniqueConstraint("proyecto_id", "codigo", name="uq_supuesto_codigo"),
        sa.CheckConstraint(f"etapa IN ({ETAPAS})", name="ck_supuesto_etapa"),
    )
    op.create_table(
        "mensaje",
        sa.Column("id", ID_SECUENCIAL, primary_key=True, autoincrement=True),
        _proyecto(),
        sa.Column("etapa", sa.String(20), nullable=False),
        sa.Column("rol", sa.String(10), nullable=False),
        _usuario("autor_id"),
        sa.Column("contenido", sa.Text(), nullable=False),
        sa.Column("creado_en", FECHA, nullable=False),
        sa.CheckConstraint("rol IN ('usuario', 'asistente')", name="ck_mensaje_rol"),
        sa.CheckConstraint(f"etapa IN ({ETAPAS})", name="ck_mensaje_etapa"),
    )
    op.create_index("ix_mensaje_proyecto_etapa", "mensaje", ["proyecto_id", "etapa", "id"])
    op.create_table(
        "exportacion",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _proyecto(),
        _usuario("generado_por"),
        sa.Column("version_contenido", sa.Integer(), nullable=False),
        sa.Column("especificacion_md", sa.Text(), nullable=False),
        sa.Column("arquitectura_md", sa.Text(), nullable=False),
        sa.Column("creado_en", FECHA, nullable=False),
    )
    op.create_index("ix_exportacion_proyecto_fecha", "exportacion", ["proyecto_id", "creado_en"])


def downgrade() -> None:
    for tabla in ("exportacion", "mensaje", "supuesto", "pregunta", "etapa_version", "etapa", "estado_ideator"):
        op.drop_table(tabla)
