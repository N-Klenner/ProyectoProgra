"""Contradicciones reales: dos afirmaciones del usuario que chocan (T73).

En la prueba de Nico, la IA abrió P-004 «Contradicción: El usuario reafirma el problema de comparar precios
y verificar stock, lo cual ya estaba registrado. No hay contradicción real, solo confirmación.», con la
sugerencia «No requiere acción correctiva.». La propia IA decía que no era una contradicción, pero quedó
como pregunta abierta (y bloqueante) que el usuario no entendía.

Desde T73 la IA debe citar en «antes» lo que ya estaba decidido y en «ahora» lo nuevo que choca con eso.
Se descarta, sin preguntarle nada al usuario, la contradicción que:
- la misma IA descarta en su texto («no hay contradicción», «solo confirmación», «no requiere acción»…);
- no trae las dos afirmaciones;
- trae dos afirmaciones que dicen lo mismo (una confirmación no es un choque).
Queda en la auditoría como `contradiccion_descartada`, con el motivo.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from ideator.esquemas.respuestas import ContradiccionDetectada

# Frases con que la IA dice que lo que reporta no es una contradicción. Se comparan sin tildes ni mayúsculas.
_DESCARTE = re.compile(
    r"\b("
    r"no (hay|existe|es|se trata de|representa|constituye) (una |ninguna )?(contradiccion|conflicto|inconsistencia)"
    r"|sin (contradiccion|conflicto)"
    r"|ninguna contradiccion"
    r"|(solo|solamente|simplemente|unicamente)( es)? (una )?(confirmacion|reafirmacion|aclaracion|repeticion)"
    r"|es (una )?(confirmacion|reafirmacion)"
    r"|no requiere (ninguna )?(accion|cambio|correccion)"
    r")\b"
)

# Dos afirmaciones con este parecido (0 a 1) o más se consideran la misma.
PARECIDO_MAXIMO = 0.85

# Largo máximo de una afirmación para usarla como opción de respuesta.
LARGO_OPCION = 90


def _simple(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\W+", " ", sin_tildes.lower()).strip()


def motivo_descarte(c: ContradiccionDetectada) -> str | None:
    """Por qué la contradicción no es real, o None si hay que preguntársela al usuario."""
    if _DESCARTE.search(_simple(f"{c.descripcion} {c.sugerencia or ''}")):
        return "la misma IA dice que no es una contradicción"
    antes, ahora = _simple(c.antes), _simple(c.ahora)
    if not antes or not ahora:
        return "no cita las dos afirmaciones que chocan"
    if antes in ahora or ahora in antes or SequenceMatcher(None, antes, ahora).ratio() >= PARECIDO_MAXIMO:
        return "las dos afirmaciones dicen lo mismo"
    return None


def detalle(c: ContradiccionDetectada) -> str:
    """Lo que se muestra bajo la contradicción: las dos afirmaciones y, si viene, la sugerencia de la IA."""
    texto = f"Antes: «{c.antes.strip()}». Ahora: «{c.ahora.strip()}»."
    sugerencia = (c.sugerencia or "").strip()
    return f"{texto} {sugerencia}" if sugerencia else texto


def opciones(c: ContradiccionDetectada) -> list[str]:
    """Una opción por afirmación, para elegir con un clic cuál vale."""
    antes, ahora = c.antes.strip().rstrip("."), c.ahora.strip().rstrip(".")
    if len(antes) <= LARGO_OPCION and len(ahora) <= LARGO_OPCION:
        return [f"Vale lo anterior: {antes}", f"Vale lo nuevo: {ahora}"]
    return ["Vale lo anterior", "Vale lo nuevo"]
