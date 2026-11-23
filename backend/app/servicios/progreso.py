"""Progreso de los pedidos a la IA y cuánto suelen tardar (T115).

Con un modelo local, un turno puede tardar de segundos a varios minutos según la etapa, el largo de la
respuesta y si hubo que reintentar. Un texto fijo («puede tardar un par de minutos») no sirve: en Arquitectura
mentía. Aquí se guarda, en memoria del proceso de la API:

- el pedido en curso de cada proyecto: qué tipo de pedido es y en qué intento va (1 de 3, 2 de 3…);
- T124: qué se pidió (acción) y el mensaje que mandó el usuario, en la etapa en que va a quedar. Así la
  interfaz lo vuelve a mostrar («Tú, enviando…») si se cambia de pestaña, se recarga la página o lo mira
  otro integrante: antes solo lo tenía la pestaña que envió el pedido y se perdía al salir de ella;
- cuánto tardaron los últimos pedidos que terminaron bien, por tipo y etapa, medidos en este mismo equipo.

El tiempo esperado es la mediana de los últimos `MUESTRAS` pedidos iguales (misma etapa y tipo; si no hay,
del mismo tipo en cualquier etapa). Sin pedidos anteriores (por ejemplo, recién encendida la API) no se
inventa un número: la interfaz dice que todavía no hay una medición. La API corre en un solo proceso, así que
basta con memoria; al reiniciarla se vuelve a medir.
"""

from __future__ import annotations

import statistics
import threading
import time
import uuid
from collections import deque

MUESTRAS = 5

_candado = threading.Lock()
_en_curso: dict[uuid.UUID, dict] = {}
_duraciones: dict[str, deque[float]] = {}


def tipo_de(esquema: str | None) -> str | None:
    """El tipo de pedido según el esquema que se le pidió a la IA."""
    if not esquema:
        return None
    if esquema.startswith("propuesta_"):
        return "propuesta"
    return {"respuesta_turno": "conversacion", "respuesta_preparacion": "auditoria"}.get(esquema, esquema)


def empezar(proyecto_id: uuid.UUID, etapa: str, accion: str | None = None, mensaje: str | None = None) -> None:
    with _candado:
        _en_curso[proyecto_id] = {
            "etapa": etapa, "tipo": None, "intento": None, "intentos": None, "inicio": time.monotonic(),
            "accion": accion, "mensaje": mensaje,
        }


def anotar(proyecto_id: uuid.UUID, mensaje: str) -> None:
    """T124: el mensaje del usuario cuando se arma dentro del pedido (responder o modificar una respuesta)."""
    with _candado:
        pedido = _en_curso.get(proyecto_id)
        if pedido is not None:
            pedido["mensaje"] = mensaje


def intento(proyecto_id: uuid.UUID, numero: int, total: int, esquema: str) -> None:
    with _candado:
        pedido = _en_curso.get(proyecto_id)
        if pedido is not None:
            pedido.update(tipo=tipo_de(esquema), intento=numero, intentos=total)


def terminar(proyecto_id: uuid.UUID, exito: bool) -> float | None:
    """Cierra el pedido. Si terminó bien y llamó a la IA, su duración queda como muestra. Devuelve los segundos."""
    with _candado:
        pedido = _en_curso.pop(proyecto_id, None)
        if pedido is None:
            return None
        segundos = time.monotonic() - pedido["inicio"]
        if exito and pedido["tipo"]:
            for clave in (f"{pedido['tipo']}:{pedido['etapa']}", pedido["tipo"]):
                _duraciones.setdefault(clave, deque(maxlen=MUESTRAS)).append(segundos)
        return segundos


def estimado(tipo: str | None, etapa: str | None) -> tuple[int | None, int]:
    """(segundos esperados, cuántas mediciones lo respaldan). (None, 0) si todavía no hay mediciones."""
    if not tipo:
        return None, 0
    with _candado:
        for clave in (f"{tipo}:{etapa}", tipo):
            muestras = list(_duraciones.get(clave) or [])
            if muestras:
                return round(statistics.median(muestras)), len(muestras)
    return None, 0


def estado(proyecto_id: uuid.UUID) -> dict:
    """Lo que la interfaz muestra del pedido en curso: qué se pidió, el mensaje enviado, el intento y el
    tiempo esperado. {} si no hay pedido en curso; sin intento ni tiempo si todavía no llamó a la IA."""
    with _candado:
        pedido = dict(_en_curso.get(proyecto_id) or {})
    if not pedido:
        return {}
    pedido_de = {"etapa": pedido["etapa"], "accion": pedido.get("accion"), "mensaje": pedido.get("mensaje")}  # T124
    if not pedido.get("tipo"):
        return pedido_de
    segundos, muestras = estimado(pedido["tipo"], pedido["etapa"])
    return {
        **pedido_de,
        "tipo": pedido["tipo"],
        "intento": pedido["intento"],
        "intentos": pedido["intentos"],
        "estimado_segundos": segundos,
        "muestras": muestras,
    }


# ---------------------------------------------------------------------------
# T137 (error 6 de la corrida de la lavandería): pedidos con número propio
# ---------------------------------------------------------------------------
# Vercel corta la espera a los 120 s con un 502. La API sigue y termina el turno, pero la interfaz tomaba el 502 como
# «la API no está» y devolvía el texto al cuadro: si la persona lo reenviaba, el turno se hacía dos veces. Ahora la
# interfaz manda un número de pedido (cabecera X-Pedido-Id). Aquí se recuerda en qué quedó cada pedido: si se corta
# la conexión, la interfaz pregunta por él hasta que termine y recibe el mismo resultado; si llega otra vez el mismo
# pedido, no se vuelve a hacer.
MAX_PEDIDOS = 300
VIGENCIA_PEDIDO_S = 3 * 3600
_pedidos: dict[tuple[uuid.UUID, str], dict] = {}


def _limpiar_pedidos() -> None:
    limite = time.monotonic() - VIGENCIA_PEDIDO_S
    for clave in [c for c, p in _pedidos.items() if p["momento"] < limite]:
        _pedidos.pop(clave, None)
    while len(_pedidos) > MAX_PEDIDOS:
        _pedidos.pop(next(iter(_pedidos)))


def pedido(proyecto_id: uuid.UUID, pedido_id: str) -> dict | None:
    with _candado:
        dato = _pedidos.get((proyecto_id, pedido_id))
        return dict(dato) if dato else None


def pedido_empezado(proyecto_id: uuid.UUID, pedido_id: str) -> bool:
    """Anota el pedido como en curso. False si ya existía (llegó dos veces)."""
    with _candado:
        _limpiar_pedidos()
        if (proyecto_id, pedido_id) in _pedidos:
            return False
        _pedidos[(proyecto_id, pedido_id)] = {"estado": "en_curso", "momento": time.monotonic()}
        return True


def pedido_terminado(proyecto_id: uuid.UUID, pedido_id: str, resultado: dict | None = None, error: dict | None = None) -> None:
    with _candado:
        _pedidos[(proyecto_id, pedido_id)] = {
            "estado": "error" if error else "listo", "momento": time.monotonic(), "resultado": resultado, "error": error,
        }


def reiniciar() -> None:
    """Para las pruebas."""
    with _candado:
        _en_curso.clear()
        _duraciones.clear()
        _pedidos.clear()
