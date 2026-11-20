"""Inicio de sesión con Google (SSO). El navegador llega aquí por redirección, no por fetch."""

import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import Config
from app.db import obtener_sesion
from app.dependencias import obtener_config
from app.errores import ErrorApi
from app.seguridad import crear_token, leer_token, poner_cookie_sesion
from app.servicios import usuarios
from app.sso_google import ErrorSSO, generar_pkce

router = APIRouter(prefix="/auth/google", tags=["autenticación"])

COOKIE_OAUTH = "ideator_oauth"
RUTA_COOKIE = "/auth/google"


def _proveedor(request: Request):
    proveedor = request.app.state.proveedor_google
    if proveedor is None:
        raise ErrorApi(503, "SSO_NO_CONFIGURADO", "El inicio de sesión con Google no está configurado.")
    return proveedor


def _volver_con_error(config: Config, codigo: str) -> RedirectResponse:
    respuesta = RedirectResponse(f"{config.frontend_url}/login?error={codigo}", status_code=302)
    respuesta.delete_cookie(COOKIE_OAUTH, path=RUTA_COOKIE)
    return respuesta


@router.get("/disponible", summary="Indica si el inicio de sesión con Google está configurado")
def sso_disponible(request: Request) -> dict:
    """El frontend lo usa para mostrar u ocultar el botón «Continuar con Google»."""
    return {"disponible": request.app.state.proveedor_google is not None}


@router.get("/login", summary="Redirige a Google para iniciar sesión", status_code=302)
def login_google(request: Request, config: Config = Depends(obtener_config)):
    proveedor = _proveedor(request)
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    verificador, desafio = generar_pkce()
    respuesta = RedirectResponse(proveedor.url_autorizacion(state, nonce, desafio), status_code=302)
    respuesta.set_cookie(
        COOKIE_OAUTH,
        crear_token({"tipo": "oauth", "state": state, "nonce": nonce, "verificador": verificador}, config, timedelta(minutes=10)),
        max_age=600,
        httponly=True,
        secure=config.cookie_segura,
        samesite="lax",  # Lax permite que la cookie viaje en la redirección GET desde Google
        path=RUTA_COOKIE,
    )
    return respuesta


@router.get("/callback", summary="Google vuelve aquí con el código de autorización", status_code=302)
def callback_google(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(obtener_sesion),
    config: Config = Depends(obtener_config),
):
    proveedor = _proveedor(request)
    if error:
        return _volver_con_error(config, "sso_cancelado")
    guardado = leer_token(request.cookies.get(COOKIE_OAUTH, ""), config, "oauth")
    if not guardado or not code or not state or not secrets.compare_digest(state, guardado["state"]):
        return _volver_con_error(config, "sso_estado_invalido")
    try:
        datos = proveedor.intercambiar_codigo(code, guardado["verificador"], guardado["nonce"])
    except ErrorSSO:
        return _volver_con_error(config, "sso_fallido")
    if not datos.email_verificado:
        return _volver_con_error(config, "sso_email_no_verificado")

    try:
        usuario = usuarios.desde_proveedor_externo(db, "google", datos.subject, datos.email, datos.nombre)
    except ErrorApi as error_api:
        if error_api.codigo == "IDENTIDAD_YA_VINCULADA":
            return _volver_con_error(config, "sso_otra_cuenta_google")
        raise
    respuesta = RedirectResponse(config.frontend_url, status_code=302)
    respuesta.delete_cookie(COOKIE_OAUTH, path=RUTA_COOKIE)
    poner_cookie_sesion(respuesta, usuario, config, metodo="google")
    return respuesta
