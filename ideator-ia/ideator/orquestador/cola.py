"""Fila de preguntas: ThinkIT muestra una sola pregunta a la vez (T72).

Pedido por Nico: «que el programa solo sea capaz de entregar una pregunta a la vez», y que la IA «piense
en 3 preguntas pero las muestre de a 1 en orden». Se eligió que la siguiente aparezca cuando la IA termina
de registrar la respuesta (sin procesamiento en segundo plano).

Reglas:
- Las preguntas abiertas de una etapa (en la Revisión, de todas las etapas) forman una fila. Solo la
  primera está «en pantalla»; las demás esperan su turno.
- El orden se calcula siempre igual, así que no se guarda en la base: primero las contradicciones, después
  las bloqueantes y después el resto; dentro de cada grupo, en el orden en que se crearon (por código).
- La IA mantiene la fila con hasta MAX_FILA preguntas: en cada turno solo puede agregar las que faltan
  (`cupo`). Si propone más, se guardan las más prioritarias y el resto se omite (queda en la auditoría como
  `pregunta_omitida`). La IA las vuelve a ver en el checklist y las pregunta cuando haya cupo.
- Las contradicciones y las preguntas de la auditoría final no cuentan para ese cupo: entran a la fila
  aunque esté llena, para no perder un choque entre decisiones ni un dato que piden los documentos.
- En cada turno la IA revisa la fila y retira las preguntas que ya no aplican (`preguntas_retiradas`):
  quedan descartadas con la respuesta «Ya no aplica: …».
"""

from __future__ import annotations

import re

from ideator.esquemas.comunes import EstadoPregunta, Etapa, Pregunta
from ideator.esquemas.proyecto import Proyecto

# Preguntas que la IA mantiene preparadas: una en pantalla y dos esperando.
MAX_FILA = 3

# Respuesta que queda en una pregunta que la IA retiró de la fila.
PREFIJO_RETIRADA = "Ya no aplica"

# Orden de prioridad de los campos de Producto (el mismo de PRIORIDADES_PRODUCTO en textos.py). Sirve para
# elegir cuáles guardar cuando la IA propone más preguntas que el cupo. Un campo que no está va al final.
PRIORIDAD_CAMPOS_PRODUCTO = (
    ("problema", "resumen", "contexto"),
    ("usuarios",),
    ("seguridad",),  # cuentas e inicio de sesión
    ("integraciones",),  # de dónde salen los datos
    ("reglas_negocio",),  # transacciones
    ("plataformas",),
    # T107: el resto de lo que exige el checklist, antes del nombre (que va al final).
    ("resultados_esperados",),
    ("mvp_incluye", "mvp_excluye"),
    ("recorrido_principal",),
    ("requisitos_funcionales",),
    ("definiciones",),
    ("casos_borde",),
    ("nombre_producto",),
)


def en_alcance(pregunta: Pregunta, etapa: Etapa) -> bool:
    """Si la pregunta se ve desde esta etapa: las de la misma etapa, o todas en la Revisión."""
    return etapa == Etapa.REVISION or pregunta.etapa == etapa


def _numero(pregunta: Pregunta) -> int:
    encontrado = re.search(r"\d+", pregunta.id)
    return int(encontrado.group()) if encontrado else 0


def _grupo(pregunta: Pregunta) -> int:
    if pregunta.origen == "contradiccion":
        return 0
    if pregunta.bloqueante:
        return 1
    return 2


def fila(proyecto: Proyecto, etapa: Etapa) -> list[Pregunta]:
    """Preguntas abiertas que se ven desde la etapa, en el orden en que se mostrarán."""
    abiertas = [p for p in proyecto.preguntas if p.estado == EstadoPregunta.ABIERTA and en_alcance(p, etapa)]
    return sorted(abiertas, key=lambda p: (_grupo(p), _numero(p)))


def en_pantalla(proyecto: Proyecto, etapa: Etapa) -> Pregunta | None:
    """La única pregunta que se muestra ahora, o None si no hay ninguna abierta."""
    abiertas = fila(proyecto, etapa)
    return abiertas[0] if abiertas else None


def cupo(proyecto: Proyecto, etapa: Etapa) -> int:
    """Cuántas preguntas nuevas puede agregar la IA en este turno."""
    return max(0, MAX_FILA - len(fila(proyecto, etapa)))


def _rango_campo(etapa: Etapa, campo: str | None) -> int:
    if etapa != Etapa.PRODUCTO or not campo:
        return 0
    nombre = campo.split(".")[-1].strip().lower()
    for indice, grupo in enumerate(PRIORIDAD_CAMPOS_PRODUCTO):
        if nombre in grupo:
            return indice
    return len(PRIORIDAD_CAMPOS_PRODUCTO)


def ordenar_propuestas(etapa: Etapa, propuestas: list, es_bloqueante) -> list:
    """Ordena las preguntas que propuso la IA: primero la bloqueante válida, después según el orden de
    prioridad de la etapa (en Producto, PRIORIDAD_CAMPOS_PRODUCTO) y, a igualdad, en el orden de la IA."""
    claves = [
        (not es_bloqueante(p), _rango_campo(etapa, getattr(p, "campo_afectado", None)), i)
        for i, p in enumerate(propuestas)
    ]
    return [propuestas[i] for *_, i in sorted(claves)]


def es_retirada(pregunta: Pregunta) -> bool:
    return pregunta.estado == EstadoPregunta.DESCARTADA and (pregunta.respuesta or "").startswith(PREFIJO_RETIRADA)
