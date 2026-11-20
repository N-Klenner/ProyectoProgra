"""Entorno de Alembic: usa DATABASE_URL de la configuración y los modelos de app.modelos."""

from logging.config import fileConfig

from alembic import context

from app.config import Config
from app.db import crear_motor
import app.modelos_ideator  # noqa: F401  (registra las tablas de Ideator en Base.metadata)
from app.modelos import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    # Permite que las pruebas pasen la URL con config.set_main_option("sqlalchemy.url", ...)
    return config.get_main_option("sqlalchemy.url") or Config().database_url


def run_migrations_offline() -> None:
    url = _url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=url.startswith("sqlite"),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = _url()
    motor = crear_motor(url)
    with motor.connect() as conexion:
        context.configure(
            connection=conexion,
            target_metadata=target_metadata,
            render_as_batch=url.startswith("sqlite"),
        )
        with context.begin_transaction():
            context.run_migrations()
    motor.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
