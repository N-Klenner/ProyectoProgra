"""Configuración leída de variables de entorno (o de backend/.env)."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict

CLAVE_POR_DEFECTO = "cambia-esta-clave-en-produccion"


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ambiente: str = "desarrollo"
    database_url: str = "postgresql+psycopg://ideator:ideator@localhost:5432/ideator"

    # Sesión
    secret_key: str = CLAVE_POR_DEFECTO
    sesion_horas: int = 8
    cookie_segura: bool = False  # true en producción (solo HTTPS)

    # Frontend: origen permitido por CORS y destino después del login con Google
    frontend_url: str = "http://localhost:5173"

    # SSO con Google (OpenID Connect). Sin client_id, el SSO queda desactivado.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://localhost:8000/auth/google/callback"

    invitacion_dias: int = 7

    def validar_para_produccion(self) -> None:
        if self.ambiente == "produccion":
            if self.secret_key == CLAVE_POR_DEFECTO or len(self.secret_key) < 32:
                raise RuntimeError("En producción SECRET_KEY debe definirse y tener al menos 32 caracteres.")
            if not self.cookie_segura:
                raise RuntimeError("En producción COOKIE_SEGURA debe ser true.")
