"""Formas de las respuestas que se le piden a la IA."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import ConfigDict, Field, create_model

from ideator.esquemas.comunes import Base


class PreguntaNueva(Base):
    texto: str
    opciones: list[str] = Field(default_factory=list)
    bloqueante: bool = Field(
        description=(
            "true SOLO si es una decisión que únicamente el usuario puede tomar, sin respuesta razonable "
            "por defecto, y adivinarla cambiaría el diseño. Máximo una por turno."
        )
    )
    campo_afectado: str | None = None
    motivo: str | None = Field(
        default=None, description="Por qué importa la pregunta. Obligatorio si es bloqueante: qué se rompería al adivinar."
    )
    sugerencia: str | None = Field(
        default=None,
        description=(
            "Solo en preguntas técnicas o de detalle: qué se hace habitualmente en proyectos parecidos y por qué, "
            "como orientación. Vacío en preguntas sobre qué quiere el usuario, sus usuarios, su negocio o el alcance."
        ),
    )


def _respaldo_obligatorio_para_la_ia(esquema: dict) -> None:
    """En el esquema que recibe la IA, "respaldo" es obligatorio (la salida estructurada lo genera siempre).

    Al validar se acepta sin él para no rechazar el turno completo: un cambio sin respaldo se descarta
    después, uno por uno, en las etapas que lo exigen (ver orquestador/respaldo.py, T65).
    """
    requeridos = esquema.setdefault("required", [])
    if "respaldo" not in requeridos:
        requeridos.insert(1, "respaldo")


class Cambio(Base):
    model_config = ConfigDict(json_schema_extra=_respaldo_obligatorio_para_la_ia)

    campo: str = Field(description="Nombre exacto del campo del artefacto a reemplazar.")
    respaldo: str = Field(
        default="",
        description=(
            "Copia textual de las palabras del usuario que respaldan este cambio (una frase corta de su "
            "mensaje, de su idea inicial o de una respuesta suya). En la etapa Producto, un cambio sin "
            "respaldo o con una cita que el usuario no escribió se descarta. Vacío solo en cambios técnicos "
            "de otras etapas."
        ),
    )
    valor: Any = Field(description="Valor completo del campo.")
    etapa: str | None = Field(
        default=None, description="Solo en la revisión final: etapa cuyo artefacto se modifica."
    )


class ContradiccionDetectada(Base):
    descripcion: str
    # T73: las dos afirmaciones que chocan. Sin ellas (o si dicen lo mismo) la contradicción se descarta.
    antes: str = Field(default="", description="Lo que ya estaba decidido, citado tal cual (una etapa aprobada o una respuesta anterior).")
    ahora: str = Field(default="", description="Lo nuevo que el usuario dijo y que choca con 'antes', citado tal cual.")
    severidad: Literal["error", "advertencia"] = "error"
    sugerencia: str | None = None


class RetiroPregunta(Base):
    id: str = Field(description="ID de una pregunta abierta que ya no hay que hacer.")
    motivo: str = Field(default="", description="En una frase simple, por qué ya no aplica.")


class RespuestaTurno(Base):
    # T105: false solo si el mensaje del usuario no tiene ningún sentido posible (teclas al azar). Ver
    # orquestador/entendimiento.py: con false no se registra nada y se responde «Lo siento, no entendí…».
    entendido: bool = Field(
        default=True,
        description=(
            "false SOLO si el último mensaje del usuario no tiene ningún significado posible (teclas al azar como "
            "'adsada' o 'kjhkjh'). Respuestas cortas ('sí', 'no', 'ok', 'la segunda', un número), con faltas de "
            "ortografía, en otro idioma o fuera de tema SÍ se entienden. Ante la duda, true."
        ),
    )
    mensaje: str = Field(description="Resumen breve para el usuario de lo registrado en este turno.")
    cambios: list[Cambio] = Field(default_factory=list)
    preguntas_nuevas: list[PreguntaNueva] = Field(default_factory=list)
    preguntas_resueltas: list[str] = Field(default_factory=list, description="IDs de preguntas respondidas.")
    preguntas_retiradas: list[RetiroPregunta] = Field(
        default_factory=list,
        description="Preguntas de la fila que ya no aplican (lo dicho las dejó sin sentido o ya estaban respondidas).",
    )
    supuestos_nuevos: list[str] = Field(default_factory=list)
    contradicciones: list[ContradiccionDetectada] = Field(default_factory=list)


class VacioDetectado(Base):
    etapa: str
    descripcion: str = Field(description="Qué decisión falta y qué tendría que inventar la IA implementadora.")
    pregunta: str
    opciones: list[str] = Field(default_factory=list)
    bloqueante: bool = Field(
        default=False,
        description="true solo si una respuesta equivocada cambiaría qué hace el producto o quién lo usa.",
    )
    sugerencia: str | None = Field(default=None, description="Orientación opcional: qué se hace habitualmente y por qué.")


class RespuestaPreparacion(Base):
    mensaje: str
    vacios: list[VacioDetectado] = Field(default_factory=list)
    supuestos: list[str] = Field(
        default_factory=list,
        description="Detalles técnicos que faltaban y que decides tú, sin preguntar: qué faltaba y qué se asume.",
    )


def crear_modelo_propuesta(artefacto_cls: type[Base]) -> type[Base]:
    """Modelo de respuesta para el modo «proponer»: la IA entrega el artefacto completo."""
    return create_model(  # type: ignore[call-overload]
        f"Propuesta{artefacto_cls.__name__}",
        __base__=Base,
        mensaje=(str, Field(description="Explicación breve de la propuesta.")),
        artefacto=(artefacto_cls, ...),
        preguntas_nuevas=(list[PreguntaNueva], Field(default_factory=list)),
        supuestos_nuevos=(list[str], Field(default_factory=list)),
    )
