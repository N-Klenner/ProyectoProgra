"""Registro de quién hizo qué en cada proyecto.

`registrar` solo agrega la fila: la confirma el servicio que hizo el cambio, en la misma transacción.
Así nunca queda un cambio sin su registro, ni un registro de un cambio que no ocurrió.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modelos import RegistroAuditoria, Usuario


def registrar(
    db: Session,
    proyecto_id: uuid.UUID | None,
    usuario_id: uuid.UUID | None,
    accion: str,
    entidad: str,
    entidad_id: object | None = None,
    detalle: dict | None = None,
) -> None:
    db.add(
        RegistroAuditoria(
            proyecto_id=proyecto_id,
            usuario_id=usuario_id,
            accion=accion,
            entidad=entidad,
            entidad_id=str(entidad_id) if entidad_id is not None else None,
            detalle=detalle or {},
        )
    )


def listar(db: Session, proyecto_id: uuid.UUID, limite: int, desplazamiento: int) -> list[tuple[RegistroAuditoria, str | None]]:
    consulta = (
        select(RegistroAuditoria, Usuario.nombre)
        .outerjoin(Usuario, Usuario.id == RegistroAuditoria.usuario_id)
        .where(RegistroAuditoria.proyecto_id == proyecto_id)
        .order_by(RegistroAuditoria.creado_en.desc(), RegistroAuditoria.id.desc())
        .limit(limite)
        .offset(desplazamiento)
    )
    return [(fila[0], fila[1]) for fila in db.execute(consulta).all()]
