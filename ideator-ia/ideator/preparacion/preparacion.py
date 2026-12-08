"""Detección de vacíos antes de generar los documentos finales."""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ideator.esquemas.comunes import NOMBRES_ETAPA, ORDEN_ETAPAS, EstadoEtapa, EstadoPregunta, Etapa, Mensaje, Pregunta
from ideator.esquemas.proyecto import Proyecto, Supuesto
from ideator.esquemas.respuestas import RespuestaPreparacion
from ideator.orquestador.agentes import AGENTE_AUDITORIA
from ideator.orquestador.cola import fila
from ideator.orquestador.compuertas import CAMPOS_DOCUMENTOS, es_obligatorio, no_se_aceptan_a_mano, pendientes, valor_campo
from ideator.orquestador.lenguaje import (
    MAX_PREGUNTAS_AUDITORIA,
    MAX_PREGUNTAS_AUDITORIA_TOTAL,
    es_tecnica,
    supuesto_de_pregunta,
    supuesto_de_vacio,
)
from ideator.prompts.constructor import construir_mensajes_preparacion, construir_sistema_preparacion

if TYPE_CHECKING:
    from ideator.orquestador.orquestador import Orquestador

# Campos que las plantillas necesitan sí o sí. Desde T56 se definen en `compuertas.CAMPOS_DOCUMENTOS`
# (con un texto legible) y son parte de los pendientes de cada etapa.
CAMPOS_REQUERIDOS: dict[Etapa, list[str]] = {etapa: list(campos) for etapa, campos in CAMPOS_DOCUMENTOS.items()}

# Campos recomendados: si están vacíos se avisa, pero no se bloquea.
CAMPOS_RECOMENDADOS: dict[Etapa, list[str]] = {
    Etapa.PRODUCTO: ["definiciones", "reglas_negocio", "seguridad", "restricciones", "riesgos"],
    Etapa.DATOS: ["relaciones"],
    Etapa.FRONTEND: ["formatos"],
    Etapa.PRUEBAS: ["datos_prueba"],
    Etapa.ARQUITECTURA: [
        "componentes", "alternativas_descartadas", "despliegue_produccion", "riesgos_tecnicos",
    ],
}


@dataclass
class Vacio:
    etapa: Etapa
    descripcion: str
    requerido: bool
    campo: str | None = None  # campo de CAMPOS_DOCUMENTOS que falta, si el vacío es de ese tipo


@dataclass
class ResultadoPreparacion:
    mensaje: str
    preguntas_nuevas: list[Pregunta] = field(default_factory=list)
    recomendaciones: list[Vacio] = field(default_factory=list)
    preguntas_cerradas: list[Pregunta] = field(default_factory=list)  # T57: su dato ya estaba completo
    supuestos_nuevos: list[Supuesto] = field(default_factory=list)  # T87: detalles que no se preguntan


_valor = valor_campo


_RUTA_DE_ACCION = re.compile(
    r"/(?:internal|interno|internos|jobs?|tareas|procesos|cron)/|"
    r"(?:logout|signout|sign-out|cierre|cerrar|salir|refresh|renovar|reintentar\w*|ejecutar|sincronizar|limpieza\w*)(?:[-/?]|$)"
)
# T175 (ensayo 4 Salud Familiar, 5-dic): PATCH /alertas/{alerta_id}/leida (EP-38) marca un estado y no lleva cuerpo,
# pero salía como pregunta bloqueante en la Revisión. Un POST/PUT/PATCH cuyo último tramo es un estado en participio
# («leida», «leido», «visto», «archivado», «tomada»…) sobre un recurso nombrado en la ruta es una acción sin cuerpo.
_RUTA_DE_ESTADO = re.compile(
    r"/\{[^}]+\}/(?:leid|vist|tomad|archivad|confirmad|completad|terminad|aceptad|rechazad|cancelad|recibid|entregad|"
    r"atendid|usad|revisad|cerrad|abiert|publicad|pagad|resuelt|marcad|notificad)[oa]s?$"
)
_SIN_CUERPO = re.compile(r"\bsin cuerpo\b|\bno (?:lleva|tiene|recibe|necesita|requiere) cuerpo\b|\bcuerpo vacio\b")


def _simple(texto: str | None) -> str:
    import unicodedata
    return " ".join(unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower().split())


def _codigo(respuesta) -> int | None:
    try:
        return int(str(getattr(respuesta, "codigo", "")).strip()[:3])
    except ValueError:
        return None


