"""Arma el prompt de sistema y los mensajes que recibe la IA en cada llamada."""

from __future__ import annotations

import json
import re
from typing import get_args, get_origin

from pydantic import BaseModel

from ideator.catalogo import arquitecturas_base
from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import NOMBRES_ETAPA, ORDEN_ETAPAS, Agente, EstadoEtapa, EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import agentes, cola
from ideator.orquestador.compuertas import pendientes
from ideator.orquestador.consistencia import verificar_todo
from ideator.orquestador.traspaso import decisiones_del_cliente
from ideator.prompts.textos import (
    ETAPAS, INSTRUCCION_INICIAR, INSTRUCCION_INICIAR_DETALLADA, REGLA_ENTENDIDO, SISTEMA_COBERTURA, SISTEMA_INICIO, SISTEMA_PREPARACION,
)


def construir_sistema(etapa: Etapa, agente: Agente | None = None) -> str:
    """Prompt de sistema: las reglas del agente (T95) y la guía de la etapa.

    Sin `agente`, el que responde un mensaje libre en esa etapa (el Entrevistador, o el Gestor en Pruebas).
    """
    agente = agente or agentes.agente_de_turno(etapa)
    textos = ETAPAS[etapa]
    numero = ORDEN_ETAPAS.index(etapa) + 1
    # T105: quien recibe los mensajes del usuario en esta etapa sabe qué hacer con uno sin sentido.
    entendido = f"{REGLA_ENTENDIDO}\n" if agente == agentes.agente_de_turno(etapa) else ""
    return (
        f"{agentes.reglas(agente)}\n"
        f"{entendido}"
        f"ETAPA ACTUAL: {numero} de {len(ORDEN_ETAPAS)}, {NOMBRES_ETAPA[etapa]}\n"
        f"OBJETIVO: {textos['objetivo']}\n\n"
        f"CÓMO TRABAJAR EN ESTA ETAPA:\n{textos['guia']}\n\n"
        f"PARA COMPLETAR LA ETAPA SE NECESITA: {textos['checklist']}\n"
        # T107: antes decía «se puede aprobar sin todo lo anterior», y un modelo chico lo tomaba como permiso
        # para dejar de preguntar. Desde T92 solo el owner aprueba con pendientes.
        "Mientras falte algo de lo anterior, la etapa no está lista: sigue completándolo (pregunta lo que "
        "decide el usuario; lo técnico decídelo tú y déjalo en supuestos). Nadie la aprueba con preguntas "
        "bloqueantes abiertas; con pendientes, solo el owner, y los pendientes se exigen antes de generar los "
        "documentos.\n"
    )


def construir_sistema_preparacion() -> str:
    return SISTEMA_PREPARACION


def _nombre_tipo(anotacion) -> str:
    tipo = str(anotacion) if get_origin(anotacion) else getattr(anotacion, "__name__", str(anotacion))
    return re.sub(r"[\w.]*\.(\w+)", r"\1", tipo)  # quita prefijos de módulo


def _modelo_interno(anotacion) -> type[BaseModel] | None:
    """El modelo de un campo compuesto (list[ResultadoEsperado] -> ResultadoEsperado), si lo hay."""
    if isinstance(anotacion, type) and issubclass(anotacion, BaseModel):
        return anotacion
    for argumento in get_args(anotacion):
        interno = _modelo_interno(argumento)
        if interno is not None:
            return interno
    return None


def descripcion_campos(modelo: type[BaseModel]) -> dict[str, str]:
    """Campos de primer nivel del artefacto con su descripción, para guiar a la IA.

    T109: en los campos compuestos se agrega su forma («Cada elemento: {criterio: str, meta: str}»). Antes
    la IA solo veía «list[ResultadoEsperado]» y adivinaba la estructura: Qwen inventó una «meta» como objeto
    y el turno falló tres veces seguidas.
    """
    campos = {}
    for nombre, campo in modelo.model_fields.items():
        texto = f"{_nombre_tipo(campo.annotation)}. {campo.description or ''}".strip()
        interno = _modelo_interno(campo.annotation)
        if interno is not None:
            forma = ", ".join(f"{n}: {_nombre_tipo(c.annotation)}" for n, c in interno.model_fields.items())
            prefijo = "Cada elemento" if get_origin(campo.annotation) in (list, tuple, set) else "Forma"
            texto += f" {prefijo}: {{{forma}}}."
        campos[nombre] = texto
    return campos


