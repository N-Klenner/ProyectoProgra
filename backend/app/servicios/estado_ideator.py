"""Puente entre las tablas de ThinkIT y el núcleo de IA (paquete `ideator`).

Cada operación que modifica el proceso sigue estos pasos:

1. Toma el bloqueo del proyecto (`estado_ideator.ocupado_desde`). Si otro integrante tiene una
   operación en curso, responde 409 PROYECTO_OCUPADO. Así dos turnos con la IA nunca se pisan.
2. Carga el estado desde la base en un `Proyecto` del núcleo y cierra la transacción de lectura
   (no se mantiene una transacción abierta mientras la IA responde, que puede tardar minutos).
3. Ejecuta la operación con el `Orquestador` del núcleo.
4. Guarda solo lo que cambió, agrega la auditoría con el autor y libera el bloqueo, en una transacción.

Si algo falla en cualquier paso, no se guarda nada y el bloqueo se libera.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import TypeVar

from ideator.diferencias import resumen_etapa
from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import ORDEN_ETAPAS, Agente, EstadoEtapa
from ideator.esquemas.proyecto import Proyecto as ProyectoIA
from ideator.orquestador import ErrorIdeator, Orquestador
from ideator.proveedores import ErrorProveedor, ProveedorLLM
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errores import ErrorApi
from app.modelos import Proyecto, Usuario, ahora
from app.modelos_ideator import EstadoIdeator, Etapa, EtapaVersion, Mensaje, Pregunta, Supuesto
from app.servicios import auditoria, progreso, proyectos

log = logging.getLogger("ideator")

T = TypeVar("T")

# Código del núcleo → estado HTTP. Lo no listado responde 409.
# T109: antes era 502. Un 502 lo puede reemplazar el túnel o Vercel por su propia página de error, y la
# interfaz lo mostraba como «no se pudo llegar a la API» (parecía un problema del túnel). La API sí respondió:
# fue la IA la que no entregó algo usable. 422 pasa intacto por el túnel y llega con su mensaje.
ESTADO_HTTP = {
    "IA_RESPUESTA_INVALIDA": 422,
    "PREGUNTA_NO_ENCONTRADA": 404,
}


@dataclass
class ContextoIA:
    """Lo que necesita el orquestador del núcleo. Se arma una vez al crear la app."""

    # Un proveedor para los tres agentes o, desde T95, uno por agente ({Agente: ProveedorLLM}).
    obtener_proveedor: Callable[[], ProveedorLLM | Mapping[Agente, ProveedorLLM]]
    max_reintentos: int = 2
    historial_turnos: int = 8
    bloqueo_segundos: int = 1900
    # T115: tope de salida de una respuesta en la conversación (IDEATOR_MAX_TOKENS_TURNO). None = sin tope propio.
    max_tokens_turno: int | None = None


# ---------------------------------------------------------------------------
# Inicialización y carga
# ---------------------------------------------------------------------------


def asegurar(db: Session, proyecto: Proyecto) -> EstadoIdeator:
    """Crea el estado y las siete etapas la primera vez que se abre el proyecto."""
    estado = db.get(EstadoIdeator, proyecto.id)
    if estado is not None:
        return estado
    db.add(EstadoIdeator(proyecto_id=proyecto.id, etapa_actual="producto", version_contenido=0))
    for indice, etapa in enumerate(ORDEN_ETAPAS):
        db.add(
            Etapa(
                proyecto_id=proyecto.id,
                tipo=etapa.value,
                estado=(EstadoEtapa.EN_CURSO if indice == 0 else EstadoEtapa.BLOQUEADA).value,
                artefacto=ARTEFACTOS[etapa]().model_dump(mode="json"),
                version=0,
            )
        )
    try:
        db.commit()
    except IntegrityError:  # otra solicitud lo inicializó al mismo tiempo
        db.rollback()
    return db.get(EstadoIdeator, proyecto.id)


def _filas_etapa(db: Session, proyecto_id: uuid.UUID) -> dict[str, Etapa]:
    return {e.tipo: e for e in db.scalars(select(Etapa).where(Etapa.proyecto_id == proyecto_id))}


def cargar(db: Session, proyecto: Proyecto, estado: EstadoIdeator, max_mensajes: int = 40) -> ProyectoIA:
    """Arma el `Proyecto` del núcleo. Se cargan todas las preguntas y supuestos (sus códigos son
    correlativos) y solo los últimos mensajes de la etapa actual (los que usa la IA como historial)."""
    etapas = _filas_etapa(db, proyecto.id)
    preguntas = db.scalars(
        select(Pregunta).where(Pregunta.proyecto_id == proyecto.id).order_by(Pregunta.creada_en, Pregunta.codigo)
    ).all()
    supuestos = db.scalars(
        select(Supuesto).where(Supuesto.proyecto_id == proyecto.id).order_by(Supuesto.creado_en, Supuesto.codigo)
    ).all()
    mensajes = list(
        db.scalars(
            select(Mensaje)
            .where(Mensaje.proyecto_id == proyecto.id, Mensaje.etapa == estado.etapa_actual)
            .order_by(Mensaje.id.desc())
            .limit(max_mensajes)
        )
    )[::-1]
    return ProyectoIA.model_validate(
        {
            "id": str(proyecto.id),
            "nombre": proyecto.nombre,
            "idea_inicial": proyecto.idea_inicial,
            "creado_en": proyecto.creado_en,
            "etapa_actual": estado.etapa_actual,
            "etapas": {
                tipo: {
                    "estado": fila.estado,
                    "artefacto": fila.artefacto or {},
                    "version": fila.version,
                    "aprobada_en": fila.aprobada_en,
                    "versiones_aprobadas": [],
                }
                for tipo, fila in etapas.items()
            },
            "preguntas": [
                {
                    "id": p.codigo, "etapa": p.etapa, "texto": p.texto, "opciones": p.opciones or [],
                    "bloqueante": p.bloqueante, "campo_afectado": p.campo_afectado, "motivo": p.motivo,
                    "sugerencia": p.sugerencia, "origen": p.origen, "estado": p.estado, "respuesta": p.respuesta, "decision": p.decision, "creada_en": p.creada_en,
                }
                for p in preguntas
            ],
            "supuestos": [
                {
                    "id": s.codigo, "etapa": s.etapa, "texto": s.texto, "creado_en": s.creado_en,
                    "vigente": s.vigente is not False, "reemplazado_por": s.reemplazado_por,
                }
                for s in supuestos
            ],
            "mensajes": [
                {"rol": m.rol, "etapa": m.etapa, "contenido": m.contenido, "agente": m.agente, "nota": m.nota, "creado_en": m.creado_en}
                for m in mensajes
            ],
            "auditoria": [],
            "version_global": estado.version_contenido,
            "preparacion_en_version": estado.preparacion_en_version,
        }
    )


def leer(db: Session, proyecto: Proyecto) -> tuple[ProyectoIA, EstadoIdeator]:
    """Lectura sin bloqueo (para los GET)."""
    estado = asegurar(db, proyecto)
    return cargar(db, proyecto, estado), estado


# ---------------------------------------------------------------------------
# Guardado de los cambios
# ---------------------------------------------------------------------------


def guardar(
    db: Session, proyecto_id: uuid.UUID, estado: EstadoIdeator, antes: ProyectoIA, despues: ProyectoIA,
    actor_id: uuid.UUID,
) -> None:
    momento = ahora()
    filas = _filas_etapa(db, proyecto_id)
    for etapa in ORDEN_ETAPAS:
        previa, nueva, fila = antes.etapas[etapa], despues.etapas[etapa], filas[etapa.value]
        if (previa.estado, previa.artefacto, previa.version, previa.aprobada_en) != (
            nueva.estado, nueva.artefacto, nueva.version, nueva.aprobada_en,
        ):
            fila.estado = nueva.estado.value
            fila.artefacto = nueva.artefacto
            fila.version = nueva.version
            fila.aprobada_en = nueva.aprobada_en
            fila.actualizado_en = momento
            if nueva.estado == EstadoEtapa.APROBADA and previa.estado != EstadoEtapa.APROBADA:
                fila.aprobada_por = actor_id
            elif nueva.estado != EstadoEtapa.APROBADA:
                fila.aprobada_por = None
        for copia in nueva.versiones_aprobadas[len(previa.versiones_aprobadas):]:
            # Reabrir y volver a aprobar sin cambios repite la versión: se actualiza la copia existente.
            existente = db.scalar(
                select(EtapaVersion).where(EtapaVersion.etapa_id == fila.id, EtapaVersion.version == copia.version)
            )
            if existente:
                existente.artefacto, existente.aprobada_por, existente.aprobada_en = copia.artefacto, actor_id, momento
            else:
                db.add(EtapaVersion(
                    etapa_id=fila.id, version=copia.version, artefacto=copia.artefacto,
                    aprobada_por=actor_id, aprobada_en=momento,
                ))

    filas_pregunta = {p.codigo: p for p in db.scalars(select(Pregunta).where(Pregunta.proyecto_id == proyecto_id))}
    previas = {p.id: p for p in antes.preguntas}
    for pregunta in despues.preguntas:
        fila = filas_pregunta.get(pregunta.id)
        if fila is None:
            db.add(Pregunta(
                proyecto_id=proyecto_id, codigo=pregunta.id, etapa=pregunta.etapa.value, texto=pregunta.texto,
                opciones=pregunta.opciones, bloqueante=pregunta.bloqueante, campo_afectado=pregunta.campo_afectado,
                motivo=pregunta.motivo, sugerencia=pregunta.sugerencia, origen=pregunta.origen,
                estado=pregunta.estado.value,
                respuesta=pregunta.respuesta, decision=pregunta.decision, creada_en=pregunta.creada_en,
            ))
            continue
        previa = previas.get(pregunta.id)
        if previa and previa.decision != pregunta.decision:
            fila.decision = pregunta.decision  # T180
        if previa and (previa.estado, previa.respuesta, previa.bloqueante) != (
            pregunta.estado, pregunta.respuesta, pregunta.bloqueante,
        ):
            # Quien responde, descarta o modifica la respuesta (T70) queda como autor de la respuesta.
            if (previa.estado, previa.respuesta) != (pregunta.estado, pregunta.respuesta):
                fila.respondida_por, fila.respondida_en = actor_id, momento
            fila.estado, fila.respuesta, fila.bloqueante = pregunta.estado.value, pregunta.respuesta, pregunta.bloqueante

    for supuesto in despues.supuestos[len(antes.supuestos):]:
        db.add(Supuesto(
            proyecto_id=proyecto_id, codigo=supuesto.id, etapa=supuesto.etapa.value, texto=supuesto.texto,
            vigente=supuesto.vigente, reemplazado_por=supuesto.reemplazado_por,
            creado_por=actor_id, creado_en=supuesto.creado_en,
        ))
    # T180: los supuestos que se retiraron en esta operación (vigente o reemplazo cambiaron).
    previos_s = {s.id: s for s in antes.supuestos}
    retirados = {
        s.id: s for s in despues.supuestos
        if s.id in previos_s and (previos_s[s.id].vigente, previos_s[s.id].reemplazado_por) != (s.vigente, s.reemplazado_por)
    }
    if retirados:
        for fila in db.scalars(select(Supuesto).where(Supuesto.proyecto_id == proyecto_id, Supuesto.codigo.in_(list(retirados)))):
            fila.vigente, fila.reemplazado_por = retirados[fila.codigo].vigente, retirados[fila.codigo].reemplazado_por

    for mensaje in despues.mensajes[len(antes.mensajes):]:
        db.add(Mensaje(
            proyecto_id=proyecto_id, etapa=mensaje.etapa.value, rol=mensaje.rol,
            autor_id=actor_id if mensaje.rol == "usuario" else None, contenido=mensaje.contenido,
            agente=mensaje.agente.value if mensaje.agente else None, nota=mensaje.nota, creado_en=mensaje.creado_en,
        ))

    # T82: qué cambió en cada artefacto. Se adjunta al último "artefacto_actualizado" de esa etapa en
    # esta operación (si un turno cambia la etapa dos veces, se muestra el cambio total una sola vez).
    cambios = {
        etapa: resumen_etapa(etapa, antes.etapas[etapa].artefacto, despues.etapas[etapa].artefacto)
        for etapa in ORDEN_ETAPAS
        if antes.etapas[etapa].artefacto != despues.etapas[etapa].artefacto
    }
    ultimo = {e.etapa: i for i, e in enumerate(despues.auditoria) if e.accion == "artefacto_actualizado" and e.etapa}
    for i, evento in enumerate(despues.auditoria):  # se cargó vacía: todo lo que hay es de esta operación
        detalle: dict = {"detalle": evento.detalle} if evento.detalle else {}
        if evento.etapa in cambios and ultimo.get(evento.etapa) == i and cambios[evento.etapa]["cambios"]:
            detalle.update(cambios[evento.etapa], version=despues.etapas[evento.etapa].version)
        auditoria.registrar(
            db, proyecto_id, actor_id, evento.accion, "etapa" if evento.etapa else "proyecto",
            evento.etapa.value if evento.etapa else None, detalle,
        )
    for etapa, resumen in cambios.items():
        if etapa not in ultimo and resumen["cambios"]:  # un cambio sin evento propio igual queda registrado
            auditoria.registrar(
                db, proyecto_id, actor_id, "artefacto_actualizado", "etapa", etapa.value,
                {**resumen, "version": despues.etapas[etapa].version},
            )

    proyectos.tocar(db, proyecto_id, momento)  # T62: la lista de proyectos refleja el trabajo reciente

    estado.etapa_actual = despues.etapa_actual.value
    estado.version_contenido = despues.version_global
    estado.preparacion_en_version = despues.preparacion_en_version
    estado.actualizado_en = momento


# ---------------------------------------------------------------------------
# Bloqueo y ejecución
# ---------------------------------------------------------------------------


def tomar_bloqueo(db: Session, proyecto_id: uuid.UUID, usuario_id: uuid.UUID, segundos: int) -> None:
    """Un bloqueo más viejo que `segundos` se considera abandonado (por ejemplo, si el servidor se reinició)."""
    momento = ahora()
    resultado = db.execute(
        update(EstadoIdeator)
        .where(
            EstadoIdeator.proyecto_id == proyecto_id,
            or_(EstadoIdeator.ocupado_desde.is_(None), EstadoIdeator.ocupado_desde < momento - timedelta(seconds=segundos)),
        )
        .values(ocupado_desde=momento, ocupado_por=usuario_id)
        .execution_options(synchronize_session=False)
    )
    if resultado.rowcount == 0:
        db.rollback()
        estado = db.get(EstadoIdeator, proyecto_id)
        db.refresh(estado)
        quien = db.get(Usuario, estado.ocupado_por) if estado.ocupado_por else None
        nombre = quien.nombre if quien else "Otro integrante"
        raise ErrorApi(
            409, "PROYECTO_OCUPADO",
            f"{nombre} está trabajando con ThinkIT en este proyecto. Intenta de nuevo en unos segundos.",
            {"ocupado_por": nombre, "desde": estado.ocupado_desde.isoformat() if estado.ocupado_desde else None},
        )
    db.commit()


def liberar_bloqueos_huerfanos(db: Session) -> int:
    """Libera todos los bloqueos. Se llama al arrancar la API (T55).

    La API corre en un solo proceso: si al arrancar hay proyectos marcados como ocupados, es porque el
    proceso anterior murió a mitad de un turno (por ejemplo, `docker compose up --build` mientras la IA
    respondía) y nadie los va a liberar. Sin esto quedaban bloqueados hasta `bloqueo_segundos` (~32 min).
    Devuelve cuántos proyectos se liberaron.
    """
    resultado = db.execute(
        update(EstadoIdeator)
        .where(EstadoIdeator.ocupado_desde.is_not(None))
        .values(ocupado_desde=None, ocupado_por=None)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return resultado.rowcount or 0


def liberar_bloqueo(db: Session, proyecto_id: uuid.UUID, usuario_id: uuid.UUID) -> None:
    db.execute(
        update(EstadoIdeator)
        .where(EstadoIdeator.proyecto_id == proyecto_id, EstadoIdeator.ocupado_por == usuario_id)
        .values(ocupado_desde=None, ocupado_por=None)
        .execution_options(synchronize_session=False)
    )
    db.commit()


def traducir(error: ErrorIdeator | ErrorProveedor) -> ErrorApi:
    if isinstance(error, ErrorProveedor):
        return ErrorApi(503, "IA_NO_DISPONIBLE", f"No se pudo usar la IA: {error}")
    if error.codigo == "IA_RESPUESTA_INVALIDA":
        # T109: un mensaje para el equipo; el detalle técnico (qué falló en cada intento) queda en `detalles`.
        return ErrorApi(
            422, error.codigo,
            "La IA respondió con un formato que ThinkIT no pudo usar, ni siquiera después de reintentar. No se "
            "guardó nada y lo que escribiste volvió al cuadro: envíalo de nuevo. Si se repite, escríbelo con otras palabras.",
            [str(error), *(error.detalles or [])],
        )
    return ErrorApi(ESTADO_HTTP.get(error.codigo, 409), error.codigo, str(error), error.detalles)


def _registrar_llamadas(orquestador: Orquestador | None, etapa: str, segundos: float | None, exito: bool) -> None:
    """T115: una línea en el registro de la API por pedido a la IA, con lo medido en cada llamada. Así se ve
    en `docker compose logs api` cuántas llamadas hubo, cuánto tardó cada una y si el modelo razonó antes de
    responder (lo que más alarga un turno con LM Studio)."""
    if orquestador is None or not orquestador.llamadas:
        return
    partes = []
    for llamada in orquestador.llamadas:
        detalle = f"{llamada.get('esquema', '?')} intento {llamada.get('intento', '?')}: {llamada.get('segundos')} s"
        if llamada.get("tokens_entrada") is not None:
            detalle += f", entrada {llamada['tokens_entrada']} tokens"
        detalle += f", salida {llamada.get('tokens_salida') if llamada.get('tokens_salida') is not None else '≈' + str(llamada.get('caracteres_salida', 0) // 3)} tokens"
        if llamada.get("tokens_razonamiento") or llamada.get("caracteres_razonamiento"):
            detalle += f", RAZONÓ ({llamada.get('tokens_razonamiento') or str(llamada.get('caracteres_razonamiento')) + ' caracteres'})"
        if llamada.get("fin") == "length":
            detalle += f", SE CORTÓ en el tope de {llamada.get('tope')}"
        if llamada.get("errores"):
            detalle += f", reintento por: {'; '.join(llamada['errores'])[:200]}"
        partes.append(detalle)
    log.info(
        "IA %s en %s: %s llamada(s), %s s en total. %s",
        "terminó" if exito else "falló", etapa, len(orquestador.llamadas),
        round(segundos) if segundos is not None else "?", " | ".join(partes),
    )


def ejecutar(
    db: Session, proyecto: Proyecto, usuario: Usuario, contexto: ContextoIA,
    operacion: Callable[[Orquestador], T],
    accion: str | None = None, mensaje: str | None = None,
) -> T:
    """`accion` y `mensaje` (T124): qué pidió el usuario y lo que escribió. El resumen los devuelve en
    `ocupado` mientras dura el pedido, para que la interfaz los muestre aunque se cambie de página."""
    estado = asegurar(db, proyecto)
    tomar_bloqueo(db, proyecto.id, usuario.id, contexto.bloqueo_segundos)
    orquestador: Orquestador | None = None
    etapa = estado.etapa_actual
    exito = False
    try:
        db.refresh(estado)
        ia = cargar(db, proyecto, estado)
        antes = ia.model_copy(deep=True)
        db.commit()  # cierra la transacción de lectura antes de llamar a la IA
        orquestador = Orquestador(
            ia, contexto.obtener_proveedor(),  # T95: un proveedor por agente (ver main.crear_contexto_ia)
            max_reintentos=contexto.max_reintentos, historial_turnos=contexto.historial_turnos,
            max_tokens_turno=contexto.max_tokens_turno,
        )
        # T115: en qué intento va y cuánto suele tardar (lo lee el resumen mientras el proyecto está ocupado).
        progreso.empezar(proyecto.id, ia.etapa_actual.value, accion, mensaje)
        orquestador.al_intentar = lambda numero, total, esquema: progreso.intento(proyecto.id, numero, total, esquema)
        resultado = operacion(orquestador)
        db.refresh(estado)
        guardar(db, proyecto.id, estado, antes, ia, usuario.id)
        estado.ocupado_desde = None
        estado.ocupado_por = None
        db.commit()
        exito = True
        return resultado
    except (ErrorIdeator, ErrorProveedor) as error:
        db.rollback()
        liberar_bloqueo(db, proyecto.id, usuario.id)
        raise traducir(error) from error
    except BaseException:
        db.rollback()
        liberar_bloqueo(db, proyecto.id, usuario.id)
        raise
    finally:
        segundos = progreso.terminar(proyecto.id, exito)
        _registrar_llamadas(orquestador, etapa, segundos, exito)
