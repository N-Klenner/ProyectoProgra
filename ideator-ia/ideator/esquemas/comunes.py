"""Tipos compartidos: etapas, estados, preguntas, supuestos y mensajes."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


def ahora() -> datetime:
    return datetime.now(timezone.utc)


class Base(BaseModel):
    """Base de todos los modelos: ignora claves extra para tolerar respuestas de modelos locales."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class Etapa(str, Enum):
    PRODUCTO = "producto"
    DATOS = "datos"
    API = "api"
    FRONTEND = "frontend"
    PRUEBAS = "pruebas"  # T94: pruebas unitarias y funcionales con origen verificado
    ARQUITECTURA = "arquitectura"
    REVISION = "revision"


ORDEN_ETAPAS: list[Etapa] = [
    Etapa.PRODUCTO,
    Etapa.DATOS,
    Etapa.API,
    Etapa.FRONTEND,
    Etapa.PRUEBAS,
    Etapa.ARQUITECTURA,
    Etapa.REVISION,
]

NOMBRES_ETAPA: dict[Etapa, str] = {
    Etapa.PRODUCTO: "Producto",
    Etapa.DATOS: "Modelo de datos",
    Etapa.API: "Backend y API",
    Etapa.FRONTEND: "Frontend",
    Etapa.PRUEBAS: "Pruebas",
    Etapa.ARQUITECTURA: "Arquitectura",
    Etapa.REVISION: "Revisión final",
}


class Agente(str, Enum):
    """Los tres agentes de IA (T95). Cada uno tiene su prompt, su contexto y lo que puede modificar.

    No conversan entre ellos con la IA: se comunican por el estado del proyecto (lo aprobado, la fila de
    preguntas y los pendientes), que el orquestador les entrega. Ver `ideator/orquestador/agentes.py`.
    """

    ENTREVISTADOR = "entrevistador"  # conversa con el equipo y registra lo que decide
    CONSTRUCTOR = "constructor"  # propone las etapas técnicas y audita la especificación antes de los .md
    PRUEBAS = "pruebas"  # gestor de pruebas: deriva las pruebas de lo aprobado y verifica su origen


NOMBRES_AGENTE: dict[Agente, str] = {
    Agente.ENTREVISTADOR: "Entrevistador",
    Agente.CONSTRUCTOR: "Constructor",
    Agente.PRUEBAS: "Gestor de pruebas",
}


class EstadoEtapa(str, Enum):
    BLOQUEADA = "bloqueada"
    EN_CURSO = "en_curso"
    DESACTUALIZADA = "desactualizada"
    APROBADA = "aprobada"


class EstadoPregunta(str, Enum):
    ABIERTA = "abierta"
    RESPONDIDA = "respondida"
    DESCARTADA = "descartada"


class Pregunta(Base):
    id: str
    etapa: Etapa
    texto: str
    opciones: list[str] = Field(default_factory=list)
    bloqueante: bool = False
    campo_afectado: str | None = None
    motivo: str | None = None
    sugerencia: str | None = None  # orientación opcional de la IA (qué se hace habitualmente); nunca se aplica sola
    origen: Literal["ia", "contradiccion", "preparacion"] = "ia"
    estado: EstadoPregunta = EstadoPregunta.ABIERTA
    respuesta: str | None = None
    # T180: la decisión en una frase autocontenida (la escribe la IA al registrar la respuesta). La sección 16 de la
    # especificación muestra esto y no la respuesta del chat («yo no pedí eso», «Hoy dice…»).
    decision: str | None = None
    creada_en: datetime = Field(default_factory=ahora)


class Supuesto(Base):
    id: str
    etapa: Etapa
    texto: str
    # T180: un supuesto se retira (la IA lo pone en «supuestos_retirados», el equipo lo descarta, otro supuesto lo
    # reemplaza o una propuesta completa rehace la etapa). Uno retirado no va al contexto de la IA ni a los .md.
    vigente: bool = True
    reemplazado_por: str | None = None
    creado_en: datetime = Field(default_factory=ahora)


class Mensaje(Base):
    rol: Literal["usuario", "asistente"]
    etapa: Etapa
    contenido: str
    agente: Agente | None = None  # T95: qué agente escribió la respuesta (None en los mensajes del usuario)
    # T137: lo que quedó guardado (y lo que no) en el turno que respondió este mensaje, calculado por el programa:
    # {"cambios": [...], "cambios_omitidos": n, "campos_descartados": [...]}. Se guarda con el mensaje para que la
    # nota siga bajo él al recargar la página o si la respuesta HTTP se cortó (Vercel, 120 s).
    nota: dict | None = None
    creado_en: datetime = Field(default_factory=ahora)


class EventoAuditoria(Base):
    accion: str
    detalle: str = ""
    etapa: Etapa | None = None
    creado_en: datetime = Field(default_factory=ahora)
