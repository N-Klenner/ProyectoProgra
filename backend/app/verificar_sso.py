"""Revisa que el inicio de sesión con Google esté listo para la demo.

Uso (desde backend/, con el entorno virtual activo):
    python -m app.verificar_sso
Con Docker:
    docker compose exec api python -m app.verificar_sso

No cambia nada: lee la configuración (backend/.env o variables de entorno), revisa los errores típicos
y, si hay red, comprueba que Google responda. Termina con código 0 si todo está bien y 1 si hay errores.
"""

from __future__ import annotations

import re
import sys
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import httpx

from app.config import Config
from app.sso_google import MARGEN_RELOJ_S, URL_JWKS

RUTA_CALLBACK = "/auth/google/callback"


@dataclass
class Resultado:
    nivel: str  # "ok", "aviso" o "error"
    texto: str


def revisar_configuracion(config: Config) -> list[Resultado]:
    """Chequeos que no necesitan red."""
    r: list[Resultado] = []
    client_id = (config.google_client_id or "").strip()
    secreto = (config.google_client_secret or "").strip()

    if not client_id:
        r.append(Resultado("error", "Falta GOOGLE_CLIENT_ID en backend/.env: sin él, el botón «Continuar con Google» no aparece."))
    elif not client_id.endswith(".apps.googleusercontent.com"):
        r.append(Resultado("error", "GOOGLE_CLIENT_ID no parece un ID de cliente de Google (debe terminar en .apps.googleusercontent.com)."))
    else:
        r.append(Resultado("ok", "GOOGLE_CLIENT_ID tiene el formato correcto."))
    if client_id != (config.google_client_id or ""):
        r.append(Resultado("error", "GOOGLE_CLIENT_ID tiene espacios al principio o al final: bórralos."))

    if not secreto:
        r.append(Resultado("error", "Falta GOOGLE_CLIENT_SECRET en backend/.env."))
    else:
        r.append(Resultado("ok", "GOOGLE_CLIENT_SECRET está definido."))

    redireccion = urlparse(config.google_redirect_uri)
    # T90: detrás del proxy de Vercel la ruta lleva el prefijo /api (…/api/auth/google/callback).
    if not redireccion.path.endswith(RUTA_CALLBACK):
        r.append(Resultado("error", f"GOOGLE_REDIRECT_URI debe terminar en {RUTA_CALLBACK} (ahora: {config.google_redirect_uri})."))
    elif redireccion.hostname == "127.0.0.1":
        r.append(Resultado("error", "GOOGLE_REDIRECT_URI usa 127.0.0.1: usa localhost, igual que en el navegador, o la cookie de sesión no viaja."))
    else:
        r.append(Resultado("ok", f"GOOGLE_REDIRECT_URI = {config.google_redirect_uri}. Debe estar registrada letra por letra en Google."))

    frontend = urlparse(config.frontend_url)
    if frontend.hostname == "127.0.0.1":
        r.append(Resultado("error", "FRONTEND_URL usa 127.0.0.1: usa localhost."))
    publicado = frontend.hostname not in ("localhost", "127.0.0.1", None)
    if publicado and redireccion.hostname == "localhost":
        r.append(Resultado(
            "error",
            f"FRONTEND_URL es {config.frontend_url} pero GOOGLE_REDIRECT_URI apunta a localhost: "
            f"con el frontend publicado usa {config.frontend_url.rstrip('/')}/api{RUTA_CALLBACK}.",
        ))
    elif redireccion.hostname and frontend.hostname and redireccion.hostname != frontend.hostname:
        r.append(Resultado(
            "aviso",
            f"El frontend ({frontend.hostname}) y la API ({redireccion.hostname}) están en hosts distintos: "
            "la cookie de sesión podría no compartirse.",
        ))
    if redireccion.scheme == "http" and redireccion.hostname not in ("localhost", None):
        r.append(Resultado("error", "Google solo acepta http con localhost: en otro dominio la URI debe usar https."))
    if config.ambiente == "produccion" and not config.cookie_segura:
        r.append(Resultado("error", "En producción COOKIE_SEGURA debe ser true."))
    if re.search(r"\s", config.google_redirect_uri):
        r.append(Resultado("error", "GOOGLE_REDIRECT_URI tiene espacios."))
    return r


