"""Listas de pasos sin numeración doble (T113).

En la prueba de Nico (21-11) el recorrido principal se veía «1. 1. El usuario busca…», «2. 2. La app
muestra…»: la IA escribió el número dentro de cada paso, y la interfaz y el documento agregan el suyo.

`sin_numeracion` quita el número del texto solo si TODOS los elementos de la lista empiezan con su número en
orden (1, 2, 3…), con formatos como «1.», «1)», «1 -», «1:» o «Paso 1:». Si la lista no está numerada así
(por ejemplo, un solo elemento que empieza con «2 horas…»), no se toca.
"""

from __future__ import annotations

import re

_NUMERO = re.compile(r"^\s*(?:paso\s+)?(\d{1,3})\s*(?:[.):\-–]|\s-)\s*(?=\S)", re.IGNORECASE)


_LINEA_NUMERADA = re.compile(r"\n(?=\s*(?:paso\s+)?\d{1,3}\s*(?:[.):\-–]|\s-)\s*\S)", re.IGNORECASE)


def _clave(texto: str) -> str:
    return re.sub(r"\W+", " ", texto.lower()).strip()


def _sin_numero(valor: str) -> str:
    """Quita uno o más números al inicio («1. 1. Construir» → «Construir»)."""
    while (coincidencia := _NUMERO.match(valor)):
        valor = valor[coincidencia.end():]
    return valor


def sin_numeracion(valores):
    if not isinstance(valores, list) or not valores or not all(isinstance(v, str) for v in valores):
        return valores
    if any(_LINEA_NUMERADA.search(v) for v in valores):
        return _pasos_mezclados(valores)
    limpios = []
    for esperado, valor in enumerate(valores, start=1):
        coincidencia = _NUMERO.match(valor)
        if not coincidencia or int(coincidencia.group(1)) != esperado:
            doble = any((m := _NUMERO.match(v)) and _NUMERO.match(v[m.end():]) for v in valores)
            return _pasos_mezclados(valores) if doble else valores
        limpios.append(_sin_numero(valor))
    return limpios


def _pasos_mezclados(valores: list[str]):
    """T136, caso TaskFlow AI (22-11): «1. 1. Construir…» y un séptimo paso que traía la lista completa otra
    vez, con saltos de línea. Si al separar esos pasos TODOS empiezan con número, se quitan los números y los
    pasos repetidos. Si no, la lista queda como está."""
    pasos = [parte.strip() for valor in valores for parte in _LINEA_NUMERADA.split(valor) if parte.strip()]
    if len(pasos) < 2 or not all(_NUMERO.match(p) for p in pasos):
        return valores
    salida, vistos = [], set()
    for paso in pasos:
        texto = _sin_numero(paso).strip()
        if texto and _clave(texto) not in vistos:
            vistos.add(_clave(texto))
            salida.append(texto)
    return salida
