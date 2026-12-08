"""Estado completo de un proyecto de ThinkIT."""

from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import datetime

from pydantic import Field, model_validator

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


def agregar_etapa_pruebas(datos: dict) -> dict:
    """Completa un proyecto guardado antes de T94, que tenía seis etapas, con la etapa Pruebas.

    Si el proyecto todavía no aprueba Frontend, Pruebas queda bloqueada y se llega a ella normalmente. Si ya la
    aprobó, Pruebas queda en curso y pasa a ser la etapa actual; Arquitectura y Revisión, si ya se habían
    trabajado, quedan por revisar, igual que al reabrir una etapa (ver `Orquestador.reabrir`). La migración
    0007 del backend hace lo mismo en la base de datos.
    """
    etapas = datos.get("etapas")
    if not isinstance(etapas, dict) or not etapas or Etapa.PRUEBAS.value in {str(getattr(k, "value", k)) for k in etapas}:
        return datos

    def estado_de(nombre: str) -> str:
        fila = etapas.get(nombre) or etapas.get(Etapa(nombre)) or {}
        valor = fila.get("estado") if isinstance(fila, dict) else getattr(fila, "estado", None)
        return str(getattr(valor, "value", valor) or EstadoEtapa.BLOQUEADA.value)

    datos = {**datos, "etapas": dict(etapas)}
    frontend_aprobada = estado_de("frontend") == EstadoEtapa.APROBADA.value
    datos["etapas"][Etapa.PRUEBAS.value] = {
        "estado": (EstadoEtapa.EN_CURSO if frontend_aprobada else EstadoEtapa.BLOQUEADA).value,
        "artefacto": ARTEFACTOS[Etapa.PRUEBAS]().model_dump(mode="json"),
    }
    actual = str(getattr(datos.get("etapa_actual"), "value", datos.get("etapa_actual")) or "producto")
    if frontend_aprobada and actual in ("arquitectura", "revision"):
        for posterior in ("arquitectura", "revision"):
            if estado_de(posterior) in (EstadoEtapa.APROBADA.value, EstadoEtapa.EN_CURSO.value):
                clave = posterior if posterior in datos["etapas"] else Etapa(posterior)
                fila = datos["etapas"][clave]
                fila = dict(fila) if isinstance(fila, dict) else fila.model_dump()
                fila["estado"] = EstadoEtapa.DESACTUALIZADA.value
                datos["etapas"][clave] = fila
        datos["etapa_actual"] = Etapa.PRUEBAS.value
        datos["preparacion_en_version"] = None
    return datos


def _codigo_supuesto(texto: str | None) -> int | None:
    """«S-012», «s-12» o «S12» → 12."""
    m = re.fullmatch(r"\s*S-?0*(\d+)\s*", str(texto or ""), re.IGNORECASE)
    return int(m.group(1)) if m else None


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

    @model_validator(mode="before")
    @classmethod
    def _completar_etapas(cls, datos):
        return agregar_etapa_pruebas(datos) if isinstance(datos, dict) else datos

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

    def supuestos_vigentes(self, etapa: Etapa | None = None) -> list[Supuesto]:
        """T180: los supuestos que siguen valiendo (los retirados quedan solo como historial)."""
        return [s for s in self.supuestos if s.vigente and (etapa is None or s.etapa == etapa)]

    def supuesto(self, id_supuesto: str) -> Supuesto | None:
        clave = _codigo_supuesto(id_supuesto)
        return next((s for s in self.supuestos if _codigo_supuesto(s.id) == clave), None) if clave else None

    def retirar_supuesto(self, id_supuesto: str, reemplazado_por: str | None = None, motivo: str = "") -> Supuesto | None:
        """T180: marca un supuesto como no vigente. Devuelve None si no existe o ya estaba retirado."""
        supuesto = self.supuesto(id_supuesto)
        if supuesto is None or not supuesto.vigente:
            return None
        supuesto.vigente = False
        supuesto.reemplazado_por = reemplazado_por
        detalle = f"{supuesto.id}" + (f" (lo reemplaza {reemplazado_por})" if reemplazado_por else "") + (f": {motivo}" if motivo else "")
        self.registrar("supuesto_retirado", detalle[:300], supuesto.etapa)
        return supuesto

    def agregar_supuesto(self, etapa: Etapa, texto: str) -> Supuesto | None:
        """Agrega un supuesto. T180: antes solo crecían (192 en el caso Salud Familiar, algunos repetidos 3 o 4 veces,
        y los viejos contradecían a los nuevos). Ahora, si ya hay uno vigente que dice lo mismo con las mismas
        palabras, no se agrega (devuelve None); si dice casi lo mismo con otras palabras, el nuevo lo reemplaza."""
        from ideator.orquestador.documentos import mismo_supuesto, mismo_texto

        texto = (texto or "").strip()
        if not texto:
            return None
        vigentes = self.supuestos_vigentes()
        if any(mismo_texto(texto, s.texto) for s in vigentes):
            return None
        supuesto = Supuesto(id=f"S-{len(self.supuestos) + 1:03d}", etapa=etapa, texto=texto)
        for anterior in vigentes:
            if mismo_supuesto(texto, anterior.texto):
                self.retirar_supuesto(anterior.id, reemplazado_por=supuesto.id, motivo="dice lo mismo que el nuevo")
        self.supuestos.append(supuesto)
        return supuesto

    def guardar_artefacto(self, etapa: Etapa, artefacto: dict, motivo: str) -> None:
        estado = self.etapas[etapa]
        estado.artefacto = artefacto
        estado.version += 1
        self.version_global += 1
        self.registrar("artefacto_actualizado", motivo, etapa)
