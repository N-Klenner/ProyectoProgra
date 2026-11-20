"""Miembros de un proyecto: listar, cambiar rol y quitar. Siempre queda al menos un owner."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errores import ErrorApi
from app.modelos import MiembroProyecto, Usuario
from app.permisos import Acceso, Rol, parsear_id
from app.servicios import auditoria


def listar(db: Session, proyecto_id: uuid.UUID) -> list[tuple[MiembroProyecto, Usuario]]:
    consulta = (
        select(MiembroProyecto, Usuario)
        .join(Usuario, Usuario.id == MiembroProyecto.usuario_id)
        .where(MiembroProyecto.proyecto_id == proyecto_id)
        .order_by(MiembroProyecto.creado_en)
    )
    return [(fila[0], fila[1]) for fila in db.execute(consulta).all()]


def _bloquear_y_obtener(db: Session, proyecto_id: uuid.UUID, usuario_id: str) -> MiembroProyecto:
    """Bloquea los miembros del proyecto (FOR UPDATE en PostgreSQL) para que dos cambios simultáneos
    no dejen el proyecto sin owner."""
    objetivo = parsear_id(usuario_id, "MIEMBRO_NO_ENCONTRADO", "Esa persona no es miembro del proyecto.")
    miembros = db.scalars(
        select(MiembroProyecto).where(MiembroProyecto.proyecto_id == proyecto_id).with_for_update()
    ).all()
    for miembro in miembros:
        if miembro.usuario_id == objetivo:
            return miembro
    raise ErrorApi(404, "MIEMBRO_NO_ENCONTRADO", "Esa persona no es miembro del proyecto.")


def _cantidad_owners(db: Session, proyecto_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count()).where(MiembroProyecto.proyecto_id == proyecto_id, MiembroProyecto.rol == Rol.OWNER.value)
    )


def cambiar_rol(db: Session, acceso: Acceso, usuario_id: str, rol: Rol) -> MiembroProyecto:
    proyecto_id = acceso.proyecto.id
    miembro = _bloquear_y_obtener(db, proyecto_id, usuario_id)
    anterior = miembro.rol
    if anterior == rol.value:
        db.rollback()
        return miembro
    if anterior == Rol.OWNER.value and _cantidad_owners(db, proyecto_id) == 1:
        db.rollback()
        raise ErrorApi(409, "SIN_OWNER", "El proyecto debe tener al menos un owner. Asigna otro owner primero.")
    miembro.rol = rol.value
    auditoria.registrar(
        db, proyecto_id, acceso.usuario.id, "rol_cambiado", "miembro", miembro.usuario_id,
        {"antes": anterior, "despues": rol.value},
    )
    db.commit()
    return miembro


def quitar(db: Session, acceso: Acceso, usuario_id: str) -> None:
    """El owner puede quitar a cualquiera; cualquier miembro puede salir del proyecto."""
    proyecto_id = acceso.proyecto.id
    miembro = _bloquear_y_obtener(db, proyecto_id, usuario_id)
    es_uno_mismo = miembro.usuario_id == acceso.usuario.id
    if not es_uno_mismo and acceso.rol != Rol.OWNER:
        db.rollback()
        raise ErrorApi(403, "ROL_INSUFICIENTE", "Solo un owner puede quitar a otros miembros.")
    if miembro.rol == Rol.OWNER.value and _cantidad_owners(db, proyecto_id) == 1:
        db.rollback()
        raise ErrorApi(409, "SIN_OWNER", "El proyecto debe tener al menos un owner. Asigna otro owner primero.")
    db.delete(miembro)
    auditoria.registrar(
        db, proyecto_id, acceso.usuario.id, "miembro_salio" if es_uno_mismo else "miembro_quitado",
        "miembro", miembro.usuario_id, {"rol": miembro.rol},
    )
    db.commit()
