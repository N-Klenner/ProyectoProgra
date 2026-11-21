"""Proveedor falso: devuelve respuestas predefinidas. Sirve para pruebas y para probar sin IA."""

from __future__ import annotations

import json
from collections import deque

from ideator.proveedores.base import ProveedorLLM


class ProveedorFalso(ProveedorLLM):
    nombre = "falso"

    def __init__(self, respuestas: list[str | dict] | None = None) -> None:
        self.respuestas: deque[str | dict] = deque(respuestas or [])
        self.llamadas: list[dict] = []
        # T129: respuestas para la consulta de cobertura, aparte, para no consumir las de los turnos. Sin ninguna,
        # la consulta vuelve vacía y sale la pregunta de respaldo.
        self.respuestas_cobertura: deque[str | dict] = deque()
        self.llamadas_cobertura: list[dict] = []  # sus llamadas quedan aparte: `llamadas` son las de los turnos

    def agregar_cobertura(self, *respuestas: str | dict) -> None:
        self.respuestas_cobertura.extend(respuestas)

    def agregar(self, *respuestas: str | dict) -> None:
        self.respuestas.extend(respuestas)

    def generar_json(self, sistema: str, mensajes: list[dict], esquema: dict, nombre_esquema: str) -> str:
        llamada = {"sistema": sistema, "mensajes": mensajes, "esquema": esquema, "nombre_esquema": nombre_esquema}
        if nombre_esquema == "consulta_cobertura":
            self.llamadas_cobertura.append(llamada)
            if not self.respuestas_cobertura:
                return "{}"
            respuesta = self.respuestas_cobertura.popleft()
            return respuesta if isinstance(respuesta, str) else json.dumps(respuesta, ensure_ascii=False)
        self.llamadas.append(llamada)
        if not self.respuestas:
            if nombre_esquema == "respuesta_preparacion":
                return json.dumps({"mensaje": "Sin vacíos detectados (proveedor falso).", "vacios": []})
            return json.dumps({"mensaje": "Respuesta del proveedor falso."})
        respuesta = self.respuestas.popleft()
        return respuesta if isinstance(respuesta, str) else json.dumps(respuesta, ensure_ascii=False)
