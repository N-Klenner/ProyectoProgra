"""Contraseñas (Argon2) y tokens de sesión (JWT firmado, en cookie httpOnly)."""

from __future__ import annotations

import uuid
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Response

from app.config import Config
from app.modelos import Usuario, ahora

COOKIE_SESION = "ideator_sesion"
ALGORITMO = "HS256"

_hasher = PasswordHasher()
# Se usa para gastar el mismo tiempo cuando el email no existe (evita detectar cuentas por tiempo de respuesta).
_HASH_FALSO = _hasher.hash("contraseña-que-nadie-usa")


def hashear_password(password: str) -> str:
    return _hasher.hash(password)


def verificar_password(hash_guardado: str | None, password: str) -> bool:
    try:
        return _hasher.verify(hash_guardado or _HASH_FALSO, password) and hash_guardado is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def crear_token(datos: dict, config: Config, duracion: timedelta) -> str:
    momento = ahora()
    return jwt.encode({**datos, "iat": momento, "exp": momento + duracion}, config.secret_key, algorithm=ALGORITMO)


def leer_token(token: str, config: Config, tipo: str) -> dict | None:
    try:
        datos = jwt.decode(token, config.secret_key, algorithms=[ALGORITMO])
    except jwt.PyJWTError:
        return None
    return datos if datos.get("tipo") == tipo else None


def crear_token_sesion(usuario_id: uuid.UUID, config: Config, version: int = 0, metodo: str = "password") -> str:
    """`sv` es la versión de sesión del usuario (T84): al cerrar sesión sube y este token deja de valer.
    `met` (T89) dice cómo se abrió la sesión: "password" o "google"."""
    datos = {"sub": str(usuario_id), "tipo": "sesion", "sv": version, "met": metodo}
    return crear_token(datos, config, timedelta(hours=config.sesion_horas))


def leer_token_sesion_con_version(token: str, config: Config) -> tuple[uuid.UUID, int] | None:
    datos = leer_token(token, config, "sesion")
    if not datos:
        return None
    try:
        # Un token emitido antes de T84 no trae "sv": cuenta como versión 0 (la de todos al migrar).
        return uuid.UUID(datos["sub"]), int(datos.get("sv", 0))
    except (KeyError, ValueError, TypeError):
        return None


def leer_token_sesion(token: str, config: Config) -> uuid.UUID | None:
    leido = leer_token_sesion_con_version(token, config)
    return leido[0] if leido else None


def metodo_de_sesion(token: str | None, config: Config) -> str:
    """T89: "google" si la sesión se abrió con Google; "password" en otro caso (también tokens antiguos)."""
    datos = leer_token(token or "", config, "sesion") or {}
    return "google" if datos.get("met") == "google" else "password"


def poner_cookie_sesion(respuesta: Response, usuario: Usuario, config: Config, metodo: str = "password") -> None:
    respuesta.set_cookie(
        COOKIE_SESION,
        crear_token_sesion(usuario.id, config, usuario.sesion_version or 0, metodo),
        max_age=config.sesion_horas * 3600,
        httponly=True,
        secure=config.cookie_segura,
        samesite="lax",
        path="/",
    )


def borrar_cookie_sesion(respuesta: Response, config: Config) -> None:
    respuesta.delete_cookie(COOKIE_SESION, path="/", httponly=True, secure=config.cookie_segura, samesite="lax")
