from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.permisos import Rol

Nombre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Idea = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class ProyectoEntrada(BaseModel):
    nombre: Nombre
    idea_inicial: Idea


class ProyectoCambio(BaseModel):
    nombre: Nombre
    version: int = Field(ge=1, description="Versión que vio el usuario; si cambió, se responde 409.")


class ProyectoSalida(BaseModel):
    id: uuid.UUID
    nombre: str
    idea_inicial: str
    creado_por: uuid.UUID
    version: int
    creado_en: datetime
    actualizado_en: datetime
    mi_rol: Rol

    @classmethod
    def desde(cls, proyecto, rol) -> "ProyectoSalida":
        return cls(
            id=proyecto.id,
            nombre=proyecto.nombre,
            idea_inicial=proyecto.idea_inicial,
            creado_por=proyecto.creado_por,
            version=proyecto.version,
            creado_en=proyecto.creado_en,
            actualizado_en=proyecto.actualizado_en,
            mi_rol=Rol(rol),
        )
