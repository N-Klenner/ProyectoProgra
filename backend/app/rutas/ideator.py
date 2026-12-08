"""Proceso de definición: etapas, conversación con la IA, preguntas, aprobación y auditoría final.

Lectura (GET): cualquier miembro (viewer). Cambios: editor u owner. Dar por cumplido a mano un
pendiente de "Para aprobar": solo owner. Aprobar (T92): el editor solo cuando la etapa está lista (sin
bloqueantes ni pendientes sin marcar); forzarla con pendientes, quitar «bloqueante» o descartar una
bloqueante abierta: solo owner (403 APROBAR_SOLO_OWNER). Ver servicios/aprobacion.py.
Las operaciones que cambian el proceso toman el bloqueo del proyecto (409 PROYECTO_OCUPADO si otro
integrante tiene una en curso) y solo actúan sobre la etapa actual (409 ETAPA_NO_ACTUAL).

Una sola pregunta a la vez (T74): las abiertas forman una fila y solo se muestra (y se responde) la
primera, `pregunta_en_pantalla` del resumen; responder otra da 409 PREGUNTA_EN_ESPERA.

Preguntas (T70): la interfaz muestra cada pregunta como tarjeta en el chat y la responde desde el
cuadro de mensajes (POST /preguntas/{codigo}/responder). Una respuesta se puede modificar después
(PUT /preguntas/{codigo}/respuesta): la IA recibe la corrección en un turno para actualizar lo que
dependía de ella, y queda en la auditoría como `respuesta_modificada`.
"""

from __future__ import annotations

import re

from collections.abc import Callable

from fastapi import APIRouter, Depends, Header, Query, Request
from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import NOMBRES_ETAPA
from ideator.esquemas.comunes import EstadoPregunta, Pregunta as PreguntaIA
from ideator.esquemas.comunes import Etapa as EtapaIA
from ideator.orquestador import Orquestador
from ideator.orquestador.aplicar import explicar_error_validacion
from ideator.orquestador.compuertas import problemas_para_aprobar
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import obtener_sesion
from app.errores import ErrorApi
from app.marca import MARCA
from app.esquemas.ideator import (
    ArtefactoCambio,
    EtapaDetalle,
    MensajeEntrada,
    MensajeSalida,
    PreguntaCambio,
    PreguntaSalida,
    PreparacionEntrada,
    PreparacionSalida,
    ReaperturaSalida,
    Recomendacion,
    RequisitoCambio,
    RespuestaCambio,
    RespuestaEntrada,
    ResumenIdeator,
    SupuestoCambio,
    SupuestoSalida,
    TurnoSalida,
    CambioTurno,
)
from app.modelos import Usuario
from app.modelos_ideator import Mensaje
from app.permisos import Acceso, Rol, requerir_rol
from app.servicios import aprobacion, estado_ideator, progreso, requisitos, vistas_ideator
from app.servicios.estado_ideator import ContextoIA

router = APIRouter(prefix="/proyectos/{proyecto_id}", tags=["proceso de definición"])


def contexto_ia(request: Request) -> ContextoIA:
    return request.app.state.contexto_ia


def _exigir_actual(orq: Orquestador, etapa: EtapaIA) -> None:
    actual = orq.proyecto.etapa_actual
    if actual != etapa:
        raise ErrorApi(
            409, "ETAPA_NO_ACTUAL",
            f"Esta acción solo se puede hacer en la etapa actual ({NOMBRES_ETAPA[actual]}).",
            {"etapa_actual": actual.value},
        )


def _pregunta_de_la_etapa(orq: Orquestador, codigo: str) -> PreguntaIA:
    """La pregunta, si se puede responder (o modificar) ahora: es de la etapa actual, o se está en la Revisión."""
    pregunta = orq.proyecto.pregunta(codigo)
    if pregunta is None:
        raise ErrorApi(404, "PREGUNTA_NO_ENCONTRADA", f"No existe la pregunta {codigo}.")
    actual = orq.proyecto.etapa_actual
    if pregunta.etapa != actual and actual != EtapaIA.REVISION:
        raise ErrorApi(
            409, "PREGUNTA_DE_OTRA_ETAPA",
            f"{pregunta.id} es de la etapa {NOMBRES_ETAPA[pregunta.etapa]}. Reabre esa etapa o descarta la pregunta.",
        )
    return pregunta


