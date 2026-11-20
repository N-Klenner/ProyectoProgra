"""Guarda y carga proyectos como archivos JSON (suficiente para la CLI; el backend usará PostgreSQL)."""

from __future__ import annotations

from pathlib import Path

from ideator.esquemas.proyecto import Proyecto


def ruta_proyecto(proyecto: Proyecto, carpeta: str | Path) -> Path:
    return Path(carpeta) / f"{proyecto.slug}-{proyecto.id}.json"


def guardar(proyecto: Proyecto, ruta: str | Path) -> Path:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(proyecto.model_dump_json(indent=2), encoding="utf-8")
    temporal.replace(ruta)
    return ruta


def cargar(ruta: str | Path) -> Proyecto:
    return Proyecto.model_validate_json(Path(ruta).read_text(encoding="utf-8"))
