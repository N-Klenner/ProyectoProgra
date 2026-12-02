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

DIA = 86400

# (máximo de intentos, ventana en segundos). T140: "registro_ip" y los tres "ia_*" se pueden cambiar con
# variables de entorno (ver Config y Limitador.desde_config); 0 o menos = sin límite para ese tipo.
LIMITES: dict[str, tuple[int, int]] = {
    "login_ip": (40, 600),
    "login_email": (10, 600),
    "registro_ip": (20, 3600),
    "codigo_envio": (5, 3600),
    "codigo_confirmar": (20, 3600),
    # T140: pedidos a la IA (mensajes, propuestas, respuestas y auditoría) en 24 horas
    "ia_usuario": (300, DIA),
    "ia_ip": (1000, DIA),
    "ia_total": (3000, DIA),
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
    def __init__(self, activo: bool = True, limites: dict[str, tuple[int, int]] | None = None) -> None:
        self.activo = activo
        self.limites = {**LIMITES, **(limites or {})}
        self._candado = threading.Lock()
        self._marcas: dict[tuple[str, str], deque[float]] = {}

    @classmethod
    def desde_config(cls, config) -> "Limitador":
        """T140: los máximos que se ajustan sin tocar código (LIMITE_REGISTROS_IP_HORA, LIMITE_IA_*)."""
        return cls(config.limite_intentos, {
            "registro_ip": (config.limite_registros_ip_hora, 3600),
            "ia_usuario": (config.limite_ia_usuario_dia, DIA),
            "ia_ip": (config.limite_ia_ip_dia, DIA),
            "ia_total": (config.limite_ia_total_dia, DIA),
        })

    def revisar(self, tipo: str, clave: str, codigo: str = "DEMASIADOS_INTENTOS", mensaje: str | None = None) -> None:
        """Cuenta un intento; con el máximo ya alcanzado en la ventana, 429 (por defecto DEMASIADOS_INTENTOS).
        `mensaje` puede traer {espera}, que se reemplaza por «unos N minutos» o «unas N horas»."""
        if not self.activo:
            return
        maximo, ventana = self.limites[tipo]
        if maximo <= 0:
            return
        ahora = time.monotonic()
        with self._candado:
            marcas = self._marcas.setdefault((tipo, clave.lower()), deque())
            while marcas and marcas[0] <= ahora - ventana:
                marcas.popleft()
            if len(marcas) >= maximo:
                espera = int(marcas[0] + ventana - ahora) + 1
                texto = mensaje or "Demasiados intentos. Espera {espera} y vuelve a probar."
                raise ErrorApi(
                    429, codigo, texto.format(espera=_espera(espera)), {"reintentar_en_s": espera, "maximo": maximo},
                    headers={"Retry-After": str(espera)},
                )
            marcas.append(ahora)


def _espera(segundos: int) -> str:
    """«unos 5 minutos», «1 minuto», «unas 3 horas»."""
    if segundos >= 5400:
        horas = round(segundos / 3600)
        return f"unas {horas} horas"
    minutos = max(1, round(segundos / 60))
    return f"unos {minutos} minutos" if minutos != 1 else "1 minuto"


def limitador(request: Request) -> Limitador:
    return request.app.state.limitador