# Respuestas guardadas antes de T63 repetían la pregunta: «Respuesta a P-001 («¿…?»): Sí».
_PREFIJO_ANTIGUO = re.compile(r"^Respuesta a P-\d+ \(«[\s\S]*?»\): ")


def mensaje_de_correccion(pregunta: PreguntaIA, anterior: str, nueva: str) -> str:
    """Mensaje que recibe la IA al modificar una respuesta (T70).

    Empieza igual que el de `Orquestador.responder` («Respuesta a P-001 («…»): …»), que el núcleo
    reconoce para no tomar el texto de la pregunta como palabras del usuario. La nota final le dice a
    la IA qué respuesta reemplaza; el núcleo la quita al buscar las palabras del usuario (T65), para
    que la IA no vuelva a registrar justo lo que se corrige.
    """
    anterior = _PREFIJO_ANTIGUO.sub("", anterior).strip()
    return (
        f"Respuesta a {pregunta.id} («{pregunta.texto}»): {nueva}\n\n"
        f"(Corrijo mi respuesta anterior, que era «{anterior}». Actualiza lo que dependía de ella.)"
    )


def _resumen(db: Session, acceso: Acceso, contexto: ContextoIA) -> ResumenIdeator:
    ia, estado = estado_ideator.leer(db, acceso.proyecto)
    return vistas_ideator.resumen(db, ia, estado, contexto.bloqueo_segundos)


def _turno(db: Session, acceso: Acceso, contexto: ContextoIA, resultado) -> TurnoSalida:
    return TurnoSalida(
        mensaje=resultado.mensaje,
        campos_cambiados=resultado.campos_cambiados,
        cambios=[CambioTurno(**c) for c in getattr(resultado, "cambios", [])],
        cambios_omitidos=getattr(resultado, "cambios_omitidos", 0),
        campos_descartados=resultado.campos_descartados,
        preguntas_nuevas=[vistas_ideator.pregunta_desde_ia(p) for p in resultado.preguntas_nuevas],
        preguntas_resueltas=[p.id for p in resultado.preguntas_resueltas],
        preguntas_retiradas=[p.id for p in resultado.preguntas_retiradas],
        supuestos_nuevos=[vistas_ideator.supuesto_desde_ia(s) for s in resultado.supuestos_nuevos],
        contradicciones=[vistas_ideator.pregunta_desde_ia(p) for p in resultado.contradicciones],
        reintentos=resultado.reintentos,
        agente=resultado.agente.value,
        entendido=resultado.entendido,
        resumen=_resumen(db, acceso, contexto),
    )


# --- T137: pedidos con número propio (error 6, corte de Vercel a los 120 s) ----------------------

PEDIDO = Header(
    None, alias="X-Pedido-Id", max_length=64, pattern=r"^[A-Za-z0-9-]{8,64}$",
    description="T137: número del pedido que genera la interfaz. Si la conexión se corta, se consulta con "
    "GET /pedidos/{pedido_id}; si el mismo pedido llega otra vez, no se repite.",
)


def _con_pedido(acceso: Acceso, pedido_id: str | None, hacer: Callable[[], TurnoSalida]) -> TurnoSalida:
    if not pedido_id:
        return hacer()
    proyecto_id = acceso.proyecto.id
    if not progreso.pedido_empezado(proyecto_id, pedido_id):
        previo = progreso.pedido(proyecto_id, pedido_id) or {}
        if previo.get("estado") == "listo":
            return TurnoSalida.model_validate(previo["resultado"])
        if previo.get("estado") == "error":
            e = previo["error"]
            raise ErrorApi(e["estado"], e["codigo"], e["mensaje"], e.get("detalles"))
        raise ErrorApi(409, "PEDIDO_EN_CURSO", "ThinkIT todavía está trabajando en este mismo pedido.")
    try:
        salida = hacer()
    except ErrorApi as error:
        progreso.pedido_terminado(proyecto_id, pedido_id, error={
            "estado": error.estado, "codigo": error.codigo, "mensaje": error.mensaje, "detalles": error.detalles,
        })
        raise
    except Exception:
        progreso.pedido_terminado(proyecto_id, pedido_id, error={
            "estado": 500, "codigo": "ERROR_INTERNO", "mensaje": "Error interno del servidor.", "detalles": None,
        })
        raise
    progreso.pedido_terminado(proyecto_id, pedido_id, resultado=salida.model_dump(mode="json"))
    return salida


