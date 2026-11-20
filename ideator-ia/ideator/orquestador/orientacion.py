"""Orientaciones sin marcas ni servicios inventados (T68).

En la prueba real, la orientación de una pregunta sobre el origen de los datos de un comparador de
farmacias decía «lo habitual es integrar con APIs de terceros (como Groupon o agregadores locales)».
Groupon no tiene relación con farmacias: el modelo chico rellena los ejemplos con nombres que conoce.
En la etapa Producto la orientación habla del negocio del usuario, así que una marca, empresa o servicio
que el usuario no nombró es casi siempre un ejemplo inventado que lo puede confundir.

Qué se hace con una orientación de Producto:
- Si el nombre propio desconocido está dentro de un paréntesis («(como Groupon o ...)»), se quita solo
  el paréntesis y la orientación queda con su idea general.
- Si aparece fuera de un paréntesis, la orientación completa se descarta: es opcional y la pregunta se
  entiende sin ella.

Un nombre propio es una palabra con mayúscula inicial que no empieza una oración. No cuentan las siglas
(API, MVP, SSO), las plataformas (Android, iOS, web) ni lo que el usuario escribió (Santiago, Salcobrand).
En las etapas técnicas no se aplica: ahí nombrar PostgreSQL o React es justamente la orientación.
"""

from __future__ import annotations

import re

from ideator.esquemas.comunes import Etapa
from ideator.orquestador.respaldo import normalizar

ETAPAS_SIN_MARCAS = {Etapa.PRODUCTO}

# Plataformas y términos genéricos que pueden aparecer con mayúscula en una orientación de Producto.
PERMITIDOS = {
    "android", "ios", "iphone", "ipad", "windows", "linux", "macos", "mac", "web", "internet", "app",
    "apps", "excel", "email", "pdf", "chile",
}

_PALABRA = re.compile(r"[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñü0-9]+")
_PARENTESIS = re.compile(r"\s*\([^()]*\)")
_INICIO_ORACION = re.compile(r"(^|[.!?:¿¡«\"“]\s*)$")


def _es_sigla(palabra: str) -> bool:
    return bool(re.match(r"^[A-ZÁÉÍÓÚÑ]{2,}", palabra))


def nombres_desconocidos(texto: str, textos_usuario: list[str]) -> list[str]:
    """Nombres propios del texto que el usuario nunca escribió."""
    del_usuario = set(" ".join(textos_usuario).split())
    encontrados = []
    for coincidencia in _PALABRA.finditer(texto):
        palabra = coincidencia.group()
        if _INICIO_ORACION.search(texto[: coincidencia.start()]) or _es_sigla(palabra):
            continue
        clave = normalizar(palabra)
        if clave in PERMITIDOS or clave in del_usuario:
            continue
        encontrados.append(palabra)
    return encontrados


def limpiar_orientacion(sugerencia: str | None, textos_usuario: list[str]) -> tuple[str | None, list[str]]:
    """Devuelve (orientación limpia o None, nombres que se quitaron)."""
    texto = (sugerencia or "").strip()
    if not texto:
        return None, []
    quitados: list[str] = []

    def sin_parentesis(m: re.Match) -> str:
        nombres = nombres_desconocidos(m.group(), textos_usuario)
        if nombres:
            quitados.extend(nombres)
            return ""
        return m.group()

    texto = _PARENTESIS.sub(sin_parentesis, texto).strip()
    restantes = nombres_desconocidos(texto, textos_usuario)
    if restantes:
        return None, quitados + restantes
    return texto, quitados
