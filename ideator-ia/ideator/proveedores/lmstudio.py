"""Proveedor para modelos locales servidos por LM Studio (API compatible con OpenAI)."""

from __future__ import annotations

import json

import httpx

from ideator.proveedores.base import ErrorProveedor, ProveedorLLM


class ProveedorLMStudio(ProveedorLLM):
    nombre = "lmstudio"

    def __init__(
        self,
        url: str = "http://localhost:1234/v1",
        modelo: str = "",
        temperatura: float = 0.2,
        max_tokens: int = 8000,
        timeout_s: float = 600.0,
        usar_json_schema: bool = True,
        cliente: httpx.Client | None = None,
    ) -> None:
        self.url = url.rstrip("/")
        self.modelo = modelo
        self.temperatura = temperatura
        self.max_tokens = max_tokens
        self.usar_json_schema = usar_json_schema
        self.cliente = cliente or httpx.Client(timeout=timeout_s)

    def descripcion(self) -> str:
        return f"LM Studio ({self.modelo or 'modelo cargado'}) en {self.url}"

    # -- modelos ------------------------------------------------------------

    def listar_modelos(self) -> list[str]:
        respuesta = self._enviar("GET", "/models")
        return [m.get("id", "") for m in respuesta.get("data", []) if m.get("id")]

    def _modelo_a_usar(self) -> str:
        if self.modelo:
            return self.modelo
        modelos = [m for m in self.listar_modelos() if "embed" not in m.lower()]
        if not modelos:
            raise ErrorProveedor(
                "LM Studio no tiene ningún modelo cargado. Carga un modelo en la pestaña Developer "
                "o define LMSTUDIO_MODELO."
            )
        self.modelo = modelos[0]
        return self.modelo

    # -- generación -----------------------------------------------------------

    def generar_json(self, sistema: str, mensajes: list[dict], esquema: dict, nombre_esquema: str) -> str:
        if not self.usar_json_schema:
            sistema = (
                f"{sistema}\n\nResponde ÚNICAMENTE con un objeto JSON válido, sin texto adicional ni bloques "
                f"de código, que cumpla este JSON Schema:\n{json.dumps(esquema, ensure_ascii=False)}"
            )
        cuerpo: dict = {
            "model": self._modelo_a_usar(),
            "messages": [{"role": "system", "content": sistema}, *mensajes],
            "temperature": self.temperatura,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        if self.usar_json_schema:
            cuerpo["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": nombre_esquema, "strict": True, "schema": esquema},
            }
        datos = self._enviar("POST", "/chat/completions", cuerpo)
        try:
            contenido = datos["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ErrorProveedor(f"Respuesta inesperada de LM Studio: {str(datos)[:500]}") from error
        if not contenido:
            raise ErrorProveedor("LM Studio devolvió una respuesta vacía.")
        return contenido

    def _enviar(self, metodo: str, ruta: str, cuerpo: dict | None = None) -> dict:
        try:
            respuesta = self.cliente.request(metodo, f"{self.url}{ruta}", json=cuerpo)
        except httpx.ConnectError as error:
            raise ErrorProveedor(
                f"No se pudo conectar con LM Studio en {self.url}. Revisa que el servidor esté encendido "
                "(pestaña Developer → Start Server) y que LMSTUDIO_URL sea correcta."
            ) from error
        except httpx.TimeoutException as error:
            raise ErrorProveedor(
                "LM Studio tardó demasiado en responder. Prueba un modelo más pequeño o sube IDEATOR_TIMEOUT_S."
            ) from error
        if respuesta.status_code >= 400:
            raise ErrorProveedor(f"LM Studio respondió {respuesta.status_code}: {respuesta.text[:500]}")
        return respuesta.json()
