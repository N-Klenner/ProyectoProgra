"""Proveedor para Claude (API de Anthropic).

Cómo se obtiene el JSON con esquema fijo (T76):

- Se ofrece una sola herramienta cuyo `input_schema` es el esquema de la respuesta y se le pide a
  Claude, en el prompt de sistema, que responda llamándola. Se usa `tool_choice` "auto": los modelos
  vigentes (Claude Sonnet 5.5, Claude Opus 5.5, Claude Fable 5.1/5.2) rechazan con un 400 el uso
  forzado (`{"type": "tool"}` o `{"type": "any"}`).
- No se usa la salida estructurada (`output_config.format`) porque el esquema de ThinkIT tiene un
  campo libre (`Cambio.valor`, de tipo Any) que ese modo no admite, y supera sus límites de campos
  opcionales. El orquestador valida igual cada respuesta con Pydantic y reintenta si no sirve.
- No se manda `temperature`: el SDK 2.x de Anthropic ya no lo acepta y la versión de la API que ese
  SDK usa (2026-10-21) lo rechaza en todos los modelos; Claude Sonnet 5.5 además rechaza valores
  distintos del predeterminado con cualquier versión.
- Si Claude no llama a la herramienta y contesta con texto, se devuelve ese texto: el orquestador
  extrae el JSON si lo trae o pide la corrección en el siguiente intento.
"""

from __future__ import annotations

import json

from ideator.proveedores.base import ErrorProveedor, ErrorRespuestaCortada, ProveedorLLM

ESFUERZOS = ("low", "medium", "high", "xhigh", "max")

# Veces que el SDK repite una llamada que falló por algo pasajero (429, 5xx, red). El backend lo
# considera al calcular cuánto dura el bloqueo del proyecto (backend/app/main.py).
REINTENTOS_RED_CLAUDE = 1

INSTRUCCION_HERRAMIENTA = (
    "\n\n## Formato de la respuesta\n"
    "Entrega SIEMPRE tu respuesta completa llamando una sola vez a la herramienta `{nombre}`, con "
    "todos sus campos según su esquema. No escribas la respuesta como texto aparte."
)


class ProveedorClaude(ProveedorLLM):
    nombre = "claude"
    admite_paralelo = True  # T139: la propuesta de pruebas se escribe por partes a la vez

    def __init__(
        self,
        api_key: str | None,
        modelo: str = "claude-sonnet-5-5",
        max_tokens: int = 16000,
        esfuerzo: str | None = None,
        timeout_s: float = 600.0,
        reintentos_red: int = REINTENTOS_RED_CLAUDE,
        cliente=None,
    ) -> None:
        if esfuerzo and esfuerzo not in ESFUERZOS:
            raise ErrorProveedor(
                f"CLAUDE_ESFUERZO='{esfuerzo}' no es válido. Usa uno de: {', '.join(ESFUERZOS)}, o déjalo vacío."
            )
        if not modelo or not modelo.strip():
            raise ErrorProveedor("CLAUDE_MODELO está vacío. Usa, por ejemplo, CLAUDE_MODELO=claude-sonnet-5-5.")
        if cliente is None:
            if not api_key:
                raise ErrorProveedor(
                    "Falta ANTHROPIC_API_KEY para usar el proveedor Claude. Agrégala en backend/.env y reinicia la API."
                )
            try:
                import anthropic
            except ImportError as error:
                raise ErrorProveedor(
                    "Falta el paquete 'anthropic'. Instálalo con: pip install -e '.[claude]'"
                ) from error
            # El SDK reintenta solo los errores pasajeros (429, 5xx, red); los 400 no se reintentan.
            cliente = anthropic.Anthropic(api_key=api_key, timeout=timeout_s, max_retries=reintentos_red)
        self.cliente = cliente
        self.modelo = modelo.strip()
        self.max_tokens = max_tokens
        self.esfuerzo = esfuerzo or None

    def descripcion(self) -> str:
        extra = f", esfuerzo {self.esfuerzo}" if self.esfuerzo else ""
        return f"Claude ({self.modelo}{extra})"

    def parametros(self, sistema: str, mensajes: list[dict], esquema: dict, nombre_esquema: str) -> dict:
        """Cuerpo de la solicitud a la API de Messages (separado para poder probarlo)."""
        herramienta = {
            "name": nombre_esquema,
            "description": "Entrega la respuesta estructurada de ThinkIT. Llámala una vez con la respuesta completa.",
            "input_schema": esquema,
        }
        parametros = {
            "model": self.modelo,
            "max_tokens": self.max_tokens,
            "system": sistema + INSTRUCCION_HERRAMIENTA.format(nombre=nombre_esquema),
            "messages": mensajes,
            "tools": [herramienta],
            # "auto" funciona en todos los modelos; "tool"/"any" dan 400 en los vigentes.
            # Una sola llamada a la vez: la respuesta es un único objeto.
            "tool_choice": {"type": "auto", "disable_parallel_tool_use": True},
        }
        if self.esfuerzo:
            parametros["output_config"] = {"effort": self.esfuerzo}
        return parametros

    def _llamar(self, parametros: dict):
        """T143: con streaming. Sin él, el SDK no deja pedir más de ~21.000 tokens de salida (exige streaming
        para respuestas largas) y la propuesta de la API del caso Salud Familiar se cortaba en 32.000. El
        resultado es el mismo mensaje final que daba `create`."""
        stream = getattr(self.cliente.messages, "stream", None)
        if callable(stream):
            with stream(**parametros) as flujo:
                return flujo.get_final_message()
        return self.cliente.messages.create(**parametros)

    def generar_json(self, sistema: str, mensajes: list[dict], esquema: dict, nombre_esquema: str) -> str:
        parametros = self.parametros(sistema, mensajes, esquema, nombre_esquema)
        try:
            respuesta = self._llamar(parametros)
        except TypeError as error:
            # El SDK instalado no acepta algún parámetro: versión del paquete incompatible.
            raise ErrorProveedor(
                f"El paquete 'anthropic' instalado no acepta la solicitud ({error}). "
                "Reconstruye la API (docker compose up --build -d api) o instala la versión indicada en "
                "ideator-ia/pyproject.toml."
            ) from error
        except Exception as error:  # el SDK define varias clases de error; se traducen por su código HTTP
            raise ErrorProveedor(traducir_error(error, self.modelo)) from error

        motivo = getattr(respuesta, "stop_reason", None)
        if motivo == "refusal":
            raise ErrorProveedor(
                "Claude se negó a responder esta solicitud (stop_reason=refusal). Reformula el mensaje e inténtalo de nuevo."
            )
        if motivo == "max_tokens":
            raise ErrorRespuestaCortada(
                f"La respuesta de Claude se cortó al llegar a max_tokens ({self.max_tokens}): lo pedido era "
                "demasiado largo para una sola respuesta. Pídelo por partes (por ejemplo, un módulo a la vez) o "
                f"sube CLAUDE_MAX_TOKENS (hoy {self.max_tokens}; Claude Haiku 5.5 admite hasta 128000)."
            )

        textos = []
        for bloque in getattr(respuesta, "content", None) or []:
            tipo = getattr(bloque, "type", None)
            if tipo == "tool_use" and getattr(bloque, "name", nombre_esquema) == nombre_esquema:
                return json.dumps(bloque.input, ensure_ascii=False)
            if tipo == "text":
                textos.append(getattr(bloque, "text", ""))
        texto = "\n".join(t for t in textos if t).strip()
        if texto:
            # Sin llamada a la herramienta: el orquestador intenta extraer el JSON del texto o pide corregirlo.
            return texto
        raise ErrorProveedor("Claude no devolvió la respuesta estructurada esperada (respuesta vacía).")


