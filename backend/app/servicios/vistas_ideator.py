"""Arma las respuestas de la API a partir del estado del núcleo y de las tablas."""

from __future__ import annotations

import uuid
from datetime import timedelta

from ideator.esquemas.comunes import NOMBRES_ETAPA, ORDEN_ETAPAS, EstadoEtapa
from ideator.esquemas.comunes import Etapa as EtapaIA
from ideator.esquemas.comunes import Pregunta as PreguntaIA
from ideator.esquemas.comunes import Supuesto as SupuestoIA
from ideator.esquemas.proyecto import Proyecto as ProyectoIA
from ideator.orquestador import cola
from ideator.orquestador.compuertas import pendientes, problemas_para_aprobar
from ideator.orquestador.consistencia import verificar_etapa
from ideator.orquestador.orquestador import necesita_inicio, necesita_propuesta
from ideator.orquestador.origen import cobertura, resumen_origen
from ideator.preparacion import auditoria_hecha, estado_revision, necesita_auditoria, problemas_para_generar
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errores import ErrorApi
from app.esquemas.ideator import (
    EstadoRevisionSalida,
    PuntoRevision,
    CoberturaSalida,
    CriterioCubierto,
    EtapaDetalle,
    EtapaResumen,
    Ocupado,
    OrigenPrueba,
    PreguntaSalida,
    ProblemaSalida,
    RequisitoSalida,
    ResumenIdeator,
    SupuestoSalida,
    VersionAprobada,
)
from app.modelos import Usuario, ahora, como_utc
from app.modelos_ideator import EstadoIdeator, Etapa, EtapaVersion, Exportacion, Pregunta
from app.servicios import progreso, requisitos


def etapa_desde_ruta(tipo: str) -> EtapaIA:
    try:
        return EtapaIA(tipo.lower())
    except ValueError:
        validas = ", ".join(e.value for e in ORDEN_ETAPAS)
        raise ErrorApi(404, "ETAPA_NO_ENCONTRADA", f"La etapa '{tipo}' no existe. Etapas: {validas}.") from None


def pregunta_desde_ia(p: PreguntaIA) -> PreguntaSalida:
    return PreguntaSalida(
        codigo=p.id, etapa=p.etapa.value, texto=p.texto, opciones=p.opciones, bloqueante=p.bloqueante,
        motivo=p.motivo, sugerencia=p.sugerencia, campo_afectado=p.campo_afectado, origen=p.origen,
        estado=p.estado.value, respuesta=p.respuesta, creada_en=p.creada_en,
    )


def pregunta_desde_fila(p: Pregunta, respondida_por: str | None) -> PreguntaSalida:
    return PreguntaSalida(
        codigo=p.codigo, etapa=p.etapa, texto=p.texto, opciones=p.opciones or [], bloqueante=p.bloqueante,
        motivo=p.motivo, sugerencia=p.sugerencia, campo_afectado=p.campo_afectado, origen=p.origen,
        estado=p.estado, respuesta=p.respuesta, respondida_por=respondida_por, creada_en=p.creada_en,
    )


def supuesto_desde_ia(s: SupuestoIA) -> SupuestoSalida:
    return SupuestoSalida(codigo=s.id, etapa=s.etapa.value, texto=s.texto, vigente=s.vigente, creado_en=s.creado_en)


def listar_preguntas(
    db: Session, proyecto_id: uuid.UUID, estado: str | None = None, etapa: str | None = None
) -> list[PreguntaSalida]:
    consulta = (
        select(Pregunta, Usuario.nombre)
        .outerjoin(Usuario, Usuario.id == Pregunta.respondida_por)
        .where(Pregunta.proyecto_id == proyecto_id)
        .order_by(Pregunta.creada_en, Pregunta.codigo)
    )
    if estado:
        consulta = consulta.where(Pregunta.estado == estado)
    if etapa:
        consulta = consulta.where(Pregunta.etapa == etapa)
    return [pregunta_desde_fila(p, nombre) for p, nombre in db.execute(consulta).all()]


