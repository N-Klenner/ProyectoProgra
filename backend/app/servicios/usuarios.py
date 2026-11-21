"""Registro, autenticación y cuentas vinculadas a Google."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errores import ErrorApi
from app.modelos import IdentidadExterna, Usuario
from app.seguridad import hashear_password, verificar_password
from app.servicios.verificacion import marcar_verificado


def normalizar_email(email: str) -> str:
    return email.strip().lower()


def buscar_por_email(db: Session, email: str) -> Usuario | None:
    return db.scalar(select(Usuario).where(Usuario.email == normalizar_email(email)))


def registrar(db: Session, email: str, nombre: str, password: str) -> Usuario:
    email = normalizar_email(email)
    if buscar_por_email(db, email):
        raise ErrorApi(
            409,
            "EMAIL_EN_USO",
            "Ya existe una cuenta con ese email. Inicia sesión (con tu contraseña o con Google); "
            "si la creaste con Google, puedes agregarle una contraseña desde «Tu cuenta».",
        )
    usuario = Usuario(email=email, nombre=nombre, password_hash=hashear_password(password))
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError:  # dos registros simultáneos con el mismo email
        db.rollback()
        raise ErrorApi(409, "EMAIL_EN_USO", "Ya existe una cuenta con ese email.") from None
    return usuario


def autenticar(db: Session, email: str, password: str) -> Usuario:
    usuario = buscar_por_email(db, email)
    if not verificar_password(usuario.password_hash if usuario else None, password):
        # Mismo mensaje si el email no existe, la contraseña es incorrecta o la cuenta solo usa Google.
        raise ErrorApi(401, "CREDENCIALES_INVALIDAS", "Email o contraseña incorrectos.")
    return usuario


def desde_proveedor_externo(db: Session, proveedor: str, subject: str, email: str, nombre: str | None) -> Usuario:
    """Busca la cuenta por su identidad externa (ej. Google); si no existe, la vincula o crea una cuenta.

    T89: si ya hay una cuenta con ese email (creada con contraseña), se VINCULA a esta identidad en vez
    de rechazarla. Desde ese momento la persona entra a la misma cuenta con Google o con su contraseña,
    sin preferencia entre uno y otro. Solo es seguro porque quien llama garantiza que el proveedor
    verificó el email (Google con email_verified): así se sabe que quien entra es dueño de ese correo.

    No se vincula si la cuenta ya tiene OTRA identidad del mismo proveedor (otra cuenta de Google con el
    mismo email): se responde 409 IDENTIDAD_YA_VINCULADA para no sumar accesos que el dueño no pidió.

    T118: si la cuenta existente tiene contraseña pero su correo NUNCA se verificó, esa contraseña pudo
    ponerla otra persona que registró el correo antes que su dueña. Se borra y se cierran sus sesiones:
    desde aquí solo entra la dueña del correo, que puede agregar una contraseña nueva en «Tu cuenta».
    Una cuenta que ya verificó su correo (con el código) conserva su contraseña. Entrar con Google deja
    el correo verificado.
    """
    identidad = _buscar_identidad(db, proveedor, subject)
    if identidad:
        if not identidad.usuario.email_verificado:
            marcar_verificado(identidad.usuario)
            db.commit()
        return identidad.usuario
    usuario = buscar_por_email(db, email)
    if usuario is not None:
        if any(i.proveedor == proveedor for i in usuario.identidades):
            raise ErrorApi(
                409, "IDENTIDAD_YA_VINCULADA", "Esa cuenta de ThinkIT ya está vinculada a otra cuenta de Google."
            )
        if not usuario.email_verificado and usuario.password_hash is not None:
            usuario.password_hash = None
            usuario.sesion_version = (usuario.sesion_version or 0) + 1
    else:
        usuario = Usuario(email=normalizar_email(email), nombre=(nombre or email.split("@")[0])[:120])
        db.add(usuario)
        db.flush()
    marcar_verificado(usuario)
    db.add(IdentidadExterna(usuario_id=usuario.id, proveedor=proveedor, subject=subject))
    try:
        db.commit()
    except IntegrityError:
        # Dos inicios de sesión simultáneos con la misma cuenta de Google: el otro ya la vinculó o la creó.
        db.rollback()
        identidad = _buscar_identidad(db, proveedor, subject)
        if identidad is None:
            raise
        return identidad.usuario
    db.refresh(usuario)
    return usuario


def _buscar_identidad(db: Session, proveedor: str, subject: str) -> IdentidadExterna | None:
    return db.scalar(
        select(IdentidadExterna).where(IdentidadExterna.proveedor == proveedor, IdentidadExterna.subject == subject)
    )


def cambiar_password(
    db: Session, usuario: Usuario, password_actual: str | None, password_nueva: str, sesion_con_google: bool = False
) -> Usuario:
    """T89: pone o cambia la contraseña de la cuenta.

    - Cuenta creada con Google (sin contraseña): la agrega sin pedir otra cosa; la sesión abierta con
      Google ya prueba quién es. Desde ahí entra con cualquiera de los dos métodos.
    - Cuenta con contraseña: exige la actual, para que alguien con la sesión abierta en un equipo
      ajeno no pueda cambiarla. Excepción: si la sesión se abrió con Google, Google ya probó que es la
      dueña del email, y así puede recuperar el acceso aunque no recuerde la contraseña (o si otra
      persona registró su email antes que ella).
    En ambos casos sube la versión de sesión (T84): se cierran las demás sesiones de esa persona y
    quien llama emite una cookie nueva para el navegador actual.
    """
    exige_actual = usuario.password_hash is not None and not sesion_con_google
    if exige_actual and not verificar_password(usuario.password_hash, password_actual or ""):
        # 400 y no 401: un 401 haría que el frontend cierre la sesión.
        raise ErrorApi(400, "PASSWORD_ACTUAL_INCORRECTA", "La contraseña actual no es correcta.")
    usuario.password_hash = hashear_password(password_nueva)
    usuario.sesion_version = (usuario.sesion_version or 0) + 1
    db.commit()
    db.refresh(usuario)
    return usuario
