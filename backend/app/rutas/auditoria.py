"""Historial de cambios del proyecto: quién hizo qué y cuándo, y qué cambió (T82)."""

from fastapi import APIRouter, Depends, Query
from ideator.diferencias import diferencias_etapa
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import obtener_sesion
from app.errores import ErrorApi
from app.esquemas.auditoria import CambioSalida, ComparacionSalida, RegistroSalida, VersionEtapaSalida
from app.modelos import Usuario
from app.modelos_ideator import Etapa, EtapaVersion
from app.permisos import Acceso, Rol, requerir_rol
from app.servicios import auditoria, vistas_ideator

router = APIRouter(prefix="/proyectos/{proyecto_id}", tags=["auditoría"])


def enmascarar_email(email: str) -> str:
    """T118: «ana.perez@uai.cl» → «a***@uai.cl». Se ve el dominio, no a quién se invitó."""
    usuario, arroba, dominio = email.partition("@")
    return f"{usuario[:1]}***{arroba}{dominio}" if arroba else "***"


def _detalle_para(rol: Rol, detalle: dict) -> dict:
    """T118: solo el owner ve completos los correos de las personas invitadas (él mismo las invitó). Para
    los demás miembros salen enmascarados: antes un viewer veía los correos de gente que nunca entró."""
    if rol == Rol.OWNER or not isinstance(detalle.get("email"), str):
        return detalle
    return {**detalle, "email": enmascarar_email(detalle["email"])}


@router.get("/auditoria", response_model=list[RegistroSalida], summary="Historial de cambios (más reciente primero)")
def historial(
    limite: int = Query(50, ge=1, le=200),
    desplazamiento: int = Query(0, ge=0),
    acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)),
    db: Session = Depends(obtener_sesion),
):
    return [
        RegistroSalida(
            id=r.id,
            accion=r.accion,
            entidad=r.entidad,
            entidad_id=r.entidad_id,
            detalle=_detalle_para(acceso.rol, r.detalle or {}),
            usuario_id=r.usuario_id,
            usuario_nombre=nombre,
            creado_en=r.creado_en,
        )
        for r, nombre in auditoria.listar(db, acceso.proyecto.id, limite, desplazamiento)
    ]


def _fila_etapa(db: Session, acceso: Acceso, tipo: str) -> Etapa | None:
    """None si el proyecto todavía no tiene estado de ThinkIT (recién creado, sin turnos)."""
    etapa = vistas_ideator.etapa_desde_ruta(tipo)
    return db.scalar(select(Etapa).where(Etapa.proyecto_id == acceso.proyecto.id, Etapa.tipo == etapa.value))


@router.get(
    "/etapas/{tipo}/versiones", response_model=list[VersionEtapaSalida],
    summary="Versiones aprobadas de una etapa (más reciente primero)",
)
def versiones(tipo: str, acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)), db: Session = Depends(obtener_sesion)):
    fila = _fila_etapa(db, acceso, tipo)
    if fila is None:
        return []
    consulta = (
        select(EtapaVersion, Usuario.nombre)
        .outerjoin(Usuario, Usuario.id == EtapaVersion.aprobada_por)
        .where(EtapaVersion.etapa_id == fila.id)
        .order_by(EtapaVersion.version.desc())
    )
    return [
        VersionEtapaSalida(version=v.version, aprobada_por=nombre, aprobada_en=v.aprobada_en)
        for v, nombre in db.execute(consulta).all()
    ]


@router.get(
    "/etapas/{tipo}/comparar", response_model=ComparacionSalida,
    summary="Qué cambió entre una versión aprobada y otra (o la vigente)",
)
def comparar(
    tipo: str,
    desde: int = Query(..., ge=0, description="Versión aprobada de partida."),
    hasta: int | None = Query(None, ge=0, description="Versión aprobada de llegada; si se omite, la vigente."),
    acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)),
    db: Session = Depends(obtener_sesion),
):
    fila = _fila_etapa(db, acceso, tipo)

    def artefacto(version: int) -> dict:
        copia = fila and db.scalar(
            select(EtapaVersion).where(EtapaVersion.etapa_id == fila.id, EtapaVersion.version == version)
        )
        if copia is None:
            raise ErrorApi(404, "VERSION_NO_ENCONTRADA", f"La versión {version} de esta etapa no fue aprobada nunca.")
        return copia.artefacto

    antes = artefacto(desde)
    despues = artefacto(hasta) if hasta is not None else fila.artefacto  # fila existe: `desde` la encontró
    etapa = vistas_ideator.etapa_desde_ruta(tipo)
    return ComparacionSalida(
        etapa=etapa.value, desde=desde, hasta=hasta,
        cambios=[CambioSalida(**c.model_dump()) for c in diferencias_etapa(etapa, antes, despues)],
    )
