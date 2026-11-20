"""Interfaz común de los proveedores y utilidades de esquema."""

from __future__ import annotations

import copy
from abc import ABC, abstractmethod

from pydantic import BaseModel


class ErrorProveedor(Exception):
    """Falla al comunicarse con el proveedor de IA (conexión, credenciales, respuesta vacía)."""


class ProveedorLLM(ABC):
    nombre: str = "base"

    @abstractmethod
    def generar_json(
        self,
        sistema: str,
        mensajes: list[dict],
        esquema: dict,
        nombre_esquema: str,
    ) -> str:
        """Devuelve el texto JSON que produjo el modelo.

        `mensajes` es una lista alternada de {"role": "user"|"assistant", "content": str}
        que siempre empieza y termina con "user". `esquema` es un JSON Schema sin $ref.
        """

    def descripcion(self) -> str:
        return self.nombre


def esquema_para_llm(modelo: type[BaseModel]) -> dict:
    """JSON Schema del modelo con las referencias ($ref) resueltas en línea.

    Los motores de salida estructurada de modelos locales y las herramientas de Claude
    funcionan mejor con un esquema plano.
    """
    esquema = modelo.model_json_schema()
    definiciones = esquema.get("$defs", {})

    def resolver(nodo):
        if isinstance(nodo, dict):
            if "$ref" in nodo:
                nombre = nodo["$ref"].split("/")[-1]
                base = resolver(copy.deepcopy(definiciones[nombre]))
                extra = {k: resolver(v) for k, v in nodo.items() if k != "$ref"}
                return {**base, **extra}
            return {k: resolver(v) for k, v in nodo.items() if k != "$defs"}
        if isinstance(nodo, list):
            return [resolver(x) for x in nodo]
        return nodo

    return resolver(esquema)
