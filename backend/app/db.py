"""Motor de base de datos y sesiones."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


def crear_motor(url: str) -> Engine:
    if url.startswith("sqlite"):
        opciones: dict = {"connect_args": {"check_same_thread": False}}
        if ":memory:" in url or url.rstrip("/").endswith("sqlite+pysqlite:"):
            opciones["poolclass"] = StaticPool
        motor = create_engine(url, **opciones)

        @event.listens_for(motor, "connect")
        def _activar_fk(conexion, _):  # SQLite no aplica FK ni ON DELETE CASCADE por defecto
            cursor = conexion.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return motor
    # Sesión en UTC: todas las fechas de la API salen con la misma zona horaria.
    return create_engine(url, pool_pre_ping=True, connect_args={"options": "-c timezone=utc"})


def crear_fabrica(motor: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=motor, expire_on_commit=False)


def obtener_sesion(request: Request) -> Iterator[Session]:
    sesion = request.app.state.fabrica_sesiones()
    try:
        yield sesion
    finally:
        sesion.close()
