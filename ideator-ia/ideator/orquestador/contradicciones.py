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

T110. En la prueba de Nico (21-11) la IA abrió P-004 «Contradicción: El usuario confirma que los datos se
obtienen automáticamente ('saque esa información solo'), lo cual es consistente con la idea inicial…», con
«antes» = «No hay contradicción detectada. La respuesta del usuario refuerza el enfoque…» y «ahora» =
«Confirmación de extracción automática…». Pasó el filtro porque la IA lo decía con otras palabras («es
consistente con») y porque su conclusión estaba en «antes», que no se revisaba. Ahora también se descarta:
- la que la IA describe como consistente, coherente o compatible con lo anterior (sin un «no» delante);
- la que en «antes» o en «ahora» trae el análisis de la IA («no hay contradicción…») en vez de una
  afirmación. Esas dos citas deben ser lo decidido y lo nuevo, no una conclusión.
Una cita que empieza con «Confirmación de…» no se descarta sola, porque puede ser una función real (por
ejemplo «Confirmación de reserva por correo»).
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
    # T110: la IA dice con otras palabras que no hay choque. El «(?<!no )» deja pasar «no es consistente».
    r"|(?<!no )(es|son|resulta|resultan|sigue siendo|siguen siendo|seria|queda) (totalmente |completamente |plenamente |muy )?"
    r"(consistente|consistentes|coherente|coherentes|compatible|compatibles)"
    r"|(?<!no )(concuerda|concuerdan|esta alineado|esta alineada|va en linea|en linea) con"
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
    if any(_DESCARTE.search(cita) for cita in (antes, ahora)):
        return "«antes» o «ahora» traen el análisis de la IA, no dos afirmaciones que chocan"
    if antes in ahora or ahora in antes or SequenceMatcher(None, antes, ahora).ratio() >= PARECIDO_MAXIMO:
        return "las dos afirmaciones dicen lo mismo"
    return None


def detalle(c: ContradiccionDetectada) -> str:
    """Lo que se muestra bajo la contradicción: las dos afirmaciones y, si viene, la sugerencia de la IA."""
    texto = f"Antes: «{legible(c.antes.strip())}». Ahora: «{legible(c.ahora.strip())}»."
    sugerencia = legible((c.sugerencia or "").strip())
    return f"{texto} {sugerencia}" if sugerencia else texto


def opciones(c: ContradiccionDetectada) -> list[str]:
    """Una opción por afirmación, para elegir con un clic cuál vale."""
    antes, ahora = legible(c.antes.strip()).rstrip("."), legible(c.ahora.strip()).rstrip(".")
    if len(antes) <= LARGO_OPCION and len(ahora) <= LARGO_OPCION:
        return [f"Vale lo anterior: {antes}", f"Vale lo nuevo: {ahora}"]
    return ["Vale lo anterior", "Vale lo nuevo"]


# ---------------------------------------------------------------------------
# T137 (error 12): sin jerga, y sin preguntar la corrección que el cliente acaba de pedir
# ---------------------------------------------------------------------------
# Caso real (Lavandería, 22-11): P-014 «Contradicción: El artefacto decía 'Sistema asigna fecha y franja horaria' y
# ahora el usuario dice que el vecino elige la franja», bloqueante, justo después de que la clienta pidió esa
# corrección. Y el detalle mostraba «recorrido_principal: ['El sistema asigna…']».

# «campo_con_guion: ['a', 'b']» o «campo_con_guion = ["a"]».
_CAMPO_CON_LISTA = re.compile(r"\b([a-z]+(?:_[a-z]+)+)\s*[:=]\s*\[([^\]]*)\]")
_CAMPO_SUELTO = re.compile(r"\b([a-z]+(?:_[a-z]+)+)\b")
_ARTEFACTO = (
    (re.compile(r"\b(en|de|a) el artefacto\b", re.IGNORECASE), lambda m: f"{m.group(1)} lo definido"),
    (re.compile(r"\bdel artefacto\b", re.IGNORECASE), lambda m: "de lo definido"),
    (re.compile(r"\bal artefacto\b", re.IGNORECASE), lambda m: "a lo definido"),
    (re.compile(r"\b(el|un) artefacto\b", re.IGNORECASE), lambda m: "Lo definido" if m.group(1)[0].isupper() else "lo definido"),
    (re.compile(r"\bartefactos?\b", re.IGNORECASE), lambda m: "lo definido"),
)


def legible(texto: str) -> str:
    """El texto de una pregunta en palabras del cliente: sin nombres de campo ni «artefacto»."""
    from ideator.diferencias import nombre_campo
    from ideator.esquemas.artefactos import ARTEFACTOS

    if not texto:
        return texto
    campos = {c for m in ARTEFACTOS.values() for c in m.model_fields}

    def lista(m: re.Match) -> str:
        elementos = [e.strip().strip("'\"").strip() for e in m.group(2).split("',")]
        elementos = [e.strip("'\" ") for e in elementos if e.strip("'\" ")]
        return f"{nombre_campo(m.group(1))}: " + ", ".join(f"«{e}»" for e in elementos)

    salida = _CAMPO_CON_LISTA.sub(lista, texto)
    salida = _CAMPO_SUELTO.sub(lambda m: nombre_campo(m.group(1)).lower() if m.group(1) in campos else m.group(0), salida)
    for patron, cambio in _ARTEFACTO:
        salida = patron.sub(cambio, salida)
    return salida


# Lo que dijo el cliente en este mensaje cubre «ahora» (fracción de sus palabras con contenido).
COBERTURA_DEL_MENSAJE = 0.6
# El mensaje pide corregir algo (sin tildes ni mayúsculas). Sin esto, «Mostrar también sin stock» frente a una regla
# que el equipo escribió a mano sigue siendo un choque que se pregunta.
_PIDE_CORREGIR = re.compile(
    r"\b(corrig|correg|cambi|en vez de|en lugar de|ya no\b|equivoc|esta mal|estan mal|en realidad|reemplaz"
    r"|no es\b|no son\b|sino\b|no va\b|no van\b)"
)


def correccion_del_mismo_mensaje(c: ContradiccionDetectada, mensaje: str | None, textos_previos: list[str]) -> bool:
    """True si el cliente pide corregir algo en este mismo mensaje, «ahora» es lo que pide y «antes» no lo dijo él (lo escribió la IA en
    lo definido): es una corrección, no un choque entre dos cosas que dijo el cliente. Se aplica, no se pregunta.
    Si «antes» sí lo dijo el cliente en otro momento, se sigue preguntando cuál vale (T73)."""
    from ideator.orquestador.documentos import _raices

    if not (mensaje or "").strip() or not c.ahora.strip() or not _PIDE_CORREGIR.search(_simple(mensaje)):
        return False
    ahora = _raices(c.ahora)
    if not ahora or len(ahora & _raices(mensaje)) / len(ahora) < COBERTURA_DEL_MENSAJE:
        return False
    antes = _raices(c.antes)
    if not antes:
        return True
    return not any(len(antes & _raices(t)) / len(antes) >= COBERTURA_DEL_MENSAJE for t in textos_previos)
