"""Crea el proveedor indicado en la configuración."""

from __future__ import annotations

from ideator.config import Config
from ideator.proveedores.base import ErrorProveedor, ProveedorLLM


def crear_proveedor(config: Config) -> ProveedorLLM:
    if config.proveedor == "lmstudio":
        from ideator.proveedores.lmstudio import ProveedorLMStudio

        return ProveedorLMStudio(
            url=config.lmstudio_url,
            modelo=config.lmstudio_modelo,
            temperatura=config.temperatura,
            max_tokens=config.max_tokens,
            timeout_s=config.timeout_s,
            usar_json_schema=config.lmstudio_json_schema,
        )
    if config.proveedor == "claude":
        from ideator.proveedores.claude import ProveedorClaude

        return ProveedorClaude(
            api_key=config.anthropic_api_key,
            modelo=config.claude_modelo,
            # Sin temperatura: la API vigente la rechaza (T76). IDEATOR_TEMPERATURA solo aplica a LM Studio.
            max_tokens=config.claude_max_tokens,
            esfuerzo=config.claude_esfuerzo,
            timeout_s=config.timeout_s,
        )
    if config.proveedor == "falso":
        from ideator.proveedores.falso import ProveedorFalso

        return ProveedorFalso()
    raise ErrorProveedor(
        f"Proveedor desconocido: '{config.proveedor}'. Usa 'lmstudio', 'claude' o 'falso' en IDEATOR_PROVEEDOR."
    )