def _sin_vacios(valor):
    """Quita claves vacías para que el contexto sea más corto."""
    if isinstance(valor, dict):
        limpio = {k: _sin_vacios(v) for k, v in valor.items()}
        return {k: v for k, v in limpio.items() if v not in (None, "", [], {})}
    if isinstance(valor, list):
        return [_sin_vacios(v) for v in valor]
    return valor


# Cuántas preguntas cerradas (respondidas o descartadas) se muestran a la IA y cuánto de cada respuesta.
MAX_PREGUNTAS_CERRADAS = 40
MAX_LARGO_RESPUESTA = 300


def supuestos_para_la_ia(proyecto: Proyecto) -> list[str]:
    """T180: solo los vigentes y con su ID («S-012: …»), para que la IA pueda retirar el que quedó obsoleto en
    «supuestos_retirados». Antes iban todos, también los que contradecían lo último que se decidió."""
    return [f"{s.id}: {s.texto}" for s in proyecto.supuestos_vigentes()]


def preguntas_cerradas(proyecto: Proyecto, etapa: Etapa) -> list[dict]:
    """Preguntas ya respondidas o descartadas de la etapa (en la Revisión, de todas), las más recientes.

    Sin esto la IA solo veía las abiertas y los últimos turnos del historial, así que en una etapa larga
    no tenía cómo saber qué ya se había preguntado y podía repetirlo (T60).
    """
    cerradas = [
        p for p in proyecto.preguntas
        if p.estado != EstadoPregunta.ABIERTA and (etapa == Etapa.REVISION or p.etapa == etapa)
    ][-MAX_PREGUNTAS_CERRADAS:]
    salida = []
    for p in cerradas:
        item = {"id": p.id, "texto": p.texto, "estado": p.estado.value}
        if p.respuesta:
            item["respuesta"] = p.respuesta[:MAX_LARGO_RESPUESTA]
        salida.append(item)
    return salida


def fila_para_la_ia(proyecto: Proyecto, etapa: Etapa) -> list[dict]:
    """La fila de preguntas abiertas (T72), en el orden en que se muestran: la primera es la que el
    usuario tiene en pantalla; las demás esperan su turno y la IA las puede retirar si ya no aplican."""
    return [
        {
            "id": p.id, "etapa": p.etapa.value, "texto": p.texto, "bloqueante": p.bloqueante,
            "lugar": "en pantalla" if indice == 0 else "en espera",
        }
        for indice, p in enumerate(cola.fila(proyecto, etapa))
    ]


def contexto_proyecto(proyecto: Proyecto, etapa: Etapa, agente: Agente | None = None) -> dict:
    """Contexto en JSON que recibe la IA. Con `agente`, recortado a lo que ese agente usa (T95)."""
    contexto = _contexto_general(proyecto, etapa)
    return agentes.recortar_contexto(agente, etapa, contexto, proyecto) if agente else contexto


def _contexto_general(proyecto: Proyecto, etapa: Etapa) -> dict:
    anteriores = ORDEN_ETAPAS[: ORDEN_ETAPAS.index(etapa)]
    aprobadas = {
        e.value: _sin_vacios(proyecto.etapas[e].artefacto)
        for e in anteriores
        if proyecto.estado(e) == EstadoEtapa.APROBADA
    }
    contexto: dict = {
        "nombre_proyecto": proyecto.nombre,
        "idea_inicial": proyecto.idea_inicial,
        "etapa_actual": etapa.value,
        "etapas_aprobadas": aprobadas,
        "artefacto_actual": _sin_vacios(proyecto.etapas[etapa].artefacto),
        "campos_del_artefacto": descripcion_campos(ARTEFACTOS[etapa]),
        "preguntas_abiertas": fila_para_la_ia(proyecto, etapa),
        "cupo_preguntas_nuevas": cola.cupo(proyecto, etapa),
        "preguntas_cerradas": preguntas_cerradas(proyecto, etapa),
        "supuestos": supuestos_para_la_ia(proyecto),
    }
    if etapa == Etapa.REVISION:
        contexto["pendientes"] = {
            e.value: faltas for e in ORDEN_ETAPAS if (faltas := pendientes(proyecto, e))
        }
    elif proyecto.etapas[etapa].version > 0 and (faltas := pendientes(proyecto, etapa)):
        # Solo cuando ya hay algo trabajado: en una etapa vacía todo "falta" y no aporta.
        contexto["pendientes"] = faltas
    if etapa == Etapa.PRODUCTO:
        # T129: lo siguiente que falta y nadie preguntó, para que la IA lo pregunte con sus palabras en este turno.
        from ideator.orquestador import cobertura

        if falta := cobertura.falta_para_la_ia(proyecto):
            contexto["siguiente_falta"] = falta
    if etapa == Etapa.REVISION:
        contexto["campos_por_etapa"] = {
            e.value: list(ARTEFACTOS[e].model_fields) for e in ORDEN_ETAPAS
        }
    if etapa == Etapa.ARQUITECTURA:
        contexto["catalogo_arquitecturas"] = arquitecturas_base()
    if etapa == Etapa.PRUEBAS:
        # T94: de qué se puede sacar una prueba (con el ID y el texto exacto a citar) y qué falta cubrir.
        from ideator.orquestador.origen import faltas_de_cobertura, fuentes_para_la_ia

        contexto["fuentes_de_pruebas"] = fuentes_para_la_ia(proyecto)
        contexto["cobertura_pendiente"] = faltas_de_cobertura(proyecto)
    return contexto


