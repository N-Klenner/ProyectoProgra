"""Tope diario de pedidos a la IA (T140).

Con ThinkIT publicado en Google Cloud y Claude Haiku 5.5, cada pedido a la IA se paga con la API key del
equipo. En la feria cualquiera puede crear una cuenta, así que se limita cuántos pedidos se aceptan en 24
horas: por cuenta (LIMITE_IA_USUARIO_DIA), por IP (LIMITE_IA_IP_DIA) y en total (LIMITE_IA_TOTAL_DIA).

Es un middleware ASGI propio (no `@app.middleware`) para no tocar las rutas de la IA ni cambiar cómo
terminan los turnos cuando el navegador corta la conexión. Solo mira los POST y PUT que llaman a la IA;
el resto pasa sin contar. Un pedido sin sesión válida tampoco cuenta: la ruta responde 401 igual.
"""

from __future__ import annotations

import re

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from app.errores import ErrorApi, respuesta_error
from app.limite import Limitador, ip_cliente
from app.seguridad import COOKIE_SESION, leer_token_sesion

# Las rutas que hacen trabajar a la IA (backend/app/rutas/ideator.py).
RUTAS_IA = re.compile(
    r"^/proyectos/[^/]+/(?:"
    r"ideator/iniciar|etapas/[^/]+/(?:mensajes|proponer)|preguntas/[^/]+/(?:responder|respuesta)|preparacion"
    r")/?$"
)
METODOS_IA = {"POST", "PUT"}

MENSAJE_USUARIO = (
    "Llegaste al máximo de {maximo} pedidos a ThinkIT por día para tu cuenta. Podrás seguir en {espera}."
)
MENSAJE_IP = "Desde esta red se alcanzó el máximo de pedidos a ThinkIT por hoy. Podrás seguir en {espera}."
MENSAJE_TOTAL = "ThinkIT alcanzó su límite de uso por hoy. Vuelve a intentarlo en {espera}."


def es_pedido_ia(metodo: str, ruta: str) -> bool:
    return metodo in METODOS_IA and bool(RUTAS_IA.match(ruta))


class LimiteIA:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not es_pedido_ia(scope["method"], scope["path"]):
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        aplicacion = scope["app"]
        usuario = _usuario(request, aplicacion.state.config)
        if usuario is not None:
            try:
                revisar(aplicacion.state.limitador, usuario, ip_cliente(request))
            except ErrorApi as error:
                respuesta = respuesta_error(error.estado, error.codigo, error.mensaje, error.detalles, error.headers)
                await respuesta(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _usuario(request: Request, config) -> str | None:
    cabecera = request.headers.get("authorization", "")
    token = cabecera[7:].strip() if cabecera.lower().startswith("bearer ") else request.cookies.get(COOKIE_SESION)
    if not token:
        return None
    usuario = leer_token_sesion(token, config)
    return str(usuario) if usuario else None


def revisar(limites: Limitador, usuario: str, ip: str) -> None:
    """Cuenta el pedido en los tres contadores; el primero que esté lleno responde 429 LIMITE_IA.
    Se revisa primero el de la cuenta: así quien abusa se frena antes de gastar el cupo de los demás."""
    limites.revisar("ia_usuario", usuario, "LIMITE_IA", MENSAJE_USUARIO.replace("{maximo}", str(limites.limites["ia_usuario"][0])))
    limites.revisar("ia_ip", ip, "LIMITE_IA", MENSAJE_IP)
    limites.revisar("ia_total", "todos", "LIMITE_IA", MENSAJE_TOTAL)
