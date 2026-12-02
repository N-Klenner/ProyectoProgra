"""Aplicación FastAPI.

Se crea con una fábrica para que las pruebas usen otra base de datos:
    uvicorn app.main:crear_app --factory --reload
"""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from ideator.config import Config as ConfigIA
from ideator.config import cargar_config as cargar_config_ia
from ideator.esquemas.comunes import Agente
from ideator.proveedores import ProveedorLLM, crear_equipo
from ideator.proveedores.claude import REINTENTOS_RED_CLAUDE

from app import __version__
from app.config import Config
from app.db import crear_fabrica, crear_motor
from app.errores import registrar_manejadores
from app.limite import Limitador
from app.limite_ia import LimiteIA
from app.marca import MARCA
from app.rutas import auditoria, auth, exportaciones, ideator, invitaciones, miembros, proyectos, salud, sso
from app.servicios.estado_ideator import ContextoIA, liberar_bloqueos_huerfanos
from app.sso_google import ProveedorGoogle


def crear_contexto_ia(config_ia: ConfigIA) -> ContextoIA:
    """El proveedor de IA (LM Studio, Claude o falso) se crea en el primer uso: si falta una credencial,
    la API arranca igual y las rutas de IA responden 503 IA_NO_DISPONIBLE con el motivo."""
    candado = threading.Lock()
    creado: list[dict[Agente, ProveedorLLM]] = []

    def obtener_proveedor() -> dict[Agente, ProveedorLLM]:
        # T95: un proveedor por agente (Entrevistador, Constructor y Gestor de pruebas). Sin
        # IDEATOR_MODELO_<AGENTE>, los tres comparten el mismo.
        with candado:
            if not creado:
                creado.append(crear_equipo(config_ia))
            return creado[0]

    # El bloqueo dura más que la peor operación posible: todos los intentos agotando el tiempo de espera.
    # Con Claude, el SDK repite una vez cada llamada si falla por algo pasajero (429, 5xx, red) (T76).
    llamadas_por_intento = 1 + REINTENTOS_RED_CLAUDE if config_ia.proveedor == "claude" else 1
    peor_caso = int(config_ia.timeout_s * (config_ia.max_reintentos + 1) * llamadas_por_intento) + 100
    return ContextoIA(
        obtener_proveedor=obtener_proveedor,
        max_reintentos=config_ia.max_reintentos,
        historial_turnos=config_ia.historial_turnos,
        bloqueo_segundos=peor_caso,
        max_tokens_turno=config_ia.max_tokens_turno,
    )


log = logging.getLogger("ideator")


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    """Al arrancar, libera los proyectos que quedaron "ocupados" si la API se cerró a mitad de un turno (T55)."""
    try:
        with app.state.fabrica_sesiones() as db:
            liberados = liberar_bloqueos_huerfanos(db)
        if liberados:
            log.warning("Se liberaron %s proyectos que quedaron ocupados por un turno interrumpido.", liberados)
    except Exception:  # base sin migrar o sin conexión: la API arranca igual y el error se verá al usarla
        log.exception("No se pudieron revisar los bloqueos al arrancar.")
    yield


def crear_app(config: Config | None = None, config_ia: ConfigIA | None = None) -> FastAPI:
    config = config or Config()
    config.validar_para_produccion()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    # T118: en producción no se publica la documentación interactiva (/docs, /redoc ni /openapi.json).
    sin_docs = {"docs_url": None, "redoc_url": None, "openapi_url": None} if config.es_produccion else {}
    app = FastAPI(
        **sin_docs,
        lifespan=ciclo_de_vida,
        title=f"{MARCA} API",
        version=__version__,
        description=(
            "Usuarios, autenticación (contraseña y Google), proyectos, roles e invitaciones, "
            "y el proceso de definición por etapas con IA hasta generar los tres documentos Markdown (especificación, pruebas y arquitectura)."
        ),
    )
    motor = crear_motor(config.database_url)
    app.state.config = config
    app.state.limitador = Limitador.desde_config(config)  # T118; T140: máximos desde la configuración
    app.state.motor = motor
    app.state.fabrica_sesiones = crear_fabrica(motor)
    app.state.proveedor_google = (
        ProveedorGoogle(config.google_client_id, config.google_client_secret or "", config.google_redirect_uri)
        if config.google_client_id
        else None
    )
    app.state.contexto_ia = crear_contexto_ia(config_ia or cargar_config_ia())

    # T140: tope diario de pedidos a la IA por cuenta, por IP y en total (ver app/limite_ia.py). Va antes que
    # CORS para que la respuesta 429 también lleve las cabeceras de CORS.
    app.add_middleware(LimiteIA)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.origenes_cors(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    registrar_manejadores(app)

    @app.middleware("http")
    async def sin_cache_en_autenticacion(request: Request, call_next):
        """T93: nada de /auth se guarda en caché (navegador, Vercel ni Cloudflare). Así, al volver atrás
        desde Google, el navegador vuelve a preguntar por la sesión en vez de reusar una respuesta vieja."""
        respuesta = await call_next(request)
        if "/auth/" in request.url.path:
            respuesta.headers["Cache-Control"] = "no-store"
            respuesta.headers["Pragma"] = "no-cache"
        return respuesta

    for modulo in (salud, auth, sso, proyectos, miembros, invitaciones, auditoria, ideator, exportaciones):
        app.include_router(modulo.router)
    return app
