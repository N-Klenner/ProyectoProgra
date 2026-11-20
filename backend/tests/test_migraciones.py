"""La migración de Alembic debe crear exactamente lo que describen los modelos."""

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config as ConfigAlembic
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.db import crear_motor
from app.modelos import Base

from conftest import URL_PRUEBAS

RAIZ = Path(__file__).resolve().parents[1]


def _url_migracion(tmp_path) -> str:
    # Con SQLite se usa un archivo temporal (Alembic abre su propia conexión).
    return f"sqlite+pysqlite:///{tmp_path / 'migracion.db'}" if URL_PRUEBAS.startswith("sqlite") else URL_PRUEBAS


def _alembic(url: str) -> ConfigAlembic:
    config = ConfigAlembic(str(RAIZ / "alembic.ini"))
    config.set_main_option("script_location", str(RAIZ / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    return config


def test_migracion_coincide_con_los_modelos(tmp_path):
    url = _url_migracion(tmp_path)
    motor = crear_motor(url)
    Base.metadata.drop_all(motor)
    with motor.begin() as conexion:
        conexion.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    try:
        command.upgrade(_alembic(url), "head")
        with motor.connect() as conexion:
            diferencias = compare_metadata(MigrationContext.configure(conexion), Base.metadata)
            assert diferencias == [], diferencias
            assert set(inspect(conexion).get_table_names()) >= set(Base.metadata.tables)
        command.downgrade(_alembic(url), "base")
        with motor.connect() as conexion:
            assert set(inspect(conexion).get_table_names()) <= {"alembic_version"}
    finally:
        Base.metadata.drop_all(motor)
        with motor.begin() as conexion:
            conexion.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
        motor.dispose()
