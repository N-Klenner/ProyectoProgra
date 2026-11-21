"""Mensajes que no se entienden (T105).

Si alguien escribe teclas al azar («adsada», «asdfgh», «????»), ThinkIT responde «Lo siento, no entendí…» y no
registra nada. Hay dos capas, las dos pensadas para NO rechazar nunca un mensaje coherente:

1. `parece_garabato`: un filtro sin IA, muy conservador. Solo marca mensajes cortos (hasta 3 palabras) en los
   que TODAS las palabras parecen teclas al azar: 5 letras o más sin vocales, una sílaba repetida
   («asdasdasd») o letras vecinas de una misma fila del teclado («adsada», «qwerty»). Las siglas en mayúscula (SQL, HTTP), los números, los códigos
   (RF-01, P-007) y las respuestas cortas habituales (sí, no, ok, dale…) nunca cuentan como garabato.
2. La IA marca `entendido: false` cuando no le encuentra sentido al mensaje. Se le hace caso solo si el texto
   del usuario es corto (hasta `MAX_PALABRAS_NO_ENTENDIDO` palabras) y no es una respuesta corta conocida ni
   una de las opciones de la pregunta. Un mensaje largo siempre se procesa normalmente.
"""

from __future__ import annotations

import re
import unicodedata

MENSAJE_NO_ENTENDI = "Lo siento, no entendí tu mensaje. ¿Puedes escribirlo de nuevo con otras palabras?"

# Sobre este largo, aunque la IA diga que no entendió, el mensaje se procesa igual: es muy improbable que un
# texto de varias palabras sea teclas al azar, y Nico pidió no confundir nunca un mensaje coherente.
MAX_PALABRAS_NO_ENTENDIDO = 6
MAX_PALABRAS_GARABATO = 3

# Respuestas cortas válidas, sin tildes y en minúscula. Nunca son garabato y la IA no puede descartarlas.
RESPUESTAS_CORTAS = {
    "si", "no", "ok", "oka", "okey", "okay", "vale", "dale", "listo", "lista", "claro", "bueno", "bien", "ya",
    "nada", "ninguno", "ninguna", "ningun", "todos", "todas", "todo", "ambos", "ambas", "otro", "otra", "obvio",
    "sip", "nop", "nel", "yes", "gracias", "hola", "perfecto", "correcto", "exacto", "seguro", "quizas", "tal",
    "vez", "depende", "nose", "sigue", "siguiente", "continua", "continuar", "adelante", "aprobar", "ninguna",
    "primera", "primero", "segunda", "segundo", "tercera", "tercero", "ultima", "ultimo", "web", "app", "api",
    "android", "ios", "movil", "celular", "pc", "admin", "usuario", "usuarios",
    # Siglas que a veces se escriben en minúscula y no tienen vocales.
    "html", "http", "https", "rrhh", "xml", "crm", "erp", "pwa", "cms", "csv", "pdf", "sql", "ssh", "smtp",
}
# Risas: no aportan, pero tampoco son teclas al azar; la IA decide qué contestar.
_RISA = re.compile(r"^(?:[jh][aeiou]){2,}[jh]?$|^(?:xd)+$|^(?:lo)+l$")

_VOCALES = set("aeiouy")
_FILAS_TECLADO = ("qwertyuiop", "asdfghjklñ", "zxcvbnm")
_POSICION = {letra: (fila, col) for fila, teclas in enumerate(_FILAS_TECLADO) for col, letra in enumerate(teclas)}
_TOKEN = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)


def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn" or c == "̃")


def _normalizar(palabra: str) -> str:
    # Conserva la ñ (n + tilde de la ñ) y quita las demás tildes.
    return unicodedata.normalize("NFC", _sin_tildes(palabra.lower()))


def _vecinas(a: str, b: str) -> bool:
    """True si las dos letras están en la misma fila del teclado, a 1 o 2 teclas de distancia."""
    pa, pb = _POSICION.get(a), _POSICION.get(b)
    if pa is None or pb is None:
        return False
    return pa[0] == pb[0] and abs(pa[1] - pb[1]) <= 2


def _repetida(palabra: str) -> bool:
    """«aaaa», «asdasdasd», «jkjkjk»: una unidad de 1 a 3 letras repetida 3 veces o más."""
    for largo in (1, 2, 3):
        unidad = palabra[:largo]
        veces = len(palabra) // largo
        if veces >= 3 and len(palabra) % largo == 0 and unidad * veces == palabra:
            return largo > 1 or veces >= 4  # «aaa» puede ser un error de tipeo; «aaaa» ya no
    return False


def es_tecleo_al_azar(original: str) -> bool:
    """True si una palabra suelta parece teclas al azar. Pensada para equivocarse hacia el lado de «es válida»."""
    if any(c.isdigit() for c in original) or (original.isupper() and len(original) > 1):
        return False  # números y siglas (SQL, HTTP, RRHH)
    palabra = _normalizar(original)
    if len(palabra) < 4 or palabra in RESPUESTAS_CORTAS or _RISA.match(palabra):
        return False
    if _repetida(palabra):
        return True
    if len(palabra) >= 5 and not (set(palabra) & _VOCALES):
        return True  # «sdfgh», «zxcvb»
    if len(palabra) >= 5:
        # Todas las letras están en una misma fila del teclado y cada una a 1 o 2 teclas de la anterior:
        # «adsada», «qwerty», «asdfg». Las palabras reales casi nunca cumplen esto («desde», «salsa», «falda» no).
        pares = list(zip(palabra, palabra[1:]))
        return all(_vecinas(a, b) or a == b for a, b in pares)
    return False


def palabras(texto: str) -> list[str]:
    return _TOKEN.findall(texto or "")


def parece_garabato(texto: str) -> bool:
    """True solo si el mensaje entero parece teclas al azar (ver el docstring del módulo)."""
    texto = (texto or "").strip()
    if not texto:
        return False
    tokens = palabras(texto)
    if not tokens:
        return True  # solo signos: «???», «...», «!!»
    if len(tokens) > MAX_PALABRAS_GARABATO or re.search(r"\b[A-Za-z]{1,4}-\d+\b", texto):
        return False  # códigos como RF-01 o P-007
    return all(es_tecleo_al_azar(t) for t in tokens)


def se_puede_no_entender(texto: str, opciones: list[str] | None = None) -> bool:
    """Si la IA dice que no entendió, ¿se le hace caso? Solo con textos cortos que no sean respuestas conocidas."""
    tokens = palabras(texto)
    if len(tokens) > MAX_PALABRAS_NO_ENTENDIDO:
        return False
    normal = " ".join(_normalizar(t) for t in tokens)
    if normal in RESPUESTAS_CORTAS or any(t.isdigit() for t in tokens) or re.search(r"\b[A-Za-z]{1,4}-\d+\b", texto or ""):
        return False
    opciones_normales = {" ".join(_normalizar(t) for t in palabras(o)) for o in opciones or []}
    return normal not in opciones_normales
