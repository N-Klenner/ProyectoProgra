from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, EmailStr, Field, StringConstraints

Nombre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class RegistroEntrada(BaseModel):
    email: EmailStr
    nombre: Nombre
    password: str = Field(min_length=8, max_length=128)


class LoginEntrada(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PasswordEntrada(BaseModel):
    """T89: password_actual solo se pide si la cuenta ya tiene contraseña."""

    password_actual: str | None = Field(default=None, max_length=128)
    password_nueva: str = Field(min_length=8, max_length=128)


class CodigoEntrada(BaseModel):
    """T118: el código de 6 dígitos que llegó al correo."""

    codigo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=6, pattern=r"^[0-9]{6}$")]


class UsuarioSalida(BaseModel):
    id: uuid.UUID
    email: str
    nombre: str
    tiene_password: bool
    proveedores: list[str]
    creado_en: datetime
    # T89: la sesión actual se abrió con Google (entonces cambiar la contraseña no pide la actual).
    sesion_con_google: bool = False
    # T118: el correo está probado como de esta persona (Google o código por correo).
    email_verificado: bool = False

    @classmethod
    def desde(cls, usuario, sesion_con_google: bool = False) -> "UsuarioSalida":
        return cls(
            sesion_con_google=sesion_con_google,
            email_verificado=bool(usuario.email_verificado),
            id=usuario.id,
            email=usuario.email,
            nombre=usuario.nombre,
            tiene_password=usuario.password_hash is not None,
            proveedores=sorted({i.proveedor for i in usuario.identidades}),
            creado_en=usuario.creado_en,
        )
