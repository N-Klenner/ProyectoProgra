"""IDs estables de las pruebas al volver a proponerlas (T182).

Caso Salud Familiar (7-dic): «Pedir una propuesta completa» en Pruebas numeraba desde PR-01, así que PR-01 pasó de
«edad 18 años» a «rectificación» y las citas a PR-xx en la arquitectura y el chat quedaron apuntando a otra prueba.
Ahora una prueba que verifica lo mismo que una anterior (mismo origen y misma cita, o mismo origen y nombre) conserva
su ID, y las nuevas siguen después del mayor ID que ya existió: un ID nunca cambia de significado.
"""

from __future__ import annotations

import re

from ideator.orquestador.respaldo import normalizar

_NUMERO = re.compile(r"^PR-(\d+)$", re.IGNORECASE)


def _numero(ident: str) -> int:
    m = _NUMERO.match(str(ident or "").strip())
    return int(m.group(1)) if m else 0


def _claves(caso: dict) -> list[tuple]:
    origen = str(caso.get("origen", "")).strip().upper()
    return [
        ("cita", origen, normalizar(str(caso.get("cita", ""))), str(caso.get("clase", "normal"))),
        ("nombre", origen, normalizar(str(caso.get("nombre", "")))),
    ]


def asignar_ids(anteriores: list[dict], nuevos: list[dict], ocupados: set[str]) -> list[str]:
    """El ID de cada prueba de `nuevos`, en el mismo orden. `anteriores` son las pruebas que tenía la etapa y
    `ocupados` los IDs que no se pueden usar (las pruebas que pidió el equipo, que se mantienen)."""
    ocupados = {o.upper() for o in ocupados}
    disponibles: dict[tuple, list[str]] = {}
    for caso in anteriores:
        ident = str(caso.get("id", "")).upper()
        if not _numero(ident) or ident in ocupados:
            continue
        for clave in _claves(caso):
            disponibles.setdefault(clave, []).append(ident)
    usados = set(ocupados)
    salida: list[str | None] = [None] * len(nuevos)
    for indice, caso in enumerate(nuevos):  # primero los que verifican lo mismo que una anterior
        for clave in _claves(caso):
            libre = next((i for i in disponibles.get(clave, []) if i not in usados), None)
            if libre:
                salida[indice] = libre
                usados.add(libre)
                break
    siguiente = max([_numero(str(c.get("id", ""))) for c in anteriores] + [_numero(o) for o in ocupados] + [0]) + 1
    for indice in range(len(nuevos)):
        if salida[indice] is None:
            while f"PR-{siguiente:02d}" in usados:
                siguiente += 1
            salida[indice] = f"PR-{siguiente:02d}"
            usados.add(salida[indice])
            siguiente += 1
    return [s for s in salida if s]


def renumerar_referencias(caso: dict, mapa: dict[str, str]) -> None:
    """Las referencias internas («como en PR-03») al ID nuevo."""
    for clave in ("nombre", "dado", "cuando", "entonces", "calculo"):
        if isinstance(caso.get(clave), str):
            caso[clave] = re.sub(r"\bPR-\d+\b", lambda m: mapa.get(m.group(0).upper(), m.group(0)), caso[clave])
