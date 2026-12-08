"""T183: una respuesta que claramente habla de otra pregunta abierta no cierra la pregunta a la que llegó.

Pasa cuando aparece una pregunta nueva mientras el usuario escribe y el cuadro cambia de destino (la pantalla ya
lo evita) o cuando otro cliente responde con el código equivocado. El criterio es conservador para no molestar
en una respuesta normal, que suele no repetir palabras de la pregunta: solo se desvía si la respuesta comparte
al menos 3 raíces de tema con otra pregunta abierta de la etapa y a lo más una con la pregunta respondida
(y siempre 2 más con la otra que con la suya).
"""

from __future__ import annotations

import re

from ideator.esquemas.comunes import Pregunta
from ideator.orquestador.vigencia import _plano

_GENERICAS = {
    "menos", "hasta", "maximo", "minimo", "como", "mayor", "menor", "mucho", "cuando", "debe", "deben", "puede",
    "pueden", "solo", "esta", "este", "estos", "estas", "para", "porque", "pero", "tambien", "todo", "todos",
    "todas", "cada", "otro", "otra", "otros", "otras", "sobre", "entre", "desde", "tiene", "tienen", "hace",
    "hacer", "sistema", "usuario", "usuarios", "aplicacion", "app", "plataforma", "quien", "quienes", "cual",
    "cuales", "cuanto", "cuantos", "cuantas", "donde", "debería", "deberia", "seria", "sera", "algun", "alguna",
    "ninguno", "ninguna", "mismo", "misma", "dato", "datos", "caso", "casos", "vale", "queda", "quedan",
}
MIN_PALABRAS = 8
MIN_COMUNES = 3


def raices(texto: str) -> set[str]:
    palabras = re.findall(r"[a-zñ]{4,}", _plano(texto))
    return {p[:5] for p in palabras if p not in _GENERICAS}


def pregunta_de_la_que_habla(respuesta: str, pregunta: Pregunta, abiertas: list[Pregunta]) -> Pregunta | None:
    """La otra pregunta abierta de la que habla `respuesta`, si es claramente otra; si no, None."""
    if len(respuesta.split()) < MIN_PALABRAS:
        return None
    plano = _plano(respuesta)
    if any(_plano(o).strip() and _plano(o).strip() in plano for o in pregunta.opciones):
        return None
    propias = raices(respuesta)
    con_la_suya = len(propias & raices(f"{pregunta.texto} {pregunta.motivo or ''} {pregunta.campo_afectado or ''}"))
    if con_la_suya > 1:  # una palabra en común puede ser del dominio («paciente»); dos ya son su tema
        return None
    mejor, comunes = None, max(MIN_COMUNES, con_la_suya + 2) - 1
    for otra in abiertas:
        if otra.id == pregunta.id:
            continue
        n = len(propias & raices(f"{otra.texto} {otra.motivo or ''}"))
        if n > comunes:
            mejor, comunes = otra, n
    return mejor