@router.get("/pedidos/{pedido_id}", summary="T137: en qué quedó un pedido a ThinkIT cuya respuesta se cortó")
def ver_pedido(pedido_id: str, acceso: Acceso = Depends(requerir_rol(Rol.VIEWER))):
    """`estado`: «en_curso», «listo» (con `resultado`, el mismo turno que habría devuelto el POST), «error» (con
    `error`) o «desconocido» (la API no lo recibió o se reinició: se puede volver a enviar)."""
    dato = progreso.pedido(acceso.proyecto.id, pedido_id)
    if not dato:
        return {"estado": "desconocido"}
    return {k: v for k, v in dato.items() if k in ("estado", "resultado", "error") and v is not None}


# --- Lectura ---------------------------------------------------------------------------------


@router.get("/ideator", response_model=ResumenIdeator, summary="Estado del proceso: etapas, bloqueantes y si se puede generar")
def resumen(
    acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
):
    return _resumen(db, acceso, contexto)


@router.get("/etapas/{tipo}", response_model=EtapaDetalle, summary="Artefacto, preguntas, consistencia y faltantes de una etapa")
def ver_etapa(tipo: str, acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)), db: Session = Depends(obtener_sesion)):
    etapa = vistas_ideator.etapa_desde_ruta(tipo)
    ia, _ = estado_ideator.leer(db, acceso.proyecto)
    return vistas_ideator.detalle(db, ia, acceso.proyecto.id, etapa)


@router.get("/etapas/{tipo}/esquema", summary="T137: la forma del contenido de una etapa, para editarlo con un formulario")
def esquema_etapa(tipo: str, acceso: Acceso = Depends(requerir_rol(Rol.VIEWER))):
    """El esquema JSON del artefacto de la etapa (campos, listas, valores permitidos). El editor a mano lo usa para
    mostrar un formulario en vez del JSON crudo (error 15 de la corrida de la lavandería)."""
    return ARTEFACTOS[vistas_ideator.etapa_desde_ruta(tipo)].model_json_schema()


@router.get("/etapas/{tipo}/mensajes", response_model=list[MensajeSalida], summary="Conversación de la etapa (más antiguos primero)")
def mensajes(
    tipo: str,
    limite: int = Query(100, ge=1, le=200),
    antes_de: int | None = Query(None, description="Para paginar hacia atrás: id del mensaje más antiguo recibido"),
    acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)),
    db: Session = Depends(obtener_sesion),
):
    etapa = vistas_ideator.etapa_desde_ruta(tipo)
    consulta = (
        select(Mensaje, Usuario.nombre)
        .outerjoin(Usuario, Usuario.id == Mensaje.autor_id)
        .where(Mensaje.proyecto_id == acceso.proyecto.id, Mensaje.etapa == etapa.value)
        .order_by(Mensaje.id.desc())
        .limit(limite)
    )
    if antes_de is not None:
        consulta = consulta.where(Mensaje.id < antes_de)
    filas = db.execute(consulta).all()[::-1]
    return [
        MensajeSalida(
            id=m.id, etapa=m.etapa, rol=m.rol, autor_id=m.autor_id,
            autor_nombre=nombre if m.rol == "usuario" else MARCA, contenido=m.contenido,
            # T96: los mensajes anteriores a la migración 0007 no tienen agente: eran del Entrevistador.
            agente=None if m.rol == "usuario" else (m.agente or "entrevistador"), nota=m.nota, creado_en=m.creado_en,
        )
        for m, nombre in filas
    ]


