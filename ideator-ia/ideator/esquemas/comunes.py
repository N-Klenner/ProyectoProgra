"""Tipos compartidos: etapas, estados, preguntas, supuestos y mensajes."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


def ahora() -> datetime:
    return datetime.now(timezone.utc)


class Base(BaseModel):
    """Base de todos los modelos: ignora claves extra para tolerar respuestas de modelos locales."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class Etapa(str, Enum):
    PRODUCTO = "producto"
    DATOS = "datos"
    API = "api"
    FRONTEND = "frontend"
    ARQUITECTURA = "arquitectura"
    REVISION = "revision"


ORDEN_ETAPAS: list[Etapa] = [
    Etapa.PRODUCTO,
    Etapa.DATOS,
    Etapa.API,
    Etapa.FRONTEND,
    Etapa.ARQUITECTURA,
    Etapa.REVISION,
]

NOMBRES_ETAPA: dict[Etapa, str] = {
    Etapa.PRODUCTO: "Producto",
    Etapa.DATOS: "Modelo de datos",
    Etapa.API: "Backend y API",
    Etapa.FRONTEND: "Frontend",
    Etapa.ARQUITECTURA: "Arquitectura",
    Etapa.REVISION: "Revisión final",
}


class EstadoEtapa(str, Enum):
    BLOQUEADA = "bloqueada"
    EN_CURSO = "en_curso"
    DESACTUALIZADA = "desactualizada"
    APROBADA = "aprobada"


class EstadoPregunta(str, Enum):
    ABIERTA = "abierta"
    RESPONDIDA = "respondida"
    DESCARTADA = "descartada"


class Pregunta(Base):
    id: str
    etapa: Etapa
    texto: str
    opciones: list[str] = Field(default_factory=list)
    bloqueante: bool = False
    campo_afectado: str | None = None
    motivo: str | None = None
    sugerencia: str | None = None  # orientación opcional de la IA (qué se hace habitualmente); nunca se aplica sola
    origen: Literal["ia", "contradiccion", "preparacion"] = "ia"
    estado: EstadoPregunta = EstadoPregunta.ABIERTA
    respuesta: str | None = None
    creada_en: datetime = Field(default_factory=ahora)


class Supuesto(Base):
    id: str
    etapa: Etapa
    texto: str
    creado_en: datetime = Field(default_factory=ahora)


class Mensaje(Base):
    rol: Literal["usuario", "asistente"]
    etapa: Etapa
    contenido: str
    creado_en: datetime = Field(default_factory=ahora)


class EventoAuditoria(Base):
    accion: str
    detalle: str = ""
    etapa: Etapa | None = None
    creado_en: datetime = Field(default_factory=ahora)