def resumen(db: Session, ia: ProyectoIA, estado: EstadoIdeator, bloqueo_segundos: int) -> ResumenIdeator:
    marcados = requisitos.marcados_por_etapa(db, estado.proyecto_id)
    etapas = [
        EtapaResumen(
            tipo=e.value,
            nombre=NOMBRES_ETAPA[e],
            numero=indice,
            estado=ia.estado(e).value,
            version=ia.etapas[e].version,
            aprobada_en=ia.etapas[e].aprobada_en,
            preguntas_abiertas=len(ia.preguntas_abiertas(e)),
            bloqueantes_abiertas=len(ia.preguntas_abiertas(e, solo_bloqueantes=True)),
            # Sin contar los que el owner dio por cumplidos a mano (T50).
            pendientes=0 if ia.estado(e) == EstadoEtapa.BLOQUEADA else len(
                [p for p in pendientes(ia, e) if p not in marcados.get(e.value, set())]
            ),
        )
        for indice, e in enumerate(ORDEN_ETAPAS, start=1)
    ]
    # Los pendientes que el owner marcó a mano como cumplidos no impiden generar.
    aceptados = requisitos.aceptados(db, estado.proyecto_id)
    problemas = problemas_para_generar(ia, aceptados=aceptados)
    ocupado = None
    if estado.ocupado_desde and como_utc(estado.ocupado_desde) > ahora() - timedelta(seconds=bloqueo_segundos):
        quien = db.get(Usuario, estado.ocupado_por) if estado.ocupado_por else None
        ocupado = Ocupado(
            por=quien.nombre if quien else "Otro integrante", desde=estado.ocupado_desde,
            **progreso.estado(estado.proyecto_id),  # T115
        )
    fila = cola.fila(ia, ia.etapa_actual)
    return ResumenIdeator(
        etapa_actual=ia.etapa_actual.value,
        etapas=etapas,
        version_contenido=ia.version_global,
        preparacion_al_dia=auditoria_hecha(ia),  # T87: responder sus preguntas no la invalida
        supuestos=len(ia.supuestos_vigentes()),  # T180
        listo_para_generar=not problemas,
        problemas_para_generar=problemas,
        ocupado=ocupado,
        necesita_inicio=necesita_inicio(ia),
        necesita_propuesta=necesita_propuesta(ia),
        pregunta_en_pantalla=fila[0].id if fila else None,
        preguntas_en_espera=max(0, len(fila) - 1),
        necesita_auditoria=necesita_auditoria(ia),
        revision=revision(db, ia, estado.proyecto_id, aceptados),
    )


def revision(db: Session, ia: ProyectoIA, proyecto_id: uuid.UUID, aceptados) -> EstadoRevisionSalida:
    """T116: el estado de la Revisión final. «generados» si los últimos documentos ya son de esta versión."""
    actual = estado_revision(ia, aceptados)
    nombre = actual.estado
    if nombre == "lista":
        ultima = db.scalar(
            select(Exportacion.version_contenido)
            .where(Exportacion.proyecto_id == proyecto_id)
            .order_by(Exportacion.creado_en.desc())
            .limit(1)
        )
        if ultima is not None and ultima == ia.version_global:
            nombre = "generados"
    return EstadoRevisionSalida(
        estado=nombre,
        puntos=[
            PuntoRevision(texto=p.texto, tipo=p.tipo, etapa=p.etapa.value if p.etapa else None, pregunta=p.pregunta)
            for p in actual.puntos
        ],
        preguntas_sin_responder=[p.id for p in actual.preguntas_sin_responder],
    )


def detalle(db: Session, ia: ProyectoIA, proyecto_id: uuid.UUID, etapa: EtapaIA) -> EtapaDetalle:
    estado = ia.estado(etapa)
    es_actual = ia.etapa_actual == etapa
    faltantes: list[str] = []
    if es_actual and etapa != EtapaIA.REVISION and estado in (EstadoEtapa.EN_CURSO, EstadoEtapa.DESACTUALIZADA):
        faltantes = problemas_para_aprobar(ia, etapa)
    faltas = [] if estado == EstadoEtapa.BLOQUEADA else pendientes(ia, etapa)
    requisitos_etapa: list[RequisitoSalida] = []
    if requisitos.se_puede_marcar(ia, etapa):
        requisitos_etapa = requisitos.vista(db, proyecto_id, ia, etapa)
    fila = db.scalar(select(Etapa).where(Etapa.proyecto_id == proyecto_id, Etapa.tipo == etapa.value))
    versiones = db.execute(
        select(EtapaVersion, Usuario.nombre)
        .outerjoin(Usuario, Usuario.id == EtapaVersion.aprobada_por)
        .where(EtapaVersion.etapa_id == fila.id)
        .order_by(EtapaVersion.version)
    ).all()
    return EtapaDetalle(
        tipo=etapa.value,
        nombre=NOMBRES_ETAPA[etapa],
        estado=estado.value,
        version=ia.etapas[etapa].version,
        es_actual=es_actual,
        artefacto=ia.etapas[etapa].artefacto,
        preguntas=listar_preguntas(db, proyecto_id, etapa=etapa.value),
        supuestos=[supuesto_desde_ia(s) for s in ia.supuestos_vigentes(etapa)],  # T180: los retirados no se muestran
        consistencia=[ProblemaSalida(severidad=p.severidad, descripcion=p.descripcion) for p in verificar_etapa(ia, etapa)],
        faltantes_para_aprobar=faltantes,
        pendientes=faltas,
        requisitos=requisitos_etapa,
        versiones_aprobadas=[
            VersionAprobada(version=v.version, aprobada_en=v.aprobada_en, aprobada_por=nombre) for v, nombre in versiones
        ],
        **(_vista_pruebas(ia) if etapa == EtapaIA.PRUEBAS else {}),
    )


def _vista_pruebas(ia: ProyectoIA) -> dict:
    """Origen verificado y cobertura de la etapa Pruebas (T94), para la insignia y la matriz de la interfaz."""
    return {
        "origen_pruebas": {ident: OrigenPrueba(**datos) for ident, datos in resumen_origen(ia).items()},
        "cobertura": [
            CoberturaSalida(
                id=c.id, tipo=c.tipo, titulo=c.titulo, pruebas=c.pruebas, con_borde=c.con_borde, resumen=c.resumen,
                criterios=[CriterioCubierto(criterio=criterio, pruebas=ids) for criterio, ids in c.criterios],
            )
            for c in cobertura(ia)
        ],
    }
