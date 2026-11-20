"""Detección de vacíos antes de generar los documentos finales."""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ideator.esquemas.comunes import NOMBRES_ETAPA, ORDEN_ETAPAS, EstadoEtapa, EstadoPregunta, Etapa, Pregunta
from ideator.esquemas.proyecto import Proyecto, Supuesto
from ideator.esquemas.respuestas import RespuestaPreparacion
from ideator.orquestador.agentes import AGENTE_AUDITORIA
from ideator.orquestador.compuertas import CAMPOS_DOCUMENTOS, pendientes, valor_campo
from ideator.orquestador.lenguaje import (
    MAX_PREGUNTAS_AUDITORIA,
    MAX_PREGUNTAS_AUDITORIA_TOTAL,
    es_tecnica,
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
        "componentes", "estructura_repositorio", "alternativas_descartadas", "despliegue_produccion", "riesgos_tecnicos",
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
    for ep in api.endpoints:
        en_ruta = set(re.findall(r"{(\w+)}", ep.ruta))
        declarados = {p.nombre for p in ep.parametros if p.ubicacion == "ruta"}
        for faltante in sorted(en_ruta - declarados):
            vacios.append(Vacio(Etapa.API, f"{ep.id} no documenta el parámetro de ruta «{faltante}».", True))
        if ep.metodo in ("POST", "PUT", "PATCH") and not ep.cuerpo_ejemplo and not any(
            p.ubicacion == "cuerpo" for p in ep.parametros
        ):
            vacios.append(Vacio(Etapa.API, f"{ep.id} ({ep.metodo}) no documenta el cuerpo de la solicitud.", True))

    arquitectura = proyecto.artefacto(Etapa.ARQUITECTURA)
    for servicio in arquitectura.despliegue:
        if servicio.imagen.lower().startswith("build") and not servicio.health_check:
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
    """Al generar, las preguntas de la Revisión que quedaron sin responder (y no bloquean) se cierran con
    un supuesto declarado: la orientación o la primera opción, que queda visible en los documentos (T87)."""
    nuevos: list[Supuesto] = []
    for pregunta in preguntas_de_la_revision(proyecto):
        if pregunta.estado != EstadoPregunta.ABIERTA or pregunta.bloqueante:
            continue
        texto = supuesto_de_vacio(pregunta.motivo or pregunta.texto, pregunta.sugerencia, pregunta.opciones)
        nuevos.append(proyecto.agregar_supuesto(Etapa.REVISION, texto))
        pregunta.estado = EstadoPregunta.DESCARTADA
        pregunta.respuesta = f"Sin respuesta al generar. {texto[texto.find('Se asume:'):]}"[:1000]
        proyecto.registrar("pregunta_como_supuesto", f"{pregunta.id}: {texto[:200]}", Etapa.REVISION)
    return nuevos


def problemas_para_generar(proyecto: Proyecto, forzar: bool = False, aceptados: Collection[str] = ()) -> list[str]:
    """Lo que impide generar los documentos.

    Incluye los pendientes con que se aprobaron las etapas (checklist y consistencia). `aceptados`
    son textos de pendientes que el equipo dio por resueltos a mano: solo pueden filtrar pendientes,
    nunca etapas sin aprobar, preguntas bloqueantes, vacíos estructurales ni la auditoría.
    """
    problemas: list[str] = []
    for etapa in ORDEN_ETAPAS[:-1]:
        if proyecto.estado(etapa) != EstadoEtapa.APROBADA:
            problemas.append(f"La etapa {NOMBRES_ETAPA[etapa]} no está aprobada ({proyecto.estado(etapa).value}).")
    for pregunta in proyecto.preguntas_abiertas(solo_bloqueantes=True):
        problemas.append(f"Pregunta bloqueante abierta {pregunta.id}: {pregunta.texto}")
    aceptados = set(aceptados)
    for etapa in ORDEN_ETAPAS[:-1]:
        # Los datos que piden los documentos (CAMPOS_DOCUMENTOS) también son pendientes, pero nunca se
        # aceptan a mano: sin ellos los documentos saldrían incompletos (T56).
        obligatorios = set(CAMPOS_DOCUMENTOS.get(etapa, {}).values())
        problemas.extend(
            f"Pendiente de {NOMBRES_ETAPA[etapa]}: {texto}"
            for texto in pendientes(proyecto, etapa)
            if texto in obligatorios or texto not in aceptados
        )
    # Vacíos de la API (parámetros y cuerpos sin documentar). Los campos obligatorios ya salieron arriba.
    problemas.extend(
        v.descripcion for v in vacios_estructurales(proyecto)
        if v.requerido and v.campo is None
    )
    # T87: basta con que la auditoría final se haya hecho una vez desde la última reapertura. Responder sus
    # preguntas cambia el proyecto, pero no la invalida: si la invalidara, cada respuesta obligaría a auditar
    # de nuevo y cada auditoría traería preguntas nuevas (el loop de la prueba real, P-031 a P-034).
    if not forzar and not auditoria_hecha(proyecto):
        problemas.append("Ejecuta /preparar: falta la auditoría final.")
    return problemas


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


def revisar_con_ia(orquestador: "Orquestador") -> ResultadoPreparacion:
    """Convierte los vacíos estructurales y los que detecta la IA en preguntas de la Revisión."""
    from ideator.orquestador.orquestador import ErrorIdeator, acotar_pregunta

    proyecto = orquestador.proyecto
    if proyecto.etapa_actual != Etapa.REVISION:
        raise ErrorIdeator("La preparación se ejecuta en la Revisión final, después de aprobar las seis etapas.", "PREPARACION_NO_DISPONIBLE")

    # Antes de buscar vacíos, se cierran las preguntas de una auditoría anterior cuyo dato ya se completó.
    cerradas = orquestador.cerrar_auditoria_cumplida()
    if auditoria_hecha(proyecto):
        return _reverificar(proyecto, cerradas)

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
        if not texto or any(_mismo(texto, s.texto) for s in proyecto.supuestos):
            return
        supuestos.append(proyecto.agregar_supuesto(Etapa.REVISION, texto))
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
    return ResultadoPreparacion(
        mensaje=respuesta.mensaje, preguntas_nuevas=nuevas, recomendaciones=recomendaciones, preguntas_cerradas=cerradas,
        supuestos_nuevos=supuestos,
    )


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
    sin_responder = [
        p for p in preguntas_de_la_revision(proyecto) if p.estado == EstadoPregunta.ABIERTA and not p.bloqueante
    ]
    partes = ["La auditoría final ya se hizo: no busqué preguntas nuevas, solo revisé lo que faltaba."]
    if nuevas:
        partes.append("Falta completar un dato que los documentos necesitan.")
    elif sin_responder:
        partes.append("Puedes generar los documentos: lo que quede sin responder se anotará como supuesto.")
    else:
        partes.append("Puedes generar los documentos.")
    proyecto.registrar("preparacion_reverificada", f"{len(nuevas)} datos faltantes, {len(cerradas)} cerradas", Etapa.REVISION)
    return ResultadoPreparacion(
        mensaje=" ".join(partes), preguntas_nuevas=nuevas, recomendaciones=recomendaciones, preguntas_cerradas=cerradas,
    )
