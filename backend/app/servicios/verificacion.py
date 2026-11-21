"""Verificación del correo con un código de 6 dígitos (T118).

Una cuenta creada con contraseña no prueba que el correo sea de quien lo escribió. Hasta verificarlo
no ve ni acepta invitaciones (ver servicios/invitaciones.py). Se verifica de dos formas:
- entrando con Google con ese mismo correo (Google exige email_verified), o
- con el código que se envía al correo y se confirma en «Tu cuenta».

El código se guarda con hash Argon2, vence en CODIGO_MINUTOS y admite 5 intentos; pedir otro anula el
anterior.
"""

from __future__ import annotations

import logging
import secrets
import smtplib
from datetime import timedelta
from email.message import EmailMessage

from sqlalchemy.orm import Session

from app.config import Config
from app.errores import ErrorApi
from app.marca import MARCA
from app.modelos import Usuario, ahora, como_utc
from app.seguridad import hashear_password, verificar_password

log = logging.getLogger("ideator")

MAX_INTENTOS_CODIGO = 5


def envio_disponible(config: Config) -> bool:
    """Hay forma de hacer llegar el código: SMTP configurado, o desarrollo (el código va al registro)."""
    return bool(config.smtp_host) or not config.es_produccion


def _enviar_correo(config: Config, destino: str, codigo: str) -> None:
    if not config.smtp_host:
        # Solo en desarrollo (envio_disponible lo impide en producción): para probar sin servidor de correo.
        log.warning("Código de verificación para %s: %s (sin SMTP_HOST, no se envió por correo)", destino, codigo)
        return
    mensaje = EmailMessage()
    mensaje["Subject"] = f"{MARCA}: tu código de verificación es {codigo}"
    mensaje["From"] = config.smtp_remitente or config.smtp_usuario
    mensaje["To"] = destino
    mensaje.set_content(
        f"Tu código para verificar tu correo en {MARCA} es:\n\n    {codigo}\n\n"
        f"Vence en {config.codigo_minutos} minutos. Si no lo pediste, ignora este mensaje."
    )
    try:
        with smtplib.SMTP(config.smtp_host, config.smtp_puerto, timeout=20) as servidor:
            servidor.starttls()
            if config.smtp_usuario:
                servidor.login(config.smtp_usuario, config.smtp_password)
            servidor.send_message(mensaje)
    except (OSError, smtplib.SMTPException) as error:
        log.error("No se pudo enviar el código de verificación: %s", error)
        raise ErrorApi(
            503, "CORREO_NO_ENVIADO",
            "No se pudo enviar el correo con el código. Intenta más tarde o entra con Google con este correo.",
        ) from None


def enviar_codigo(db: Session, usuario: Usuario, config: Config) -> None:
    if usuario.email_verificado:
        raise ErrorApi(409, "CORREO_YA_VERIFICADO", "Tu correo ya está verificado.")
    if not envio_disponible(config):
        raise ErrorApi(
            503, "VERIFICACION_NO_DISPONIBLE",
            "Por ahora no se pueden enviar códigos por correo. Para verificar tu correo, cierra sesión y entra "
            "con «Continuar con Google» usando este mismo correo.",
        )
    codigo = f"{secrets.randbelow(1_000_000):06d}"
    usuario.codigo_verificacion_hash = hashear_password(codigo)
    usuario.codigo_verificacion_expira = ahora() + timedelta(minutes=config.codigo_minutos)
    usuario.codigo_verificacion_intentos = 0
    db.commit()
    _enviar_correo(config, usuario.email, codigo)


def confirmar_codigo(db: Session, usuario: Usuario, codigo: str) -> Usuario:
    if usuario.email_verificado:
        return usuario
    if not usuario.codigo_verificacion_hash or not usuario.codigo_verificacion_expira:
        raise ErrorApi(400, "CODIGO_NO_SOLICITADO", "Primero pide un código: te lo enviamos a tu correo.")
    if como_utc(usuario.codigo_verificacion_expira) <= ahora():
        raise ErrorApi(400, "CODIGO_VENCIDO", "El código venció. Pide uno nuevo.")
    if (usuario.codigo_verificacion_intentos or 0) >= MAX_INTENTOS_CODIGO:
        raise ErrorApi(400, "CODIGO_AGOTADO", "Se agotaron los intentos con este código. Pide uno nuevo.")
    if not verificar_password(usuario.codigo_verificacion_hash, codigo.strip()):
        usuario.codigo_verificacion_intentos = (usuario.codigo_verificacion_intentos or 0) + 1
        db.commit()
        quedan = MAX_INTENTOS_CODIGO - usuario.codigo_verificacion_intentos
        # 400 y no 401: un 401 haría que el frontend cierre la sesión.
        raise ErrorApi(
            400, "CODIGO_INCORRECTO",
            f"El código no es correcto. Te quedan {quedan} intento{'s' if quedan != 1 else ''}." if quedan
            else "El código no es correcto y se agotaron los intentos. Pide uno nuevo.",
        )
    marcar_verificado(usuario)
    db.commit()
    db.refresh(usuario)
    return usuario


def marcar_verificado(usuario: Usuario) -> None:
    usuario.email_verificado = True
    usuario.codigo_verificacion_hash = None
    usuario.codigo_verificacion_expira = None
    usuario.codigo_verificacion_intentos = 0
