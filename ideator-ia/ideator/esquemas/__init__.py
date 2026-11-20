"""Módulo 2: esquemas de los artefactos de cada etapa y de las respuestas de la IA."""

from ideator.esquemas.artefactos import (
    ARTEFACTOS,
    ArtefactoApi,
    ArtefactoArquitectura,
    ArtefactoDatos,
    ArtefactoFrontend,
    ArtefactoProducto,
    ArtefactoRevision,
)
from ideator.esquemas.comunes import (
    NOMBRES_ETAPA,
    ORDEN_ETAPAS,
    Etapa,
    EstadoEtapa,
    EstadoPregunta,
    Mensaje,
    Pregunta,
    Supuesto,
)
from ideator.esquemas.proyecto import Proyecto
from ideator.esquemas.respuestas import (
    Cambio,
    ContradiccionDetectada,
    PreguntaNueva,
    RespuestaPreparacion,
    RespuestaTurno,
    VacioDetectado,
    crear_modelo_propuesta,
)

__all__ = [
    "ARTEFACTOS",
    "ArtefactoApi",
    "ArtefactoArquitectura",
    "ArtefactoDatos",
    "ArtefactoFrontend",
    "ArtefactoProducto",
    "ArtefactoRevision",
    "Cambio",
    "ContradiccionDetectada",
    "EstadoEtapa",
    "EstadoPregunta",
    "Etapa",
    "Mensaje",
    "NOMBRES_ETAPA",
    "ORDEN_ETAPAS",
    "Pregunta",
    "PreguntaNueva",
    "Proyecto",
    "RespuestaPreparacion",
    "RespuestaTurno",
    "Supuesto",
    "VacioDetectado",
    "crear_modelo_propuesta",
]
