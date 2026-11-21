"""Correo verificado y código de verificación por correo (T118).

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-21

- `usuario.email_verificado`: el correo está probado como de esa persona. Sin esto no se ven ni se aceptan
  invitaciones (antes, cualquiera podía registrarse con el correo de una persona invitada y aceptar su
  invitación).
- `usuario.codigo_verificacion_hash`, `codigo_verificacion_expira`, `codigo_verificacion_intentos`: el
  código de 6 dígitos que se envía al correo, guardado con hash.

Datos existentes: las cuentas que ya tienen Google vinculado quedan verificadas (Google exige
email_verified para entrar). Las cuentas solo con contraseña quedan sin verificar: confirman el código
desde «Tu cuenta» o entran una vez con Google con ese mismo correo.
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usuario", sa.Column("email_verificado", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("usuario", sa.Column("codigo_verificacion_hash", sa.String(255), nullable=True))
    op.add_column("usuario", sa.Column("codigo_verificacion_expira", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "usuario", sa.Column("codigo_verificacion_intentos", sa.Integer(), nullable=False, server_default="0")
    )
    op.execute(
        "UPDATE usuario SET email_verificado = true "
        "WHERE id IN (SELECT usuario_id FROM identidad_externa)"
    )


def downgrade() -> None:
    op.drop_column("usuario", "codigo_verificacion_intentos")
    op.drop_column("usuario", "codigo_verificacion_expira")
    op.drop_column("usuario", "codigo_verificacion_hash")
    op.drop_column("usuario", "email_verificado")
