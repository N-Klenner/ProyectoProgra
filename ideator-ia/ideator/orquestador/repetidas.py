"""T137 (error 12): una pregunta nueva que se parece a una ya respondida.

Caso real (Lavandería, 22-11): en Arquitectura la IA preguntó «¿Los empleados deben poder ver el historial
completo de cambios de estado…?» (P-019) y «¿La dueña vea un resumen de todos los pedidos activos…?» (P-020),
que ya se habían respondido en Frontend (P-015 y P-017). La clienta tuvo que escribir «eso ya lo respondí».

Por qué volvía: el programa solo descartaba una pregunta IDÉNTICA a otra de la MISMA etapa (T60); con otras
palabras, o de otra etapa, pasaba. Medido con las 20 preguntas de la corrida, comparar palabras no alcanza para
borrarla sin riesgo: «¿Los empleados necesitan crear una cuenta…?» se parece tanto a «¿Los vecinos necesitan crear
una cuenta…?» como P-019 a P-015, y la primera sí era una pregunta nueva. Por eso no se borra: se le muestra al
cliente la respuesta que ya dio y una opción «Igual que en P-015», que con un clic responde con esa respuesta.
"""

from __future__ import annotations

import re
from collections import Counter

from ideator.esquemas.comunes import EstadoPregunta, Pregunta
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador.documentos import _raices

# Dos preguntas «del mismo tema»: comparten al menos 4 palabras poco comunes en el proyecto y su parecido
# (palabras en común sobre palabras en total) llega a 0,3. Una palabra es común si está en 3 o más preguntas
# («pedido», «vecino», «pasa si»): no distingue un tema de otro.
PALABRAS_EN_COMUN = 4
PARECIDO = 0.3
VECES_COMUN = 3
LARGO_RESPUESTA = 160

_IGUAL_QUE = re.compile(r"^\s*igual que en (P-\d+)\b\.?\s*$", re.IGNORECASE)


def _respondidas(proyecto: Proyecto) -> list[Pregunta]:
    return [
        q for q in proyecto.preguntas
        if q.estado == EstadoPregunta.RESPONDIDA and (q.respuesta or "").strip() and q.origen != "contradiccion"
    ]


def parecida_respondida(proyecto: Proyecto, texto: str) -> Pregunta | None:
    """La pregunta ya respondida (de cualquier etapa) que trata lo mismo que `texto`, o None."""
    previas = _respondidas(proyecto)
    if not previas:
        return None
    veces = Counter(r for q in proyecto.preguntas for r in _raices(q.texto))
    comunes = {r for r, n in veces.items() if n >= VECES_COMUN}
    propias = _raices(texto) - comunes
    mejor, mejor_parecido = None, 0.0
    for q in previas:
        otras = _raices(q.texto) - comunes
        juntas = propias & otras
        parecido = len(juntas) / max(len(propias | otras), 1)
        if len(juntas) >= PALABRAS_EN_COMUN and parecido >= PARECIDO and parecido > mejor_parecido:
            mejor, mejor_parecido = q, parecido
    return mejor


def avisar_si_ya_se_respondio(proyecto: Proyecto, pregunta: Pregunta) -> Pregunta | None:
    """Si la pregunta nueva se parece a una respondida, le agrega la respuesta anterior y la opción de repetirla."""
    previa = parecida_respondida(proyecto, pregunta.texto)
    if previa is None or previa.id == pregunta.id:
        return None
    respuesta = " ".join((previa.respuesta or "").split())
    if len(respuesta) > LARGO_RESPUESTA:
        respuesta = respuesta[: LARGO_RESPUESTA - 1].rstrip() + "…"
    aviso = f"Ya respondiste algo parecido en {previa.id}: «{respuesta}». Si vale lo mismo, elige «Igual que en {previa.id}»."
    pregunta.sugerencia = f"{aviso} {pregunta.sugerencia}" if pregunta.sugerencia else aviso
    opcion = f"Igual que en {previa.id}"
    if opcion not in pregunta.opciones:
        pregunta.opciones = [opcion, *pregunta.opciones]
    proyecto.registrar("pregunta_parecida", f"{pregunta.id} se parece a {previa.id}, ya respondida", pregunta.etapa)
    return previa


def expandir_igual_que(proyecto: Proyecto, texto: str) -> str:
    """«Igual que en P-015» → «Igual que en P-015: <lo que se respondió ahí>», para que la IA y los documentos lo
    tengan escrito y no solo el número."""
    m = _IGUAL_QUE.match(texto or "")
    if not m:
        return texto
    previa = proyecto.pregunta(m.group(1).upper())
    if previa is None or not (previa.respuesta or "").strip():
        return texto
    return f"Igual que en {previa.id}: {previa.respuesta.strip()}"
