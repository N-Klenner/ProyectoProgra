from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr

from app.permisos import Rol


class MiembroSalida(BaseModel):
    usuario_id: uuid.UUID
    email: str
    nombre: str
    rol: Rol
    desde: datetime


class CambioRol(BaseModel):
    rol: Rol


class InvitacionEntrada(BaseModel):
    email: EmailStr
    rol: Rol


class InvitacionSalida(BaseModel):
    id: uuid.UUID
    proyecto_id: uuid.UUID
    proyecto_nombre: str
    email: str
    rol: Rol
    estado: str
    invitado_por: str | None
    creado_en: datetime
    expira_en: datetime