def _historial(proyecto: Proyecto, etapa: Etapa, max_turnos: int) -> list[dict]:
    """Últimos turnos completos (usuario + asistente) de la etapa, en formato de chat."""
    mensajes = proyecto.mensajes_de(etapa)
    pares: list[tuple[str, str]] = []
    pendiente: str | None = None
    for m in mensajes:
        if m.rol == "usuario":
            pendiente = m.contenido
        elif pendiente is not None:
            pares.append((pendiente, m.contenido))
            pendiente = None
    historial: list[dict] = []
    for usuario, asistente in pares[-max_turnos:] if max_turnos > 0 else []:
        historial.append({"role": "user", "content": usuario})
        historial.append({"role": "assistant", "content": asistente})
    return historial


# ---------------------------------------------------------------------------
# T137 (error 5 de la corrida de la lavandería): presupuesto de contexto
# ---------------------------------------------------------------------------
# En la Revisión, al responder P-021, LM Studio devolvió «request (26554 tokens) exceeds the available context size
# (24576)». El contexto de la Revisión lleva las seis etapas aprobadas, todos los supuestos (eran 80), las preguntas
# cerradas y el historial, y nada lo acotaba: crecía con el proyecto hasta no caber. Ahora cada consulta se arma
# dentro de un presupuesto: el contexto del modelo (IDEATOR_CONTEXTO_TOKENS, por defecto 24576, el de Qwen en LM
# Studio) menos la salida reservada (IDEATOR_MAX_TOKENS_TURNO) y un margen. Si no cabe, se acorta por niveles, de lo
# que menos aporta a lo que más: historial, supuestos repetidos y antiguos, respuestas largas, ejemplos y bocetos,
# textos largos. Lo que decide la especificación (ids, nombres, reglas) no se quita.
CARACTERES_POR_TOKEN = 3.0  # estimación conservadora para JSON en español (Qwen cuenta unos 3,5)
MARGEN_TOKENS = 600


def presupuesto_tokens() -> int:
    import os

    contexto = int(os.getenv("IDEATOR_CONTEXTO_TOKENS") or "24576")
    salida = int(os.getenv("IDEATOR_MAX_TOKENS_TURNO") or "3000")
    return max(2000, contexto - salida - MARGEN_TOKENS)


def estimar_tokens(*textos: str) -> int:
    return int(sum(len(t or "") for t in textos) / CARACTERES_POR_TOKEN) + 1


_CLAVES_PRESCINDIBLES = {"wireframe", "cuerpo_ejemplo", "ejemplo", "registros", "explicacion", "campos_del_artefacto", "campos_por_etapa"}


def _recortar_textos(valor, largo: int):
    if isinstance(valor, str):
        return valor if len(valor) <= largo else valor[: largo - 1].rstrip() + "…"
    if isinstance(valor, dict):
        return {k: _recortar_textos(v, largo) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_recortar_textos(v, largo) for v in valor]
    return valor


def _sin_claves(valor, claves: set[str]):
    if isinstance(valor, dict):
        return {k: _sin_claves(v, claves) for k, v in valor.items() if k not in claves}
    if isinstance(valor, list):
        return [_sin_claves(v, claves) for v in valor]
    return valor


def _supuestos_unicos(supuestos: list[str]) -> list[str]:
    vistos, salida = set(), []
    for texto in supuestos:
        clave = re.sub(r"\W+", " ", re.sub(r"^S-\d+:\s*", "", texto).lower()).strip()
        if clave and clave not in vistos:
            vistos.add(clave)
            salida.append(texto)
    return salida


