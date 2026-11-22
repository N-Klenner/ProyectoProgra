"""Pendientes de "Para aprobar" que el owner da por cumplidos a mano.

El núcleo calcula los pendientes de cada etapa (`compuertas.pendientes`: lo que falta del checklist y
los errores de consistencia). Desde T45 esos pendientes ya no impiden aprobar la etapa, pero sí
impiden generar los documentos. El owner puede decidir que un pendiente ya está cubierto y marcar su
casilla: mientras la marca exista, ese pendiente no impide generar (se pasa como `aceptados` a
`problemas_para_generar`).

Reglas:
- Solo el owner marca o desmarca (la ruta usa `requerir_rol(Rol.OWNER)`: 401, 404, 403).
- Solo se marca un texto que hoy es pendiente de esa etapa. Las preguntas bloqueantes y las reglas de
  orden entre etapas no son pendientes, así que nunca se pueden saltar con una marca.
- Se envía la versión de la etapa que vio el owner: si cambió, 409 VERSION_DESACTUALIZADA.
- Cada marca y desmarca queda en la auditoría, en la misma transacción.
- Los datos que necesitan los documentos (`compuertas.CAMPOS_DOCUMENTOS`, desde T56) son pendientes pero
  no se pueden marcar: hay que completarlos (se ven sin casilla, con `marcable` en false).
- La marca se guarda por texto. Si la IA completa el campo, el pendiente desaparece y la marca queda
  sin efecto; si el pendiente vuelve a aparecer con el mismo texto, sigue marcado.
"""

from __future__ import annotations

import hashlib
import uuid

from ideator.esquemas.comunes import EstadoEtapa
from ideator.esquemas.comunes import Etapa as EtapaIA
from ideator.esquemas.proyecto import Proyecto as ProyectoIA
from ideator.orquestador.compuertas import no_se_aceptan_a_mano, pendientes
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errores import ErrorApi
from app.esquemas.ideator import RequisitoSalida
from app.modelos import Usuario
from app.modelos_ideator import Etapa, RequisitoMarcado
from app.permisos import Acceso
from app.servicios import auditoria, proyectos


def clave(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def se_puede_marcar(ia: ProyectoIA, etapa: EtapaIA) -> bool:
    """Etapas con pendientes que el owner puede revisar: las ya trabajadas, menos la Revisión."""
    return etapa != EtapaIA.REVISION and ia.estado(etapa) != EstadoEtapa.BLOQUEADA


def aceptados(db: Session, proyecto_id: uuid.UUID) -> set[str]:
    """Textos marcados en todo el proyecto (para `problemas_para_generar`)."""
    return set(db.scalars(select(RequisitoMarcado.texto).where(RequisitoMarcado.proyecto_id == proyecto_id)))


def marcados_por_etapa(db: Session, proyecto_id: uuid.UUID) -> dict[str, set[str]]:
    """Textos marcados, agrupados por etapa (para el contador de pendientes del resumen)."""
    salida: dict[str, set[str]] = {}
    for etapa, texto in db.execute(
        select(RequisitoMarcado.etapa, RequisitoMarcado.texto).where(RequisitoMarcado.proyecto_id == proyecto_id)
    ).all():
        salida.setdefault(etapa, set()).add(texto)
    return salida


def vista(db: Session, proyecto_id: uuid.UUID, ia: ProyectoIA, etapa: EtapaIA) -> list[RequisitoSalida]:
    """Los pendientes de la etapa con su marca."""
    marcadas = {
        m.texto: (m, nombre)
        for m, nombre in db.execute(
            select(RequisitoMarcado, Usuario.nombre)
            .outerjoin(Usuario, Usuario.id == RequisitoMarcado.marcado_por)
            .where(RequisitoMarcado.proyecto_id == proyecto_id, RequisitoMarcado.etapa == etapa.value)
        ).all()
    }
    salida: list[RequisitoSalida] = []
    obligatorios = no_se_aceptan_a_mano(ia, etapa)  # T136: también los errores de consistencia
    for texto in pendientes(ia, etapa):
        fila, nombre = marcadas.get(texto, (None, None))
        salida.append(RequisitoSalida(
            texto=texto, marcable=texto not in obligatorios, cumplido_a_mano=fila is not None and texto not in obligatorios,
            marcado_por=nombre if fila else None, marcado_en=fila.marcado_en if fila else None,
        ))
    return salida


def cambiar(db: Session, acceso: Acceso, ia: ProyectoIA, etapa: EtapaIA, texto: str, cumplido: bool, version: int) -> None:
    """Marca o desmarca un pendiente. Confirma la transacción junto con su auditoría."""
    proyecto_id = acceso.proyecto.id
    if not se_puede_marcar(ia, etapa):
        raise ErrorApi(409, "ETAPA_SIN_REQUISITOS", "Esta etapa no tiene pendientes que se puedan marcar.")
    # Bloquea la fila de la etapa (en PostgreSQL) para comparar la versión sin carreras.
    fila_etapa = db.scalar(
        select(Etapa).where(Etapa.proyecto_id == proyecto_id, Etapa.tipo == etapa.value).with_for_update()
    )
    if fila_etapa.version != version:
        db.rollback()
        raise ErrorApi(
            409, "VERSION_DESACTUALIZADA",
            "Otro integrante o la IA cambiaron esta etapa. Recarga para ver lo que falta ahora.",
            {"version_actual": fila_etapa.version},
        )
    existente = db.scalar(
        select(RequisitoMarcado).where(
            RequisitoMarcado.proyecto_id == proyecto_id, RequisitoMarcado.etapa == etapa.value,
            RequisitoMarcado.clave == clave(texto),
        )
    )
    if cumplido:
        if texto not in pendientes(ia, etapa):
            db.rollback()
            raise ErrorApi(
                422, "REQUISITO_NO_MARCABLE",
                "Eso no está entre los pendientes de la etapa. Las preguntas bloqueantes se responden o se descartan.",
            )
        if texto in no_se_aceptan_a_mano(ia, etapa):
            db.rollback()
            raise ErrorApi(
                422, "REQUISITO_NO_MARCABLE",
                "Este dato lo necesitan los documentos finales: no se puede dar por cumplido. Complétalo "
                "conversando con ThinkIT o con «Editar a mano».",
            )
        if existente is not None:  # ya estaba marcado: nada que hacer
            db.rollback()
            return
        db.add(RequisitoMarcado(
            proyecto_id=proyecto_id, etapa=etapa.value, clave=clave(texto), texto=texto, marcado_por=acceso.usuario.id,
        ))
        accion = "requisito_marcado"
    else:
        if existente is None:
            db.rollback()
            return
        db.delete(existente)
        accion = "requisito_desmarcado"
    auditoria.registrar(db, proyecto_id, acceso.usuario.id, accion, "etapa", etapa.value, {"detalle": texto})
    proyectos.tocar(db, proyecto_id)  # T62
    try:
        db.commit()
    except IntegrityError:  # otro owner lo marcó al mismo tiempo: el resultado es el mismo
        db.rollback()