def vacios_estructurales(proyecto: Proyecto) -> list[Vacio]:
    vacios: list[Vacio] = []
    for etapa, campos in CAMPOS_DOCUMENTOS.items():
        for campo, texto in campos.items():
            if _valor(proyecto.etapas[etapa].artefacto, campo) in (None, "", [], {}):
                vacios.append(Vacio(etapa, f"{NOMBRES_ETAPA[etapa]}: {texto}", True, campo))
    for etapa, campos in CAMPOS_RECOMENDADOS.items():
        for campo in campos:
            if _valor(proyecto.etapas[etapa].artefacto, campo) in (None, "", [], {}):
                vacios.append(Vacio(etapa, f"«{campo}» de la etapa {NOMBRES_ETAPA[etapa]} está vacío.", False))

    api = proyecto.artefacto(Etapa.API)
    respondidos_sin_cuerpo = {
        m.group(1).upper()
        for q in proyecto.preguntas
        if q.respuesta and _SIN_CUERPO.search(_simple(q.respuesta))
        and (m := re.match(r"\s*(EP-\d+)\b.*cuerpo", q.texto or "", re.IGNORECASE))
    }
    for ep in api.endpoints:
        en_ruta = set(re.findall(r"{(\w+)}", ep.ruta))
        declarados = {p.nombre for p in ep.parametros if p.ubicacion == "ruta"}
        for faltante in sorted(en_ruta - declarados):
            vacios.append(Vacio(Etapa.API, f"{ep.id} no documenta el parámetro de ruta «{faltante}».", True))
        # T127: un POST sobre un recurso que ya existe y se nombra en la ruta («/horas/{id}/aviso-listo») es una
        # acción y puede no llevar cuerpo. Antes salía como pregunta bloqueante con jerga para el usuario.
        accion_sin_cuerpo = ep.metodo == "POST" and bool(en_ruta)
        # T153 (Salud Familiar, 4-dic): cerrar sesión (EP-03) y los procesos programados (EP-37, EP-38, EP-50) son
        # POST sin cuerpo: los identifica la ruta y la sesión o un secreto en la cabecera. Salían como 4 preguntas
        # bloqueantes y, aunque el equipo respondiera «no lleva cuerpo», seguían bloqueando Generar. Tampoco lleva
        # cuerpo un POST cuya descripción dice que va sin cuerpo, que responde 204 o cuya ruta es una acción.
        if ep.metodo == "POST" and not any(_codigo(r) == 201 for r in ep.respuestas) and (
            any(_codigo(r) == 204 for r in ep.respuestas) or _RUTA_DE_ACCION.search(_simple(ep.ruta))
        ):
            accion_sin_cuerpo = True
        if _SIN_CUERPO.search(_simple(ep.descripcion)):
            accion_sin_cuerpo = True
        if ep.metodo in ("POST", "PUT", "PATCH") and _RUTA_DE_ESTADO.search((ep.ruta or "").strip().rstrip("/").lower()):
            accion_sin_cuerpo = True  # T175
        # T156: el equipo respondió la pregunta de la Revisión con «no lleva cuerpo» (P-026 a P-029 en el ensayo):
        # ThinkIT decía «Listo: queda documentado» pero, si la IA no lo escribía en el endpoint, el bloqueo seguía.
        if ep.id in respondidos_sin_cuerpo:
            accion_sin_cuerpo = True
        if ep.metodo in ("POST", "PUT", "PATCH") and not accion_sin_cuerpo and not ep.cuerpo_ejemplo and not any(
            p.ubicacion == "cuerpo" for p in ep.parametros
        ):
            vacios.append(Vacio(Etapa.API, f"{ep.id} ({ep.metodo}) no documenta el cuerpo de la solicitud.", True))

    arquitectura = proyecto.artefacto(Etapa.ARQUITECTURA)
    for servicio in arquitectura.despliegue:
        # T117: solo los servicios que responden (los que publican un puerto) llevan health check; un proceso
        # programado no responde y la regla del Constructor dice que no lo lleve.
        if servicio.imagen.lower().startswith("build") and not servicio.health_check and servicio.puertos:
            vacios.append(Vacio(
                Etapa.ARQUITECTURA, f"El servicio «{servicio.nombre}» no define su health check (se construye con código propio).", False,
            ))

    frontend = proyecto.artefacto(Etapa.FRONTEND)
    for pantalla in frontend.pantallas:
        if not pantalla.estados_especiales and any(a.endpoint for a in pantalla.acciones):
            vacios.append(
                Vacio(Etapa.FRONTEND, f"{pantalla.id} llama a la API pero no define estados de error, vacío o carga.", False)
            )
    return vacios


