"""Configuración leída de variables de entorno (o de un archivo .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


def _bool(valor: str | None, defecto: bool) -> bool:
    if valor is None or valor == "":
        return defecto
    return valor.strip().lower() in {"1", "true", "si", "sí", "yes", "on"}


def _limpiar(valor: str | None) -> str | None:
    """Quita espacios y comillas que quedan al copiar una clave en el .env (p. ej. "sk-ant-..." )."""
    if valor is None:
        return None
    limpio = valor.strip().strip('"').strip("'").strip()
    return limpio or None


@dataclass(frozen=True)
class Config:
    proveedor: str = "lmstudio"
    lmstudio_url: str = "http://localhost:1234/v1"
    lmstudio_modelo: str = ""
    lmstudio_json_schema: bool = True
    # T115: false = se le pide al modelo que responda sin «pensar» antes (Qwen3.5 lo hace por defecto).
    lmstudio_razonar: bool = False
    anthropic_api_key: str | None = None
    claude_modelo: str = "claude-sonnet-5-5"
    # Claude piensa antes de responder y esos tokens cuentan en max_tokens: necesita más que LM Studio.
    claude_max_tokens: int = 16000
    claude_esfuerzo: str | None = None  # low, medium, high, xhigh o max; vacío = el del modelo
    temperatura: float = 0.2
    max_tokens: int = 8000
    # T115: tope de salida de una respuesta en la conversación (no de una propuesta completa ni de la auditoría).
    # Una respuesta que solo trae lo que cambia cabe de sobra; si se corta, se pide de nuevo más corta y sin tope.
    max_tokens_turno: int = 3000
    max_reintentos: int = 2
    historial_turnos: int = 8
    timeout_s: float = 600.0
    carpeta_proyectos: str = "proyectos"
    # T95: modelo de cada agente. Vacío = el modelo del proveedor (LMSTUDIO_MODELO o CLAUDE_MODELO).
    modelo_entrevistador: str | None = None
    modelo_constructor: str | None = None
    modelo_pruebas: str | None = None


def cargar_config() -> Config:
    load_dotenv()
    return Config(
        proveedor=os.getenv("IDEATOR_PROVEEDOR", "lmstudio").strip().lower(),
        lmstudio_url=os.getenv("LMSTUDIO_URL", "http://localhost:1234/v1").rstrip("/"),
        lmstudio_modelo=os.getenv("LMSTUDIO_MODELO", ""),
        lmstudio_json_schema=_bool(os.getenv("LMSTUDIO_JSON_SCHEMA"), True),
        lmstudio_razonar=_bool(os.getenv("LMSTUDIO_RAZONAR"), False),
        anthropic_api_key=_limpiar(os.getenv("ANTHROPIC_API_KEY")),
        claude_modelo=_limpiar(os.getenv("CLAUDE_MODELO")) or "claude-sonnet-5-5",
        claude_max_tokens=int(os.getenv("CLAUDE_MAX_TOKENS") or "16000"),
        claude_esfuerzo=(_limpiar(os.getenv("CLAUDE_ESFUERZO")) or "").lower() or None,
        temperatura=float(os.getenv("IDEATOR_TEMPERATURA", "0.2")),
        max_tokens=int(os.getenv("IDEATOR_MAX_TOKENS", "8000")),
        max_tokens_turno=int(os.getenv("IDEATOR_MAX_TOKENS_TURNO") or "3000"),
        max_reintentos=int(os.getenv("IDEATOR_MAX_REINTENTOS", "2")),
        historial_turnos=int(os.getenv("IDEATOR_HISTORIAL_TURNOS", "8")),
        timeout_s=float(os.getenv("IDEATOR_TIMEOUT_S", "600")),
        carpeta_proyectos=os.getenv("IDEATOR_CARPETA_PROYECTOS", "proyectos"),
        modelo_entrevistador=_limpiar(os.getenv("IDEATOR_MODELO_ENTREVISTADOR")),
        modelo_constructor=_limpiar(os.getenv("IDEATOR_MODELO_CONSTRUCTOR")),
        modelo_pruebas=_limpiar(os.getenv("IDEATOR_MODELO_PRUEBAS")),
    )
