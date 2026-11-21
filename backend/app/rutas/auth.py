"""Registro, inicio y cierre de sesión con email y contraseña."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.config import Config
from app.db import obtener_sesion
from app.dependencias import metodo_sesion_actual, obtener_config, usuario_actual, usuario_opcional
from app.esquemas.auth import CodigoEntrada, LoginEntrada, PasswordEntrada, RegistroEntrada, UsuarioSalida
from app.limite import Limitador, ip_cliente, limitador
from app.modelos import Usuario
from app.seguridad import borrar_cookie_sesion, poner_cookie_sesion
from app.servicios import usuarios, verificacion

router = APIRouter(prefix="/auth", tags=["autenticación"])


@router.post("/registro", status_code=201, response_model=UsuarioSalida, summary="Crear cuenta e iniciar sesión")
def registro(
    datos: RegistroEntrada,
    request: Request,
    respuesta: Response,
    db: Session = Depends(obtener_sesion),
    config: Config = Depends(obtener_config),
    limites: Limitador = Depends(limitador),
):
    limites.revisar("registro_ip", ip_cliente(request))  # T118
    usuario = usuarios.registrar(db, datos.email, datos.nombre, datos.password)
    poner_cookie_sesion(respuesta, usuario, config)
    return UsuarioSalida.desde(usuario)


@router.post("/login", response_model=UsuarioSalida, summary="Iniciar sesión con email y contraseña")
def login(
    datos: LoginEntrada,
    request: Request,
    respuesta: Response,
    db: Session = Depends(obtener_sesion),
    config: Config = Depends(obtener_config),
    limites: Limitador = Depends(limitador),
):
    # T118: por IP (muchas cuentas desde un lugar) y por correo (muchas claves contra una cuenta).
    limites.revisar("login_ip", ip_cliente(request))
    limites.revisar("login_email", usuarios.normalizar_email(datos.email))
    usuario = usuarios.autenticar(db, datos.email, datos.password)
    poner_cookie_sesion(respuesta, usuario, config)
    return UsuarioSalida.desde(usuario)


@router.post("/logout", status_code=204, summary="Cerrar sesión (invalida los tokens ya emitidos)")
def logout(
    usuario: Usuario | None = Depends(usuario_opcional),
    db: Session = Depends(obtener_sesion),
    config: Config = Depends(obtener_config),
):
    """T84: además de borrar la cookie, sube la versión de sesión del usuario. Así un token copiado
    antes del cierre deja de valer (401 SESION_INVALIDA), y también las sesiones abiertas de ese usuario
    en otros navegadores. Sin sesión válida responde 204 igual: cerrar sesión dos veces no es un error."""
    if usuario is not None:
        usuario.sesion_version = (usuario.sesion_version or 0) + 1
        db.commit()
    respuesta = Response(status_code=204)
    borrar_cookie_sesion(respuesta, config)
    return respuesta


@router.get("/me", response_model=UsuarioSalida, summary="Usuario de la sesión actual")
def yo(usuario: Usuario = Depends(usuario_actual), metodo: str = Depends(metodo_sesion_actual)):
    return UsuarioSalida.desde(usuario, sesion_con_google=metodo == "google")


@router.post("/password", response_model=UsuarioSalida, summary="Agregar o cambiar la contraseña de la cuenta")
def cambiar_password(
    datos: PasswordEntrada,
    respuesta: Response,
    usuario: Usuario = Depends(usuario_actual),
    metodo: str = Depends(metodo_sesion_actual),
    db: Session = Depends(obtener_sesion),
    config: Config = Depends(obtener_config),
):
    """T89: una cuenta creada con Google agrega aquí su contraseña (y queda con los dos métodos);
    una cuenta con contraseña la cambia indicando la actual, salvo que la sesión se haya abierto con
    Google, que ya probó que es la dueña del email. Cierra las demás sesiones del usuario."""
    usuario = usuarios.cambiar_password(
        db, usuario, datos.password_actual, datos.password_nueva, sesion_con_google=metodo == "google"
    )
    poner_cookie_sesion(respuesta, usuario, config, metodo)
    return UsuarioSalida.desde(usuario, sesion_con_google=metodo == "google")


# --- T118: verificación del correo -------------------------------------------------------------


@router.post("/verificacion/enviar", status_code=204, summary="Enviar al correo un código para verificarlo")
def enviar_codigo(
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(obtener_sesion),
    config: Config = Depends(obtener_config),
    limites: Limitador = Depends(limitador),
):
    """Sin SMTP en producción responde 503 VERIFICACION_NO_DISPONIBLE: se verifica entrando con Google."""
    limites.revisar("codigo_envio", str(usuario.id))
    verificacion.enviar_codigo(db, usuario, config)
    return Response(status_code=204)


@router.post("/verificacion/confirmar", response_model=UsuarioSalida, summary="Confirmar el código recibido")
def confirmar_codigo(
    datos: CodigoEntrada,
    usuario: Usuario = Depends(usuario_actual),
    metodo: str = Depends(metodo_sesion_actual),
    db: Session = Depends(obtener_sesion),
    limites: Limitador = Depends(limitador),
):
    limites.revisar("codigo_confirmar", str(usuario.id))
    usuario = verificacion.confirmar_codigo(db, usuario, datos.codigo)
    return UsuarioSalida.desde(usuario, sesion_con_google=metodo == "google")


@router.get("/verificacion/disponible", summary="Indica si se pueden enviar códigos por correo")
def verificacion_disponible(config: Config = Depends(obtener_config)):
    return {"disponible": verificacion.envio_disponible(config)}