def auditoria_hecha(proyecto: Proyecto) -> bool:
    """True si la auditoría completa con IA ya corrió desde la última vez que se reabrió una etapa (T87).

    `preparacion_en_version` guarda la versión del proyecto en que corrió; reabrir una etapa lo borra.
    """
    return proyecto.preparacion_en_version is not None


def preguntas_de_la_revision(proyecto: Proyecto) -> list[Pregunta]:
    """Preguntas que la IA le hizo al usuario en la Revisión (auditoría o conversación), sin contar las
    estructurales ni las contradicciones. Todas comparten el tope MAX_PREGUNTAS_AUDITORIA_TOTAL (T87)."""
    return [
        p for p in proyecto.preguntas
        if p.etapa == Etapa.REVISION and p.origen in ("ia", "preparacion") and not es_pregunta_estructural(p)
    ]


def cerrar_con_supuestos(proyecto: Proyecto) -> list[Supuesto]:
    """Al generar, las preguntas que quedaron sin responder (y no bloquean) se cierran con un supuesto
    declarado: la orientación o la primera opción, que queda visible en los documentos (T87).

    T116: antes solo se cerraban las de la Revisión, pero en la Revisión el chat muestra las abiertas de
    todas las etapas y el panel dice «lo que quede sin responder se anota como supuesto»: ahora es cierto
    para todas. Las bloqueantes nunca llegan aquí, porque impiden generar.
    """
    nuevos: list[Supuesto] = []
    for pregunta in proyecto.preguntas:
        if pregunta.estado != EstadoPregunta.ABIERTA or pregunta.bloqueante:
            continue
        texto = supuesto_de_pregunta(pregunta.texto, pregunta.sugerencia, pregunta.opciones)
        if supuesto := proyecto.agregar_supuesto(Etapa.REVISION, texto):
            nuevos.append(supuesto)
        pregunta.estado = EstadoPregunta.DESCARTADA
        pregunta.respuesta = f"Sin respuesta al generar. {texto[texto.find('Se asume:'):]}"[:1000]
        proyecto.registrar("pregunta_como_supuesto", f"{pregunta.id}: {texto[:200]}", Etapa.REVISION)
    return nuevos


@dataclass
class Punto:
    """Algo que impide generar, con lo necesario para que la interfaz ofrezca el paso siguiente (T116)."""

    texto: str
    tipo: str  # "etapa" | "bloqueante" | "pendiente" | "vacio" | "auditoria"
    etapa: Etapa | None = None
    pregunta: str | None = None  # código de la pregunta bloqueante, si el punto es una


def puntos_para_generar(proyecto: Proyecto, forzar: bool = False, aceptados: Collection[str] = ()) -> list[Punto]:
    """Lo que impide generar los documentos, punto por punto (ver `problemas_para_generar`)."""
    puntos: list[Punto] = []
    for etapa in ORDEN_ETAPAS[:-1]:
        if proyecto.estado(etapa) != EstadoEtapa.APROBADA:
            puntos.append(Punto(
                f"La etapa {NOMBRES_ETAPA[etapa]} no está aprobada ({proyecto.estado(etapa).value}).", "etapa", etapa,
            ))
    for pregunta in proyecto.preguntas_abiertas(solo_bloqueantes=True):
        puntos.append(Punto(
            f"Pregunta bloqueante abierta {pregunta.id}: {pregunta.texto}", "bloqueante", pregunta.etapa, pregunta.id,
        ))
    aceptados = set(aceptados)
    for etapa in ORDEN_ETAPAS[:-1]:
        # Los datos que piden los documentos (CAMPOS_DOCUMENTOS) también son pendientes, pero nunca se
        # aceptan a mano: sin ellos los documentos saldrían incompletos (T56).
        obligatorios = set(CAMPOS_DOCUMENTOS.get(etapa, {}).values()) | no_se_aceptan_a_mano(proyecto, etapa)
        puntos.extend(
            Punto(f"Pendiente de {NOMBRES_ETAPA[etapa]}: {texto}", "pendiente", etapa)
            for texto in pendientes(proyecto, etapa)
            if texto in obligatorios or es_obligatorio(texto) or texto not in aceptados
        )
    # Vacíos de la API (parámetros y cuerpos sin documentar). Los campos obligatorios ya salieron arriba.
    puntos.extend(
        Punto(v.descripcion, "vacio", v.etapa) for v in vacios_estructurales(proyecto)
        if v.requerido and v.campo is None
    )
    # T87: basta con que la auditoría final se haya hecho una vez desde la última reapertura. Responder sus
    # preguntas cambia el proyecto, pero no la invalida: si la invalidara, cada respuesta obligaría a auditar
    # de nuevo y cada auditoría traería preguntas nuevas (el loop de la prueba real, P-031 a P-034).
    if not forzar and not auditoria_hecha(proyecto):
        puntos.append(Punto("Ejecuta /preparar: falta la auditoría final.", "auditoria", Etapa.REVISION))
    return puntos