def revisar_red(cliente: httpx.Client | None = None) -> Resultado:
    """Comprueba que el backend llegue a Google (lo necesita para validar el id_token)."""
    try:
        cliente = cliente or httpx.Client(timeout=10)
        respuesta = cliente.get(URL_JWKS)
        respuesta.raise_for_status()
        if not respuesta.json().get("keys"):
            return Resultado("error", "Google respondió, pero sin claves públicas.")
        return Resultado("ok", "El backend llega a Google y obtiene sus claves públicas.")
    except Exception as error:  # sin red, proxy, DNS...
        return Resultado("error", f"El backend no llega a Google ({error.__class__.__name__}). Revisa la conexión a internet del equipo o de Docker.")


def revisar_reloj(cliente: httpx.Client | None = None, ahora: float | None = None) -> Resultado:
    """T121: compara la hora de este equipo con la de Google (cabecera Date de su respuesta).

    Si el reloj está atrasado, Google entrega un id_token "del futuro" y el inicio de sesión falla con
    «Google rechazó el inicio de sesión». Con Docker Desktop en Windows pasa tras suspender el notebook.
    """
    try:
        cliente = cliente or httpx.Client(timeout=10)
        fecha = cliente.get(URL_JWKS).headers.get("date")
        hora_google = parsedate_to_datetime(fecha).timestamp()
    except Exception as error:
        return Resultado("aviso", f"No se pudo comparar la hora con Google ({error.__class__.__name__}).")
    diferencia = (time.time() if ahora is None else ahora) - hora_google
    if abs(diferencia) > MARGEN_RELOJ_S:
        sentido = "atrasado" if diferencia < 0 else "adelantado"
        return Resultado(
            "error",
            f"El reloj de este equipo está {sentido} {abs(int(diferencia))} s respecto de Google: el inicio de sesión "
            "con Google va a fallar. Con Docker en Windows: wsl --shutdown, abre Docker Desktop y docker compose up -d.",
        )
    if abs(diferencia) > 30:
        return Resultado("aviso", f"El reloj de este equipo difiere {abs(int(diferencia))} s de Google; aún se tolera, pero conviene sincronizarlo.")
    return Resultado("ok", "La hora de este equipo coincide con la de Google.")


def recordatorios(config: Config) -> list[str]:
    entrada = config.frontend_url.rstrip("/")
    return [
        "En Google, la URI de redireccionamiento autorizada es exactamente la de GOOGLE_REDIRECT_URI.",
        "Si la app está en modo Prueba, el correo del profesor y los del equipo están en «Usuarios de prueba».",
        "Después de cambiar backend/.env, reinicia la API: docker compose up -d api.",
        f"Entra por {entrada} (no 127.0.0.1) y prueba «Continuar con Google» con una cuenta de prueba.",
    ]


def main(argv: list[str] | None = None) -> int:
    config = Config()
    resultados = revisar_configuracion(config)
    if "--sin-red" not in (argv if argv is not None else sys.argv[1:]):
        resultados.append(revisar_red())
        resultados.append(revisar_reloj())
    marcas = {"ok": "[OK]   ", "aviso": "[AVISO]", "error": "[ERROR]"}
    print("Revisión del inicio de sesión con Google\n")
    for r in resultados:
        print(f"{marcas[r.nivel]} {r.texto}")
    print("\nRevisa también a mano:")
    for texto in recordatorios(config):
        print(f"  - {texto}")
    errores = sum(r.nivel == "error" for r in resultados)
    print("\n" + ("Todo listo para probar el SSO." if not errores else f"Hay {errores} error(es) que corregir."))
    return 1 if errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
