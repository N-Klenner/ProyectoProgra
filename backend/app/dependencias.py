"""Dependencias comunes: configuración y usuario autenticado."""

from __future__ import annotations

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import Config
from app.db import obtener_sesion
from app.errores import ErrorApi
from app.modelos import Usuario
from app.seguridad import COOKIE_SESION, leer_token_sesion_con_version, metodo_de_sesion


def obtener_config(request: Request) -> Config:
    return request.app.state.config


def _token(request: Request) -> str | None:
    """La sesión viaja en la cookie httpOnly. También se acepta 'Authorization: Bearer' para pruebas o scripts."""
    cabecera = request.headers.get("authorization", "")
    if cabecera.lower().startswith("bearer "):
        return cabecera[7:].strip() or None
    return request.cookies.get(COOKIE_SESION)


def metodo_sesion_actual(request: Request, config: Config = Depends(obtener_config)) -> str:
    """T89: cómo se abrió la sesión de esta petición ("google" o "password")."""
    return metodo_de_sesion(_token(request), config)


def usuario_opcional(
    request: Request,
    db: Session = Depends(obtener_sesion),
    config: Config = Depends(obtener_config),
) -> Usuario | None:
    """El usuario de la sesión si es válida; None si no hay sesión o ya no vale (no lanza 401)."""
    try:
        return usuario_actual(request, db, config)
    except ErrorApi:
        return None


def usuario_actual(
    request: Request,
    db: Session = Depends(obtener_sesion),
    config: Config = Depends(obtener_config),
) -> Usuario:
    token = _token(request)
    if not token:
        raise ErrorApi(401, "NO_AUTENTICADO", "Debes iniciar sesión.")
    leido = leer_token_sesion_con_version(token, config)
    usuario = db.get(Usuario, leido[0]) if leido else None
    # T84: un token de antes del último cierre de sesión ya no vale, aunque no haya vencido.
    if usuario is None or leido[1] < (usuario.sesion_version or 0):
        raise ErrorApi(401, "SESION_INVALIDA", "La sesión expiró o no es válida. Inicia sesión de nuevo.")
    return usuario