@router.get("/preguntas", response_model=list[PreguntaSalida], summary="Preguntas del proyecto")
def preguntas(
    estado: str | None = Query(None, pattern="^(abierta|respondida|descartada)$"),
    etapa: str | None = None,
    acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)),
    db: Session = Depends(obtener_sesion),
):
    tipo = vistas_ideator.etapa_desde_ruta(etapa).value if etapa else None
    estado_ideator.asegurar(db, acceso.proyecto)
    return vistas_ideator.listar_preguntas(db, acceso.proyecto.id, estado, tipo)


# --- Conversación con la IA ------------------------------------------------------------------


@router.post("/etapas/{tipo}/mensajes", response_model=TurnoSalida, summary="Enviar un mensaje a ThinkIT en la etapa actual")
def enviar_mensaje(
    tipo: str,
    datos: MensajeEntrada,
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
    pedido_id: str | None = PEDIDO,
):
    etapa = vistas_ideator.etapa_desde_ruta(tipo)

    def operacion(orq: Orquestador):
        _exigir_actual(orq, etapa)
        return orq.turno(datos.contenido)

    return _con_pedido(acceso, pedido_id, lambda: _turno(db, acceso, contexto, estado_ideator.ejecutar(
        db, acceso.proyecto, acceso.usuario, contexto, operacion, accion="mensaje", mensaje=datos.contenido[:10000],
    )))


@router.post(
    "/ideator/iniciar",
    response_model=TurnoSalida,
    summary="Primer turno automático: la IA lee la idea inicial y hace la pregunta más importante",
)
def iniciar(
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
    pedido_id: str | None = PEDIDO,
):
    """Solo en un proyecto recién creado (`necesita_inicio` en el resumen); si ya hay conversación,
    409 YA_INICIADO. Toma el bloqueo del proyecto como cualquier turno (409 PROYECTO_OCUPADO) y, si
    la IA falla, no se guarda nada y se puede reintentar."""
    return _con_pedido(acceso, pedido_id, lambda: _turno(db, acceso, contexto, estado_ideator.ejecutar(
        db, acceso.proyecto, acceso.usuario, contexto, lambda orq: orq.iniciar(),
        accion="iniciar", mensaje=f"Idea inicial: {(acceso.proyecto.idea_inicial or '').strip()}"[:10000],
    )))


@router.post("/etapas/{tipo}/proponer", response_model=TurnoSalida, summary="La IA propone el artefacto completo de la etapa")
def proponer(
    tipo: str,
    automatica: bool = Query(
        False,
        description="T108: true cuando la interfaz la pide sola al entrar a la etapa (`necesita_propuesta`); "
        "si la etapa ya se empezó a trabajar, 409 YA_INICIADO.",
    ),
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
    pedido_id: str | None = PEDIDO,
):
    etapa = vistas_ideator.etapa_desde_ruta(tipo)

    def operacion(orq: Orquestador):
        _exigir_actual(orq, etapa)
        return orq.proponer(automatica=automatica)

    return _con_pedido(acceso, pedido_id, lambda: _turno(db, acceso, contexto, estado_ideator.ejecutar(
        db, acceso.proyecto, acceso.usuario, contexto, operacion,
        accion="propuesta_automatica" if automatica else "proponer",
    )))


@router.post("/preguntas/{codigo}/responder", response_model=TurnoSalida, summary="Responder una pregunta (la IA registra la decisión)")
def responder(
    codigo: str,
    datos: RespuestaEntrada,
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
    pedido_id: str | None = PEDIDO,
):
    def operacion(orq: Orquestador):
        pregunta = _pregunta_de_la_etapa(orq, codigo)
        # Una sola pregunta a la vez (T74): solo se responde la que está en pantalla. Las demás esperan su
        # turno (y la IA puede retirarlas si dejan de tener sentido).
        vista = orq.en_pantalla()
        if pregunta.estado == EstadoPregunta.ABIERTA and vista is not None and vista.id != pregunta.id:
            raise ErrorApi(
                409, "PREGUNTA_EN_ESPERA",
                f"{pregunta.id} todavía no se muestra: primero responde {vista.id}.",
                {"pregunta_en_pantalla": vista.id},
            )
        # T124: lo que se verá en el chat mientras la IA responde (el mismo texto que guarda el núcleo).
        progreso.anotar(acceso.proyecto.id, f"Respuesta a {pregunta.id} («{pregunta.texto}»): {datos.respuesta}")
        resultado = orq.responder(pregunta.id, datos.respuesta)
        # La respuesta queda ligada a su pregunta y en la auditoría, con quién respondió (T70). Si no se
        # entendió (T105), la pregunta sigue abierta y no se registra como respondida.
        if resultado.entendido:
            orq.proyecto.registrar("pregunta_respondida", f"{pregunta.id}: {pregunta.respuesta}", pregunta.etapa)
        return resultado

    return _con_pedido(acceso, pedido_id, lambda: _turno(db, acceso, contexto, estado_ideator.ejecutar(
        db, acceso.proyecto, acceso.usuario, contexto, operacion, accion="responder",
    )))


