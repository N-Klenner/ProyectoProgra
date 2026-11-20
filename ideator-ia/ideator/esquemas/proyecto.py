"""Estado completo de un proyecto de Ideator."""

from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import datetime

from pydantic import Field

from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import (
    ORDEN_ETAPAS,
    Base,
    EstadoEtapa,
    EstadoPregunta,
    Etapa,
    EventoAuditoria,
    Mensaje,
    Pregunta,
    Supuesto,
    ahora,
)


class VersionArtefacto(Base):
    version: int
    artefacto: dict
    aprobada_en: datetime = Field(default_factory=ahora)


class EstadoEtapaProyecto(Base):
    estado: EstadoEtapa = EstadoEtapa.BLOQUEADA
    artefacto: dict = Field(default_factory=dict)
    version: int = 0
    aprobada_en: datetime | None = None
    versiones_aprobadas: list[VersionArtefacto] = Field(default_factory=list)


def slug(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-zA-Z0-9]+", "-", base).strip("-").lower()
    return base or "proyecto"


class Proyecto(Base):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    nombre: str
    idea_inicial: str
    creado_en: datetime = Field(default_factory=ahora)
    etapa_actual: Etapa = Etapa.PRODUCTO
    etapas: dict[Etapa, EstadoEtapaProyecto] = Field(default_factory=dict)
    preguntas: list[Pregunta] = Field(default_factory=list)
    supuestos: list[Supuesto] = Field(default_factory=list)
    mensajes: list[Mensaje] = Field(default_factory=list)
    auditoria: list[EventoAuditoria] = Field(default_factory=list)
    version_global: int = 0
    preparacion_en_version: int | None = None

    @classmethod
    def nuevo(cls, nombre: str, idea_inicial: str) -> "Proyecto":
        etapas = {}
        for etapa in ORDEN_ETAPAS:
            etapas[etapa] = EstadoEtapaProyecto(
                estado=EstadoEtapa.EN_CURSO if etapa == Etapa.PRODUCTO else EstadoEtapa.BLOQUEADA,
                artefacto=ARTEFACTOS[etapa]().model_dump(mode="json"),
            )
        proyecto = cls(nombre=nombre, idea_inicial=idea_inicial, etapas=etapas)
        proyecto.registrar("proyecto_creado", f"Idea inicial: {idea_inicial}")
        return proyecto

    # -- consultas --------------------------------------------------------

    @property
    def slug(self) -> str:
        return slug(self.nombre)

    def artefacto(self, etapa: Etapa):
        """Artefacto de la etapa como modelo Pydantic validado."""
        return ARTEFACTOS[etapa].model_validate(self.etapas[etapa].artefacto)

    def estado(self, etapa: Etapa) -> EstadoEtapa:
        return self.etapas[etapa].estado

    def preguntas_abiertas(self, etapa: Etapa | None = None, solo_bloqueantes: bool = False) -> list[Pregunta]:
        return [
            p
            for p in self.preguntas
            if p.estado == EstadoPregunta.ABIERTA
            and (etapa is None or p.etapa == etapa)
            and (not solo_bloqueantes or p.bloqueante)
        ]

    def pregunta(self, id_pregunta: str) -> Pregunta | None:
        for p in self.preguntas:
            if p.id.lower() == id_pregunta.lower():
                return p
        return None

    def mensajes_de(self, etapa: Etapa) -> list[Mensaje]:
        return [m for m in self.mensajes if m.etapa == etapa]

    # -- modificaciones ---------------------------------------------------

    def registrar(self, accion: str, detalle: str = "", etapa: Etapa | None = None) -> None:
        self.auditoria.append(EventoAuditoria(accion=accion, detalle=detalle, etapa=etapa))

    def agregar_pregunta(self, **datos) -> Pregunta:
        pregunta = Pregunta(id=f"P-{len(self.preguntas) + 1:03d}", **datos)
        self.preguntas.append(pregunta)
        return pregunta

    def agregar_supuesto(self, etapa: Etapa, texto: str) -> Supuesto:
        supuesto = Supuesto(id=f"S-{len(self.supuestos) + 1:03d}", etapa=etapa, texto=texto)
        self.supuestos.append(supuesto)
        return supuesto

    def guardar_artefacto(self, etapa: Etapa, artefacto: dict, motivo: str) -> None:
        estado = self.etapas[etapa]
        estado.artefacto = artefacto
        estado.version += 1
        self.version_global += 1
        self.registrar("artefacto_actualizado", motivo, etapa)