def problemas_para_generar(proyecto: Proyecto, forzar: bool = False, aceptados: Collection[str] = ()) -> list[str]:
    """Lo que impide generar los documentos.

    Incluye los pendientes con que se aprobaron las etapas (checklist y consistencia). `aceptados`
    son textos de pendientes que el equipo dio por resueltos a mano: solo pueden filtrar pendientes,
    nunca etapas sin aprobar, preguntas bloqueantes, vacíos estructurales ni la auditoría.
    """
    return [p.texto for p in puntos_para_generar(proyecto, forzar, aceptados)]


# Estados de la Revisión final (T116). Una sola fuente de verdad para el panel y el chat: antes el panel
# decía «Todo listo» con una pregunta abierta en pantalla y el chat seguía invitando a auditar.
REVISION_BLOQUEADA = "bloqueada"      # todavía no se llega a la Revisión
REVISION_SIN_AUDITAR = "sin_auditar"  # la auditoría no ha corrido desde que se entró (o se reabrió una etapa)
REVISION_FALTAN = "faltan"            # hay algo que impide generar (bloqueantes, pendientes, datos)
REVISION_PREGUNTAS = "preguntas"      # se puede generar, pero quedan preguntas sin responder
REVISION_LISTA = "lista"              # nada pendiente: generar


@dataclass
class EstadoRevision:
    estado: str
    puntos: list[Punto] = field(default_factory=list)  # lo que falta, sin el aviso de la auditoría
    preguntas_sin_responder: list[Pregunta] = field(default_factory=list)  # abiertas que no bloquean


def estado_revision(proyecto: Proyecto, aceptados: Collection[str] = ()) -> EstadoRevision:
    """En qué punto está la Revisión final y qué falta, para mostrar un solo estado y un solo botón."""
    if proyecto.etapa_actual != Etapa.REVISION:
        return EstadoRevision(REVISION_BLOQUEADA)
    puntos = [p for p in puntos_para_generar(proyecto, aceptados=aceptados) if p.tipo != "auditoria"]
    sin_responder = [p for p in fila(proyecto, Etapa.REVISION) if not p.bloqueante]
    if not auditoria_hecha(proyecto):
        estado = REVISION_SIN_AUDITAR
    elif puntos:
        estado = REVISION_FALTAN
    elif sin_responder:
        estado = REVISION_PREGUNTAS
    else:
        estado = REVISION_LISTA
    return EstadoRevision(estado, puntos, sin_responder)


def necesita_auditoria(proyecto: Proyecto) -> bool:
    """True si se acaba de llegar a la Revisión (o se volvió a ella tras reabrir una etapa) y la auditoría
    todavía no corre. T116: entonces la interfaz la ejecuta sola, como la propuesta automática de T108."""
    return (
        proyecto.etapa_actual == Etapa.REVISION
        # T156 (ensayo 4-dic): tras reabrir Pruebas y volver a aprobar, la Revisión queda «desactualizada» (no «en
        # curso»), y la auditoría automática respondía 409 YA_INICIADO: había que apretar «Ejecutar auditoría».
        and proyecto.estado(Etapa.REVISION) in (EstadoEtapa.EN_CURSO, EstadoEtapa.DESACTUALIZADA)
        and not auditoria_hecha(proyecto)
        and all(proyecto.estado(e) == EstadoEtapa.APROBADA for e in ORDEN_ETAPAS[:-1])
    )


