"""Modelo de datos de esta parte: usuarios, identidades SSO, proyectos, miembros, invitaciones y auditoría.

Las tablas de etapas, preguntas y mensajes se agregan en la parte que integra el núcleo de IA.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    false,
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

ROLES = ("owner", "editor", "viewer")
ESTADOS_INVITACION = ("pendiente", "aceptada", "rechazada", "cancelada", "expirada")


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def como_utc(fecha: datetime) -> datetime:
    """SQLite devuelve fechas sin zona horaria: se interpretan como UTC."""
    return fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)


def _en(valores: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in valores)


Fecha = DateTime(timezone=True)
JsonDoc = JSON().with_variant(JSONB(), "postgresql")
IdSecuencial = BigInteger().with_variant(Integer(), "sqlite")


class Base(DeclarativeBase):
    pass


class Usuario(Base):
    __tablename__ = "usuario"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(String(255))  # NULL si solo usa SSO
    creado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)
    # T84: sube al cerrar sesión; los tokens emitidos con una versión anterior dejan de valer.
    sesion_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # T118: el correo está probado como de esta persona (entró con Google o confirmó el código enviado
    # al correo). Sin esto no se ven ni se aceptan invitaciones: si no, cualquiera podría registrarse
    # con el correo de una persona invitada y quedarse con su invitación.
    email_verificado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # T118: código de verificación vigente (guardado con hash, nunca en texto), cuándo vence y cuántas
    # veces se intentó confirmar.
    codigo_verificacion_hash: Mapped[str | None] = mapped_column(String(255))
    codigo_verificacion_expira: Mapped[datetime | None] = mapped_column(Fecha)
    codigo_verificacion_intentos: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    identidades: Mapped[list[IdentidadExterna]] = relationship(
        back_populates="usuario", lazy="selectin", cascade="all, delete-orphan"
    )


class IdentidadExterna(Base):
    __tablename__ = "identidad_externa"
    __table_args__ = (UniqueConstraint("proveedor", "subject", name="uq_identidad_proveedor_subject"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), index=True)
    proveedor: Mapped[str] = mapped_column(String(30))
    subject: Mapped[str] = mapped_column(String(255))
    creado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)

    usuario: Mapped[Usuario] = relationship(back_populates="identidades")


class Proyecto(Base):
    __tablename__ = "proyecto"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(120))
    idea_inicial: Mapped[str] = mapped_column(Text)
    creado_por: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuario.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)  # bloqueo optimista
    creado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)
    actualizado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)


class MiembroProyecto(Base):
    __tablename__ = "miembro_proyecto"
    __table_args__ = (CheckConstraint(f"rol IN ({_en(ROLES)})", name="ck_miembro_rol"),)

    proyecto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proyecto.id", ondelete="CASCADE"), primary_key=True)
    usuario_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("usuario.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    rol: Mapped[str] = mapped_column(String(10))
    invitado_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    creado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)


class Invitacion(Base):
    __tablename__ = "invitacion"
    __table_args__ = (
        CheckConstraint(f"rol IN ({_en(ROLES)})", name="ck_invitacion_rol"),
        CheckConstraint(f"estado IN ({_en(ESTADOS_INVITACION)})", name="ck_invitacion_estado"),
        # Una sola invitación pendiente por proyecto y email
        Index(
            "uq_invitacion_pendiente",
            "proyecto_id",
            "email",
            unique=True,
            postgresql_where=text("estado = 'pendiente'"),
            sqlite_where=text("estado = 'pendiente'"),
        ),
        Index("ix_invitacion_email_estado", "email", "estado"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    proyecto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proyecto.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(254))
    rol: Mapped[str] = mapped_column(String(10))
    estado: Mapped[str] = mapped_column(String(12), default="pendiente")
    invitado_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    creado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)
    expira_en: Mapped[datetime] = mapped_column(Fecha)
    respondida_en: Mapped[datetime | None] = mapped_column(Fecha)


class RegistroAuditoria(Base):
    __tablename__ = "registro_auditoria"
    __table_args__ = (Index("ix_auditoria_proyecto_fecha", "proyecto_id", "creado_en"),)

    id: Mapped[int] = mapped_column(IdSecuencial, primary_key=True, autoincrement=True)
    proyecto_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("proyecto.id", ondelete="CASCADE"))
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    accion: Mapped[str] = mapped_column(String(50))
    entidad: Mapped[str] = mapped_column(String(40))
    entidad_id: Mapped[str | None] = mapped_column(String(64))
    detalle: Mapped[dict] = mapped_column(JsonDoc, default=dict)
    creado_en: Mapped[datetime] = mapped_column(Fecha, default=ahora)
