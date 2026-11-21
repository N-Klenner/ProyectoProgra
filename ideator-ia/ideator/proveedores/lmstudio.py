"""Proveedor para modelos locales servidos por LM Studio (API compatible con OpenAI)."""

from __future__ import annotations

import json
import logging
import re
import time

import httpx

from ideator.proveedores.base import ErrorProveedor, ProveedorLLM

log = logging.getLogger("ideator.lmstudio")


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
        razonar: bool = False,
    ) -> None:
        self.url = url.rstrip("/")
        self.modelo = modelo
        self.temperatura = temperatura
        self.max_tokens = max_tokens
        self.usar_json_schema = usar_json_schema
        # T115: Qwen3.5 «piensa» antes de responder si nadie se lo impide, y esos tokens salen a ~17 por segundo
        # en una tarjeta de video común: minutos por turno sin mejorar el JSON. Se pide sin razonamiento
        # (LMSTUDIO_RAZONAR=false). Si el servidor rechaza el parámetro, se deja de enviar (ver _enviar_chat).
        self.razonar = razonar
        self._control_razonamiento = not razonar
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
        return self.generar_json_limitado(sistema, mensajes, esquema, nombre_esquema, None)

    def generar_json_limitado(
        self, sistema: str, mensajes: list[dict], esquema: dict, nombre_esquema: str, max_tokens: int | None,
    ) -> str:
        if not self.usar_json_schema:
            sistema = (
                f"{sistema}\n\nResponde ÚNICAMENTE con un objeto JSON válido, sin texto adicional ni bloques "
                f"de código, que cumpla este JSON Schema:\n{json.dumps(esquema, ensure_ascii=False)}"
            )
        cuerpo: dict = {
            "model": self._modelo_a_usar(),
            "messages": [{"role": "system", "content": sistema}, *mensajes],
            "temperature": self.temperatura,
            "max_tokens": min(max_tokens, self.max_tokens) if max_tokens else self.max_tokens,
            "stream": False,
        }
        if self.usar_json_schema:
            cuerpo["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": nombre_esquema, "strict": True, "schema": esquema},
            }
        inicio = time.monotonic()
        datos = self._enviar_chat(cuerpo)
        try:
            eleccion = datos["choices"][0]
            mensaje = eleccion["message"]
            contenido = mensaje["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ErrorProveedor(f"Respuesta inesperada de LM Studio: {str(datos)[:500]}") from error
        self._medir(datos, eleccion, mensaje, contenido or "", time.monotonic() - inicio, cuerpo["max_tokens"])
        if not contenido:
            raise ErrorProveedor("LM Studio devolvió una respuesta vacía.")
        return contenido

    def _enviar_chat(self, cuerpo: dict) -> dict:
        if not self._control_razonamiento:
            return self._enviar("POST", "/chat/completions", cuerpo)
        con_control = {**cuerpo, "chat_template_kwargs": {"enable_thinking": False}}
        try:
            return self._enviar("POST", "/chat/completions", con_control)
        except ErrorProveedor as error:
            if " 400" not in str(error) and "422" not in str(error):
                raise
            # Puede ser una versión de LM Studio que no acepta el parámetro: se prueba sin él. Solo si así
            # funciona se deja de enviar (y se avisa una vez); si también falla, el error era otro.
            datos = self._enviar("POST", "/chat/completions", cuerpo)
            self._control_razonamiento = False
            log.warning("LM Studio no aceptó apagar el razonamiento por la API (%s). Apágalo en LM Studio.", str(error)[:200])
            return datos

    def _medir(self, datos: dict, eleccion: dict, mensaje: dict, contenido: str, segundos: float, tope: int) -> None:
        uso = datos.get("usage") or {}
        detalle = uso.get("completion_tokens_details") or {}
        pensado = mensaje.get("reasoning_content") or mensaje.get("reasoning") or ""
        pensado_en_texto = "".join(re.findall(r"<think>(.*?)</think>", contenido, flags=re.DOTALL))
        caracteres_razonamiento = len(pensado if isinstance(pensado, str) else "") + len(pensado_en_texto)
        metricas = {
            "segundos": round(segundos, 1),
            "tokens_entrada": uso.get("prompt_tokens"),
            "tokens_salida": uso.get("completion_tokens"),
            "tokens_razonamiento": detalle.get("reasoning_tokens"),
            "caracteres_razonamiento": caracteres_razonamiento,
            "fin": eleccion.get("finish_reason"),
            "tope": tope,
        }
        self._anotar(**metricas)
        if caracteres_razonamiento or (metricas["tokens_razonamiento"] or 0) > 0:
            log.warning(
                "El modelo razonó antes de responder (%s caracteres): eso alarga cada turno. Apaga «Thinking» del "
                "modelo en LM Studio o revisa LMSTUDIO_RAZONAR.", caracteres_razonamiento or metricas["tokens_razonamiento"],
            )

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
