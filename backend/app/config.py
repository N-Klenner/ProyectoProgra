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
    # T90: otros orígenes que pueden llamar a la API desde el navegador, separados por comas
    # (por ejemplo, http://localhost:5173 cuando FRONTEND_URL apunta a Vercel). Con el proxy /api de
    # Vercel el navegador no hace llamadas entre dominios, así que normalmente queda vacía.
    cors_origenes_extra: str = ""

    # SSO con Google (OpenID Connect). Sin client_id, el SSO queda desactivado.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://localhost:8000/auth/google/callback"

    invitacion_dias: int = 7

    # T118: envío del código de verificación por correo (SMTP). Sin SMTP_HOST, en desarrollo el código
    # se escribe en el registro de la API (docker compose logs api) y en producción no se envía: la
    # persona verifica su correo entrando con Google. Con Gmail: smtp.gmail.com, puerto 587, el correo
    # como usuario y una «contraseña de aplicación» (no la contraseña normal).
    smtp_host: str = ""
    smtp_puerto: int = 587
    smtp_usuario: str = ""
    smtp_password: str = ""
    smtp_remitente: str = ""  # vacío: se usa SMTP_USUARIO
    codigo_minutos: int = 15

    # T118: límite de intentos (por IP y por correo) en login, registro y código de verificación.
    limite_intentos: bool = True
    # T140: cuentas nuevas por IP en una hora. En una feria todos comparten la wifi (la misma IP): súbelo.
    limite_registros_ip_hora: int = 20
    # T140: pedidos a la IA en 24 horas (mensajes, propuestas, respuestas, auditoría). Protege el saldo de la
    # API de Claude si alguien abusa. 0 = sin límite. Los contadores viven en la memoria de la API (una sola
    # instancia en Cloud Run) y vuelven a cero al reiniciarla o publicar una versión nueva.
    limite_ia_usuario_dia: int = 300
    limite_ia_ip_dia: int = 1000
    limite_ia_total_dia: int = 3000

    def origenes_cors(self) -> list[str]:
        """FRONTEND_URL más CORS_ORIGENES_EXTRA, sin barras finales ni repetidos (T90)."""
        origenes: list[str] = []
        for origen in [self.frontend_url, *self.cors_origenes_extra.split(",")]:
            origen = origen.strip().rstrip("/")
            if origen and origen not in origenes:
                origenes.append(origen)
        return origenes

    @property
    def es_produccion(self) -> bool:
        return self.ambiente == "produccion"

    def validar_para_produccion(self) -> None:
        if self.ambiente == "produccion":
            if self.secret_key == CLAVE_POR_DEFECTO or len(self.secret_key) < 32:
                raise RuntimeError("En producción SECRET_KEY debe definirse y tener al menos 32 caracteres.")
            if not self.cookie_segura:
                raise RuntimeError("En producción COOKIE_SEGURA debe ser true.")