def acortar_contexto(contexto: dict, nivel: int) -> dict:
    """El contexto acortado al `nivel` (0 = sin cambios). Cada nivel incluye los anteriores."""
    if nivel <= 0:
        return contexto
    c = dict(contexto)
    if "supuestos" in c:
        maximo = {1: 30, 2: 12, 3: 5}.get(nivel, 0)
        c["supuestos"] = _supuestos_unicos(c["supuestos"])[-maximo:] if maximo else []
    if "preguntas_cerradas" in c:
        maximo = 20 if nivel == 1 else 10
        c["preguntas_cerradas"] = [_recortar_textos(q, 150) for q in c["preguntas_cerradas"][-maximo:]]
    if "decisiones_del_cliente" in c:
        c["decisiones_del_cliente"] = _recortar_textos(c["decisiones_del_cliente"][-12:], 300)
    if nivel >= 2:
        c = _sin_claves(c, _CLAVES_PRESCINDIBLES)
    if nivel >= 3:
        citables = {
            str(f.get("id")): f for f in contexto.get("fuentes_de_pruebas") or []
            if isinstance(f, dict) and f.get("tipo") not in _FUENTES_RECORTABLES
        }
        c = _recortar_textos(c, 240 if nivel == 3 else 120)
        # T146: Salud Familiar (4-dic): en un proyecto grande el contexto de Pruebas llegaba a este nivel y los
        # criterios de los requisitos quedaban cortados con «…». La IA no podía citarlos tal cual y dejaba sin
        # prueba el enlace QR de RF-06 («el texto del criterio no se ve completo»). Lo que se cita va entero.
        if citables and "fuentes_de_pruebas" in c:
            c["fuentes_de_pruebas"] = [
                citables.get(str(f.get("id")), f) if isinstance(f, dict) else f for f in c["fuentes_de_pruebas"]
            ]
    return c


# Fuentes de pruebas que se pueden acortar: las de otras etapas (sirven para errores y permisos) y las respuestas.
_FUENTES_RECORTABLES = {"endpoint", "pantalla", "respuesta"}


NIVELES_DE_RECORTE = 5


def construir_mensajes(
    proyecto: Proyecto, etapa: Etapa, mensaje_usuario: str, max_turnos: int = 8, agente: Agente | None = None,
    presupuesto: int | None = None, ajustar=None,
) -> list[dict]:
    """`ajustar` (T139) recibe el contexto y devuelve el que se envía (por ejemplo, solo una parte de las fuentes)."""
    agente = agente or agentes.agente_de_turno(etapa)
    completo = contexto_proyecto(proyecto, etapa, agente)
    if ajustar is not None:
        completo = ajustar(completo)
    presupuesto = presupuesto or presupuesto_tokens()
    sistema = construir_sistema(etapa, agente)
    turnos = [max_turnos, min(max_turnos, 4), min(max_turnos, 2), 0, 0, 0]
    for nivel in range(NIVELES_DE_RECORTE + 1):
        contexto = json.dumps(acortar_contexto(completo, nivel), ensure_ascii=False, separators=(",", ":"))
        final = f"CONTEXTO DEL PROYECTO (JSON):\n{contexto}\n\nMENSAJE DEL USUARIO:\n{mensaje_usuario}"
        mensajes = [*_historial(proyecto, etapa, turnos[nivel]), {"role": "user", "content": final}]
        if estimar_tokens(sistema, *(m["content"] for m in mensajes)) <= presupuesto:
            break
    return mensajes


def construir_inicio(proyecto: Proyecto, campos: set[str] | None, cupo: int) -> tuple[str, list[dict]]:
    """Sistema y mensajes del primer turno (T125), más cortos que los de un turno normal.

    El proyecto recién creado no tiene historial, preguntas, supuestos ni etapas aprobadas, así que el contexto
    lleva solo la idea, el cupo de preguntas y la descripción de los campos que este turno puede llenar
    (`campos`, los de respaldo.CAMPOS_INICIO): los otros 14 se descartarían igual. El formato del mensaje es el
    de siempre («CONTEXTO DEL PROYECTO (JSON)» y «MENSAJE DEL USUARIO»).
    """
    descripciones = descripcion_campos(ARTEFACTOS[Etapa.PRODUCTO])
    contexto = {
        "nombre_proyecto": proyecto.nombre,
        "idea_inicial": proyecto.idea_inicial,
        "etapa_actual": Etapa.PRODUCTO.value,
        # T158: con una idea detallada (`campos` None) van todos los campos de Producto.
        "campos_del_artefacto": {nombre: texto for nombre, texto in descripciones.items() if campos is None or nombre in campos},
        "cupo_preguntas_nuevas": cupo,
    }
    texto = json.dumps(contexto, ensure_ascii=False, separators=(",", ":"))
    instruccion = INSTRUCCION_INICIAR if campos is not None else INSTRUCCION_INICIAR_DETALLADA
    final = f"CONTEXTO DEL PROYECTO (JSON):\n{texto}\n\nMENSAJE DEL USUARIO:\n{instruccion}"
    return SISTEMA_INICIO, [{"role": "user", "content": final}]


