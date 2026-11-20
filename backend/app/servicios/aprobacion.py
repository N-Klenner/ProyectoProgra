"""Quién puede aprobar una etapa y cuándo (T92).

Regla de Nico (20-11-2026): **solo el owner puede forzar la aprobación de una etapa.**

- Las preguntas bloqueantes abiertas y las etapas anteriores sin aprobar impiden aprobar a TODOS,
  también al owner (lo decide el núcleo, `compuertas.problemas_para_aprobar`: 409 ETAPA_NO_APROBABLE).
- Una etapa está **lista** cuando, además, no le quedan pendientes (checklist incompleto o errores
  de consistencia) sin marcar a mano por el owner (T50). Lista = el programa determina que se puede
  avanzar: el editor aprueba.
- Aprobar con pendientes sin marcar es **forzar**: solo el owner (403 APROBAR_SOLO_OWNER para el
  editor, con la lista de lo que falta). Queda en la auditoría como `etapa_aprobada_forzada`.
- Las otras dos formas de saltarse una bloqueante también son de owner: quitarle lo de bloqueante
  («No bloquea») y descartarla mientras está abierta. Marcar una pregunta como bloqueante o descartar
  una que no bloquea lo sigue pudiendo hacer el editor.
- El lector (viewer) no aprueba nunca (la ruta pide editor: 403 ROL_INSUFICIENTE).

La regla vive en el backend y no en el núcleo `ideator-ia`: el núcleo no conoce roles. La interfaz solo
oculta o deshabilita los botones; quien decide es la API.
"""

from __future__ import annotations

from ideator.esquemas.comunes import EstadoPregunta
from ideator.esquemas.comunes import Etapa as EtapaIA
from ideator.esquemas.proyecto import Proyecto as ProyectoIA
from ideator.orquestador.compuertas import pendientes

from app.errores import ErrorApi
from app.permisos import Rol

CODIGO_SOLO_OWNER = "APROBAR_SOLO_OWNER"


def pendientes_sin_marcar(ia: ProyectoIA, etapa: EtapaIA, marcados: set[str]) -> list[str]:
    """Los pendientes de la etapa que el owner no dio por cumplidos a mano."""
    return [p for p in pendientes(ia, etapa) if p not in marcados]


def exigir_que_pueda_aprobar(rol: Rol, faltan: list[str]) -> bool:
    """Lanza 403 si quien no es owner intenta aprobar con pendientes. Devuelve True si la aprobación es forzada."""
    if not faltan:
        return False
    if rol != Rol.OWNER:
        raise ErrorApi(
            403, CODIGO_SOLO_OWNER,
            "La etapa todavía tiene pendientes. Solo el owner del proyecto puede aprobarla así; "
            "resuélvelos con Ideator o pídele al owner que la apruebe.",
            faltan,
        )
    return True


def exigir_que_pueda_cambiar_pregunta(
    rol: Rol, ia: ProyectoIA, codigo: str, bloqueante: bool | None, estado: str | None
) -> None:
    """Quitar «bloqueante» o descartar una bloqueante abierta equivale a forzar: solo el owner."""
    if rol == Rol.OWNER:
        return
    pregunta = ia.pregunta(codigo)
    if pregunta is None or not pregunta.bloqueante:
        return
    if bloqueante is False:
        raise ErrorApi(
            403, CODIGO_SOLO_OWNER,
            "Solo el owner del proyecto puede decidir que una pregunta bloqueante ya no bloquea.",
        )
    if estado == "descartada" and pregunta.estado == EstadoPregunta.ABIERTA:
        raise ErrorApi(
            403, CODIGO_SOLO_OWNER,
            "Solo el owner del proyecto puede descartar una pregunta bloqueante.",
        )
