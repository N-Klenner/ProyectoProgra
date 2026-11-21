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
    ETAPAS, INSTRUCCION_INICIAR, REGLA_ENTENDIDO, SISTEMA_COBERTURA, SISTEMA_INICIO, SISTEMA_PREPARACION,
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
        "supuestos": [s.texto for s in proyecto.supuestos],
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


def construir_mensajes(
    proyecto: Proyecto, etapa: Etapa, mensaje_usuario: str, max_turnos: int = 8, agente: Agente | None = None,
) -> list[dict]:
    agente = agente or agentes.agente_de_turno(etapa)
    contexto = json.dumps(contexto_proyecto(proyecto, etapa, agente), ensure_ascii=False, separators=(",", ":"))
    final = f"CONTEXTO DEL PROYECTO (JSON):\n{contexto}\n\nMENSAJE DEL USUARIO:\n{mensaje_usuario}"
    return [*_historial(proyecto, etapa, max_turnos), {"role": "user", "content": final}]


def construir_inicio(proyecto: Proyecto, campos: set[str], cupo: int) -> tuple[str, list[dict]]:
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
        "campos_del_artefacto": {nombre: texto for nombre, texto in descripciones.items() if nombre in campos},
        "cupo_preguntas_nuevas": cupo,
    }
    texto = json.dumps(contexto, ensure_ascii=False, separators=(",", ":"))
    final = f"CONTEXTO DEL PROYECTO (JSON):\n{texto}\n\nMENSAJE DEL USUARIO:\n{INSTRUCCION_INICIAR}"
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
        "supuestos": [s.texto for s in proyecto.supuestos],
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
    texto = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))
    return [{"role": "user", "content": f"ESPECIFICACIÓN APROBADA (JSON):\n{texto}"}]
