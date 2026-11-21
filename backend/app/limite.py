"""Límite de intentos por IP y por correo (T118).

Sin límite, cualquiera podía probar contraseñas o correos sin parar (el registro responde
EMAIL_EN_USO si el correo ya tiene cuenta). Los contadores viven en memoria del proceso de la API: se
pierden al reiniciarla, lo que basta para una sola instancia (el PC con el túnel o un Cloud Run con
una instancia). Con varias instancias habría que llevarlos a la base o a Redis.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import Request

from app.errores import ErrorApi

# (máximo de intentos, ventana en segundos)
LIMITES: dict[str, tuple[int, int]] = {
    "login_ip": (40, 600),
    "login_email": (10, 600),
    "registro_ip": (20, 3600),
    "codigo_envio": (5, 3600),
    "codigo_confirmar": (20, 3600),
}


def ip_cliente(request: Request) -> str:
    """La IP de quien llama. Detrás de Vercel y del túnel, la conexión llega desde el proxy y la IP real
    viene primera en X-Forwarded-For (Vercel la escribe él mismo). Si no hay cabecera, la de la conexión."""
    reenviada = request.headers.get("x-forwarded-for", "")
    primera = reenviada.split(",")[0].strip()
    if primera:
        return primera
    return request.client.host if request.client else "desconocida"


class Limitador:
    def __init__(self, activo: bool = True) -> None:
        self.activo = activo
        self._candado = threading.Lock()
        self._marcas: dict[tuple[str, str], deque[float]] = {}

    def revisar(self, tipo: str, clave: str) -> None:
        """Cuenta un intento; con el máximo ya alcanzado en la ventana, 429 DEMASIADOS_INTENTOS."""
        if not self.activo:
            return
        maximo, ventana = LIMITES[tipo]
        ahora = time.monotonic()
        with self._candado:
            marcas = self._marcas.setdefault((tipo, clave.lower()), deque())
            while marcas and marcas[0] <= ahora - ventana:
                marcas.popleft()
            if len(marcas) >= maximo:
                espera = int(marcas[0] + ventana - ahora) + 1
                minutos = max(1, round(espera / 60))
                raise ErrorApi(
                    429,
                    "DEMASIADOS_INTENTOS",
                    f"Demasiados intentos. Espera unos {minutos} minuto{'s' if minutos != 1 else ''} y vuelve a probar.",
                    {"reintentar_en_s": espera},
                )
            marcas.append(ahora)


def limitador(request: Request) -> Limitador:
    return request.app.state.limitador
