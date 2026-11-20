"""Formato único de error: {"error": {"codigo": "...", "mensaje": "...", "detalles": [...]}}."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("ideator")


class ErrorApi(Exception):
    def __init__(
        self,
        estado: int,
        codigo: str,
        mensaje: str,
        detalles: list | dict | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(mensaje)
        self.estado = estado
        self.codigo = codigo
        self.mensaje = mensaje
        self.detalles = detalles
        self.headers = headers


def respuesta_error(estado: int, codigo: str, mensaje: str, detalles=None, headers=None) -> JSONResponse:
    cuerpo: dict = {"codigo": codigo, "mensaje": mensaje}
    if detalles is not None:
        cuerpo["detalles"] = detalles
    return JSONResponse({"error": cuerpo}, status_code=estado, headers=headers)


CODIGOS_HTTP = {
    400: "SOLICITUD_INVALIDA",
    401: "NO_AUTENTICADO",
    403: "SIN_PERMISO",
    404: "RUTA_NO_ENCONTRADA",
    405: "METODO_NO_PERMITIDO",
}


def registrar_manejadores(app: FastAPI) -> None:
    @app.exception_handler(ErrorApi)
    async def _error_api(_: Request, error: ErrorApi):
        return respuesta_error(error.estado, error.codigo, error.mensaje, error.detalles, error.headers)

    @app.exception_handler(RequestValidationError)
    async def _validacion(_: Request, error: RequestValidationError):
        detalles = [
            {"campo": ".".join(str(p) for p in e["loc"] if p != "body"), "mensaje": e["msg"]}
            for e in error.errors()
        ]
        return respuesta_error(422, "DATOS_INVALIDOS", "Los datos enviados no son válidos.", detalles)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, error: StarletteHTTPException):
        codigo = CODIGOS_HTTP.get(error.status_code, "ERROR_HTTP")
        return respuesta_error(error.status_code, codigo, str(error.detail), headers=error.headers)

    @app.exception_handler(Exception)
    async def _inesperado(request: Request, error: Exception):
        log.exception("Error no controlado en %s %s", request.method, request.url.path)
        return respuesta_error(500, "ERROR_INTERNO", "Ocurrió un error inesperado.")
