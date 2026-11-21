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


def sin_numeracion(valores):
    if not isinstance(valores, list) or not valores or not all(isinstance(v, str) for v in valores):
        return valores
    limpios = []
    for esperado, valor in enumerate(valores, start=1):
        coincidencia = _NUMERO.match(valor)
        if not coincidencia or int(coincidencia.group(1)) != esperado:
            return valores
        limpios.append(valor[coincidencia.end():])
    return limpios