def _mensaje_api(error: Exception) -> str:
    """El mensaje que devolvió la API, sin el envoltorio del SDK."""
    cuerpo = getattr(error, "body", None)
    if isinstance(cuerpo, dict):
        detalle = cuerpo.get("error")
        if isinstance(detalle, dict) and detalle.get("message"):
            return str(detalle["message"])
    return getattr(error, "message", None) or str(error)


def traducir_error(error: Exception, modelo: str) -> str:
    """Mensaje claro en español para cada tipo de error de la API de Anthropic."""
    estado = getattr(error, "status_code", None)
    detalle = _mensaje_api(error)
    nombre = type(error).__name__
    if estado == 400:
        return (
            f"Claude rechazó los parámetros de la solicitud (400, modelo {modelo}): {detalle}. "
            "Revisa CLAUDE_MODELO, CLAUDE_ESFUERZO y CLAUDE_MAX_TOKENS en backend/.env; "
            "con 'python -m ideator probar' se prueba la configuración."
        )
    if estado == 401:
        return (
            "La API key de Claude no es válida (401). Revisa ANTHROPIC_API_KEY en backend/.env: "
            "sin comillas ni espacios, y que empiece con sk-ant-."
        )
    if estado == 403:
        return f"La API key no tiene permiso para usar {modelo} (403): {detalle}."
    if estado == 404:
        return (
            f"El modelo '{modelo}' no existe o tu cuenta no tiene acceso (404). "
            "Revisa CLAUDE_MODELO (por ejemplo claude-sonnet-5-5, sin fecha al final)."
        )
    if estado == 413:
        return "La solicitud es demasiado grande para Claude (413). Baja IDEATOR_HISTORIAL_TURNOS."
    if estado == 429:
        return f"Claude alcanzó el límite de uso o de créditos de la cuenta (429): {detalle}. Espera un momento o revisa el saldo."
    if estado is not None and estado >= 500:
        return f"El servicio de Claude no está disponible ahora ({estado}): {detalle}. Inténtalo de nuevo en unos minutos."
    if "Timeout" in nombre:
        return "Claude tardó más que IDEATOR_TIMEOUT_S en responder. Inténtalo de nuevo o sube ese valor."
    if "Connection" in nombre:
        return "No se pudo conectar con la API de Claude (api.anthropic.com). Revisa la conexión a internet."
    return f"Error al llamar a Claude: {detalle}"