# Lo que queda como mensaje del usuario en el chat de la Revisión cuando corre la auditoría (T116).
MENSAJE_AUDITORIA_AUTOMATICA = "[Auditoría final automática al entrar a la Revisión]"
MENSAJE_AUDITORIA_PEDIDA = "[Pedí revisar de nuevo el proyecto]"


def _cantidad(n: int, singular: str, plural: str) -> str:
    # T166: «falta resolver una punto» (ensayo 2 Salud Familiar): el artículo concuerda con el sustantivo.
    uno = "un" if singular.split()[0] in _MASCULINOS else "una"
    return f"{uno if n == 1 else n} {singular if n == 1 else plural}"


_MASCULINOS = {"punto", "detalle", "pendiente", "supuesto", "endpoint", "requisito", "caso"}


# T156: también «está casi lista» (ensayo 4-dic, con 67 puntos pendientes) o «prácticamente lista».
_DICE_LISTA = re.compile(r"\best[aá]n? (?:casi |pr[aá]cticamente |practicamente |muy cerca de estar |bastante )?listas?|\blisto para generar|\bya (se )?puede(s|n)? generar|\bpuedes generar", re.IGNORECASE)


def _anotar_en_el_chat(proyecto: Proyecto, automatica: bool, resultado: "ResultadoPreparacion") -> None:
    """Deja el resultado de la auditoría en el chat de la Revisión, como un mensaje de ThinkIT (T116).
    Antes solo aparecía en un recuadro del panel, que desaparecía al recargar la página."""
    estado = estado_revision(proyecto)
    mensaje = resultado.mensaje.strip()
    if estado.estado == REVISION_FALTAN:
        # T150: Salud Familiar (4-dic): el chat decía «La especificación está lista.» y, dos líneas más abajo,
        # «Antes de generar falta resolver…» con 67 puntos. La IA no ve los pendientes de las etapas: si quedan,
        # se quita lo que diga que está lista o que ya se puede generar.
        mensaje = " ".join(f for f in re.split(r"(?<=[.!?])\s+", mensaje) if f and not _DICE_LISTA.search(f))
    partes = [mensaje] if mensaje else []
    if resultado.preguntas_cerradas:
        partes.append(f"Cerré {_cantidad(len(resultado.preguntas_cerradas), 'pregunta que ya estaba resuelta', 'preguntas que ya estaban resueltas')}.")
    if resultado.supuestos_nuevos:
        partes.append(
            f"Anoté {_cantidad(len(resultado.supuestos_nuevos), 'detalle técnico como supuesto', 'detalles técnicos como supuestos')}: "
            "quedan escritos en los documentos y no hace falta que los respondas."
        )
    if estado.estado == REVISION_FALTAN:
        n = len(estado.puntos)
        partes.append(
            f"Antes de generar falta resolver {_cantidad(n, 'punto', 'puntos')}: "
            + ("aparece" if n == 1 else "aparecen") + " en el panel Documentos."
        )
    elif estado.preguntas_sin_responder:
        n = len(estado.preguntas_sin_responder)
        partes.append(
            f"Me queda{'' if n == 1 else 'n'} {_cantidad(n, 'pregunta', 'preguntas')} para ti, de a una aquí abajo. "
            "Si prefieres no responder, puedes generar igual: lo que quede sin responder se anota como supuesto."
        )
    else:
        partes.append("No me queda nada que preguntarte: ya puedes generar los documentos.")
    proyecto.mensajes.append(Mensaje(
        rol="usuario", etapa=Etapa.REVISION, contenido=MENSAJE_AUDITORIA_AUTOMATICA if automatica else MENSAJE_AUDITORIA_PEDIDA,
    ))
    proyecto.mensajes.append(Mensaje(rol="asistente", etapa=Etapa.REVISION, contenido="\n\n".join(partes), agente=AGENTE_AUDITORIA))


# Textos de las preguntas que crea la auditoría a partir de vacíos estructurales (sin IA). Se reconocen
# por su forma para poder cerrarlas solas cuando el dato se completa (T57). Incluye el texto anterior a
# T56 («Falta definir «campo» en la etapa X.») para los proyectos que ya tienen esas preguntas.
_TEXTO_ESTRUCTURAL = re.compile(
    r"^(Falta definir «.+» en la etapa .+\.|EP-\S+ no documenta el parámetro de ruta «.+»\.|"
    r"EP-\S+ \(\w+\) no documenta el cuerpo de la solicitud\.)$"
)
_TEXTOS_CAMPOS = {
    f"{NOMBRES_ETAPA[etapa]}: {texto}" for etapa, campos in CAMPOS_DOCUMENTOS.items() for texto in campos.values()
}


