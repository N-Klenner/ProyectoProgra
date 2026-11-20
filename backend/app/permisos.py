"""Autorización por proyecto. Toda ruta con {proyecto_id} usa `requerir_rol`.

Orden de las validaciones:
1. Sin sesión válida            → 401 NO_AUTENTICADO / SESION_INVALIDA
2. El proyecto no existe        → 404 PROYECTO_NO_ENCONTRADO
3. El usuario no es miembro     → 403 SIN_ACCESO
4. Es miembro sin el rol mínimo → 403 ROL_INSUFICIENTE

El proyecto_id siempre se toma de la ruta y se cruza con miembro_proyecto: cambiar el ID en la URL
no da acceso a un proyecto ajeno (IDOR).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import Enum

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import obtener_sesion
from app.dependencias import usuario_actual
from app.errores import ErrorApi
from app.modelos import MiembroProyecto, Proyecto, Usuario


class Rol(str, Enum):
    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"


NIVEL = {Rol.VIEWER: 1, Rol.EDITOR: 2, Rol.OWNER: 3}


def rol_suficiente(rol: Rol | str, minimo: Rol) -> bool:
    return NIVEL[Rol(rol)] >= NIVEL[minimo]


@dataclass
class Acceso:
    usuario: Usuario
    proyecto: Proyecto
    rol: Rol


def parsear_id(valor: str, codigo: str, mensaje: str) -> uuid.UUID:
    """Un ID mal formado se trata como inexistente (404), no como error de validación."""
    try:
        return uuid.UUID(valor)
    except ValueError:
        raise ErrorApi(404, codigo, mensaje) from None


def obtener_acceso(db: Session, usuario: Usuario, proyecto_id: str, minimo: Rol) -> Acceso:
    mensaje_404 = "El proyecto no existe."
    proyecto = db.get(Proyecto, parsear_id(proyecto_id, "PROYECTO_NO_ENCONTRADO", mensaje_404))
    if proyecto is None:
        raise ErrorApi(404, "PROYECTO_NO_ENCONTRADO", mensaje_404)
    miembro = db.get(MiembroProyecto, (proyecto.id, usuario.id))
    if miembro is None:
        raise ErrorApi(403, "SIN_ACCESO", "No eres miembro de este proyecto.")
    if not rol_suficiente(miembro.rol, minimo):
        raise ErrorApi(
            403, "ROL_INSUFICIENTE", f"Esta acción requiere el rol {minimo.value} o superior; tu rol es {miembro.rol}."
        )
    return Acceso(usuario=usuario, proyecto=proyecto, rol=Rol(miembro.rol))


def requerir_rol(minimo: Rol):
    def dependencia(
        proyecto_id: str,
        usuario: Usuario = Depends(usuario_actual),
        db: Session = Depends(obtener_sesion),
    ) -> Acceso:
        return obtener_acceso(db, usuario, proyecto_id, minimo)

    return dependencia
