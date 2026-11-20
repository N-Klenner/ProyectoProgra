"""Miembros e invitaciones de un proyecto."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.config import Config
from app.db import obtener_sesion
from app.dependencias import obtener_config
from app.esquemas.miembros import CambioRol, InvitacionEntrada, InvitacionSalida, MiembroSalida
from app.permisos import Acceso, Rol, requerir_rol
from app.servicios import invitaciones, miembros

router = APIRouter(prefix="/proyectos/{proyecto_id}", tags=["miembros e invitaciones"])


def _salida(miembro, usuario) -> MiembroSalida:
    return MiembroSalida(
        usuario_id=usuario.id, email=usuario.email, nombre=usuario.nombre, rol=Rol(miembro.rol), desde=miembro.creado_en
    )


@router.get("/miembros", response_model=list[MiembroSalida], summary="Miembros del proyecto")
def listar_miembros(acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)), db: Session = Depends(obtener_sesion)):
    return [_salida(m, u) for m, u in miembros.listar(db, acceso.proyecto.id)]


@router.patch("/miembros/{usuario_id}", response_model=MiembroSalida, summary="Cambiar rol (solo owner)")
def cambiar_rol(
    usuario_id: str,
    datos: CambioRol,
    acceso: Acceso = Depends(requerir_rol(Rol.OWNER)),
    db: Session = Depends(obtener_sesion),
):
    miembro = miembros.cambiar_rol(db, acceso, usuario_id, datos.rol)
    usuario = next(u for m, u in miembros.listar(db, acceso.proyecto.id) if m.usuario_id == miembro.usuario_id)
    return _salida(miembro, usuario)


@router.delete(
    "/miembros/{usuario_id}", status_code=204, summary="Quitar miembro (owner) o salir del proyecto (uno mismo)"
)
def quitar_miembro(
    usuario_id: str,
    acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)),
    db: Session = Depends(obtener_sesion),
):
    miembros.quitar(db, acceso, usuario_id)
    return Response(status_code=204)


@router.get("/invitaciones", response_model=list[InvitacionSalida], summary="Invitaciones pendientes (solo owner)")
def listar_invitaciones(acceso: Acceso = Depends(requerir_rol(Rol.OWNER)), db: Session = Depends(obtener_sesion)):
    return invitaciones.pendientes_del_proyecto(db, acceso)


@router.post(
    "/invitaciones", status_code=201, response_model=InvitacionSalida, summary="Invitar por email (solo owner)"
)
def invitar(
    datos: InvitacionEntrada,
    acceso: Acceso = Depends(requerir_rol(Rol.OWNER)),
    db: Session = Depends(obtener_sesion),
    config: Config = Depends(obtener_config),
):
    return invitaciones.crear(db, acceso, datos.email, datos.rol, config)


@router.delete("/invitaciones/{invitacion_id}", status_code=204, summary="Cancelar invitación (solo owner)")
def cancelar_invitacion(
    invitacion_id: str,
    acceso: Acceso = Depends(requerir_rol(Rol.OWNER)),
    db: Session = Depends(obtener_sesion),
):
    invitaciones.cancelar(db, acceso, invitacion_id)
    return Response(status_code=204)
