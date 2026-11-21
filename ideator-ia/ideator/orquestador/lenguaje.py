"""Qué se le pregunta al usuario en la Revisión final y qué queda como supuesto (T87).

En la prueba real con Claude la auditoría final preguntó «¿Qué semillas y comportamiento ante robots.txt
se usan?», con opciones del tipo «Semillas de ejemplo (2 farmacias, ~20 sucursales, ~30 remedios)...».
Es un detalle de implementación: el usuario no sabe responderlo y la IA implementadora lo puede decidir
con la convención habitual. Estas reglas lo detectan sin IA para que se registre como supuesto declarado
en vez de convertirse en pregunta.
"""

from __future__ import annotations

import re

# Preguntas nuevas de la IA (no estructurales) que la auditoría puede hacer en cada ejecución y en total.
# Pasado el tope, los vacíos que quedan se registran como supuestos: la Revisión debe cerrar, no abrir
# una entrevista nueva.
MAX_PREGUNTAS_AUDITORIA = 3
MAX_PREGUNTAS_AUDITORIA_TOTAL = 5

# Palabras que delatan un detalle de implementación. Se buscan en la pregunta y en sus opciones.
_JERGA = re.compile(
    r"robots\.txt|\bsemillas?\b|\bseed|\bpar[aá]metros?\b|variables? de entorno|\bcolumnas?\b|"
    r"\b[ií]ndices?\b|\bpaginaci[oó]n\b|\bpaginad|\bendpoints?\b|\bAPI\b|\bJSON\b|\bURLs?\b|\bHTTPS?\b|"
    r"\bSQL\b|\bFK\b|clave for[aá]nea|clave primaria|\bmigraci[oó]n|\besquema\b|\btimeouts?\b|"
    r"tiempo de espera|\breintentos?\b|health ?check|\bdocker|\bcontenedor|\bcach[eé]\b|\btokens?\b|"
    r"\bcron\b|\bscraping\b|\bscraper|\bextractor|\bregex|\bUTC\b|\bISO[ -]?\d|\bUUID|\bCORS\b|"
    r"\blogs?\b|\bnull\b|\bbackend\b|\bfrontend\b|\bEP-\d|\bPANT-\d|`",
    re.IGNORECASE,
)
# Identificadores de código: nombres_con_guion_bajo o camelCase.
_IDENTIFICADOR = re.compile(r"\b[a-zñ]+_[a-zñ0-9_]+\b|\b[a-z]+[A-Z][a-zA-Z]+\b")


def es_tecnica(texto: str, opciones: list[str] | None = None) -> bool:
    """True si la pregunta (o alguna de sus opciones) trata un detalle de implementación."""
    for parte in [texto, *(opciones or [])]:
        if _JERGA.search(parte or "") or _IDENTIFICADOR.search(parte or ""):
            return True
    return False


def _frase(texto: str) -> str:
    texto = " ".join((texto or "").split()).strip()
    return texto if not texto or texto[-1] in ".!?" else f"{texto}."


def supuesto_de_vacio(descripcion: str, sugerencia: str | None, opciones: list[str] | None) -> str:
    """Texto del supuesto con que se cierra un vacío que no se pregunta: qué faltaba y qué se asume."""
    decision = (sugerencia or "").strip() or next((o.strip() for o in opciones or [] if o.strip()), "")
    asumido = _frase(decision) if decision else "Se usa la convención habitual para un proyecto así."
    texto = f"{_frase(descripcion)} Se asume: {asumido}" if descripcion.strip() else f"Se asume: {asumido}"
    return texto[:1000]


MARCA_SIN_RESPUESTA = "Sin respuesta del equipo a"


def supuesto_de_pregunta(pregunta: str, sugerencia: str | None, opciones: list[str] | None) -> str:
    """Supuesto con que se cierra una pregunta que nadie respondió (T117).

    Antes el supuesto repetía la pregunta tal cual («¿Qué mensaje se muestra…? Se asume: …») y el documento
    la mezclaba con los supuestos de la IA y con las decisiones del equipo. Ahora dice que fue una pregunta
    sin respuesta, de qué trataba y qué se asume."""
    tema = " ".join((pregunta or "").split()).strip("¿? ")
    tema = tema[:1].lower() + tema[1:] if tema else "un punto sin definir"
    decision = (sugerencia or "").strip() or next((o.strip() for o in opciones or [] if o.strip()), "")
    asumido = _frase(decision) if decision else "Se usa la convención habitual para un proyecto así."
    return f"{MARCA_SIN_RESPUESTA} «{tema}». Se asume: {asumido}"[:1000]
