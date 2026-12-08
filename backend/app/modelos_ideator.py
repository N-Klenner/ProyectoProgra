"""Tablas del proceso de definición de ThinkIT (parte 3).

El núcleo de IA trabaja sobre un objeto `Proyecto` en memoria. Estas tablas guardan ese estado de
forma normalizada (consultable por SQL) y el puente de `app.servicios.estado_ideator` lo carga y guarda.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.modelos import Base, Fecha, IdSecuencial, JsonDoc, ahora

ETAPAS = ("producto", "datos", "api", "frontend", "pruebas", "arquitectura", "revision")  # "pruebas" desde la migración 0007
AGENTES = ("entrevistador", "constructor", "pruebas")  # T95/T96
ESTADOS_ETAPA = ("bloqueada", "en_curso", "desactualizada", "aprobada")
ESTADOS_PREGUNTA = ("abierta", "respondida", "descartada")
ORIGENES_PREGUNTA = ("ia", "contradiccion", "preparacion")


def _en(valores: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in valores)


class EstadoIdeator(Base):
    """Estado global del proceso de un proyecto (1:1). También hace de bloqueo durante una operación."""

    __tablename__ = "estado_ideator"
    __table_args__ = (CheckConstraint(f"etapa_actual IN ({_en(ETAPAS)})", name="ck_estado_etapa_actual"),)

    proyecto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proyecto.id", ondelete="CASCADE"), primary_key=True)
    etapa_actual: Mapped[str] = mapped_column(String(20), default="producto")
    version_contenido: Mapped[int] = mapped_column(Integer, default=0)  # sube con cada cambio de artefacto
    preparacion_en_version: Mapped[int | None] = mapped_column(Integer)  # versión auditada por /preparacion
    ocupado_desde: Mapped[datetime | None] = mapped_column(Fecha)
    ocupado_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    actualizado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)


class Etapa(Base):
    __tablename__ = "etapa"
    __table_args__ = (
        UniqueConstraint("proyecto_id", "tipo", name="uq_etapa_proyecto_tipo"),
        CheckConstraint(f"tipo IN ({_en(ETAPAS)})", name="ck_etapa_tipo"),
        CheckConstraint(f"estado IN ({_en(ESTADOS_ETAPA)})", name="ck_etapa_estado"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    proyecto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proyecto.id", ondelete="CASCADE"))
    tipo: Mapped[str] = mapped_column(String(20))
    estado: Mapped[str] = mapped_column(String(20))
    artefacto: Mapped[dict] = mapped_column(JsonDoc, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=0)  # bloqueo optimista de la edición manual
    aprobada_en: Mapped[datetime | None] = mapped_column(Fecha)
    aprobada_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    actualizado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)


class EtapaVersion(Base):
    """Copia del artefacto en el momento en que se aprobó la etapa."""

    __tablename__ = "etapa_version"
    __table_args__ = (UniqueConstraint("etapa_id", "version", name="uq_etapa_version"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    etapa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("etapa.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    artefacto: Mapped[dict] = mapped_column(JsonDoc)
    aprobada_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    aprobada_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)


class Pregunta(Base):
    __tablename__ = "pregunta"
    __table_args__ = (
        UniqueConstraint("proyecto_id", "codigo", name="uq_pregunta_codigo"),
        CheckConstraint(f"etapa IN ({_en(ETAPAS)})", name="ck_pregunta_etapa"),
        CheckConstraint(f"estado IN ({_en(ESTADOS_PREGUNTA)})", name="ck_pregunta_estado"),
        CheckConstraint(f"origen IN ({_en(ORIGENES_PREGUNTA)})", name="ck_pregunta_origen"),
        Index("ix_pregunta_proyecto_estado", "proyecto_id", "estado"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    proyecto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proyecto.id", ondelete="CASCADE"))
    codigo: Mapped[str] = mapped_column(String(10))  # P-001, legible y estable dentro del proyecto
    etapa: Mapped[str] = mapped_column(String(20))
    texto: Mapped[str] = mapped_column(Text)
    opciones: Mapped[list] = mapped_column(JsonDoc, default=list)
    bloqueante: Mapped[bool] = mapped_column(Boolean, default=False)
    campo_afectado: Mapped[str | None] = mapped_column(String(200))
    motivo: Mapped[str | None] = mapped_column(Text)
    sugerencia: Mapped[str | None] = mapped_column(Text)  # orientación opcional de la IA (migración 0004)
    origen: Mapped[str] = mapped_column(String(20), default="ia")
    estado: Mapped[str] = mapped_column(String(12), default="abierta")
    respuesta: Mapped[str | None] = mapped_column(Text)
    decision: Mapped[str | None] = mapped_column(Text)  # T180: lo decidido en una frase (migración 0010)
    respondida_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    creada_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)
    respondida_en: Mapped[datetime | None] = mapped_column(Fecha)


class Supuesto(Base):
    __tablename__ = "supuesto"
    __table_args__ = (
        UniqueConstraint("proyecto_id", "codigo", name="uq_supuesto_codigo"),
        CheckConstraint(f"etapa IN ({_en(ETAPAS)})", name="ck_supuesto_etapa"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    proyecto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proyecto.id", ondelete="CASCADE"))
    codigo: Mapped[str] = mapped_column(String(10))  # S-001
    etapa: Mapped[str] = mapped_column(String(20))
    texto: Mapped[str] = mapped_column(Text)
    # T180 (migración 0010): un supuesto retirado no va al contexto de la IA ni a los documentos.
    vigente: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    reemplazado_por: Mapped[str | None] = mapped_column(String(10))
    creado_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    creado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)


class Mensaje(Base):
    __tablename__ = "mensaje"
    __table_args__ = (
        CheckConstraint("rol IN ('usuario', 'asistente')", name="ck_mensaje_rol"),
        CheckConstraint(f"etapa IN ({_en(ETAPAS)})", name="ck_mensaje_etapa"),
        CheckConstraint(f"agente IS NULL OR agente IN ({_en(AGENTES)})", name="ck_mensaje_agente"),
        Index("ix_mensaje_proyecto_etapa", "proyecto_id", "etapa", "id"),
    )

    id: Mapped[int] = mapped_column(IdSecuencial, primary_key=True, autoincrement=True)
    proyecto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proyecto.id", ondelete="CASCADE"))
    etapa: Mapped[str] = mapped_column(String(20))
    rol: Mapped[str] = mapped_column(String(10))
    autor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))  # NULL = la IA
    agente: Mapped[str | None] = mapped_column(String(20))  # qué agente respondió (migración 0007); NULL en los del usuario
    contenido: Mapped[str] = mapped_column(Text)
    # T137: lo que quedó guardado (y lo que no) en el turno que respondió este mensaje (migración 0009).
    nota: Mapped[dict | None] = mapped_column(JsonDoc, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)


class Exportacion(Base):
    """Los documentos generados, guardados tal como se entregaron (desde la migración 0007, también pruebas.md)."""

    __tablename__ = "exportacion"
    __table_args__ = (Index("ix_exportacion_proyecto_fecha", "proyecto_id", "creado_en"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    proyecto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proyecto.id", ondelete="CASCADE"))
    generado_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    version_contenido: Mapped[int] = mapped_column(Integer)
    especificacion_md: Mapped[str] = mapped_column(Text)
    arquitectura_md: Mapped[str] = mapped_column(Text)
    pruebas_md: Mapped[str | None] = mapped_column(Text)  # NULL en las exportaciones anteriores a T96
    creado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)


class RequisitoMarcado(Base):
    """Un pendiente de "Para aprobar" que el owner dio por cumplido a mano (migración 0005).

    Se identifica por el texto exacto del pendiente (con `clave` = SHA-256 del texto para el índice
    único). Mientras exista la fila, ese pendiente no impide generar los documentos. Se borra al
    desmarcarlo (la auditoría conserva quién lo marcó y desmarcó).
    """

    __tablename__ = "requisito_marcado"
    __table_args__ = (
        UniqueConstraint("proyecto_id", "etapa", "clave", name="uq_requisito_marcado"),
        CheckConstraint(f"etapa IN ({_en(ETAPAS)})", name="ck_requisito_marcado_etapa"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    proyecto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proyecto.id", ondelete="CASCADE"))
    etapa: Mapped[str] = mapped_column(String(20))
    clave: Mapped[str] = mapped_column(String(64))
    texto: Mapped[str] = mapped_column(Text)
    marcado_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    marcado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)
