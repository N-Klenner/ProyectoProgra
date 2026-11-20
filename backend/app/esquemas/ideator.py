"""Entradas y salidas de los endpoints del proceso de definición."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]


class EtapaResumen(BaseModel):
    tipo: str
    nombre: str
    numero: int
    estado: str
    version: int
    aprobada_en: datetime | None
    preguntas_abiertas: int
    bloqueantes_abiertas: int
    pendientes: int = Field(description="Faltas del checklist y errores de consistencia: no impiden aprobar, sí generar. No cuenta los que el owner dio por cumplidos.")


class Ocupado(BaseModel):
    por: str
    desde: datetime


class ResumenIdeator(BaseModel):
    etapa_actual: str
    etapas: list[EtapaResumen]
    version_contenido: int
    preparacion_al_dia: bool
    supuestos: int
    listo_para_generar: bool
    problemas_para_generar: list[str] = Field(description="Incluye los pendientes de cada etapa aprobada.")
    ocupado: Ocupado | None
    necesita_inicio: bool = Field(
        False,
        description="Proyecto recién creado: la interfaz debe llamar a POST /ideator/iniciar para que la IA haga la primera pregunta.",
    )
    # Una sola pregunta a la vez (T72/T74): la que se muestra en la etapa actual y cuántas esperan detrás.
    pregunta_en_pantalla: str | None = Field(
        None, description="Código de la única pregunta abierta que se muestra ahora (la primera de la fila).",
    )
    preguntas_en_espera: int = Field(0, description="Preguntas abiertas que esperan su turno detrás de la que se muestra.")


class PreguntaSalida(BaseModel):
    codigo: str
    etapa: str
    texto: str
    opciones: list[str]
    bloqueante: bool
    motivo: str | None
    sugerencia: str | None = None
    campo_afectado: str | None
    origen: str
    estado: str
    respuesta: str | None
    respondida_por: str | None = None
    creada_en: datetime


class SupuestoSalida(BaseModel):
    codigo: str
    etapa: str
    texto: str
    creado_en: datetime


class ProblemaSalida(BaseModel):
    severidad: Literal["error", "advertencia"]
    descripcion: str


class VersionAprobada(BaseModel):
    version: int
    aprobada_en: datetime
    aprobada_por: str | None


class RequisitoSalida(BaseModel):
    """Un pendiente de la etapa (checklist o consistencia) y si el owner lo dio por cumplido a mano."""

    texto: str
    cumplido_a_mano: bool
    marcable: bool = Field(True, description="false si es un dato que piden los documentos: hay que completarlo (T56).")
    marcado_por: str | None = None
    marcado_en: datetime | None = None


class RequisitoCambio(BaseModel):
    texto: Texto
    cumplido: bool
    version: int = Field(ge=0, description="Versión de la etapa que vio el owner; si cambió, se responde 409.")


class EtapaDetalle(BaseModel):
    tipo: str
    nombre: str
    estado: str
    version: int
    es_actual: bool
    artefacto: dict
    preguntas: list[PreguntaSalida]
    supuestos: list[SupuestoSalida]
    consistencia: list[ProblemaSalida]
    faltantes_para_aprobar: list[str] = Field(
        description="Lo que IMPIDE aprobar: preguntas bloqueantes abiertas y etapas anteriores sin aprobar."
    )
    pendientes: list[str] = Field(
        description="Lo que falta completar: no impide aprobar la etapa, pero sí generar los documentos."
    )
    requisitos: list[RequisitoSalida] = Field(
        default_factory=list,
        description="Los mismos pendientes, con la marca manual del owner. Los marcados no impiden generar (T50).",
    )
    versiones_aprobadas: list[VersionAprobada]


class ArtefactoCambio(BaseModel):
    artefacto: dict
    version: int = Field(ge=0, description="Versión de la etapa que vio el usuario; si cambió, se responde 409.")


class MensajeEntrada(BaseModel):
    contenido: Texto


class MensajeSalida(BaseModel):
    id: int
    etapa: str
    rol: str
    autor_id: uuid.UUID | None
    autor_nombre: str | None
    contenido: str
    creado_en: datetime


class TurnoSalida(BaseModel):
    mensaje: str
    campos_cambiados: list[str]
    # Lo que la IA quiso registrar sin respaldo en lo que escribió el equipo, y por eso no se registró
    # (T65/T66). Cada elemento es "campo: motivo".
    campos_descartados: list[str] = []
    preguntas_nuevas: list[PreguntaSalida]
    preguntas_resueltas: list[str]
    # Preguntas que la IA sacó de la fila porque ya no aplican (T72/T74).
    preguntas_retiradas: list[str] = []
    supuestos_nuevos: list[SupuestoSalida]
    contradicciones: list[PreguntaSalida]
    reintentos: int
    resumen: ResumenIdeator


class RespuestaEntrada(BaseModel):
    respuesta: Texto


class RespuestaCambio(BaseModel):
    """Modificar la respuesta de una pregunta ya respondida (T70).

    `respuesta_anterior` es la respuesta que el usuario tenía a la vista: si otro integrante la cambió
    entretanto, se responde 409 VERSION_DESACTUALIZADA (bloqueo optimista, como el `version` de las etapas).
    """

    respuesta: Texto
    respuesta_anterior: str = Field(
        max_length=10000,
        description="La respuesta que se estaba viendo al editar (tal como la entrega GET /preguntas).",
    )


class PreguntaCambio(BaseModel):
    bloqueante: bool | None = None
    estado: Literal["descartada"] | None = None

    @model_validator(mode="after")
    def _algo_que_cambiar(self):
        if self.bloqueante is None and self.estado is None:
            raise ValueError("Indica 'bloqueante' o 'estado'.")
        return self


class ReaperturaSalida(BaseModel):
    desactualizadas: list[str]
    resumen: ResumenIdeator


class Recomendacion(BaseModel):
    etapa: str
    descripcion: str


class PreparacionSalida(BaseModel):
    mensaje: str
    preguntas_nuevas: list[PreguntaSalida]
    recomendaciones: list[Recomendacion]
    resumen: ResumenIdeator


class ExportacionEntrada(BaseModel):
    forzar: bool = Field(False, description="Genera aunque la auditoría final no esté al día. Nunca omite las bloqueantes.")


class ExportacionSalida(BaseModel):
    id: uuid.UUID
    version_contenido: int
    generado_por: str | None
    creado_en: datetime
    archivos: list[str]
