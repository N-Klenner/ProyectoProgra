"""Crear, listar, renombrar y eliminar proyectos."""

from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.errores import ErrorApi
from app.modelos import MiembroProyecto, Proyecto, Usuario, ahora
from app.permisos import Acceso, Rol
from app.servicios import auditoria


def listar(db: Session, usuario: Usuario) -> list[tuple[Proyecto, str]]:
    """Solo los proyectos donde el usuario es miembro: el filtro está en la propia consulta."""
    consulta = (
        select(Proyecto, MiembroProyecto.rol)
        .join(MiembroProyecto, MiembroProyecto.proyecto_id == Proyecto.id)
        .where(MiembroProyecto.usuario_id == usuario.id)
        .order_by(Proyecto.actualizado_en.desc())
    )
    return [(fila[0], fila[1]) for fila in db.execute(consulta).all()]


def crear(db: Session, usuario: Usuario, nombre: str, idea_inicial: str) -> Proyecto:
    proyecto = Proyecto(nombre=nombre, idea_inicial=idea_inicial, creado_por=usuario.id, version=1)
    db.add(proyecto)
    db.flush()
    db.add(MiembroProyecto(proyecto_id=proyecto.id, usuario_id=usuario.id, rol=Rol.OWNER.value))
    auditoria.registrar(db, proyecto.id, usuario.id, "proyecto_creado", "proyecto", proyecto.id, {"nombre": nombre})
    db.commit()
    return proyecto


def tocar(db: Session, proyecto_id, momento=None) -> None:
    """Marca que el proyecto tuvo actividad (T62): la lista de proyectos se ordena y muestra
    «actualizado hace…» según `actualizado_en`. No cambia `version`, que solo protege el nombre."""
    db.execute(
        update(Proyecto)
        .where(Proyecto.id == proyecto_id)
        .values(actualizado_en=momento or ahora())
        .execution_options(synchronize_session=False)
    )


def renombrar(db: Session, acceso: Acceso, nombre: str, version_vista: int) -> Proyecto:
    """Bloqueo optimista: solo se actualiza si nadie cambió el proyecto desde la versión que vio el usuario."""
    proyecto = acceso.proyecto
    anterior = proyecto.nombre
    resultado = db.execute(
        update(Proyecto)
        .where(Proyecto.id == proyecto.id, Proyecto.version == version_vista)
        .values(nombre=nombre, version=Proyecto.version + 1, actualizado_en=ahora())
        .execution_options(synchronize_session=False)
    )
    if resultado.rowcount == 0:
        db.rollback()
        db.refresh(proyecto)
        raise ErrorApi(
            409,
            "VERSION_DESACTUALIZADA",
            "Otro integrante modificó el proyecto. Recarga para ver la versión actual.",
            {"version_actual": proyecto.version},
        )
    auditoria.registrar(
        db, proyecto.id, acceso.usuario.id, "proyecto_renombrado", "proyecto", proyecto.id,
        {"antes": anterior, "despues": nombre},
    )
    db.commit()
    db.refresh(proyecto)
    return proyecto


def eliminar(db: Session, acceso: Acceso) -> None:
    proyecto = acceso.proyecto
    detalle = {"nombre": proyecto.nombre}
    # ON DELETE CASCADE borra miembros, invitaciones, etapas, mensajes y la auditoría del proyecto.
    db.execute(delete(Proyecto).where(Proyecto.id == proyecto.id))
    # La eliminación queda registrada sin proyecto_id (si no, la cascada la borraría con él),
    # en la misma transacción: nunca hay un proyecto borrado sin su registro.
    auditoria.registrar(db, None, acceso.usuario.id, "proyecto_eliminado", "proyecto", proyecto.id, detalle)
    db.commit()