def es_pregunta_estructural(pregunta: Pregunta) -> bool:
    return pregunta.origen == "preparacion" and (
        pregunta.texto in _TEXTOS_CAMPOS or bool(_TEXTO_ESTRUCTURAL.match(pregunta.texto))
    )


def preguntas_estructurales_resueltas(proyecto: Proyecto) -> list[Pregunta]:
    """Preguntas abiertas de la auditoría cuyo vacío ya no existe: el dato se completó (en una conversación,
    una propuesta o a mano). Se cierran solas para que no sigan bloqueando la generación (T57)."""
    actuales: set[str] = set()
    for vacio in vacios_estructurales(proyecto):
        if vacio.requerido:
            actuales.add(vacio.descripcion)
            if vacio.campo:  # mismo vacío con el texto anterior a T56
                actuales.add(f"Falta definir «{vacio.campo}» en la etapa {NOMBRES_ETAPA[vacio.etapa]}.")
    return [p for p in proyecto.preguntas_abiertas() if es_pregunta_estructural(p) and p.texto not in actuales]


def _mismo(a: str, b: str) -> bool:
    return re.sub(r"\W+", " ", a.lower()).strip() == re.sub(r"\W+", " ", b.lower()).strip()


def revisar_con_ia(orquestador: "Orquestador", automatica: bool = False) -> ResultadoPreparacion:
    """Convierte los vacíos estructurales y los que detecta la IA en preguntas de la Revisión.

    `automatica` (T116): la pidió la interfaz al entrar a la Revisión. Solo corre si todavía hace falta;
    si otro integrante ya la hizo, ErrorIdeator YA_INICIADO.
    """
    from ideator.orquestador.orquestador import ErrorIdeator, acotar_pregunta

    proyecto = orquestador.proyecto
    if proyecto.etapa_actual != Etapa.REVISION:
        raise ErrorIdeator("La preparación se ejecuta en la Revisión final, después de aprobar las seis etapas.", "PREPARACION_NO_DISPONIBLE")
    if automatica and not necesita_auditoria(proyecto):
        raise ErrorIdeator("La auditoría final ya se hizo.", "YA_INICIADO")

    # Antes de buscar vacíos, se cierran las preguntas de una auditoría anterior cuyo dato ya se completó.
    cerradas = orquestador.cerrar_auditoria_cumplida()
    if auditoria_hecha(proyecto):
        resultado = _reverificar(proyecto, cerradas)
        _anotar_en_el_chat(proyecto, automatica, resultado)
        return resultado

    respuesta, _, _ = orquestador._llamar(
        RespuestaPreparacion,
        construir_sistema_preparacion(),
        construir_mensajes_preparacion(proyecto),
        "respuesta_preparacion",
        lambda r: ([], None),
        AGENTE_AUDITORIA,  # T95: la auditoría final es del Constructor
    )

    def clave(texto: str) -> str:
        return re.sub(r"\W+", " ", texto.lower()).strip()

    # Las de la IA no se repiten si ya se preguntaron alguna vez. Las estructurales solo se comparan con
    # las abiertas: si se respondió o descartó una pero el dato sigue vacío, se vuelve a preguntar (T57).
    ya_preguntadas = {clave(p.texto) for p in proyecto.preguntas}
    abiertas = {clave(p.texto) for p in proyecto.preguntas_abiertas()}
    nuevas: list[Pregunta] = []

    def agregar(texto: str, existentes: set[str], **datos) -> None:
        if clave(texto) in existentes:
            return
        ya_preguntadas.add(clave(texto))
        abiertas.add(clave(texto))
        nuevas.append(proyecto.agregar_pregunta(etapa=Etapa.REVISION, texto=texto, origen="preparacion", **datos))

    recomendaciones = []
    for vacio in vacios_estructurales(proyecto):
        if vacio.requerido:
            agregar(vacio.descripcion, abiertas, bloqueante=True, campo_afectado=vacio.campo and f"{vacio.etapa.value}.{vacio.campo}" or vacio.etapa.value)
        else:
            recomendaciones.append(vacio)

    # T87: la auditoría solo le pregunta al usuario lo que es suyo (qué hace el producto, para quién,
    # qué ve). Los detalles de implementación y lo que pasa del tope se cierran como supuestos
    # declarados, que quedan visibles en la Revisión y en los documentos.
    supuestos: list[Supuesto] = []

    def suponer(texto: str, motivo: str) -> None:
        texto = " ".join(texto.split())
        if not texto or any(_mismo(texto, s.texto) for s in proyecto.supuestos_vigentes()):
            return
        if supuesto := proyecto.agregar_supuesto(Etapa.REVISION, texto):
            supuestos.append(supuesto)
        proyecto.registrar("vacio_como_supuesto", f"{motivo}: {texto[:200]}", Etapa.REVISION)

    for texto in respuesta.supuestos:
        suponer(texto, "detalle técnico")

    ya_hechas = len(preguntas_de_la_revision(proyecto))
    cupo = max(0, min(MAX_PREGUNTAS_AUDITORIA, MAX_PREGUNTAS_AUDITORIA_TOTAL - ya_hechas))
    bloqueantes = 0
    # Primero las que el auditor marcó bloqueantes: si hay que recortar, se recorta lo menos importante.
    for vacio in sorted(respuesta.vacios, key=lambda v: not v.bloqueante):
        texto_pregunta = acotar_pregunta(vacio.pregunta)
        if clave(vacio.pregunta) in ya_preguntadas or clave(texto_pregunta) in ya_preguntadas:
            continue
        supuesto = supuesto_de_vacio(vacio.descripcion, vacio.sugerencia, vacio.opciones)
        if es_tecnica(vacio.pregunta, vacio.opciones):
            suponer(supuesto, "detalle técnico")
            continue
        if cupo <= 0:
            suponer(supuesto, "tope de preguntas de la auditoría")
            continue
        cupo -= 1
        bloqueante = vacio.bloqueante and bloqueantes < 1
        bloqueantes += bloqueante
        agregar(
            texto_pregunta,
            ya_preguntadas,
            opciones=vacio.opciones,
            bloqueante=bloqueante,
            campo_afectado=vacio.etapa,
            motivo=vacio.descripcion,
            sugerencia=vacio.sugerencia or None,
        )

    proyecto.preparacion_en_version = proyecto.version_global
    proyecto.registrar("preparacion_ejecutada", f"{len(nuevas)} preguntas nuevas", Etapa.REVISION)
    resultado = ResultadoPreparacion(
        mensaje=respuesta.mensaje, preguntas_nuevas=nuevas, recomendaciones=recomendaciones, preguntas_cerradas=cerradas,
        supuestos_nuevos=supuestos,
    )
    _anotar_en_el_chat(proyecto, automatica, resultado)
    return resultado


