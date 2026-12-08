"""Formas de las respuestas que se le piden a la IA."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import ConfigDict, Field, create_model, field_validator, model_validator

from ideator.esquemas.comunes import Base


def _como_texto(valor) -> str:
    if isinstance(valor, dict):
        return "; ".join(f"{k}: {_como_texto(v)}" for k, v in valor.items())
    if isinstance(valor, list):
        return "; ".join(_como_texto(v) for v in valor)
    return "" if valor is None else str(valor)


# ---------------------------------------------------------------------------
# T156: supuestos que llegan como JSON escrito dentro de un texto
# ---------------------------------------------------------------------------
# Caso real (Salud Familiar, 4-dic, propuesta de Datos): la IA cerró mal las comillas y «supuestos_nuevos» llegó
# como UN texto: «["Identificadores BIGINT…", …, "Los índices…"],"preguntas_nuevas":[{…}, {…}]». Quedó guardado
# como el supuesto S-010 con 3 357 caracteres de JSON, y las dos preguntas se perdieron.


def _decodificar_trozo(texto: str):
    """El valor JSON de `texto`, también si trae pegado el resto del objeto («[…],"preguntas_nuevas":[…]»)."""
    for intento in (texto, '{"supuestos_nuevos":' + texto + "}", '{"supuestos_nuevos":' + texto + "]}",
                    '{"supuestos_nuevos":' + texto + "}]}"):
        try:
            return json.loads(intento)
        except ValueError:
            continue
    return None


def rescatar_supuestos(datos):
    """Antes de validar: separa los supuestos (y las preguntas) que vienen como JSON dentro de un texto."""
    if not isinstance(datos, dict) or "supuestos_nuevos" not in datos:
        return datos
    crudos = datos["supuestos_nuevos"]
    if not isinstance(crudos, list):
        crudos = [crudos]
    supuestos: list = []
    preguntas: list = []
    for valor in crudos:
        texto = valor.strip() if isinstance(valor, str) else None
        if texto and texto[0] in "[{":
            decodificado = _decodificar_trozo(texto)
            if isinstance(decodificado, dict):
                preguntas.extend(p for p in decodificado.get("preguntas_nuevas") or [] if isinstance(p, dict))
                decodificado = decodificado.get("supuestos_nuevos", decodificado.get("supuestos", []))
            if isinstance(decodificado, list):
                supuestos.extend(_como_texto(v.get("texto", v) if isinstance(v, dict) else v) for v in decodificado)
                continue
        supuestos.append(valor)
    salida = dict(datos)
    salida["supuestos_nuevos"] = [s for s in supuestos if not isinstance(s, str) or s.strip()]
    if preguntas:
        actuales = salida.get("preguntas_nuevas")
        salida["preguntas_nuevas"] = (list(actuales) if isinstance(actuales, list) else []) + preguntas
    return salida


class ConSupuestos(Base):
    """Base de las respuestas que traen «supuestos_nuevos» (T156)."""

    # T180: los supuestos solo crecían. Ahora la IA retira por su ID («S-012») el que quedó obsoleto o contradice
    # lo que el cliente decidió, en vez de escribir otro encima.
    supuestos_retirados: list[str] = Field(
        default_factory=list,
        description=(
            "IDs de 'supuestos' (ej. 'S-012') que ya no valen: el cliente decidió otra cosa, el diseño cambió o "
            "contradicen lo aprobado. No los repitas en 'supuestos_nuevos'."
        ),
    )

    @field_validator("supuestos_retirados", mode="before")
    @classmethod
    def _ids_como_lista(cls, valor):
        if isinstance(valor, str):
            valor = re.findall(r"S-?\d+", valor, re.IGNORECASE)
        if not isinstance(valor, list):
            return []
        return [str(v.get("id", "") if isinstance(v, dict) else v).strip() for v in valor if v]

    @model_validator(mode="before")
    @classmethod
    def _supuestos_en_texto_json(cls, datos):
        return rescatar_supuestos(datos)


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
            "Orientación en una frase: qué se hace habitualmente en proyectos parecidos y por qué, como punto de "
            "partida. Si la respuesta es algo que únicamente el usuario sabe (su problema, sus usuarios, su "
            "negocio, el nombre), cómo se suele responder, sin responder por él."
        ),
    )

    # T112: un modelo local a veces manda la orientación o el motivo como lista u objeto. Se escriben como
    # texto en vez de rechazar el turno completo (igual que los campos del artefacto en T109).
    @field_validator("sugerencia", "motivo", mode="before")
    @classmethod
    def _texto_de_lo_que_venga(cls, valor):
        return _como_texto(valor) if isinstance(valor, (list, dict)) else valor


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

    campo: str = Field(
        description=(
            "Nombre exacto del campo del artefacto. Con \"+\" al final (ej. \"seguridad+\"), agrega a la lista "
            "solo los elementos de \"valor\" (T115)."
        )
    )
    respaldo: str = Field(
        default="",
        description=(
            "Copia textual de las palabras del usuario que respaldan este cambio (una frase corta de su "
            "mensaje, de su idea inicial o de una respuesta suya). En la etapa Producto, un cambio sin "
            "respaldo o con una cita que el usuario no escribió se descarta. Vacío solo en cambios técnicos "
            "de otras etapas."
        ),
    )
    valor: Any = Field(description="Valor nuevo del campo; con \"campo+\", solo los elementos que se agregan.")
    etapa: str | None = Field(
        default=None, description=(
            "Etapa cuyo artefacto se modifica, si no es la actual. En la revisión final, cualquiera; en otra etapa, solo "
            "una anterior ya aprobada y cuando el usuario nombró el elemento (ej. 'EP-16') o la etapa (T155)."
        )
    )


class ContradiccionDetectada(Base):
    descripcion: str
    # T73: las dos afirmaciones que chocan. Sin ellas (o si dicen lo mismo) la contradicción se descarta.
    antes: str = Field(default="", description="Lo que ya estaba decidido, citado tal cual (una etapa aprobada o una respuesta anterior).")
    ahora: str = Field(default="", description="Lo nuevo que el usuario dijo y que choca con 'antes', citado tal cual.")
    severidad: Literal["error", "advertencia"] = "error"
    sugerencia: str | None = None


class DecisionTomada(Base):
    """T180: la decisión de una pregunta respondida, en una frase, para la sección 16 de la especificación."""

    pregunta: str = Field(description="ID de la pregunta que el cliente respondió en este mensaje (ej. 'P-012').")
    decision: str = Field(
        description=(
            "Lo que quedó decidido, en UNA frase que se entienda sola sin la pregunta (ej. 'El aviso de reposición "
            "sale cuando quedan 5 días o menos.'). Sin palabras de la conversación ('como dije', 'yo no pedí eso')."
        )
    )


class RetiroPregunta(Base):
    id: str = Field(description="ID de una pregunta abierta que ya no hay que hacer.")
    motivo: str = Field(default="", description="En una frase simple, por qué ya no aplica.")


# T143: campos del proceso que la IA a veces manda como «cambio» (vistos en la corrida Salud Familiar).
_CAMPOS_DEL_PROCESO = {
    "pendientes", "preguntas_abiertas", "preguntas", "faltantes", "faltantes_para_aprobar", "cobertura_pendiente",
    "requisitos_pendientes", "cupo_preguntas_nuevas",
}


class RespuestaTurno(ConSupuestos):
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
    mensaje: str = Field(
        description=(
            "Resumen breve para el usuario de lo registrado en este turno. No digas que la etapa está completa "
            "o lista para aprobar: eso lo indica ThinkIT según lo que falte."
        )
    )
    cambios: list[Cambio] = Field(default_factory=list)
    preguntas_nuevas: list[PreguntaNueva] = Field(default_factory=list)
    preguntas_resueltas: list[str] = Field(default_factory=list, description="IDs de preguntas respondidas.")
    preguntas_retiradas: list[RetiroPregunta] = Field(
        default_factory=list,
        description="Preguntas de la fila que ya no aplican (lo dicho las dejó sin sentido o ya estaban respondidas).",
    )
    supuestos_nuevos: list[str] = Field(default_factory=list)
    contradicciones: list[ContradiccionDetectada] = Field(default_factory=list)
    decisiones: list[DecisionTomada] = Field(
        default_factory=list,
        description="Por cada pregunta que el cliente respondió en este mensaje, la decisión en una frase.",
    )

    @model_validator(mode="after")
    def _supuestos_como_cambio(self):
        """T143: a veces la IA manda los supuestos como un cambio («supuestos_nuevos», «supuestos+»). Ningún
        artefacto tiene ese campo: se descartaba con «Ojo: no se guardó: Supuestos nuevos» y el supuesto se
        perdía. Se pasan a supuestos_nuevos, que es donde van."""
        quedan = []
        for cambio in self.cambios:
            nombre = cambio.campo.strip().rstrip("+").strip().lower()
            # T156: también nombres inventados como «supuestos_nuevos_marcador» (aviso «No se guardó: Supuestos
            # nuevos marcador» en el ensayo del 4-dic).
            if nombre.replace(" ", "_").startswith("supuesto"):
                valores = cambio.valor if isinstance(cambio.valor, list) else [cambio.valor]
                for valor in valores:
                    texto = _como_texto(valor.get("texto", valor) if isinstance(valor, dict) else valor).strip()
                    if texto and texto not in self.supuestos_nuevos:
                        self.supuestos_nuevos.append(texto)
            elif nombre in _CAMPOS_DEL_PROCESO:
                # Lo que calcula ThinkIT (pendientes, preguntas abiertas…) no es parte del artefacto: no se avisa
                # «no se guardó» por algo que la IA no tenía que escribir.
                continue
            else:
                quedan.append(cambio)
        self.cambios = quedan
        return self


class OrientacionDePregunta(Base):
    id: str = Field(description="ID de la pregunta (de \"sin_orientacion\").")
    orientacion: str = Field(description="Una frase: qué se hace habitualmente, sin responder por el usuario.")


class RespuestaCobertura(Base):
    """T129: la consulta corta de cobertura de Producto (ver Orquestador._cobertura)."""

    pregunta: PreguntaNueva | None = Field(
        default=None, description="La pregunta para \"falta\", con tus palabras. null si ya está respondida."
    )
    ya_respondida_en: str | None = Field(
        default=None, description="ID de una de las \"preguntas_respondidas\" cuya respuesta ya contesta \"falta\"."
    )
    orientaciones: list[OrientacionDePregunta] = Field(default_factory=list)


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
        __base__=ConSupuestos,
        mensaje=(str, Field(description="Explicación breve de la propuesta.")),
        artefacto=(artefacto_cls, ...),
        preguntas_nuevas=(list[PreguntaNueva], Field(default_factory=list)),
        supuestos_nuevos=(list[str], Field(default_factory=list)),
    )


def crear_modelo_casos() -> type[Base]:
    """T139: respuesta de una parte de la propuesta de pruebas: solo las pruebas de algunos elementos."""
    from ideator.esquemas.artefactos import CasoPrueba

    return create_model(  # type: ignore[call-overload]
        "PropuestaCasosPrueba",
        __base__=Base,
        mensaje=(str, Field(default="", description="Una frase: qué pruebas escribiste.")),
        casos=(list[CasoPrueba], Field(default_factory=list)),
        preguntas_nuevas=(list[PreguntaNueva], Field(default_factory=list)),
    )


def crear_modelo_endpoints() -> type[Base]:
    """T143: respuesta de una parte de la propuesta de la API: solo los endpoints de algunos requisitos."""
    from ideator.esquemas.artefactos import Endpoint

    return create_model(  # type: ignore[call-overload]
        "PropuestaEndpoints",
        __base__=ConSupuestos,
        mensaje=(str, Field(default="", description="Una frase: qué endpoints escribiste.")),
        endpoints=(list[Endpoint], Field(default_factory=list)),
        preguntas_nuevas=(list[PreguntaNueva], Field(default_factory=list)),
        supuestos_nuevos=(list[str], Field(default_factory=list)),
    )
