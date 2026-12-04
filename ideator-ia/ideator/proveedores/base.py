"""Interfaz común de los proveedores y utilidades de esquema."""

from __future__ import annotations

import copy
import threading
from abc import ABC, abstractmethod

from pydantic import BaseModel


class ErrorProveedor(Exception):
    """Falla al comunicarse con el proveedor de IA (conexión, credenciales, respuesta vacía)."""


class ErrorRespuestaCortada(ErrorProveedor):
    """T144: la respuesta llegó al tope de tokens de salida. Quien pidió algo largo puede pedirlo más corto."""


class ProveedorLLM(ABC):
    nombre: str = "base"
    # T139: si atiende varias llamadas a la vez (la API de Claude sí; LM Studio con «Parallel 1» las pone en fila).
    admite_paralelo: bool = False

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

    def generar_json_limitado(
        self, sistema: str, mensajes: list[dict], esquema: dict, nombre_esquema: str, max_tokens: int | None,
    ) -> str:
        """Como `generar_json`, con un tope de tokens de salida para esta llamada (T115). Los proveedores que no
        lo usan (Claude, cuyo razonamiento cuenta en el tope; el falso) ignoran el tope."""
        return self.generar_json(sistema, mensajes, esquema, nombre_esquema)

    def ultima_llamada(self) -> dict:
        """Lo medido en la última llamada de este hilo (T115): segundos, tokens de entrada y salida, tokens o
        caracteres de razonamiento y por qué terminó ("length" = se cortó por el tope). {} si no se midió.
        Es por hilo porque la API comparte el proveedor entre proyectos que trabajan a la vez."""
        return dict(getattr(self._hilo(), "metricas", None) or {})

    def _anotar(self, **metricas) -> None:
        self._hilo().metricas = metricas

    def _hilo(self) -> threading.local:
        if "_local" not in self.__dict__:
            self.__dict__["_local"] = threading.local()
        return self.__dict__["_local"]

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
