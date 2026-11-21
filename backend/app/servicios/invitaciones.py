"""Invitaciones por email. La persona invitada ve sus invitaciones al iniciar sesión con ese email
(con contraseña o con Google) y las acepta o rechaza. El envío de correos queda fuera de esta parte."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Config
from app.errores import ErrorApi
from app.esquemas.miembros import InvitacionSalida
from app.modelos import Invitacion, MiembroProyecto, Proyecto, Usuario, ahora, como_utc
from app.permisos import Acceso, Rol, parsear_id
from app.servicios import auditoria
from app.servicios.usuarios import normalizar_email

NO_ENCONTRADA = "La invitación no existe."


def a_salida(invitacion: Invitacion, proyecto: Proyecto, invitado_por: str | None) -> InvitacionSalida:
    return InvitacionSalida(
        id=invitacion.id,
        proyecto_id=proyecto.id,
        proyecto_nombre=proyecto.nombre,
        email=invitacion.email,
        rol=Rol(invitacion.rol),
        estado=invitacion.estado,
        invitado_por=invitado_por,
        creado_en=invitacion.creado_en,
        expira_en=invitacion.expira_en,
    )


def _consulta_con_datos():
    return (
        select(Invitacion, Proyecto, Usuario.nombre)
        .join(Proyecto, Proyecto.id == Invitacion.proyecto_id)
        .outerjoin(Usuario, Usuario.id == Invitacion.invitado_por)
    )


def _expirada(invitacion: Invitacion) -> bool:
    return como_utc(invitacion.expira_en) <= ahora()


def crear(db: Session, acceso: Acceso, email: str, rol: Rol, config: Config) -> InvitacionSalida:
    proyecto = acceso.proyecto
    email = normalizar_email(email)
    ya_miembro = db.scalar(
        select(MiembroProyecto)
        .join(Usuario, Usuario.id == MiembroProyecto.usuario_id)
        .where(MiembroProyecto.proyecto_id == proyecto.id, Usuario.email == email)
    )
    if ya_miembro:
        raise ErrorApi(409, "YA_ES_MIEMBRO", "Esa persona ya es miembro del proyecto.")
    pendiente = db.scalar(
        select(Invitacion).where(
            Invitacion.proyecto_id == proyecto.id, Invitacion.email == email, Invitacion.estado == "pendiente"
        )
    )
    if pendiente and not _expirada(pendiente):
        raise ErrorApi(409, "INVITACION_PENDIENTE", "Ya hay una invitación pendiente para ese email.")
    if pendiente:  # vencida: se cierra para poder crear una nueva
        pendiente.estado = "expirada"
        db.flush()
    invitacion = Invitacion(
        proyecto_id=proyecto.id,
        email=email,
        rol=rol.value,
        estado="pendiente",
        invitado_por=acceso.usuario.id,
        expira_en=ahora() + timedelta(days=config.invitacion_dias),
    )
    db.add(invitacion)
    try:
        db.flush()
    except IntegrityError:  # otra invitación pendiente creada al mismo tiempo
        db.rollback()
        raise ErrorApi(409, "INVITACION_PENDIENTE", "Ya hay una invitación pendiente para ese email.") from None
    auditoria.registrar(
        db, proyecto.id, acceso.usuario.id, "invitacion_creada", "invitacion", invitacion.id,
        {"email": email, "rol": rol.value},
    )
    db.commit()
    return a_salida(invitacion, proyecto, acceso.usuario.nombre)


def pendientes_del_proyecto(db: Session, acceso: Acceso) -> list[InvitacionSalida]:
    filas = db.execute(
        _consulta_con_datos()
        .where(Invitacion.proyecto_id == acceso.proyecto.id, Invitacion.estado == "pendiente")
        .order_by(Invitacion.creado_en.desc())
    ).all()
    return [a_salida(i, p, n) for i, p, n in filas if not _expirada(i)]


def cancelar(db: Session, acceso: Acceso, invitacion_id: str) -> None:
    invitacion = db.get(Invitacion, parsear_id(invitacion_id, "INVITACION_NO_ENCONTRADA", NO_ENCONTRADA))
    if invitacion is None or invitacion.proyecto_id != acceso.proyecto.id:
        raise ErrorApi(404, "INVITACION_NO_ENCONTRADA", NO_ENCONTRADA)
    if invitacion.estado != "pendiente":
        raise ErrorApi(409, "INVITACION_NO_PENDIENTE", f"La invitación ya está {invitacion.estado}.")
    invitacion.estado = "cancelada"
    invitacion.respondida_en = ahora()
    auditoria.registrar(
        db, acceso.proyecto.id, acceso.usuario.id, "invitacion_cancelada", "invitacion", invitacion.id,
        {"email": invitacion.email},
    )
    db.commit()


def mis_invitaciones(db: Session, usuario: Usuario) -> list[InvitacionSalida]:
    """T118: con el correo sin verificar no se muestran (ni el nombre del proyecto ni quién invitó)."""
    if not usuario.email_verificado:
        return []
    filas = db.execute(
        _consulta_con_datos()
        .where(Invitacion.email == usuario.email, Invitacion.estado == "pendiente")
        .order_by(Invitacion.creado_en.desc())
    ).all()
    return [a_salida(i, p, n) for i, p, n in filas if not _expirada(i)]


def _propia_y_pendiente(db: Session, usuario: Usuario, invitacion_id: str) -> Invitacion:
    invitacion = db.get(Invitacion, parsear_id(invitacion_id, "INVITACION_NO_ENCONTRADA", NO_ENCONTRADA))
    if invitacion is None:
        raise ErrorApi(404, "INVITACION_NO_ENCONTRADA", NO_ENCONTRADA)
    if invitacion.email != usuario.email:
        raise ErrorApi(403, "INVITACION_AJENA", "Esta invitación es para otro email.")
    if not usuario.email_verificado:
        # T118: si no, cualquiera podía registrarse con el correo de la persona invitada y entrar al proyecto.
        raise ErrorApi(
            403, "CORREO_NO_VERIFICADO",
            "Verifica tu correo para aceptar invitaciones: pide el código en «Tu cuenta» o entra con Google con este correo.",
        )
    if invitacion.estado != "pendiente":
        raise ErrorApi(409, "INVITACION_NO_PENDIENTE", f"La invitación ya está {invitacion.estado}.")
    if _expirada(invitacion):
        invitacion.estado = "expirada"
        db.commit()
        raise ErrorApi(409, "INVITACION_EXPIRADA", "La invitación expiró. Pide una nueva al owner del proyecto.")
    return invitacion


def aceptar(db: Session, usuario: Usuario, invitacion_id: str) -> tuple[Proyecto, str]:
    invitacion = _propia_y_pendiente(db, usuario, invitacion_id)
    invitacion.estado = "aceptada"
    invitacion.respondida_en = ahora()
    miembro = db.get(MiembroProyecto, (invitacion.proyecto_id, usuario.id))
    if miembro is None:
        miembro = MiembroProyecto(
            proyecto_id=invitacion.proyecto_id, usuario_id=usuario.id, rol=invitacion.rol,
            invitado_por=invitacion.invitado_por,
        )
        db.add(miembro)
    auditoria.registrar(
        db, invitacion.proyecto_id, usuario.id, "invitacion_aceptada", "invitacion", invitacion.id,
        {"rol": invitacion.rol},
    )
    db.commit()
    return db.get(Proyecto, invitacion.proyecto_id), miembro.rol


def rechazar(db: Session, usuario: Usuario, invitacion_id: str) -> None:
    invitacion = _propia_y_pendiente(db, usuario, invitacion_id)
    invitacion.estado = "rechazada"
    invitacion.respondida_en = ahora()
    auditoria.registrar(db, invitacion.proyecto_id, usuario.id, "invitacion_rechazada", "invitacion", invitacion.id)
    db.commit()
