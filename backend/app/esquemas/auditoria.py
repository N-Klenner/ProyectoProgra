from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class RegistroSalida(BaseModel):
    id: int
    accion: str
    entidad: str
    entidad_id: str | None
    detalle: dict
    usuario_id: uuid.UUID | None
    usuario_nombre: str | None
    creado_en: datetime


class VersionEtapaSalida(BaseModel):
    """Una versión aprobada de una etapa (T82)."""

    version: int
    aprobada_por: str | None
    aprobada_en: datetime


class CambioSalida(BaseModel):
    tipo: str
    seccion: str
    elemento: str | None = None
    detalle: str | None = None
    texto: str


class ComparacionSalida(BaseModel):
    etapa: str
    desde: int
    hasta: int | None  # None = la versión vigente (lo que hay ahora, aprobado o no)
    cambios: list[CambioSalida]
