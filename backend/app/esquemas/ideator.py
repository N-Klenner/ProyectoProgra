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
    # T115: en qué intento va la IA y cuánto tardaron los últimos pedidos iguales en este equipo. Vacíos si el
    # pedido no llama a la IA o si todavía no hay mediciones (no se inventa un número).
    tipo: str | None = Field(default=None, description="conversacion, propuesta, auditoria.")
    intento: int | None = None
    intentos: int | None = None
    estimado_segundos: int | None = Field(default=None, description="Mediana de los últimos pedidos iguales.")
    muestras: int = 0
    # T124: qué se pidió y lo que escribió el usuario, para que la interfaz lo siga mostrando aunque se cambie
    # de pestaña, se recargue la página o lo vea otro integrante (antes solo lo sabía la pestaña que envió).
    accion: str | None = Field(
        default=None,
        description="iniciar, mensaje, responder, modificar, proponer, propuesta_automatica, auditoria, "
        "auditoria_automatica u otra operación (aprobar, reabrir, editar…).",
    )
    etapa: str | None = Field(default=None, description="Etapa en la que va a quedar el mensaje.")
    mensaje: str | None = Field(default=None, description="Lo que envió el usuario, tal como quedará en la conversación.")


class PuntoRevision(BaseModel):
    texto: str
    tipo: Literal["etapa", "bloqueante", "pendiente", "vacio"]
    etapa: str | None = Field(None, description="Etapa donde se resuelve (para el botón «Ir a la etapa»).")
    pregunta: str | None = Field(None, description="Código de la pregunta bloqueante, si el punto es una.")


class EstadoRevisionSalida(BaseModel):
    """T116: un solo estado de la Revisión final para el panel y el chat."""

    estado: Literal["bloqueada", "sin_auditar", "faltan", "preguntas", "lista", "generados"] = Field(
        description=(
            "bloqueada: todavía no se llega a la Revisión. sin_auditar: falta la auditoría final (corre sola). "
            "faltan: hay algo que impide generar (ver puntos). preguntas: se puede generar, pero quedan preguntas "
            "sin responder, que al generar se anotan como supuestos. lista: nada pendiente. generados: los "
            "últimos documentos generados ya corresponden a la versión actual del proyecto."
        )
    )
    puntos: list[PuntoRevision] = []
    preguntas_sin_responder: list[str] = Field([], description="Códigos de las preguntas abiertas que no bloquean, en el orden del chat.")


class PuntoRevision(BaseModel):
    texto: str
    tipo: Literal["etapa", "bloqueante", "pendiente", "vacio"]
    etapa: str | None = Field(None, description="Etapa donde se resuelve (para el botón «Ir a la etapa»).")
    pregunta: str | None = Field(None, description="Código de la pregunta bloqueante, si el punto es una.")


class EstadoRevisionSalida(BaseModel):
    """T116: un solo estado de la Revisión final para el panel y el chat."""

    estado: Literal["bloqueada", "sin_auditar", "faltan", "preguntas", "lista", "generados"] = Field(
        description=(
            "bloqueada: todavía no se llega a la Revisión. sin_auditar: falta la auditoría final (corre sola). "
            "faltan: hay algo que impide generar (ver puntos). preguntas: se puede generar, pero quedan preguntas "
            "sin responder, que al generar se anotan como supuestos. lista: nada pendiente. generados: los "
            "últimos documentos generados ya corresponden a la versión actual del proyecto."
        )
    )
    puntos: list[PuntoRevision] = []
    preguntas_sin_responder: list[str] = Field([], description="Códigos de las preguntas abiertas que no bloquean, en el orden del chat.")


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
    necesita_propuesta: bool = Field(
        False,
        description=(
            "T108: la etapa actual (Datos, API, Frontend, Pruebas o Arquitectura) está recién abierta: la interfaz "
            "debe llamar a POST /etapas/{tipo}/proponer?automatica=true para que su agente la proponga."
        ),
    )
    # Una sola pregunta a la vez (T72/T74): la que se muestra en la etapa actual y cuántas esperan detrás.
    pregunta_en_pantalla: str | None = Field(
        None, description="Código de la única pregunta abierta que se muestra ahora (la primera de la fila).",
    )
    preguntas_en_espera: int = Field(0, description="Preguntas abiertas que esperan su turno detrás de la que se muestra.")
    necesita_auditoria: bool = Field(
        False,
        description="T116: se acaba de llegar a la Revisión: la interfaz debe llamar a POST /ideator/preparacion con automatica=true.",
    )
    revision: EstadoRevisionSalida | None = Field(None, description="T116: estado de la Revisión final.")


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
    vigente: bool = True  # T180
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