def _reverificar(proyecto: Proyecto, cerradas: list[Pregunta]) -> ResultadoPreparacion:
    """Segunda ejecución de la auditoría (T87): no llama a la IA ni agrega preguntas suyas.

    Solo revisa, sin IA, lo que los documentos necesitan sí o sí (los vacíos estructurales, que se cierran
    solos al completarse) y cuenta lo que ya se cerró. Así ejecutar la auditoría otra vez nunca abre una
    ronda nueva de preguntas.
    """
    abiertas = {p.texto for p in proyecto.preguntas_abiertas()}
    nuevas: list[Pregunta] = []
    recomendaciones: list[Vacio] = []
    for vacio in vacios_estructurales(proyecto):
        if not vacio.requerido:
            recomendaciones.append(vacio)
        elif vacio.descripcion not in abiertas:
            abiertas.add(vacio.descripcion)
            nuevas.append(proyecto.agregar_pregunta(
                etapa=Etapa.REVISION, texto=vacio.descripcion, origen="preparacion", bloqueante=True,
                campo_afectado=vacio.campo and f"{vacio.etapa.value}.{vacio.campo}" or vacio.etapa.value,
            ))
    partes = ["Revisé de nuevo el proyecto sin buscar preguntas nuevas: la auditoría completa ya se hizo."]
    if nuevas:
        partes.append("Falta completar un dato que los documentos necesitan.")
    proyecto.registrar("preparacion_reverificada", f"{len(nuevas)} datos faltantes, {len(cerradas)} cerradas", Etapa.REVISION)
    return ResultadoPreparacion(
        mensaje=" ".join(partes), preguntas_nuevas=nuevas, recomendaciones=recomendaciones, preguntas_cerradas=cerradas,
    )
