"""Inicio de sesión con Google (SSO). El navegador llega aquí por redirección, no por fetch.

T93: nunca existe una sesión sin una cuenta con correo verificado por Google.
- Empezar el login con Google cierra cualquier sesión anterior de este navegador: si la persona se
  arrepiente y vuelve atrás sin elegir cuenta, queda sin sesión (no con la de antes ni con una a medias).
- La única respuesta que pone la cookie de sesión es el callback, y solo después de validar `state`,
  el código, el `id_token` (firma, audiencia, emisor, `nonce`) y que el correo esté verificado.
- Cualquier salida con error (cancelar, volver con un `state` viejo, código repetido) borra la cookie
  temporal y la de sesión.
- La cookie temporal se usa una sola vez: el callback la borra siempre, así un callback viejo del
  historial del navegador no sirve para entrar.
"""

import logging
import secrets
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import Config
from app.db import obtener_sesion
from app.dependencias import obtener_config
from app.errores import ErrorApi
from app.seguridad import borrar_cookie_sesion, crear_token, leer_token, poner_cookie_sesion
from app.servicios import usuarios
from app.sso_google import ErrorSSO, generar_pkce

router = APIRouter(prefix="/auth/google", tags=["autenticación"])

COOKIE_OAUTH = "ideator_oauth"

log = logging.getLogger("ideator.sso")


def ruta_cookie_oauth(config: Config) -> str:
    """Ruta de la cookie temporal del login con Google, tal como la ve el navegador (T90).

    Sin proxy es /auth/google. Detrás del proxy de Vercel el navegador ve /api/auth/google/...; si la
    cookie quedara en /auth/google no viajaría al volver de Google. Por eso se toma de GOOGLE_REDIRECT_URI.
    """
    ruta = urlparse(config.google_redirect_uri).path.rstrip("/")
    return ruta.removesuffix("/callback") or "/auth/google"


def _proveedor(request: Request):
    proveedor = request.app.state.proveedor_google
    if proveedor is None:
        raise ErrorApi(503, "SSO_NO_CONFIGURADO", "El inicio de sesión con Google no está configurado.")
    return proveedor


def _volver_con_error(config: Config, codigo: str, detalle: str = "") -> RedirectResponse:
    # T121: cada rechazo queda en el log de la API con su motivo (docker compose logs api).
    log.warning("Inicio de sesión con Google rechazado: %s%s", codigo, f" ({detalle})" if detalle else "")
    respuesta = RedirectResponse(f"{config.frontend_url}/login?error={codigo}", status_code=302)
    respuesta.delete_cookie(COOKIE_OAUTH, path=ruta_cookie_oauth(config))
    borrar_cookie_sesion(respuesta, config)  # T93: un intento fallido o cancelado no deja ninguna sesión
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
        path=ruta_cookie_oauth(config),
    )
    borrar_cookie_sesion(respuesta, config)  # T93: hasta que Google confirme la cuenta, no hay sesión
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
        return _volver_con_error(config, "sso_cancelado", f"Google respondió error={error}")
    guardado = leer_token(request.cookies.get(COOKIE_OAUTH, ""), config, "oauth")
    if not guardado:
        return _volver_con_error(config, "sso_estado_invalido", "falta la cookie temporal o venció (10 min)")
    if not code or not state or not secrets.compare_digest(state, guardado["state"]):
        return _volver_con_error(config, "sso_estado_invalido", "el state no coincide con el de la cookie")
    try:
        datos = proveedor.intercambiar_codigo(code, guardado["verificador"], guardado["nonce"])
    except ErrorSSO as error_sso:
        return _volver_con_error(config, "sso_fallido", str(error_sso))
    if not datos.email_verificado or not (datos.email or "").strip():
        return _volver_con_error(config, "sso_email_no_verificado")

    try:
        usuario = usuarios.desde_proveedor_externo(db, "google", datos.subject, datos.email, datos.nombre)
    except ErrorApi as error_api:
        if error_api.codigo == "IDENTIDAD_YA_VINCULADA":
            return _volver_con_error(config, "sso_otra_cuenta_google", "el correo ya tiene otra cuenta de Google")
        raise
    if not usuario.email:  # T93: defensa extra; una cuenta siempre tiene correo
        return _volver_con_error(config, "sso_fallido", "la cuenta quedó sin correo")
    respuesta = RedirectResponse(config.frontend_url, status_code=302)
    respuesta.delete_cookie(COOKIE_OAUTH, path=ruta_cookie_oauth(config))
    poner_cookie_sesion(respuesta, usuario, config, metodo="google")
    return respuesta