class OrigenPrueba(BaseModel):
    """Si el origen de una prueba está verificado (T94): su ID existe y la cita está en ese elemento."""

    verificado: bool
    motivo: str | None = Field(None, description="Por qué no se verificó, si no se verificó.")
    tipo: str | None = Field(None, description="requisito, regla, caso borde, definición, endpoint, respuesta o pedido del equipo.")
    nivel: str | None = Field(None, description="'usuario' (lo decidió el equipo) o 'diseño' (del diseño técnico aprobado).")
    titulo: str | None = None


class CriterioCubierto(BaseModel):
    criterio: str
    pruebas: list[str]


class CoberturaSalida(BaseModel):
    """Un requisito, regla o caso borde de Producto con las pruebas que lo verifican (T94)."""

    id: str
    tipo: str
    titulo: str
    pruebas: list[str]
    con_borde: bool = Field(description="Tiene al menos una prueba de borde, error o permiso, no solo el caso normal.")
    criterios: list[CriterioCubierto] = Field(
        default=[], description="Criterios de aceptación de un requisito o, en una regla con varias partes (T139), cada parte."
    )
    resumen: str = Field(default="", description="T139: lo que falta en pocas palabras (vacío = cubierto).")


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
    # T96: solo en la etapa Pruebas. Origen de cada prueba (por su ID) y cobertura de lo aprobado.
    origen_pruebas: dict[str, OrigenPrueba] = {}
    cobertura: list[CoberturaSalida] = []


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
    # T96: qué agente respondió (entrevistador, constructor o pruebas); null en los mensajes del usuario.
    agente: str | None = None
    # T137: la nota del turno que respondió este mensaje (cambios guardados y descartados); null si no hubo.
    nota: dict | None = None
    creado_en: datetime


class CambioTurno(BaseModel):
    """T131: un cambio que quedó guardado en el turno, en palabras de la persona («Plataformas: agregó «web»»)."""

    tipo: str
    texto: str


class TurnoSalida(BaseModel):
    mensaje: str
    campos_cambiados: list[str]
    # T131: lo que quedó guardado de verdad, con su valor. Lo calcula el programa, no lo dice la IA.
    cambios: list[CambioTurno] = []
    cambios_omitidos: int = 0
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
    agente: str = Field("entrevistador", description="Qué agente respondió (T95): entrevistador, constructor o pruebas.")
    entendido: bool = Field(True, description="T105: false si el mensaje no se entendió; entonces no se registró nada.")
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
    reabrir: bool = Field(
        default=False,
        description=(
            "T138: si la pregunta es de una etapa anterior a la actual, reabrirla en el mismo pedido (las etapas "
            "siguientes quedan por revisar). Sin esto, una pregunta de otra etapa responde 409 PREGUNTA_DE_OTRA_ETAPA."
        ),
    )


class SupuestoCambio(BaseModel):
    """T180: el equipo descarta un supuesto que ya no vale (solo se puede pasar a no vigente)."""

    vigente: Literal[False]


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


class PreparacionEntrada(BaseModel):
    automatica: bool = Field(False, description="T116: la pide la interfaz al entrar a la Revisión; 409 YA_INICIADO si ya se hizo.")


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
