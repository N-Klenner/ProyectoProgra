"""Cliente de inicio de sesión con Google (OpenID Connect, flujo de código de autorización con PKCE).

Flujo:
1. /auth/google/login genera `state`, `nonce` y el verificador PKCE, los guarda firmados en una cookie
   temporal y redirige a Google.
2. Google redirige a /auth/google/callback con `code` y `state`.
3. El backend comprueba `state`, cambia el código por tokens y valida el `id_token`:
   firma (claves públicas de Google), audiencia, emisor, expiración y `nonce`.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt

URL_AUTORIZACION = "https://accounts.google.com/o/oauth2/v2/auth"
URL_TOKEN = "https://oauth2.googleapis.com/token"
URL_JWKS = "https://www.googleapis.com/oauth2/v3/certs"
EMISORES = ("https://accounts.google.com", "accounts.google.com")

# T121: tolerancia al validar las fechas del id_token (iat y exp). Sin ella, si el reloj del equipo que
# corre la API está atrasado aunque sea un segundo respecto de Google, el token "todavía no es válido"
# y Google parece rechazar el inicio de sesión. Pasa mucho con Docker Desktop en Windows después de
# suspender el notebook: el reloj de la máquina virtual queda atrás. 5 minutos es el margen habitual.
MARGEN_RELOJ_S = 300

# T123: intentos para el canje del código si la conexión con Google se corta.
INTENTOS_RED = 2


class ErrorSSO(Exception):
    """El proveedor rechazó el código o el id_token no es válido."""


@dataclass(frozen=True)
class DatosGoogle:
    subject: str
    email: str
    email_verificado: bool
    nombre: str | None


def generar_pkce() -> tuple[str, str]:
    """Devuelve (code_verifier, code_challenge) con método S256."""
    verificador = secrets.token_urlsafe(64)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    return verificador, desafio


class ProveedorGoogle:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        cliente_http: httpx.Client | None = None,
        cliente_jwks: jwt.PyJWKClient | None = None,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        # T123: sin conexiones guardadas entre un login y el siguiente. Con Docker Desktop en Windows y el
        # túnel, una conexión a Google que quedó abierta durante minutos suele estar muerta: el siguiente
        # canje del código fallaba («Server disconnected») y el posterior funcionaba, uno sí y uno no.
        self.cliente_http = cliente_http or httpx.Client(
            timeout=10,
            transport=httpx.HTTPTransport(retries=2, limits=httpx.Limits(max_keepalive_connections=0)),
        )
        self.cliente_jwks = cliente_jwks or jwt.PyJWKClient(URL_JWKS)

    def url_autorizacion(self, state: str, nonce: str, code_challenge: str) -> str:
        parametros = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return f"{URL_AUTORIZACION}?{urlencode(parametros)}"

    def intercambiar_codigo(self, code: str, code_verifier: str, nonce: str) -> DatosGoogle:
        datos = {
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": self.redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": code_verifier,
        }
        respuesta = None
        for intento in range(INTENTOS_RED):
            try:
                respuesta = self.cliente_http.post(URL_TOKEN, data=datos)
                break
            except httpx.HTTPError as error:
                # T123: una conexión cortada se reintenta una vez con una conexión nueva. Si Google alcanzó
                # a usar el código, el reintento responde invalid_grant: el resultado no empeora.
                if not isinstance(error, httpx.TransportError) or intento == INTENTOS_RED - 1:
                    raise ErrorSSO(f"No se pudo contactar a Google ({error.__class__.__name__}: {error}).") from error
        try:
            cuerpo = respuesta.json()
        except ValueError:
            cuerpo = {}
        if respuesta.status_code != 200 or "id_token" not in cuerpo:
            # T121: el motivo que da Google (invalid_grant, invalid_client, redirect_uri_mismatch...) va al
            # log; antes se perdía y no había cómo saber por qué falló.
            motivo = cuerpo.get("error_description") or cuerpo.get("error") or "sin detalle"
            raise ErrorSSO(f"Google rechazó el código ({respuesta.status_code}): {motivo}.")
        return self.validar_id_token(cuerpo["id_token"], nonce)

    def validar_id_token(self, id_token: str, nonce: str) -> DatosGoogle:
        try:
            clave = self.cliente_jwks.get_signing_key_from_jwt(id_token)
            datos = jwt.decode(
                id_token,
                clave.key,
                algorithms=["RS256"],
                audience=self.client_id,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
                leeway=MARGEN_RELOJ_S,
            )
        except jwt.ImmatureSignatureError as error:
            raise ErrorSSO(
                "id_token con fecha futura: el reloj del equipo de la API está atrasado más de "
                f"{MARGEN_RELOJ_S // 60} minutos. Sincroniza la hora (con Docker en Windows: wsl --shutdown "
                "y vuelve a abrir Docker Desktop)."
            ) from error
        except jwt.ExpiredSignatureError as error:
            raise ErrorSSO(
                "id_token vencido: o el reloj del equipo de la API está adelantado, o la respuesta de Google "
                "tardó demasiado. Revisa la hora del equipo."
            ) from error
        except jwt.PyJWTError as error:
            raise ErrorSSO(f"id_token inválido: {error}") from error
        if datos.get("iss") not in EMISORES:
            raise ErrorSSO("id_token con emisor inesperado.")
        if not secrets.compare_digest(str(datos.get("nonce", "")), nonce):
            raise ErrorSSO("El nonce del id_token no coincide.")
        if not datos.get("email"):
            raise ErrorSSO("Google no entregó el email.")
        return DatosGoogle(
            subject=str(datos["sub"]),
            email=str(datos["email"]),
            email_verificado=bool(datos.get("email_verified")),
            nombre=datos.get("name"),
        )
