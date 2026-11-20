"""Módulo 3: prompts por etapa y construcción del contexto que recibe la IA."""

from ideator.prompts.constructor import (
    construir_mensajes,
    construir_mensajes_preparacion,
    construir_sistema,
    construir_sistema_preparacion,
    descripcion_campos,
)

__all__ = [
    "construir_mensajes",
    "construir_mensajes_preparacion",
    "construir_sistema",
    "construir_sistema_preparacion",
    "descripcion_campos",
]