@router.put(
    "/preguntas/{codigo}/respuesta",
    response_model=TurnoSalida,
    summary="Modificar la respuesta de una pregunta ya respondida (la IA actualiza lo que dependía de ella)",
)
def modificar_respuesta(
    codigo: str,
    datos: RespuestaCambio,
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
    pedido_id: str | None = PEDIDO,
):
    """Errores: 404 PREGUNTA_NO_ENCONTRADA; 409 PREGUNTA_NO_RESPONDIDA (está abierta o descartada);
    409 PREGUNTA_DE_OTRA_ETAPA (la etapa ya no es la actual: hay que reabrirla, o mandar `reabrir`, T138);
    409 ETAPA_NO_REABRIBLE (con `reabrir`, si una etapa anterior a la de la pregunta no está aprobada);
    422 RESPUESTA_NO_ENTENDIDA (con `reabrir`, si la IA no entendió: no se reabre ni se cambia nada); 409
    VERSION_DESACTUALIZADA si `respuesta_anterior` ya no es la respuesta guardada (otro integrante la
    cambió); 422 RESPUESTA_SIN_CAMBIOS; y los de cualquier turno (PROYECTO_OCUPADO, IA_NO_DISPONIBLE...).
    Si la IA falla no se guarda nada: la respuesta anterior sigue vigente."""

    def operacion(orq: Orquestador):
        reabierta = False
        candidata = orq.proyecto.pregunta(codigo)
        if datos.reabrir and candidata is not None and candidata.etapa != orq.proyecto.etapa_actual:
            # T138: modificar una respuesta de una etapa ya trabajada la reabre en el mismo pedido. Si la IA
            # falla o no entiende la respuesta nueva, no se guarda nada (tampoco la reapertura).
            if candidata.estado == EstadoPregunta.RESPONDIDA:
                orq.reabrir(candidata.etapa)  # valida que se pueda (ETAPA_NO_REABRIBLE si no)
                reabierta = True
        pregunta = _pregunta_de_la_etapa(orq, codigo)
        if pregunta.estado != EstadoPregunta.RESPONDIDA:
            raise ErrorApi(
                409, "PREGUNTA_NO_RESPONDIDA",
                f"{pregunta.id} está abierta: respóndela desde el chat."
                if pregunta.estado == EstadoPregunta.ABIERTA
                else f"{pregunta.id} está descartada y no tiene una respuesta que modificar.",
            )
        anterior = pregunta.respuesta or ""
        if datos.respuesta_anterior != anterior:
            raise ErrorApi(
                409, "VERSION_DESACTUALIZADA",
                "Otro integrante modificó esta respuesta mientras la editabas. Revisa la respuesta actual y vuelve a intentarlo.",
                {"respuesta_actual": anterior},
            )
        if datos.respuesta == _PREFIJO_ANTIGUO.sub("", anterior).strip():
            raise ErrorApi(422, "RESPUESTA_SIN_CAMBIOS", "La respuesta nueva es igual a la actual.")
        correccion = mensaje_de_correccion(pregunta, anterior, datos.respuesta)
        progreso.anotar(acceso.proyecto.id, correccion)  # T124
        resultado = orq.turno(
            correccion,
            texto_propio=datos.respuesta, opciones=pregunta.opciones,
        )
        if not resultado.entendido:
            if reabierta:
                # T138: sin la respuesta nueva no hay nada que justifique reabrir la etapa: no se guarda nada.
                raise ErrorApi(
                    422, "RESPUESTA_NO_ENTENDIDA",
                    "ThinkIT no entendió la respuesta nueva. No se cambió nada: la etapa sigue como estaba.",
                )
            return resultado  # T105: no se entendió; la respuesta anterior sigue vigente.
        pregunta.respuesta = datos.respuesta[:1000]
        orq.proyecto.registrar(
            "respuesta_modificada", f"{pregunta.id}: «{anterior[:300]}» → «{pregunta.respuesta[:300]}»", pregunta.etapa,
        )
        return resultado

    return _con_pedido(acceso, pedido_id, lambda: _turno(db, acceso, contexto, estado_ideator.ejecutar(
        db, acceso.proyecto, acceso.usuario, contexto, operacion, accion="modificar",
    )))


