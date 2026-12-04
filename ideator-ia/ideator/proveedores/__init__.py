"""Proveedores de IA intercambiables: LM Studio (local), Claude y uno falso para pruebas."""

from ideator.proveedores.base import ErrorProveedor, ErrorRespuestaCortada, ProveedorLLM, esquema_para_llm
from ideator.proveedores.fabrica import crear_equipo, crear_proveedor
from ideator.proveedores.falso import ProveedorFalso

__all__ = ["ErrorProveedor", "ErrorRespuestaCortada", "ProveedorFalso", "ProveedorLLM", "crear_equipo", "crear_proveedor", "esquema_para_llm"]
