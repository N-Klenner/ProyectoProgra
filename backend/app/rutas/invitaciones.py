"""Invitaciones recibidas por el usuario de la sesión."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db import obtener_sesion
from app.dependencias import usuario_actual
from app.esquemas.miembros import InvitacionSalida
from app.esquemas.proyectos import ProyectoSalida
from app.modelos import Usuario
from app.servicios import invitaciones

router = APIRouter(prefix="/invitaciones", tags=["miembros e invitaciones"])


@router.get("", response_model=list[InvitacionSalida], summary="Mis invitaciones pendientes")
def mis_invitaciones(usuario: Usuario = Depends(usuario_actual), db: Session = Depends(obtener_sesion)):
    return invitaciones.mis_invitaciones(db, usuario)


@router.post("/{invitacion_id}/aceptar", response_model=ProyectoSalida, summary="Aceptar invitación")
def aceptar(invitacion_id: str, usuario: Usuario = Depends(usuario_actual), db: Session = Depends(obtener_sesion)):
    proyecto, rol = invitaciones.aceptar(db, usuario, invitacion_id)
    return ProyectoSalida.desde(proyecto, rol)


@router.post("/{invitacion_id}/rechazar", status_code=204, summary="Rechazar invitación")
def rechazar(invitacion_id: str, usuario: Usuario = Depends(usuario_actual), db: Session = Depends(obtener_sesion)):
    invitaciones.rechazar(db, usuario, invitacion_id)
    return Response(status_code=204)
