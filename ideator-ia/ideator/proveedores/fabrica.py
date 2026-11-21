"""Crea el proveedor indicado en la configuración."""

from __future__ import annotations

from dataclasses import replace

from ideator.config import Config
from ideator.esquemas.comunes import Agente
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
            razonar=config.lmstudio_razonar,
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


def modelo_de(config: Config, agente: Agente) -> str | None:
    """Modelo configurado para el agente (IDEATOR_MODELO_<AGENTE>), o None si usa el del proveedor."""
    return {
        Agente.ENTREVISTADOR: config.modelo_entrevistador,
        Agente.CONSTRUCTOR: config.modelo_constructor,
        Agente.PRUEBAS: config.modelo_pruebas,
    }[agente]


def crear_equipo(config: Config) -> dict[Agente, ProveedorLLM]:
    """Un proveedor por agente (T95). Los agentes sin modelo propio comparten el mismo proveedor.

    Con LM Studio lo normal es un solo modelo para los tres (cargar dos modelos de 9B no cabe en una tarjeta
    de video común). Con Claude conviene, por ejemplo, un modelo rápido para el Entrevistador, que conversa
    turno a turno, y uno más capaz para el Constructor y el Gestor de pruebas, que trabajan pocas veces.
    """
    por_modelo: dict[str | None, ProveedorLLM] = {}
    equipo: dict[Agente, ProveedorLLM] = {}
    for agente in Agente:
        modelo = modelo_de(config, agente)
        if modelo not in por_modelo:
            if modelo is None:
                por_modelo[modelo] = crear_proveedor(config)
            elif config.proveedor == "claude":
                por_modelo[modelo] = crear_proveedor(replace(config, claude_modelo=modelo))
            elif config.proveedor == "lmstudio":
                por_modelo[modelo] = crear_proveedor(replace(config, lmstudio_modelo=modelo))
            else:
                por_modelo[modelo] = por_modelo.get(None) or crear_proveedor(config)
        equipo[agente] = por_modelo[modelo]
    return equipo