# --- Cambios sin IA --------------------------------------------------------------------------


@router.put("/etapas/{tipo}/artefacto", response_model=EtapaDetalle, summary="Edición manual del artefacto (con versión)")
def editar_artefacto(
    tipo: str,
    datos: ArtefactoCambio,
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
):
    etapa = vistas_ideator.etapa_desde_ruta(tipo)

    def operacion(orq: Orquestador):
        _exigir_actual(orq, etapa)
        actual = orq.proyecto.etapas[etapa]
        if actual.version != datos.version:
            raise ErrorApi(
                409, "VERSION_DESACTUALIZADA",
                "Otro integrante o la IA cambiaron esta etapa. Recarga para ver la versión actual.",
                {"version_actual": actual.version},
            )
        try:
            artefacto = ARTEFACTOS[etapa].model_validate(datos.artefacto).model_dump(mode="json")
        except ValidationError as error:
            raise ErrorApi(
                422, "ARTEFACTO_INVALIDO", "No se pudo guardar: revisa estos datos.",
                explicar_error_validacion(error, datos.artefacto, maximo=30),  # T137 (error 15)
            ) from None
        if artefacto != actual.artefacto:
            orq.proyecto.guardar_artefacto(etapa, artefacto, "Edición manual")
            orq.cerrar_auditoria_cumplida()  # T57: si completó un dato que pedía la auditoría

    estado_ideator.ejecutar(db, acceso.proyecto, acceso.usuario, contexto, operacion)
    ia, _ = estado_ideator.leer(db, acceso.proyecto)
    return vistas_ideator.detalle(db, ia, acceso.proyecto.id, etapa)


@router.patch("/preguntas/{codigo}", response_model=PreguntaSalida, summary="Descartar una pregunta o cambiar si es bloqueante")
def cambiar_pregunta(
    codigo: str,
    datos: PreguntaCambio,
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
):
    def operacion(orq: Orquestador):
        if orq.proyecto.pregunta(codigo) is None:
            raise ErrorApi(404, "PREGUNTA_NO_ENCONTRADA", f"No existe la pregunta {codigo}.")
        # T92: quitarle lo de bloqueante o descartarla abierta es forzar el avance: solo el owner.
        aprobacion.exigir_que_pueda_cambiar_pregunta(acceso.rol, orq.proyecto, codigo, datos.bloqueante, datos.estado)
        if datos.bloqueante is not None:
            orq.marcar_bloqueante(codigo, datos.bloqueante)
        if datos.estado == "descartada":
            orq.descartar(codigo)
        return orq.proyecto.pregunta(codigo).id

    codigo_real = estado_ideator.ejecutar(db, acceso.proyecto, acceso.usuario, contexto, operacion)
    return next(p for p in vistas_ideator.listar_preguntas(db, acceso.proyecto.id) if p.codigo == codigo_real)


@router.patch(
    "/supuestos/{codigo}", response_model=SupuestoSalida,
    summary="Descartar un supuesto que ya no vale (T180): deja de ir a la IA y a los documentos",
)
def descartar_supuesto(
    codigo: str,
    datos: SupuestoCambio,
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
):
    def operacion(orq: Orquestador):
        supuesto = orq.proyecto.supuesto(codigo)
        if supuesto is None:
            raise ErrorApi(404, "SUPUESTO_NO_ENCONTRADO", f"No existe el supuesto {codigo}.")
        orq.proyecto.retirar_supuesto(supuesto.id, motivo=f"lo descartó {acceso.usuario.nombre}")
        return vistas_ideator.supuesto_desde_ia(supuesto)

    return estado_ideator.ejecutar(db, acceso.proyecto, acceso.usuario, contexto, operacion)


