"""Etapa Pruebas, agente de cada mensaje y tercer documento (T96).

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-20

- La etapa «pruebas» (entre frontend y arquitectura) pasa a ser válida en todas las tablas que guardan una
  etapa (las restricciones CHECK se reemplazan).
- `mensaje.agente`: qué agente escribió la respuesta (entrevistador, constructor o pruebas). Los mensajes
  anteriores quedan con NULL y se muestran como del Entrevistador.
- `exportacion.pruebas_md`: el tercer documento, pruebas.md. Las exportaciones anteriores quedan con NULL.

Datos existentes: cada proyecto ya iniciado recibe su fila de la etapa Pruebas, igual que hace el núcleo con
un proyecto guardado antes de T94 (`ideator.esquemas.proyecto.agregar_etapa_pruebas`): si Frontend ya está
aprobada, Pruebas queda en curso y es la etapa actual, y Arquitectura y Revisión, si ya se trabajaron,
quedan por revisar (como al reabrir). Si no, Pruebas queda bloqueada y se llega a ella normalmente.
"""

import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

ANTES = "'producto', 'datos', 'api', 'frontend', 'arquitectura', 'revision'"
AHORA = "'producto', 'datos', 'api', 'frontend', 'pruebas', 'arquitectura', 'revision'"
AGENTES = "'entrevistador', 'constructor', 'pruebas'"

# (tabla, columna, nombre de la restricción)
RESTRICCIONES = (
    ("estado_ideator", "etapa_actual", "ck_estado_etapa_actual"),
    ("etapa", "tipo", "ck_etapa_tipo"),
    ("pregunta", "etapa", "ck_pregunta_etapa"),
    ("supuesto", "etapa", "ck_supuesto_etapa"),
    ("mensaje", "etapa", "ck_mensaje_etapa"),
    ("requisito_marcado", "etapa", "ck_requisito_marcado_etapa"),
)

ARTEFACTO_VACIO = {"enfoque": None, "casos": [], "datos_prueba": []}


def _restricciones(valores: str) -> None:
    for tabla, columna, nombre in RESTRICCIONES:
        with op.batch_alter_table(tabla) as tabla_batch:
            tabla_batch.drop_constraint(nombre, type_="check")
            tabla_batch.create_check_constraint(nombre, f"{columna} IN ({valores})")


def _agregar_etapa_pruebas() -> None:
    conexion = op.get_bind()
    etapa = sa.table(
        "etapa",
        sa.column("id", sa.Uuid()),
        sa.column("proyecto_id", sa.Uuid()),
        sa.column("tipo", sa.String()),
        sa.column("estado", sa.String()),
        sa.column("artefacto", sa.JSON().with_variant(JSONB(), "postgresql")),
        sa.column("version", sa.Integer()),
        sa.column("actualizado_en", sa.DateTime(timezone=True)),
    )
    estado_ideator = sa.table(
        "estado_ideator",
        sa.column("proyecto_id", sa.Uuid()),
        sa.column("etapa_actual", sa.String()),
        sa.column("preparacion_en_version", sa.Integer()),
    )
    ahora = datetime.now(timezone.utc)
    for proyecto_id, actual in conexion.execute(sa.select(estado_ideator.c.proyecto_id, estado_ideator.c.etapa_actual)).all():
        estados = dict(conexion.execute(
            sa.select(etapa.c.tipo, etapa.c.estado).where(etapa.c.proyecto_id == proyecto_id)
        ).all())
        if "pruebas" in estados:
            continue
        frontend_aprobada = estados.get("frontend") == "aprobada"
        conexion.execute(etapa.insert().values(
            id=uuid.uuid4(), proyecto_id=proyecto_id, tipo="pruebas",
            estado="en_curso" if frontend_aprobada else "bloqueada",
            artefacto=ARTEFACTO_VACIO, version=0, actualizado_en=ahora,
        ))
        if frontend_aprobada and actual in ("arquitectura", "revision"):
            conexion.execute(
                etapa.update()
                .where(
                    etapa.c.proyecto_id == proyecto_id,
                    etapa.c.tipo.in_(("arquitectura", "revision")),
                    etapa.c.estado.in_(("aprobada", "en_curso")),
                )
                .values(estado="desactualizada", actualizado_en=ahora)
            )
            conexion.execute(
                estado_ideator.update()
                .where(estado_ideator.c.proyecto_id == proyecto_id)
                .values(etapa_actual="pruebas", preparacion_en_version=None)
            )


def upgrade() -> None:
    _restricciones(AHORA)
    with op.batch_alter_table("mensaje") as tabla:
        tabla.add_column(sa.Column("agente", sa.String(20), nullable=True))
        tabla.create_check_constraint("ck_mensaje_agente", f"agente IS NULL OR agente IN ({AGENTES})")
    op.add_column("exportacion", sa.Column("pruebas_md", sa.Text(), nullable=True))
    _agregar_etapa_pruebas()


def downgrade() -> None:
    conexion = op.get_bind()
    # Lo que se trabajó en la etapa Pruebas no cabe en el esquema anterior: se borra.
    for tabla in ("mensaje", "pregunta", "supuesto", "requisito_marcado"):
        conexion.execute(sa.text(f"DELETE FROM {tabla} WHERE etapa = 'pruebas'"))
    conexion.execute(sa.text(
        "DELETE FROM etapa_version WHERE etapa_id IN (SELECT id FROM etapa WHERE tipo = 'pruebas')"
    ))
    conexion.execute(sa.text("DELETE FROM etapa WHERE tipo = 'pruebas'"))
    conexion.execute(sa.text(
        "UPDATE etapa SET estado = 'en_curso' WHERE tipo = 'arquitectura' AND estado = 'bloqueada' "
        "AND proyecto_id IN (SELECT proyecto_id FROM estado_ideator WHERE etapa_actual = 'pruebas')"
    ))
    conexion.execute(sa.text("UPDATE estado_ideator SET etapa_actual = 'arquitectura' WHERE etapa_actual = 'pruebas'"))
    op.drop_column("exportacion", "pruebas_md")
    with op.batch_alter_table("mensaje") as tabla:
        tabla.drop_constraint("ck_mensaje_agente", type_="check")
        tabla.drop_column("agente")
    _restricciones(ANTES)