def construir_consulta_cobertura(proyecto: Proyecto, falta, sin_orientacion) -> tuple[str, list[dict]]:
    """T129: sistema y mensaje de la consulta corta de cobertura (ver Orquestador._cobertura).

    Lleva solo lo necesario para escribir una buena pregunta: la idea, lo que ya dice el producto (recortado),
    las respuestas que dio el usuario en Producto, la falta y las preguntas sin orientación."""
    from ideator.orquestador import cobertura

    # Solo lo que da las palabras del producto (para escribir la pregunta como la diría el usuario); el resto del
    # artefacto no hace falta y alargaría la consulta (con Qwen en el notebook, ~60 tokens de entrada por segundo).
    artefacto = proyecto.etapas[Etapa.PRODUCTO].artefacto
    producto = {
        clave: artefacto.get(clave) for clave in ("nombre_producto", "resumen", "problema", "contexto")
        if artefacto.get(clave)
    }
    if usuarios := [u.get("nombre") for u in artefacto.get("usuarios") or [] if isinstance(u, dict) and u.get("nombre")]:
        producto["usuarios"] = usuarios
    contexto: dict = {
        "idea_inicial": proyecto.idea_inicial,
        "producto": producto,
        "preguntas_respondidas": [
            {"id": p.id, "texto": p.texto, "respuesta": (p.respuesta or "")[:200]}
            for p in cobertura.preguntas_respondidas(proyecto, maximo=8)
        ],
    }
    if falta is not None:
        contexto["falta"] = {"campo": falta.campo, "que_falta": falta.que_falta}
    if sin_orientacion:
        contexto["sin_orientacion"] = [{"id": p.id, "texto": p.texto} for p in sin_orientacion]
    texto = json.dumps(contexto, ensure_ascii=False, separators=(",", ":"))
    return SISTEMA_COBERTURA, [{"role": "user", "content": f"CONTEXTO (JSON):\n{texto}"}]


def construir_mensajes_preparacion(proyecto: Proyecto) -> list[dict]:
    etapas = {
        e.value: _sin_vacios(proyecto.etapas[e].artefacto)
        for e in ORDEN_ETAPAS
        if e != Etapa.REVISION
    }
    datos = {
        "idea_inicial": proyecto.idea_inicial,
        "etapas": etapas,
        "supuestos": supuestos_para_la_ia(proyecto),
        # T117: lo que los chequeos automáticos de coherencia entre etapas encontraron (sin bloquear).
        "advertencias": [p.descripcion for p in verificar_todo(proyecto) if p.severidad == "advertencia"][:15],
        "preguntas_ya_respondidas": [
            {"texto": p.texto, "respuesta": p.respuesta} for p in proyecto.preguntas if p.respuesta
        ],
        # T108: también los mensajes libres del cliente, para que la auditoría no los pase por alto.
        "mensajes_del_cliente": [
            d["mensaje"] for d in decisiones_del_cliente(proyecto, Etapa.REVISION) if "mensaje" in d
        ],
    }
    # T137: la auditoría final lleva toda la especificación; también se ajusta al presupuesto de contexto.
    presupuesto = presupuesto_tokens()
    for nivel in range(NIVELES_DE_RECORTE + 1):
        recortado = acortar_contexto(datos, nivel)
        if nivel >= 2:
            recortado["preguntas_ya_respondidas"] = _recortar_textos(recortado["preguntas_ya_respondidas"][-25:], 200)
            recortado["mensajes_del_cliente"] = _recortar_textos(recortado["mensajes_del_cliente"][-12:], 300)
        texto = json.dumps(recortado, ensure_ascii=False, separators=(",", ":"))
        if estimar_tokens(SISTEMA_PREPARACION, texto) <= presupuesto:
            break
    return [{"role": "user", "content": f"ESPECIFICACIÓN APROBADA (JSON):\n{texto}"}]
