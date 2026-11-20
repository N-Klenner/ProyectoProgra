"""Proyectos. Cada proyecto es privado: solo lo ven y usan sus miembros."""

import logging

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db import obtener_sesion
from app.dependencias import usuario_actual
from app.esquemas.proyectos import ProyectoCambio, ProyectoEntrada, ProyectoSalida
from app.modelos import Usuario
from app.permisos import Acceso, Rol, requerir_rol
from app.servicios import proyectos

router = APIRouter(prefix="/proyectos", tags=["proyectos"])
log = logging.getLogger("ideator")


@router.get("", response_model=list[ProyectoSalida], summary="Proyectos donde soy miembro")
def listar(usuario: Usuario = Depends(usuario_actual), db: Session = Depends(obtener_sesion)):
    return [ProyectoSalida.desde(p, rol) for p, rol in proyectos.listar(db, usuario)]


@router.post("", status_code=201, response_model=ProyectoSalida, summary="Crear proyecto (quedo como owner)")
def crear(datos: ProyectoEntrada, usuario: Usuario = Depends(usuario_actual), db: Session = Depends(obtener_sesion)):
    proyecto = proyectos.crear(db, usuario, datos.nombre, datos.idea_inicial)
    return ProyectoSalida.desde(proyecto, Rol.OWNER)


@router.get("/{proyecto_id}", response_model=ProyectoSalida, summary="Detalle del proyecto")
def detalle(acceso: Acceso = Depends(requerir_rol(Rol.VIEWER))):
    return ProyectoSalida.desde(acceso.proyecto, acceso.rol)


@router.patch("/{proyecto_id}", response_model=ProyectoSalida, summary="Renombrar (solo owner, con versión)")
def renombrar(
    datos: ProyectoCambio,
    acceso: Acceso = Depends(requerir_rol(Rol.OWNER)),
    db: Session = Depends(obtener_sesion),
):
    proyecto = proyectos.renombrar(db, acceso, datos.nombre, datos.version)
    return ProyectoSalida.desde(proyecto, acceso.rol)


@router.delete("/{proyecto_id}", status_code=204, summary="Eliminar proyecto (solo owner)")
def eliminar(acceso: Acceso = Depends(requerir_rol(Rol.OWNER)), db: Session = Depends(obtener_sesion)):
    proyecto_id, usuario_id = acceso.proyecto.id, acceso.usuario.id
    proyectos.eliminar(db, acceso)
    # El historial del proyecto se borra con él; la eliminación queda en registro_auditoria
    # (sin proyecto_id) y en el log del servidor.
    log.info("proyecto_eliminado proyecto=%s usuario=%s", proyecto_id, usuario_id)
    return Response(status_code=204)