@router.post("/etapas/{tipo}/aprobar", response_model=ResumenIdeator, summary="Aprobar la etapa actual (409 con lo que falta; con pendientes, solo el owner: 403 APROBAR_SOLO_OWNER)")
def aprobar(
    tipo: str,
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
):
    etapa = vistas_ideator.etapa_desde_ruta(tipo)
    marcados = requisitos.marcados_por_etapa(db, acceso.proyecto.id).get(etapa.value, set())

    def operacion(orq: Orquestador):
        _exigir_actual(orq, etapa)
        # Primero lo que impide a todos (bloqueantes, etapas anteriores); después, T92: con pendientes
        # sin marcar solo aprueba el owner, y queda registrado como aprobación forzada.
        problemas = [] if etapa == EtapaIA.REVISION else problemas_para_aprobar(orq.proyecto, etapa)
        if problemas:
            raise ErrorApi(409, "ETAPA_NO_APROBABLE", "La etapa todavía no se puede aprobar.", problemas)
        faltan = [] if etapa == EtapaIA.REVISION else aprobacion.pendientes_sin_marcar(orq.proyecto, etapa, marcados)
        forzada = aprobacion.exigir_que_pueda_aprobar(acceso.rol, faltan)
        problemas = orq.aprobar()
        if problemas:
            raise ErrorApi(409, "ETAPA_NO_APROBABLE", "La etapa todavía no se puede aprobar.", problemas)
        if forzada:
            orq.proyecto.registrar("etapa_aprobada_forzada", "; ".join(faltan), etapa)

    estado_ideator.ejecutar(db, acceso.proyecto, acceso.usuario, contexto, operacion)
    return _resumen(db, acceso, contexto)


@router.put(
    "/etapas/{tipo}/requisitos",
    response_model=EtapaDetalle,
    summary="Dar por cumplido (o no) un pendiente de la etapa, a mano (solo owner, con versión)",
)
def marcar_requisito(
    tipo: str,
    datos: RequisitoCambio,
    acceso: Acceso = Depends(requerir_rol(Rol.OWNER)),
    db: Session = Depends(obtener_sesion),
):
    etapa = vistas_ideator.etapa_desde_ruta(tipo)
    ia, _ = estado_ideator.leer(db, acceso.proyecto)
    requisitos.cambiar(db, acceso, ia, etapa, datos.texto, datos.cumplido, datos.version)
    return vistas_ideator.detalle(db, ia, acceso.proyecto.id, etapa)


@router.post("/etapas/{tipo}/reabrir", response_model=ReaperturaSalida, summary="Reabrir una etapa; las siguientes quedan desactualizadas")
def reabrir(
    tipo: str,
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
):
    etapa = vistas_ideator.etapa_desde_ruta(tipo)
    afectadas = estado_ideator.ejecutar(db, acceso.proyecto, acceso.usuario, contexto, lambda orq: orq.reabrir(etapa))
    return ReaperturaSalida(desactualizadas=[e.value for e in afectadas], resumen=_resumen(db, acceso, contexto))


@router.post("/preparacion", response_model=PreparacionSalida, summary="Auditoría final antes de generar los documentos")
def preparar(
    datos: PreparacionEntrada | None = None,
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
):
    # T116: la interfaz la pide sola al entrar a la Revisión (automatica=true); el botón «Revisar de nuevo» no.
    automatica = bool(datos and datos.automatica)
    resultado = estado_ideator.ejecutar(
        db, acceso.proyecto, acceso.usuario, contexto, lambda orq: orq.preparar(automatica),
        accion="auditoria_automatica" if automatica else "auditoria",
    )
    return PreparacionSalida(
        mensaje=resultado.mensaje,
        preguntas_nuevas=[vistas_ideator.pregunta_desde_ia(p) for p in resultado.preguntas_nuevas],
        recomendaciones=[Recomendacion(etapa=v.etapa.value, descripcion=v.descripcion) for v in resultado.recomendaciones],
        resumen=_resumen(db, acceso, contexto),
    )
