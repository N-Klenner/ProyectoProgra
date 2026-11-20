"""Catálogo de las cinco arquitecturas base.

Las cuatro primeras son provisionales hasta que el profesor confirme las oficiales;
la quinta es la propia del equipo. Para cambiarlas basta editar
`ideator/datos/arquitecturas_base.json`.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources


@lru_cache(maxsize=1)
def arquitecturas_base() -> list[dict]:
    texto = resources.files("ideator").joinpath("datos/arquitecturas_base.json").read_text(encoding="utf-8")
    return json.loads(texto)


def arquitectura_por_id(id_arquitectura: str | None) -> dict | None:
    for arquitectura in arquitecturas_base():
        if arquitectura["id"] == id_arquitectura:
            return arquitectura
    return None
