"""Orquestador: el ciclo de cada turno con la IA y las transiciones entre etapas.

Un turno:
1. Arma el contexto (etapas aprobadas, artefacto actual, preguntas abiertas, historial reciente).
2. Llama a la IA pidiendo un JSON con forma fija.
3. Valida el JSON y aplica los cambios al artefacto. Si algo falla, le devuelve el error a la IA
   y reintenta (hasta `max_reintentos` veces) sin modificar el proyecto.
4. Registra preguntas, respuestas, supuestos, contradicciones y el historial.
"""

from __future__ import annotations

from collections import Counter

import copy
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from ideator.esquemas.artefactos import ARTEFACTOS, ArtefactoApi, BasePruebas, Endpoint
from ideator.esquemas.comunes import (
    NOMBRES_AGENTE,
    NOMBRES_ETAPA,
    ORDEN_ETAPAS,
    Agente,
    EstadoEtapa,
    EstadoPregunta,
    Etapa,
    Mensaje,
    Pregunta,
    Supuesto,
    ahora,
)
from ideator.diferencias import resumen_etapa
from ideator.esquemas.proyecto import Proyecto, VersionArtefacto
from ideator.esquemas.respuestas import (
    Cambio, RespuestaCobertura, RespuestaTurno, crear_modelo_casos, crear_modelo_endpoints, crear_modelo_propuesta,
)
from ideator.orquestador import agentes, campos, cobertura, cola, completitud, conservar, contradicciones, entendimiento, origen, permisos, repetidas, vacios
from ideator.orquestador.aplicar import (
    SUFIJO_AGREGAR,
    _decodificar_si_es_json,
    aplicar_uno_por_uno,
    campo_base,
    describir_error_validacion,
    extraer_json,
    validar_ajustando,
)
from ideator.orquestador.compuertas import pendientes, problemas_para_aprobar
from ideator.orquestador import destino_respuesta, ids_pruebas
from ideator.orquestador.lenguaje import MAX_PREGUNTAS_AUDITORIA_TOTAL, es_tecnica, supuesto_de_vacio
from ideator.orquestador.orientacion import ETAPAS_SIN_MARCAS, limpiar_orientacion
from ideator.orquestador.respaldo import (
    CAMPOS_INICIO, ETAPAS_CON_RESPALDO, filtrar_cambios, normalizar, sin_prefijo_de_respuesta, texto_propio, textos_del_usuario,
)
from ideator.prompts.constructor import construir_consulta_cobertura, construir_inicio, construir_mensajes, construir_sistema
from ideator.prompts.textos import (
    INSTRUCCION_PROPONER, INSTRUCCION_PROPONER_BASE_API, INSTRUCCION_PROPONER_BASE_PRUEBAS, INSTRUCCION_PROPONER_BASE_PRUEBAS_CORTA, INSTRUCCION_PROPONER_GRUPO_API,
    INSTRUCCION_PROPONER_GRUPO_PRUEBAS,
)
from ideator.proveedores.base import ErrorProveedor, ErrorRespuestaCortada, ProveedorLLM, esquema_para_llm

ARTEFACTOS_CAMPOS = {campo for modelo in ARTEFACTOS.values() for campo in modelo.model_fields}
ETAPAS_CON_PROPUESTA = {Etapa.DATOS, Etapa.API, Etapa.FRONTEND, Etapa.PRUEBAS, Etapa.ARQUITECTURA}
# T136: etapas técnicas donde un endpoint, pantalla, entidad o servicio no reenviado se mantiene.
ETAPAS_CONSERVADAS = {Etapa.DATOS, Etapa.API, Etapa.FRONTEND, Etapa.ARQUITECTURA}

# Una bloqueante es una decisión vital que solo el usuario puede tomar. Para que la IA no trabe el
# avance, se acepta como máximo esta cantidad de bloqueantes nuevas por turno (las demás quedan
# como preguntas normales) y una bloqueante sin "motivo" no se acepta como bloqueante.
MAX_BLOQUEANTES_POR_TURNO = 1

# Preguntas que prepara el primer turno automático: varias cortas en vez de una que mezcla todo (T69).
# Desde T72 se muestran de a una: es la fila completa (cola.MAX_FILA).
MAX_PREGUNTAS_INICIO = cola.MAX_FILA
# T125: tope de salida del primer turno. Lo normal son 350 a 450 tokens (un saludo, hasta cuatro campos con su cita
# y tres preguntas); el tope solo corta una respuesta desbocada (por ejemplo, si el modelo razona en voz alta), que
# a 4,6 tokens por segundo tardaría más de diez minutos con el tope general de 3000.
MAX_TOKENS_INICIO = 1200
# T158: con un enunciado detallado el primer turno registra usuarios, módulos con criterios, reglas y alcance: con
# Claude Haiku son 3000 a 5000 tokens de salida, una sola vez por proyecto.
MAX_TOKENS_INICIO_DETALLADA = 8000
# T158: una idea es un «enunciado detallado» si es larga o trae una lista de módulos o requisitos.
LARGO_IDEA_DETALLADA = 1500
_LINEA_DE_LISTA = re.compile(r"^\s*(?:RF\s*-?\s*\d+|[-*•]|\d+[.)])\s+\S", re.IGNORECASE | re.MULTILINE)


def idea_detallada(idea: str | None) -> bool:
    """T158: True si la idea es un enunciado detallado (como el del caso Salud Familiar), no unas pocas frases."""
    texto = (idea or "").strip()
    return len(texto) >= LARGO_IDEA_DETALLADA or len(_LINEA_DE_LISTA.findall(texto)) >= 3
# T129: la consulta corta de cobertura de Producto (ver Orquestador._cobertura). Como máximo dos por turno (la
# segunda solo si la IA dijo que la primera falta ya estaba respondida) y una salida corta: una pregunta con su
# orientación. Sin reintentos: si falla, sale la pregunta de respaldo.
MAX_CONSULTAS_COBERTURA = 2
MAX_TOKENS_COBERTURA = 400


# Respuesta que queda en una pregunta de la auditoría que se cerró sola porque el dato se completó (T57).
RESPUESTA_CERRADA_SOLA = "Se cerró sola: el dato ya está completo."


class ErrorIdeator(Exception):
    """Acción no permitida o respuesta de la IA que no se pudo usar.

    `codigo` permite que el backend lo traduzca a una respuesta HTTP sin leer el mensaje.
    """

    def __init__(self, mensaje: str, codigo: str = "ACCION_NO_PERMITIDA", detalles: list[str] | None = None) -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.detalles = detalles


@dataclass
class ResultadoTurno:
    mensaje: str
    preguntas_nuevas: list[Pregunta] = field(default_factory=list)
    preguntas_resueltas: list[Pregunta] = field(default_factory=list)
    supuestos_nuevos: list[Supuesto] = field(default_factory=list)
    supuestos_retirados: list[str] = field(default_factory=list)  # T180
    contradicciones: list[Pregunta] = field(default_factory=list)
    campos_cambiados: list[str] = field(default_factory=list)
    # Cambios que la IA propuso y no se registraron porque no citan lo que dijo el usuario (T65).
    # Cada uno es "campo: motivo"; en la Revisión, "etapa.campo: motivo".
    campos_descartados: list[str] = field(default_factory=list)
    # Preguntas que la IA sacó de la fila porque ya no aplican (T72).
    preguntas_retiradas: list[Pregunta] = field(default_factory=list)
    reintentos: int = 0
    agente: Agente = Agente.ENTREVISTADOR  # T95: qué agente respondió
    # T105: False si el mensaje no se entendió (teclas al azar). Entonces no se registró nada y `mensaje` es
    # entendimiento.MENSAJE_NO_ENTENDI.
    entendido: bool = True
    # T131: lo que quedó guardado de verdad en este turno, en palabras de la persona y con su valor
    # ({"tipo": "agregado" | "quitado" | "modificado", "texto": "Plataformas: agregó «web»"}), para mostrarlo
    # bajo la respuesta. Lo calcula el programa comparando el antes y el después, no lo dice la IA.
    cambios: list[dict] = field(default_factory=list)
    cambios_omitidos: int = 0


MAX_CAMBIOS_TURNO = 12


def necesita_inicio(proyecto: Proyecto) -> bool:
    """True si el proyecto está recién creado: nadie ha conversado ni trabajado la etapa Producto.

    En ese caso la IA debe iniciar sola la conversación a partir de la idea inicial (`Orquestador.iniciar`).
    Si un integrante ya escribió a mano, eso cuenta como inicio.
    """
    return (
        proyecto.etapa_actual == Etapa.PRODUCTO
        and proyecto.etapas[Etapa.PRODUCTO].version == 0
        and not proyecto.mensajes
        and not proyecto.preguntas
    )


# Lo que queda como mensaje del usuario cuando ThinkIT arma sola la propuesta al entrar a la etapa (T108).
MENSAJE_PROPUESTA_AUTOMATICA = "[Propuesta automática al entrar a la etapa]"


def necesita_propuesta(proyecto: Proyecto) -> bool:
    """True si la etapa actual es de las que se proponen (Datos, API, Frontend, Pruebas y Arquitectura) y
    nadie la ha trabajado todavía: ni versión, ni mensajes, ni preguntas.

    T108: entonces su agente (el Constructor, o el Gestor en Pruebas) arma la propuesta solo, igual que el
    primer turno de Producto (T53), sin esperar a que alguien pulse «Pedir una propuesta completa».
    """
    etapa = proyecto.etapa_actual
    return (
        etapa in ETAPAS_CON_PROPUESTA
        and proyecto.estado(etapa) == EstadoEtapa.EN_CURSO
        and proyecto.etapas[etapa].version == 0
        and not proyecto.mensajes_de(etapa)
        and not any(p.etapa == etapa for p in proyecto.preguntas)
    )


def acotar_pregunta(texto: str) -> str:
    """Deja solo la primera interrogación de una pregunta que trae varias (T69).

    En la prueba real la IA preguntó «¿De dónde obtendrás los datos de precios y stock? ¿Planeas conectar
    directamente con las bases de datos de las farmacias (...), usar una API de terceros (...) o permitir
    que...?»: dos preguntas, la segunda larga y técnica, que repetía las opciones. La primera es la
    pregunta; el resto, si sirve, ya está en "opciones".
    """
    limpio = texto.strip()
    fin = limpio.find("?")
    if fin == -1 or "?" not in limpio[fin + 1 :]:
        return limpio
    return limpio[: fin + 1].strip()


def nombres_no_guardados(descartados: list[str]) -> list[str]:
    """T137: los descartes de un turno en palabras de la persona («Recorrido principal», «la prueba PR-04»), sin
    contar lo que se mantuvo (T133), que sí sigue guardado."""
    from ideator.diferencias import nombre_campo

    salida: list[str] = []
    for detalle in descartados:
        if ": se mantuvo «" in detalle:
            continue
        campo = detalle.split(":", 1)[0].strip()
        partes = [p for p in campo_base(campo).split(".") if p]
        if not partes:
            continue
        if "casos" in partes and partes[-1] != "casos":
            nombre = f"la prueba {partes[-1]}"
            # T179 (ensayo 5): el motivo dice qué hacer («la cita no aparece en RN-08»); sin él se pidió lo mismo
            # 3 veces y la respuesta fue «Esto todavía no quedó guardado».
            motivo = detalle.split(":", 1)[1].strip() if ":" in detalle else ""
            if motivo and len(motivo) <= 160:
                nombre = f"{nombre} ({motivo})"
        else:
            nombre = nombre_campo(partes[-1] if partes[-1] in ARTEFACTOS_CAMPOS else partes[0])
        if nombre not in salida:
            salida.append(nombre)
    return salida


def _normalizar(texto: str) -> str:
    return re.sub(r"\W+", " ", texto.lower()).strip()


# T155: cómo nombra el usuario una etapa anterior («en la API», «en el modelo de datos»).
_NOMBRADA = {
    Etapa.PRODUCTO: ("producto", "especificacion del producto"),
    Etapa.DATOS: ("modelo de datos", "base de datos", "tabla", "en datos", "etapa datos", "etapa de datos"),  # T173
    Etapa.API: ("api", "backend", "endpoint", "endpoints"),
    Etapa.FRONTEND: ("frontend", "pantalla", "pantallas"),
    Etapa.PRUEBAS: ("pruebas",),
    Etapa.ARQUITECTURA: ("arquitectura",),
    Etapa.REVISION: (),
}


def _singular(segmento: str) -> str:
    if segmento.startswith("{") or len(segmento) <= 4:
        return segmento
    if segmento.endswith("es") and segmento[-3] in "nrldz":
        return segmento[:-2]
    return segmento[:-1] if segmento.endswith("s") else segmento


def clave_de_ruta(ruta: str, base: str | None = None) -> str:
    """T168 (ensayo 3 Salud Familiar, 4-dic): dos partes de la propuesta de la API escribieron el inicio de sesión como
    POST /auth/sesion (EP-02) y POST /auth/sesiones (EP-23). Se comparan las rutas en singular y sin nombres de
    parámetros, así un endpoint repetido se junta en uno."""
    limpia = (ruta or "").strip().rstrip("/").lower()
    # T173 (ensayo 4 Salud Familiar, 5-dic): una parte escribió «/api/v1/especialidades» y otra «/especialidades».
    # Se juntaban antes de quitar la ruta base (T165), así que GET /especialidades quedó dos veces (EP-14 y EP-24),
    # igual que GET /perfiles/{perfil_id}/examenes/{examen_id} (EP-16 y EP-22). Se compara sin la ruta base.
    base = (base or "").strip().rstrip("/").lower()
    if base and base != "/" and limpia.startswith(base + "/"):
        limpia = limpia[len(base):]
    limpia = re.sub(r"\{[^}]*\}", "{}", limpia)
    return "/".join(_singular(x) for x in limpia.split("/"))


def _resumir_mantenidos(mantenidos: list[str]) -> list[str]:
    """T160 (Salud Familiar, 4-dic): al cambiar solo EP-02, la IA mandó «endpoints» con un elemento; T136 mantuvo
    bien los otros 45, pero el chat mostraba 45 avisos «se mantuvo «…» porque no pediste quitarlo». En las etapas
    técnicas se resume en uno por campo."""
    por_campo: dict[str, list[str]] = {}
    for linea in mantenidos:
        por_campo.setdefault(linea.split(":", 1)[0], []).append(linea)
    salida: list[str] = []
    for campo, lineas in por_campo.items():
        if len(lineas) <= 3:
            salida.extend(lineas)
        else:
            salida.append(f"{campo}: se mantuvo «{len(lineas)} elementos que no venían en el cambio» porque no pediste quitarlos")
    return salida


def _nombra_columna(texto: str, datos: dict | None) -> bool:
    """T173: el texto nombra «entidad.columna» de un modelo de datos (examen.estado)."""
    columnas = {
        (str(e.get("nombre", "")).lower(), str(a.get("nombre", "")).lower())
        for e in (datos or {}).get("entidades") or [] for a in e.get("atributos") or []
    }
    return any((m.group(1).lower(), m.group(2).lower()) in columnas for m in re.finditer(r"\b(\w+)\.(\w+)\b", texto or ""))


def _ids_del_artefacto(datos) -> set[str]:
    """Los «id» de los elementos de un artefacto (EP-16, PANT-02, RF-01…), en mayúsculas (T155)."""
    salida: set[str] = set()
    if isinstance(datos, dict):
        valor = datos.get("id")
        if isinstance(valor, str):
            salida.add(valor.strip().upper())
        for v in datos.values():
            salida |= _ids_del_artefacto(v)
    elif isinstance(datos, list):
        for v in datos:
            salida |= _ids_del_artefacto(v)
    return salida


class Orquestador:
    def __init__(
        self,
        proyecto: Proyecto,
        proveedor: ProveedorLLM | Mapping[Agente, ProveedorLLM],
        max_reintentos: int = 2,
        historial_turnos: int = 8,
        max_tokens_turno: int | None = None,
        paralelo: int | None = None,
    ) -> None:
        """`proveedor` es uno solo para los tres agentes o, desde T95, uno por agente (ver
        `proveedores.crear_equipo`): así el Entrevistador puede usar un modelo rápido y el Constructor y el
        Gestor de pruebas uno más capaz. Un agente que no está en el diccionario usa el del Entrevistador."""
        self.proyecto = proyecto
        if isinstance(proveedor, Mapping):
            self.proveedores: dict[Agente, ProveedorLLM] = dict(proveedor)
            self.proveedor = self.proveedores.get(Agente.ENTREVISTADOR) or next(iter(self.proveedores.values()))
        else:
            self.proveedores = {}
            self.proveedor = proveedor
        self.max_reintentos = max_reintentos
        self.historial_turnos = historial_turnos
        self._texto_propio: str | None = None  # T151: lo que escribió el usuario en el turno en curso
        # Pregunta que el usuario está respondiendo en este turno: la IA no la puede retirar (T72).
        self._respondiendo: str | None = None
        # T115: tope de salida de una respuesta en la conversación (None = el del proveedor), lo medido de cada
        # llamada a la IA (para el registro de la API y el tiempo esperado) y un aviso al empezar cada intento.
        self.max_tokens_turno = max_tokens_turno
        self.llamadas: list[dict] = []
        # T129: preguntas de Producto que la IA dejó sin orientación en este turno (las completa la consulta de
        # cobertura, si se hace).
        self._sin_orientacion: list[Pregunta] = []
        self.al_intentar: Callable[[int, int, str], None] | None = None
        # T139: cuántas partes de la propuesta de pruebas se piden a la vez (None = IDEATOR_PRUEBAS_PARALELO si el
        # proveedor admite llamadas simultáneas, como Claude; 1 = una sola llamada, como antes). Lo medido de la
        # última llamada se guarda por hilo, porque esas partes corren en hilos distintos.
        self.paralelo = paralelo
        self._medida = threading.local()

    @property
    def etapa(self) -> Etapa:
        return self.proyecto.etapa_actual

    def proveedor_de(self, agente: Agente) -> ProveedorLLM:
        return self.proveedores.get(agente, self.proveedor)

    # ------------------------------------------------------------------
    # Llamada a la IA con validación y reintentos
    # ------------------------------------------------------------------

    def _llamar(
        self,
        modelo_respuesta,
        sistema: str,
        mensajes: list[dict],
        nombre_esquema: str,
        validar: Callable[[Any], tuple[list[str], Any]],
        agente: Agente = Agente.ENTREVISTADOR,
        limite: int | None = None,
        avisar: bool = True,
    ) -> tuple[Any, Any, int]:
        """Llama a la IA, valida y reintenta. `limite` (T115) es el tope de tokens de salida del primer intento
        de una respuesta en la conversación; si la respuesta se corta por ese tope, se pide de nuevo más corta
        y sin tope (no se reenvía el texto cortado, que no sirve y alarga la entrada)."""
        esquema = esquema_para_llm(modelo_respuesta)
        conversacion = list(mensajes)
        errores: list[str] = []
        proveedor = self.proveedor_de(agente)
        total = self.max_reintentos + 1
        for intento in range(total):
            if self.al_intentar is not None and avisar:
                self.al_intentar(intento + 1, total, nombre_esquema)
            texto = self._generar(proveedor, sistema, conversacion, esquema, nombre_esquema, limite if intento == 0 else None)
            metricas = self._medida.ultima
            metricas.update(agente=agente.value, esquema=nombre_esquema, intento=intento + 1)
            try:
                respuesta = validar_ajustando(modelo_respuesta, extraer_json(texto))
                errores, extra = validar(respuesta)
            except ValidationError as error:
                errores = describir_error_validacion(error)
            except ValueError as error:
                errores = [f"JSON inválido: {error}"]
            if not errores:
                return respuesta, extra, intento
            metricas["errores"] = errores[:5]
            if metricas.get("fin") == "length":
                conversacion = [
                    *mensajes,
                    {
                        "role": "user",
                        "content": (
                            "Tu respuesta anterior se cortó porque fue demasiado larga. Responde de nuevo, más corto: "
                            "en \"cambios\" solo lo que cambia con este mensaje (para agregar a una lista usa el campo "
                            "con \"+\" y solo los elementos nuevos), sin repetir el artefacto, y un \"mensaje\" de una o "
                            "dos frases."
                        ),
                    },
                ]
                continue
            conversacion = [
                *conversacion,
                {"role": "assistant", "content": texto[:6000]},
                {
                    "role": "user",
                    "content": (
                        "Tu respuesta anterior no se pudo usar por estos problemas:\n- "
                        + "\n- ".join(errores)
                        + "\nResponde de nuevo con el JSON completo y corregido."
                    ),
                },
            ]
        raise ErrorIdeator(
            f"La IA ({NOMBRES_AGENTE[agente]}) no entregó una respuesta válida después de {self.max_reintentos + 1} intentos. "
            f"Últimos problemas: {'; '.join(errores)}",
            "IA_RESPUESTA_INVALIDA",
            errores,
        )

    def _generar(self, proveedor, sistema, conversacion, esquema, nombre_esquema, limite) -> str:
        """Una llamada a la IA, medida (T115): queda en `self.llamadas` con lo que informe el proveedor."""
        inicio = time.monotonic()
        limitado = getattr(proveedor, "generar_json_limitado", None)
        if limite and limitado is not None:
            texto = limitado(sistema, conversacion, esquema, nombre_esquema, limite)
        else:
            texto = proveedor.generar_json(sistema, conversacion, esquema, nombre_esquema)
        medido = proveedor.ultima_llamada() if hasattr(proveedor, "ultima_llamada") else {}
        registro = {
            "segundos": round(time.monotonic() - inicio, 1),
            "caracteres_salida": len(texto or ""),
            **medido,
        }
        self.llamadas.append(registro)
        self._medida.ultima = registro
        return texto

    # ------------------------------------------------------------------
    # Turnos
    # ------------------------------------------------------------------

    def _verificar_editable(self, etapa: Etapa) -> None:
        estado = self.proyecto.estado(etapa)
        if estado == EstadoEtapa.APROBADA:
            raise ErrorIdeator(f"La etapa {NOMBRES_ETAPA[etapa]} está aprobada. Usa /reabrir {etapa.value} para cambiarla.", "ETAPA_NO_EDITABLE")
        if estado == EstadoEtapa.BLOQUEADA:
            raise ErrorIdeator(f"La etapa {NOMBRES_ETAPA[etapa]} está bloqueada: aprueba primero las anteriores.", "ETAPA_NO_EDITABLE")

    def _preparar_cambios(
        self,
        etapa: Etapa,
        cambios: list[Cambio],
        mensaje_usuario: str | None = None,
        campos_permitidos: set[str] | None = None,
        agente: Agente = Agente.ENTREVISTADOR,
    ) -> tuple[list[str], tuple[dict[Etapa, tuple[dict, list[str]]], list[str]]]:
        """Agrupa los cambios por etapa destino y los aplica en copias. No modifica el proyecto.

        Antes de aplicarlos descarta los que no tienen respaldo en lo que escribió el usuario (T65). Un
        descarte no es un error: no provoca reintento (con un modelo local cada intento toma minutos) y el
        resto de los cambios se aplica. Devuelve (errores, (plan, descartados)).
        """
        grupos: dict[Etapa, list[Cambio]] = {}
        # T115: nada de esto provoca un reintento. Un cambio que no se puede aplicar (otra etapa, un campo que
        # no existe, un valor con forma imposible) se descarta solo, con su motivo, y el resto del turno se
        # guarda. Antes un solo cambio malo hacía repetir el turno completo: con Qwen 9B, minutos por intento.
        # Lo descartado se ve en el chat («no se registró», T67) y lo que dijo el usuario sigue en la conversación
        # y en sus respuestas, así que el agente lo puede retomar en el turno siguiente.
        errores: list[str] = []
        descartados: list[str] = []
        for cambio in cambios:
            cambio, motivo = self._normalizar_cambio(etapa, cambio)
            if motivo:
                descartados.append(motivo)
                continue
            if etapa == Etapa.REVISION:
                nombre = (cambio.etapa or "revision").strip().lower()
                try:
                    destino = Etapa(nombre)
                except ValueError:
                    descartados.append(f"{cambio.campo}: la etapa '{cambio.etapa}' no existe")
                    continue
            else:
                destino = etapa
                if cambio.etapa and cambio.etapa.strip().lower() != etapa.value:
                    anterior = self._etapa_anterior_nombrada(etapa, cambio.etapa, mensaje_usuario)
                    if anterior is None:
                        descartados.append(f"{cambio.etapa}.{cambio.campo}: solo se modifica la etapa actual")
                        continue
                    destino = anterior
            if destino != etapa and etapa != Etapa.REVISION:
                # T155: el cambio a una etapa anterior ya lo autorizó el usuario al nombrar el elemento; lo
                # escribe el agente de esa etapa (el Gestor de pruebas no toca Producto ni la API).
                permitido = agente != Agente.PRUEBAS
            else:
                permitido = agentes.puede_escribir(agente, etapa, destino)
            if not permitido:  # T95: cada agente escribe solo lo suyo
                descartados.append(f"{destino.value}.{cambio.campo}: el {NOMBRES_AGENTE[agente]} no puede modificar {NOMBRES_ETAPA[destino]}")
                continue
            grupos.setdefault(destino, []).append(cambio)

        textos = textos_del_usuario(self.proyecto, mensaje_usuario)
        plan: dict[Etapa, tuple[dict, list[str]]] = {}
        # T163: Pruebas va al final, para validar sus orígenes contra lo que este mismo turno cambió en la API.
        for destino, lista in sorted(grupos.items(), key=lambda par: par[0] == Etapa.PRUEBAS):
            lista, fuera = filtrar_cambios(
                destino, lista, textos, campos_permitidos, actual=self.proyecto.etapas[destino].artefacto,
            )
            for cambio, motivo in fuera:
                nombre = cambio.campo if destino == etapa else f"{destino.value}.{cambio.campo}"
                descartados.append(f"{nombre}: {motivo}")
            if destino in ETAPAS_CON_RESPALDO or destino in ETAPAS_CONSERVADAS:
                # T133: lo que el usuario ya definió no se borra si no pidió quitarlo (ver conservar.py).
                # T136: en las etapas técnicas, lo mismo con los elementos que tienen id o nombre.
                lista, mantenidos = conservar.mantener_lo_definido(
                    self.proyecto.etapas[destino].artefacto, lista, mensaje_usuario,
                    solo_con_clave=destino not in ETAPAS_CON_RESPALDO,
                )
                if destino not in ETAPAS_CON_RESPALDO:
                    mantenidos = _resumir_mantenidos(mantenidos)
                descartados.extend(mantenidos)
            if destino == Etapa.PRUEBAS:
                lista = self._filtrar_pruebas(
                    lista, textos, prefijo="" if destino == etapa else "pruebas.", descartados=descartados,
                    catalogo=self._fuentes_con(plan),
                    # T151: solo cuenta lo que escribió el usuario, no el texto de la pregunta que responde
                    # (una contradicción de ThinkIT puede decir «… o quitar la prueba»).
                    reemplazar=origen.pide_quitar(self._texto_propio or mensaje_usuario),
                )
            if not lista:
                continue
            nuevo, fuera, campos = aplicar_uno_por_uno(self.proyecto.etapas[destino].artefacto, lista, ARTEFACTOS[destino])
            for cambio, motivo in fuera:
                nombre = cambio.campo if destino == etapa else f"{destino.value}.{cambio.campo}"
                descartados.append(f"{nombre}: no se pudo aplicar ({motivo})")
            if campos:
                plan[destino] = (nuevo, campos)
        return errores, (plan, descartados)

    def _etapa_anterior_nombrada(self, etapa: Etapa, nombre: str, mensaje_usuario: str | None) -> Etapa | None:
        """T155 (Salud Familiar, 4-dic): la etapa anterior y aprobada que el usuario pidió corregir desde esta.

        En Frontend el usuario pidió «agrega al titular en EP-16, EP-17 y EP-18»: la IA lo hizo en la API y se
        descartó con «solo se modifica la etapa actual», aunque dijo «Actualicé». Ahora se acepta un cambio a una
        etapa ANTERIOR y ya aprobada cuando el mensaje (lo que escribió el usuario o la pregunta que responde,
        p. ej. una contradicción sobre EP-16) nombra un elemento de esa etapa por su ID o la nombra a ella. Una
        etapa posterior sigue sin poder tocarse (todavía no existe), y sin esa mención tampoco.
        """
        try:
            destino = Etapa(nombre.strip().lower())
        except ValueError:
            return None
        orden = list(Etapa)
        if orden.index(destino) >= orden.index(etapa) or self.proyecto.etapas[destino].estado != EstadoEtapa.APROBADA:
            return None
        texto = " ".join(t for t in (self._texto_propio, mensaje_usuario) if t)
        if not texto:
            return None
        nombrados = {m.upper() for m in re.findall(r"\b[A-Za-z]{1,5}-\d{1,4}\b", texto)}
        if nombrados & _ids_del_artefacto(self.proyecto.etapas[destino].artefacto):
            return destino
        sencillo = _normalizar(texto)
        if any(re.search(rf"\b{n}\b", sencillo) for n in _NOMBRADA[destino]):
            return destino
        # T173 (ensayo 4): «quita 'vigente' de examen.estado» nombra una columna de Datos como entidad.columna.
        if destino == Etapa.DATOS and _nombra_columna(texto, self.proyecto.etapas[destino].artefacto):
            return destino
        return None

    def _normalizar_cambio(self, etapa: Etapa, cambio: Cambio) -> tuple[Cambio, str | None]:
        """T137 (error 4): la etapa escrita como «2 de 7, Modelo de datos», «Modelo de datos» o «6.» antepuesto al
        campo se reconoce (ver orquestador/campos.py). Un campo «+» sin nombre va a la única lista que calza."""
        nombre_etapa = (cambio.etapa or "").strip()
        reconocida = campos.etapa_de_texto(nombre_etapa) if nombre_etapa else None
        if nombre_etapa and reconocida is not None and reconocida.value != nombre_etapa.lower():
            cambio = cambio.model_copy(update={"etapa": reconocida.value})
        destino = reconocida or (etapa if etapa != Etapa.REVISION else None)
        validos = set(ARTEFACTOS[destino].model_fields) if destino else set().union(*(m.model_fields for m in ARTEFACTOS.values()))
        prefijo, campo = campos.separar_etapa(cambio.campo, validos)
        if prefijo is not None:
            if cambio.etapa and campos.etapa_de_texto(cambio.etapa) not in (None, prefijo):
                return cambio, f"{cambio.campo}: la etapa del campo no calza con la del cambio"
            cambio = cambio.model_copy(update={"campo": campo, "etapa": cambio.etapa or (prefijo.value if prefijo != etapa else None)})
            destino = prefijo
        if campo_base(cambio.campo) == "" and destino is not None:
            adivinado = campos.adivinar_lista(_decodificar_si_es_json(cambio.valor), ARTEFACTOS[destino])
            if adivinado is None:
                return cambio, f"{cambio.campo or '(sin nombre)'}: no dice qué campo cambia"
            cambio = cambio.model_copy(update={"campo": f"{adivinado}{SUFIJO_AGREGAR}"})
        return cambio, None

    def _fuentes_con(self, plan: dict) -> dict:
        """T163 (Salud Familiar, 4-dic): en la Revisión se pidió «vuelve a agregar EP-29 y que PR-110, PR-111 y PR-216
        tengan origen EP-29». Las pruebas se validaban contra la API de antes del turno: se descartaron por «su
        origen EP-29 no existe». Ahora el catálogo de orígenes incluye lo que el mismo turno cambió en otras etapas."""
        antes = {}
        try:
            for destino, (nuevo, _campos) in plan.items():
                if destino != Etapa.PRUEBAS:
                    antes[destino] = self.proyecto.etapas[destino].artefacto
                    self.proyecto.etapas[destino].artefacto = nuevo
            return origen.fuentes(self.proyecto)
        finally:
            for destino, artefacto in antes.items():
                self.proyecto.etapas[destino].artefacto = artefacto

    def _filtrar_pruebas(
        self, cambios: list[Cambio], textos: list[str], prefijo: str, descartados: list[str], reemplazar: bool = False,
        catalogo: dict | None = None,
    ) -> list[Cambio]:
        """Quita de los cambios de "casos" las pruebas sin origen verificable (T94).

        Igual que el respaldo de Producto (T65), un descarte no es un error: no provoca reintento y el resto
        de las pruebas se guarda. Cada descarte queda como "casos.PR-03: motivo". Las pruebas que la IA no
        reenvió se mantienen, salvo que el usuario haya pedido quitar alguna (`reemplazar`).
        """
        catalogo = catalogo if catalogo is not None else origen.fuentes(self.proyecto)
        salida = []
        # T148: Salud Familiar (4-dic): la IA mandó las pruebas de RN-07 a RN-09 y las de RN-10 a RN-12 en dos
        # cambios «casos+» del mismo turno. Cada uno se unía a las pruebas de ANTES del turno, así que el segundo
        # pisaba al primero: 11 pruebas se perdieron sin aviso. Ahora cada cambio se une a lo acumulado.
        actuales = self.proyecto.etapas[Etapa.PRUEBAS].artefacto.get("casos") or []
        primero = True
        for cambio in cambios:
            if campo_base(cambio.campo) != "casos" or cambio.campo.strip().endswith("-"):  # T160: «casos-» quita
                salida.append(cambio)
                continue
            cambio = cambio.model_copy(update={"campo": "casos"})  # «casos+» (T115): combinar_casos ya agrega
            valor, fuera = origen.filtrar_casos(cambio.valor, catalogo, textos)
            descartados.extend(f"{prefijo}casos.{motivo}" for motivo in fuera)
            # T163: una prueba que se descartó (p. ej. por su origen) no se borra por haberla nombrado el usuario.
            protegidas = {m.split(":", 1)[0].strip().upper() for m in fuera}
            valor = origen.combinar_casos(actuales, valor, reemplazar and primero, self._texto_propio, protegidas)
            actuales, primero = valor, False
            salida.append(cambio.model_copy(update={"valor": valor}))
        return salida

    def _foto(self) -> dict[Etapa, dict]:
        return {etapa: copy.deepcopy(estado.artefacto) for etapa, estado in self.proyecto.etapas.items()}

    def _anotar_cambios(self, antes: dict[Etapa, dict], resultado: ResultadoTurno, etapa: Etapa) -> None:
        """T131: lo que cambió en cada etapa desde `antes` (ver ResultadoTurno.cambios)."""
        resultado.cambios, resultado.cambios_omitidos = [], 0
        for destino in ORDEN_ETAPAS:
            ahora = self.proyecto.etapas[destino].artefacto
            if antes.get(destino) == ahora:
                continue
            resumen = resumen_etapa(destino, antes.get(destino), ahora, maximo=MAX_CAMBIOS_TURNO)
            for cambio in resumen["cambios"]:
                texto = cambio["texto"] if destino == etapa else f"{NOMBRES_ETAPA[destino]} › {cambio['texto']}"
                resultado.cambios.append({"tipo": cambio["tipo"], "texto": texto})
            resultado.cambios_omitidos += resumen["cambios_omitidos"]
        if len(resultado.cambios) > MAX_CAMBIOS_TURNO:
            resultado.cambios_omitidos += len(resultado.cambios) - MAX_CAMBIOS_TURNO
            resultado.cambios = resultado.cambios[:MAX_CAMBIOS_TURNO]

    def turno(self, mensaje_usuario: str, texto_propio: str | None = None, opciones: list[str] | None = None) -> ResultadoTurno:
        """Mensaje libre (o respuesta a una pregunta). Lo atiende el agente de la etapa (T95): el Gestor de
        pruebas en Pruebas y el Entrevistador en las demás.

        T105: `texto_propio` es lo que escribió el usuario, sin el prefijo «Respuesta a P-001 («…»): » (por
        defecto, el mensaje entero), y `opciones` las de la pregunta que responde. Si el texto parece teclas
        al azar, o la IA dice que no lo entendió y es un texto corto, se responde «Lo siento, no entendí…» y
        no se registra nada más (ver orquestador/entendimiento.py)."""
        etapa = self.etapa
        self._verificar_editable(etapa)
        self._sin_orientacion = []
        antes = self._foto()
        agente = agentes.agente_de_turno(etapa)
        propio = mensaje_usuario if texto_propio is None else texto_propio
        self._texto_propio = propio
        if entendimiento.parece_garabato(propio):
            return self._no_entendido(etapa, mensaje_usuario, agente, 0, "filtro")
        sistema = construir_sistema(etapa, agente)
        mensajes = construir_mensajes(self.proyecto, etapa, mensaje_usuario, self.historial_turnos, agente)

        def no_entendido(r: RespuestaTurno) -> bool:
            return not r.entendido and entendimiento.se_puede_no_entender(propio, opciones)

        respuesta, plan, reintentos = self._llamar(
            RespuestaTurno,
            sistema,
            mensajes,
            "respuesta_turno",
            # Si no entendió, no se validan los cambios: se descartan todos.
            lambda r: ([], None) if no_entendido(r) else self._preparar_cambios(etapa, r.cambios, mensaje_usuario, agente=agente),
            agente,
            limite=self.max_tokens_turno,
        )
        self._texto_propio = None
        if no_entendido(respuesta):
            return self._no_entendido(etapa, mensaje_usuario, agente, reintentos, "ia")
        resultado = self._registrar(etapa, mensaje_usuario, respuesta, plan, reintentos, agente)
        self._valores_pedidos(etapa, propio)
        self._roles_pedidos(etapa, propio)
        if self._respondiendo is None:  # al responder una pregunta, se completa después de cerrarla
            self._completar_fila(etapa, resultado)
            self._cerrar_turno(antes, resultado, etapa)
        return resultado

    def _valores_pedidos(self, etapa: Etapa, texto: str | None) -> None:
        """T168 (ensayo 3 Salud Familiar, 4-dic): en la API, EP-50 deja examen.estado en 'archivado' y Datos no lo
        permite. El usuario escribió «En Datos, agrega 'archivado' a los valores permitidos de examen.estado», pero la
        IA respondió que había que reabrir Datos. Si el usuario nombra el valor (y Datos o la columna) mientras la API
        lo usa y Datos no lo permite, ThinkIT lo agrega a Datos sin pasar por la IA."""
        datos_estado = self.proyecto.etapas[Etapa.DATOS]
        orden = list(Etapa)
        if not texto or orden.index(etapa) <= orden.index(Etapa.DATOS) or not datos_estado.artefacto:
            return
        api_artefacto = self.proyecto.etapas[Etapa.API].artefacto
        if not api_artefacto:
            return
        try:
            datos = ARTEFACTOS[Etapa.DATOS].model_validate(datos_estado.artefacto)
            api = ArtefactoApi.model_validate(api_artefacto)
        except ValidationError:
            return
        nuevo = copy.deepcopy(datos_estado.artefacto)
        cambios_hechos = []
        # T173 (ensayo 4): «En Datos, quita 'vigente' de examen.estado» se aplica sin pasar por la IA.
        for entidad, columna, valor in vacios.valores_a_quitar(datos, texto):
            if vacios.quitar_valor_permitido(nuevo, entidad, columna, valor):
                cambios_hechos.append(f"{entidad}.{columna} sin '{valor}'")
        # T173 (ensayo 4): solo agrega si una frase lo PIDE («agrega», «permite»…) y no pide quitarlo. Antes bastaba
        # nombrar el valor y la columna: «la respuesta no tiene examen.estado: cambia "estado": "vigente"…» agregó
        # 'vigente' a examen.estado, y al pedir quitarlo lo volvía a agregar en el mismo turno.
        pedidos = _normalizar(" ".join(vacios.frases_que_piden(texto, quitar=False)))
        if pedidos:
            for _, entidad, columna, valor in vacios.valores_fuera(datos, api):
                if not re.search(rf"\b{re.escape(valor)}\b", pedidos):
                    continue
                if not re.search(rf"\b(datos|{re.escape(columna)}|{re.escape(entidad)})\b", pedidos):
                    continue
                if vacios.agregar_valor_permitido(nuevo, entidad, columna, valor):
                    cambios_hechos.append(f"{entidad}.{columna} = '{valor}'")
        if cambios_hechos:
            self.proyecto.guardar_artefacto(Etapa.DATOS, nuevo, f"Valores permitidos: {', '.join(cambios_hechos)}")

    def _roles_pedidos(self, etapa: Etapa, texto: str | None) -> None:
        """T171 (ensayo 3 Salud Familiar, 4-dic): P-018 dio al titular «cargar y corregir exámenes y recetas, configurar
        medicamentos y registrar tomas», pero la IA lo agregó solo a dos endpoints. Al responder una pregunta (o al
        escribir «Agrega <rol> a los roles de EP-18, EP-19…») ThinkIT agrega el rol a los endpoints que hacen eso."""
        orden = list(Etapa)
        api_estado = self.proyecto.etapas[Etapa.API]
        if not texto or orden.index(etapa) < orden.index(Etapa.API) or not api_estado.artefacto:
            return
        try:
            api = ArtefactoApi.model_validate(api_estado.artefacto)
            datos_artefacto = self.proyecto.etapas[Etapa.DATOS].artefacto
            datos = ARTEFACTOS[Etapa.DATOS].model_validate(datos_artefacto) if datos_artefacto else None
        except ValidationError:
            return
        faltan = permisos.roles_pedidos(texto, api)
        if self._respondiendo is not None:
            for ep_id, roles in permisos.permisos_de_respuesta(texto, api, datos).items():
                faltan.setdefault(ep_id, set()).update(roles)
        if not faltan:
            return
        nuevo = copy.deepcopy(api_estado.artefacto)
        hechos = permisos.agregar_roles(nuevo, faltan)
        if hechos:
            self.proyecto.guardar_artefacto(Etapa.API, nuevo, f"Roles: {'; '.join(hechos)}")

    def _cerrar_turno(self, antes: dict[Etapa, dict], resultado: ResultadoTurno, etapa: Etapa) -> None:
        """Lo último de todo turno (también la propuesta, T137): el mensaje no afirma lo que no quedó guardado, se
        calcula lo que cambió y la nota queda guardada con el mensaje."""
        self._sin_registro_falso(etapa, resultado)
        self._anotar_cambios(antes, resultado, etapa)
        mensaje = self._mensaje_del_turno(resultado)
        if mensaje is not None:
            mensaje.nota = {
                "cambios": resultado.cambios,
                "cambios_omitidos": resultado.cambios_omitidos,
                "campos_descartados": list(resultado.campos_descartados),
            }

    def _mensaje_del_turno(self, resultado: ResultadoTurno) -> Mensaje | None:
        for mensaje in reversed(self.proyecto.mensajes):
            if mensaje.rol == "asistente":
                return mensaje if mensaje.contenido == resultado.mensaje else None
        return None

    def _sin_registro_falso(self, etapa: Etapa, resultado: ResultadoTurno) -> None:
        """T132: si el turno no guardó nada, el mensaje no dice «Registré…» (ver completitud.quitar_registro_no_hecho).
        Se corrige también el mensaje que quedó en la conversación.

        T137: si guardó una parte y otra se descartó, el mensaje que dice «Corregí…» lleva al final, escrito, qué
        no se guardó (antes solo lo decía la nota del turno, que se perdía al recargar o con un corte de Vercel)."""
        texto, quitadas = completitud.quitar_registro_no_hecho(resultado.mensaje, bool(resultado.campos_cambiados))
        no_guardados = nombres_no_guardados(resultado.campos_descartados)
        if not quitadas and resultado.campos_cambiados and no_guardados and completitud.afirma_cambios(texto):
            texto = f"{texto.rstrip()}\n\n{completitud.aviso_no_guardado(no_guardados)}"
            self.proyecto.registrar("afirmacion_acotada", f"no se guardó: {', '.join(no_guardados)[:200]}", etapa)
        elif quitadas:
            self.proyecto.registrar("afirmacion_quitada", f"no se registró nada: {' '.join(quitadas)[:200]}", etapa)
            # T179: si lo que la IA dijo haber hecho se descartó (no solo «no hubo cambios»), se dice qué y por qué.
            con_motivo = [n for n in no_guardados if n.endswith(")")]
            if con_motivo:
                texto = f"{texto.rstrip()}\n\nNo se guardó: {', '.join(con_motivo)}."
        else:
            return
        for mensaje in reversed(self.proyecto.mensajes):
            if mensaje.rol == "asistente" and mensaje.contenido == resultado.mensaje:
                mensaje.contenido = texto
                break
        resultado.mensaje = texto

    def _completar_fila(self, etapa: Etapa, resultado: ResultadoTurno, recien: str | None = None) -> None:
        """T107/T129: si la fila de Producto quedó vacía y al checklist le falta algo, se agrega una pregunta para
        la primera falta. La escribe la IA en una consulta corta (`_cobertura`); si falla, la de respaldo.
        `recien`: la pregunta que el usuario acaba de responder, que no se vuelve a preguntar (T127).

        T137 (error 13): en la misma consulta corta la IA escribe la orientación de las preguntas abiertas que no
        la traen, en cualquier etapa y no solo las de este turno. Antes, la pregunta de respaldo («¿Me cuentas…?»)
        y las de las etapas técnicas quedaban sin orientación para siempre."""
        p = self.proyecto
        self._sin_orientacion = []
        sin_orientacion = self._por_orientar(etapa)
        falta = None
        if etapa == Etapa.PRODUCTO:
            falta = None if cola.fila(p, etapa) else cobertura.siguiente_falta(p, recien)
        consultas = 0
        while falta is not None or sin_orientacion:
            respuesta = None
            if consultas < MAX_CONSULTAS_COBERTURA:
                consultas += 1
                for pregunta in sin_orientacion:
                    p.registrar("orientacion_pedida", pregunta.id, etapa)
                respuesta = self._cobertura(falta, sin_orientacion)
            if respuesta is not None and sin_orientacion:
                self._aplicar_orientaciones(sin_orientacion, respuesta.orientaciones, etapa)
            sin_orientacion = []
            if falta is None:
                return
            previa = self._ya_respondida(respuesta.ya_respondida_en if respuesta else None, recien)
            if previa is not None:
                guardado = cobertura.marcar_ya_respondida(p, falta, previa)
                if guardado and guardado not in resultado.campos_cambiados:
                    resultado.campos_cambiados.append(guardado)
                if guardado:
                    resultado.campos_descartados = [
                        d for d in resultado.campos_descartados
                        if guardado not in {d.split(":", 1)[0].rstrip("+").strip(), cobertura.campo_de_producto(d.split(":", 1)[0])}
                    ]
                falta = cobertura.siguiente_falta(p, recien)
                continue
            nueva = self._pregunta_de_cobertura(falta, respuesta)
            repetidas.avisar_si_ya_se_respondio(p, nueva)  # T137 (error 12)
            resultado.preguntas_nuevas.append(nueva)
            if not nueva.sugerencia and respuesta is not None and consultas < MAX_CONSULTAS_COBERTURA:
                # T137 (error 13): la IA respondió pero sin pregunta; la de respaldo sale sin orientación, así que se
                # le pide solo la orientación en otra consulta corta. Si la IA no respondió, se pide en el turno
                # siguiente (ver `_por_orientar`).
                falta, sin_orientacion = None, [nueva]
                continue
            return

    # Veces que se le pide a la IA la orientación de una misma pregunta (T137, error 13): si no la escribe, la
    # pregunta se queda sin ella en vez de alargar cada turno.
    MAX_PEDIDOS_ORIENTACION = 2

    def _por_orientar(self, etapa: Etapa) -> list[Pregunta]:
        """Las preguntas abiertas de la etapa que el usuario ve sin orientación (las de este turno primero)."""
        p = self.proyecto
        pedidas = Counter(e.detalle for e in p.auditoria if e.accion == "orientacion_pedida")
        candidatas = [
            q for q in p.preguntas
            if q.etapa == etapa and q.estado == EstadoPregunta.ABIERTA and not (q.sugerencia or "").strip()
            and q.origen == "ia" and pedidas[q.id] < self.MAX_PEDIDOS_ORIENTACION
        ]
        return candidatas[:cola.MAX_FILA]

    def _cobertura(self, falta, sin_orientacion: list[Pregunta]) -> RespuestaCobertura | None:
        """T129: consulta corta a la IA (Entrevistador) para formular la pregunta de una falta y las orientaciones
        que faltan. Un solo intento, con tope de salida: si falla o no se puede leer, None (y se usa el respaldo)."""
        sistema, mensajes = construir_consulta_cobertura(self.proyecto, falta, sin_orientacion)
        proveedor = self.proveedor_de(Agente.ENTREVISTADOR)
        try:
            texto = self._generar(
                proveedor, sistema, mensajes, esquema_para_llm(RespuestaCobertura), "consulta_cobertura",
                MAX_TOKENS_COBERTURA,
            )
        except Exception as error:  # noqa: BLE001 — la consulta es una ayuda: si falla, sigue el respaldo
            self.proyecto.registrar("consulta_cobertura_fallida", str(error)[:200], Etapa.PRODUCTO)
            return None
        self.llamadas[-1].update(agente=Agente.ENTREVISTADOR.value, esquema="consulta_cobertura", intento=1)
        try:
            return RespuestaCobertura.model_validate(extraer_json(texto))
        except (ValidationError, ValueError) as error:
            self.llamadas[-1]["errores"] = [str(error)[:200]]
            self.proyecto.registrar("consulta_cobertura_fallida", f"respuesta ilegible: {str(error)[:150]}", Etapa.PRODUCTO)
            return None

    def _textos_previos(self, mensaje_usuario: str | None) -> list[str]:
        """Lo que escribió el usuario antes de este mensaje (T137, error 12)."""
        actual = normalizar(texto_propio(mensaje_usuario or ""))
        textos = textos_del_usuario(self.proyecto, None)
        if actual in textos:
            textos.remove(actual)  # el mensaje del turno ya puede estar en la conversación
        return textos

    def _ya_respondida(self, id_pregunta: str | None, recien: str | None) -> Pregunta | None:
        """La pregunta respondida que, según la IA, ya contesta la falta (solo una de las que se le mostraron)."""
        if not id_pregunta:
            return None
        ids = {q.id.upper(): q for q in cobertura.preguntas_respondidas(self.proyecto)}
        return ids.get(id_pregunta.strip().upper())

    def _pregunta_de_cobertura(self, falta, respuesta: RespuestaCobertura | None) -> Pregunta:
        """La pregunta que formuló la IA para la falta, limpia con las mismas reglas que las del turno; si no vino,
        o repite una pregunta de la etapa, la de respaldo."""
        p = self.proyecto
        formulada = respuesta.pregunta if respuesta else None
        texto = acotar_pregunta(formulada.texto) if formulada and formulada.texto.strip() else ""
        if texto and _normalizar(texto) in {_normalizar(q.texto) for q in p.preguntas if q.etapa == Etapa.PRODUCTO}:
            p.registrar("pregunta_repetida", f"la consulta de cobertura repitió: {texto[:200]}", Etapa.PRODUCTO)
            texto = ""
        if not texto:
            nueva = cobertura.agregar_pregunta(p, falta)
            p.registrar("pregunta_de_respaldo", f"{nueva.id}: la IA no formuló la pregunta de {falta.campo}", Etapa.PRODUCTO)
            return self._con_nombre_del_proyecto(nueva, falta)
        sugerencia, marcas = limpiar_orientacion((formulada.sugerencia or "").strip() or None, textos_del_usuario(p, None))
        nueva = cobertura.agregar_pregunta(p, falta, texto, formulada.opciones, formulada.motivo, sugerencia)
        if marcas:
            p.registrar("orientacion_descartada", f"{nueva.id}: nombraba {', '.join(marcas)}, que el usuario no mencionó", Etapa.PRODUCTO)
        return self._con_nombre_del_proyecto(nueva, falta)

    def _con_nombre_del_proyecto(self, pregunta: Pregunta, falta) -> Pregunta:
        """T132: la pregunta por el nombre del producto ofrece como primera opción el nombre que el equipo le puso
        al proyecto, para contestarla con un clic. No se guarda sola: «Caso prueba 01» es un buen nombre de
        proyecto y un mal nombre de producto, y eso lo decide el usuario."""
        nombre = " ".join((self.proyecto.nombre or "").split())[:80]
        if falta is None or falta.campo != "nombre_producto" or not nombre:
            return pregunta
        if all(_normalizar(o) != _normalizar(nombre) for o in pregunta.opciones):
            pregunta.opciones = [nombre, *pregunta.opciones][:4]
        return pregunta

    def _aplicar_orientaciones(self, preguntas: list[Pregunta], orientaciones, etapa: Etapa = Etapa.PRODUCTO) -> None:
        """T129: la orientación que la IA escribió en la consulta de cobertura para las preguntas que dejó sin ella."""
        por_id = {o.id.strip().upper(): o.orientacion for o in orientaciones}
        textos = textos_del_usuario(self.proyecto, None)
        for pregunta in preguntas:
            orientacion = " ".join((por_id.get(pregunta.id.upper()) or "").split())
            if not orientacion:
                continue
            # Sin marcas inventadas solo en Producto (T68): en las etapas técnicas nombrar una tecnología es la orientación.
            limpia = limpiar_orientacion(orientacion, textos)[0] if etapa in ETAPAS_SIN_MARCAS else orientacion
            if limpia:
                pregunta.sugerencia = limpia
                self.proyecto.registrar("orientacion_de_cobertura", f"{pregunta.id}: la IA la escribió en la consulta de cobertura", etapa)

    def _no_entendido(self, etapa: Etapa, mensaje_usuario: str, agente: Agente, reintentos: int, quien: str) -> ResultadoTurno:
        """T105: el mensaje no se entendió. Queda en la conversación con la respuesta «Lo siento, no entendí…»
        y en la auditoría; no cambia el artefacto ni las preguntas."""
        p = self.proyecto
        texto = entendimiento.MENSAJE_NO_ENTENDI
        p.registrar("mensaje_no_entendido", f"{'filtro' if quien == 'filtro' else 'la IA'}: {mensaje_usuario[:200]}", etapa)
        p.mensajes.append(Mensaje(rol="usuario", etapa=etapa, contenido=mensaje_usuario))
        p.mensajes.append(Mensaje(rol="asistente", etapa=etapa, contenido=texto, agente=agente))
        return ResultadoTurno(mensaje=texto, reintentos=reintentos, agente=agente, entendido=False)

    def iniciar(self) -> ResultadoTurno:
        """Primer turno automático al crear el proyecto: la IA lee la idea inicial, registra lo que ya
        está claro y hace hasta MAX_PREGUNTAS_INICIO preguntas cortas, las más importantes sin responder
        (ver PRIORIDADES_PRODUCTO).

        Solo corre en un proyecto recién creado; si no, ErrorIdeator YA_INICIADO. En la conversación
        queda como mensaje del usuario "Idea inicial: ...", no la instrucción interna.
        """
        if not necesita_inicio(self.proyecto):
            raise ErrorIdeator("La conversación de este proyecto ya comenzó.", "YA_INICIADO")
        etapa = Etapa.PRODUCTO
        self._sin_orientacion = []
        antes = self._foto()
        # T125: prompt propio y corto (ver construir_inicio y SISTEMA_INICIO): ~1500 tokens en vez de ~4100.
        # T158: con un enunciado detallado se pueden llenar todos los campos de Producto (con su cita de la idea).
        detallada = idea_detallada(self.proyecto.idea_inicial)
        campos = None if detallada else CAMPOS_INICIO
        sistema, mensajes = construir_inicio(self.proyecto, campos, cola.cupo(self.proyecto, etapa))

        def validar(respuesta: RespuestaTurno):
            # En el primer turno solo cuenta la idea inicial (la instrucción no la escribió el usuario) y
            # solo se pueden llenar los campos que una idea de pocas frases alcanza a definir (T65).
            errores, plan = self._preparar_cambios(etapa, respuesta.cambios, None, campos)
            if not respuesta.preguntas_nuevas:
                errores.append(
                    "Falta la pregunta: incluye en 'preguntas_nuevas' la pregunta más importante que la idea "
                    "todavía no responde."
                )
            return errores, plan

        respuesta, plan, reintentos = self._llamar(
            RespuestaTurno, sistema, mensajes, "respuesta_turno", validar, Agente.ENTREVISTADOR,
            limite=MAX_TOKENS_INICIO_DETALLADA if detallada else min(self.max_tokens_turno or MAX_TOKENS_INICIO, MAX_TOKENS_INICIO),
        )
        # Pocas preguntas cortas para empezar (T69); en el primer turno no hay nada que resolver ni contradecir.
        respuesta = respuesta.model_copy(
            update={
                "preguntas_nuevas": respuesta.preguntas_nuevas[:MAX_PREGUNTAS_INICIO],
                "preguntas_resueltas": [],
                "preguntas_retiradas": [],
                "contradicciones": [],
            }
        )
        idea = (self.proyecto.idea_inicial or "").strip()
        resultado = self._registrar(etapa, f"Idea inicial: {idea}"[:10000], respuesta, plan, reintentos, Agente.ENTREVISTADOR)
        self._completar_fila(etapa, resultado)
        self._cerrar_turno(antes, resultado, etapa)
        return resultado

    def proponer(self, automatica: bool = False) -> ResultadoTurno:
        """La IA propone el artefacto completo de la etapa a partir de las aprobadas: el Constructor en las
        etapas técnicas y el Gestor de pruebas en Pruebas (T95)."""
        etapa = self.etapa
        self._verificar_editable(etapa)
        if etapa not in ETAPAS_CON_PROPUESTA:
            raise ErrorIdeator("La propuesta automática está disponible en las etapas Datos, API, Frontend, Pruebas y Arquitectura.", "PROPUESTA_NO_DISPONIBLE")
        if automatica and not necesita_propuesta(self.proyecto):
            # T108: la propuesta automática es solo para una etapa recién abierta (otro integrante pudo
            # haberla empezado mientras tanto).
            raise ErrorIdeator("Esta etapa ya se empezó a trabajar.", "YA_INICIADO")
        if etapa == Etapa.PRUEBAS and len(grupos := self._grupos_de_pruebas()) > 1:
            return self._proponer_pruebas_por_partes(grupos, automatica)
        if etapa == Etapa.API and len(grupos := self._grupos_de_api()) > 1:
            return self._proponer_api_por_partes(grupos, automatica)
        agente = agentes.agente_de_propuesta(etapa)
        modelo = crear_modelo_propuesta(ARTEFACTOS[etapa])
        sistema = construir_sistema(etapa, agente)
        mensajes = construir_mensajes(self.proyecto, etapa, INSTRUCCION_PROPONER, self.historial_turnos, agente)
        propuesta, _, reintentos = self._llamar(
            modelo, sistema, mensajes, f"propuesta_{etapa.value}", lambda r: ([], None), agente
        )
        artefacto = propuesta.artefacto.model_dump(mode="json")
        descartados: list[str] = []
        menos_pruebas = ""
        if etapa in ETAPAS_CONSERVADAS:
            # T137: lo que ya estaba definido no se pierde con una propuesta nueva (ver conservar.completar_propuesta).
            artefacto, descartados = conservar.completar_propuesta(self.proyecto.etapas[etapa].artefacto, artefacto)
        if etapa == Etapa.PRUEBAS:
            # T94: en la propuesta también se guardan solo las pruebas con origen verificable.
            casos, fuera = origen.filtrar_casos(
                artefacto.get("casos", []), origen.fuentes(self.proyecto), textos_del_usuario(self.proyecto, None)
            )
            # Las pruebas que pidió el equipo (origen «usuario») no las reemplaza una propuesta nueva.
            pedidas = [c for c in self.proyecto.etapas[etapa].artefacto.get("casos") or [] if str(c.get("origen", "")).lower() == origen.ORIGEN_USUARIO]
            # T182: IDs estables (ver ids_pruebas): la IA numera desde PR-01 y una prueba nueva tomaba el ID de otra.
            anteriores = list(self.proyecto.etapas[etapa].artefacto.get("casos") or [])
            ocupados = {str(c.get("id", "")).upper() for c in pedidas}
            casos = [c for c in casos if isinstance(c, dict)]
            nuevos_ids = ids_pruebas.asignar_ids(anteriores, casos, ocupados)
            mapa = {str(c.get("id", "")).upper(): n for c, n in zip(casos, nuevos_ids)}
            for caso, nuevo_id in zip(casos, nuevos_ids):
                caso["id"] = nuevo_id
                ids_pruebas.renumerar_referencias(caso, mapa)
            artefacto["casos"] = casos + pedidas
            menos_pruebas = _aviso_menos_pruebas(len(anteriores), len(artefacto["casos"]))
            descartados = [f"casos.{motivo}" for motivo in fuera]
        respuesta = RespuestaTurno(
            mensaje=propuesta.mensaje + (menos_pruebas if etapa == Etapa.PRUEBAS else ""),
            preguntas_nuevas=propuesta.preguntas_nuevas,
            supuestos_nuevos=propuesta.supuestos_nuevos,
            supuestos_retirados=propuesta.supuestos_retirados,
        )
        self._retirar_supuestos_de_la_propuesta(etapa)
        plan = ({etapa: (artefacto, list(ARTEFACTOS[etapa].model_fields))}, descartados)
        pedido = MENSAJE_PROPUESTA_AUTOMATICA if automatica else "[Pedí una propuesta completa de esta etapa]"
        antes = self._foto()
        resultado = self._registrar(etapa, pedido, respuesta, plan, reintentos, agente)
        # T137 (error 14): la propuesta no calculaba lo que quedó guardado, así que bajo los mensajes del Constructor
        # nunca aparecía «Quedó guardado en Lo definido».
        self._cerrar_turno(antes, resultado, etapa)
        return resultado

    def _retirar_supuestos_de_la_propuesta(self, etapa: Etapa) -> None:
        """T180: una propuesta completa rehace la etapa, así que los supuestos que la etapa tenía hablan del diseño
        anterior. En el caso Salud Familiar, tras regenerar Pruebas siguió en los .md «la hora simulada es
        2026-05-20» junto a la hora nueva. Se retiran; los que siguen valiendo vuelven en la propuesta nueva."""
        for supuesto in self.proyecto.supuestos_vigentes(etapa):
            self.proyecto.retirar_supuesto(supuesto.id, motivo="la etapa se volvió a proponer completa")

    # ------------------------------------------------------------------
    # T139: propuesta de pruebas por partes
    # ------------------------------------------------------------------
    # Corrida de la biblioteca con Haiku (24-11): 30 requisitos, reglas y casos borde. «Proponer» en Pruebas pedía las
    # ~75 pruebas y los datos de ejemplo en UNA respuesta: más de 120 s, Vercel cortaba y hubo que armar el plan a
    # mano, por mensajes. Y una respuesta tan larga se va quedando corta al final: las últimas reglas recibían una
    # prueba cada una. Ahora la propuesta se arma en dos tiempos: una llamada con el enfoque y los datos de ejemplo,
    # y después, a la vez, una llamada por cada grupo de elementos, que solo mira esos elementos y usa los mismos
    # datos. Con Claude las partes corren en paralelo; con LM Studio se mantiene la llamada única de siempre.

    def _paralelo(self) -> int:
        if self.paralelo is not None:
            return max(1, int(self.paralelo))
        if not getattr(self.proveedor_de(Agente.PRUEBAS), "admite_paralelo", False):
            return 1
        try:
            return max(1, int(os.getenv("IDEATOR_PRUEBAS_PARALELO") or "4"))
        except ValueError:
            return 4

    def _grupos_de_pruebas(self) -> list[list[str]]:
        """Los requisitos, reglas y casos borde de Producto en grupos de IDEATOR_PRUEBAS_POR_LLAMADA (6). [] si
        la propuesta va en una sola llamada (proveedor sin llamadas simultáneas, o pocos elementos)."""
        if self._paralelo() <= 1:
            return []
        producto = self.proyecto.artefacto(Etapa.PRODUCTO)
        ids = [rf.id for rf in producto.requisitos_funcionales] + [rn.id for rn in producto.reglas_negocio]
        ids += [origen.id_caso_borde(i) for i in range(len(producto.casos_borde))]
        try:
            tamano = max(1, int(os.getenv("IDEATOR_PRUEBAS_POR_LLAMADA") or "6"))
        except ValueError:
            tamano = 6
        if len(ids) <= tamano:
            return []
        return [ids[i : i + tamano] for i in range(0, len(ids), tamano)]

    def _proponer_pruebas_por_partes(self, grupos: list[list[str]], automatica: bool) -> ResultadoTurno:
        etapa, agente = Etapa.PRUEBAS, Agente.PRUEBAS
        sistema = construir_sistema(etapa, agente)
        sin_validar = lambda r: ([], None)  # noqa: E731

        # 1. El enfoque y los datos de ejemplo, que comparten todas las partes.
        mensajes = construir_mensajes(self.proyecto, etapa, INSTRUCCION_PROPONER_BASE_PRUEBAS, self.historial_turnos, agente)
        try:
            base, _, reintentos = self._llamar(crear_modelo_propuesta(BasePruebas), sistema, mensajes, "propuesta_pruebas", sin_validar, agente)
        except ErrorRespuestaCortada:
            # T144: Salud Familiar (26 tablas, 51 requisitos/reglas/casos borde): los datos de ejemplo de todo el
            # modelo no cabían en 32.000 tokens y «Proponer» terminaba en 503 sin nada. Se piden más cortos.
            mensajes = construir_mensajes(
                self.proyecto, etapa, INSTRUCCION_PROPONER_BASE_PRUEBAS_CORTA, self.historial_turnos, agente
            )
            base, _, reintentos = self._llamar(crear_modelo_propuesta(BasePruebas), sistema, mensajes, "propuesta_pruebas", sin_validar, agente)
        datos = base.artefacto.model_dump(mode="json")

        # 2. Las pruebas de cada grupo, a la vez, sobre una copia del proyecto con esos datos y sin pruebas.
        copia = self.proyecto.model_copy(deep=True)
        copia.etapas[etapa].artefacto = {**datos, "casos": []}

        def ajustar(ids: set[str]):
            def recortar(contexto: dict) -> dict:
                contexto = dict(contexto)
                contexto["fuentes_de_pruebas"] = [
                    f for f in contexto.get("fuentes_de_pruebas") or []
                    if str(f.get("id", "")).upper() in ids or f.get("tipo") in ("endpoint", "pantalla", "respuesta")
                ]
                contexto["cobertura_pendiente"] = [
                    t for t in contexto.get("cobertura_pendiente") or [] if (m := re.match(r"[A-Z]+-\d+", t)) and m.group(0) in ids
                ]
                contexto.pop("pendientes", None)
                return contexto

            return recortar

        modelo_casos = crear_modelo_casos()
        pedidos = [
            construir_mensajes(
                copia, etapa, INSTRUCCION_PROPONER_GRUPO_PRUEBAS.format(ids=", ".join(grupo)), 0, agente,
                ajustar=ajustar({i.upper() for i in grupo}),
            )
            for grupo in grupos
        ]

        def una_parte(mensajes_parte: list[dict]):
            try:
                return self._llamar(modelo_casos, sistema, mensajes_parte, "propuesta_pruebas", sin_validar, agente, avisar=False)
            except (ErrorIdeator, ErrorProveedor) as error:
                return error

        paralelo = self._paralelo()
        if getattr(self.proveedor_de(agente), "admite_paralelo", False) and paralelo > 1:
            with ThreadPoolExecutor(max_workers=min(paralelo, len(pedidos))) as grupo_de_hilos:
                partes = list(grupo_de_hilos.map(una_parte, pedidos))
        else:
            partes = [una_parte(m) for m in pedidos]
        errores = [p for p in partes if isinstance(p, Exception)]
        if len(errores) == len(partes):
            raise errores[-1]

        # 3. Se juntan: origen verificado, IDs seguidos y las referencias internas («(PR-03)») al ID nuevo.
        catalogo = origen.fuentes(self.proyecto)
        textos = textos_del_usuario(self.proyecto, None)
        pedidas = [
            c for c in self.proyecto.etapas[etapa].artefacto.get("casos") or []
            if str(c.get("origen", "")).lower() == origen.ORIGEN_USUARIO
        ]
        ocupados = {str(c.get("id", "")).upper() for c in pedidas}
        anteriores = list(self.proyecto.etapas[etapa].artefacto.get("casos") or [])
        descartados: list[str] = []
        preguntas = list(base.preguntas_nuevas)
        fallidos: list[str] = []
        por_parte: list[list[dict]] = []
        for numero, (grupo, parte) in enumerate(zip(grupos, partes), start=1):
            if isinstance(parte, Exception):
                fallidos.extend(grupo)
                continue
            respuesta, _, intentos = parte
            reintentos = max(reintentos, intentos)
            preguntas.extend(respuesta.preguntas_nuevas)
            aceptados, fuera = origen.filtrar_casos([c.model_dump(mode="json") for c in respuesta.casos], catalogo, textos)
            descartados.extend(f"casos.{motivo.replace(':', f' (parte {numero}):', 1)}" for motivo in fuera)
            por_parte.append(aceptados)
        # T182: la prueba que verifica lo mismo que una anterior conserva su ID; las nuevas siguen al mayor ID que existió.
        ids = iter(ids_pruebas.asignar_ids(anteriores, [c for parte in por_parte for c in parte], ocupados))
        casos: list[dict] = []
        for aceptados in por_parte:
            nuevos = {str(caso.get("id", "")).upper(): next(ids) for caso in aceptados}
            for caso in aceptados:
                caso["id"] = nuevos[str(caso.get("id", "")).upper()]
                ids_pruebas.renumerar_referencias(caso, nuevos)
                casos.append(caso)

        artefacto = {**datos, "casos": casos + pedidas}
        mensaje = (base.mensaje or "").strip()
        elementos = sum(len(g) for g in grupos)
        cuantas = "1 prueba" if len(casos) == 1 else f"{len(casos)} pruebas"
        mensaje = f"{mensaje} Escribí {cuantas} para los {elementos} requisitos, reglas y casos borde.".strip()
        mensaje += _aviso_menos_pruebas(len(anteriores), len(casos) + len(pedidas))
        if fallidos:
            mensaje += (
                f" No alcancé a escribir las pruebas de {', '.join(fallidos)}: pídemelas en el chat, por ejemplo "
                f"«agrega las pruebas de {fallidos[0]}»."
            )
        respuesta = RespuestaTurno(
            mensaje=mensaje, preguntas_nuevas=preguntas, supuestos_nuevos=base.supuestos_nuevos,
            supuestos_retirados=base.supuestos_retirados,
        )
        self._retirar_supuestos_de_la_propuesta(etapa)
        plan = ({etapa: (artefacto, list(ARTEFACTOS[etapa].model_fields))}, descartados)
        pedido = MENSAJE_PROPUESTA_AUTOMATICA if automatica else "[Pedí una propuesta completa de esta etapa]"
        antes = self._foto()
        resultado = self._registrar(etapa, pedido, respuesta, plan, reintentos, agente)
        self._cerrar_turno(antes, resultado, etapa)
        return resultado

    # ------------------------------------------------------------------
    # T143: propuesta de la API por partes
    # ------------------------------------------------------------------
    # Caso Salud Familiar (3-dic): 6 requisitos grandes y 26 tablas. «Proponer» en la API pedía ~45 endpoints con
    # sus parámetros, ejemplos y respuestas en UNA respuesta: se cortaba en 32.000 tokens (503) y la etapa quedaba
    # sin nada. Ahora, igual que las pruebas (T139): una llamada con las convenciones y después, a la vez, una por
    # cada grupo de requisitos. Los endpoints se juntan, se quitan los repetidos (mismo método y ruta) y se renumeran.

    def _grupos_de_api(self) -> list[list[str]]:
        """Los requisitos de Producto en grupos de IDEATOR_API_POR_LLAMADA (2). [] si va en una sola llamada:
        proveedor sin llamadas simultáneas o hasta IDEATOR_API_UNA_LLAMADA (4) requisitos."""
        if self._paralelo() <= 1:
            return []
        ids = [rf.id for rf in self.proyecto.artefacto(Etapa.PRODUCTO).requisitos_funcionales]
        try:
            tamano = max(1, int(os.getenv("IDEATOR_API_POR_LLAMADA") or "2"))
            limite = max(1, int(os.getenv("IDEATOR_API_UNA_LLAMADA") or "4"))
        except ValueError:
            tamano, limite = 2, 4
        if len(ids) <= limite:
            return []
        return [ids[i : i + tamano] for i in range(0, len(ids), tamano)]

    def _proponer_api_por_partes(self, grupos: list[list[str]], automatica: bool) -> ResultadoTurno:
        etapa = Etapa.API
        agente = agentes.agente_de_propuesta(etapa)
        sistema = construir_sistema(etapa, agente)
        sin_validar = lambda r: ([], None)  # noqa: E731

        # 1. Las convenciones, que comparten todas las partes.
        mensajes = construir_mensajes(self.proyecto, etapa, INSTRUCCION_PROPONER_BASE_API, self.historial_turnos, agente)
        base, _, reintentos = self._llamar(crear_modelo_propuesta(ArtefactoApi), sistema, mensajes, "propuesta_api", sin_validar, agente)
        convenciones = base.artefacto.model_dump(mode="json").get("convenciones") or {}

        # 2. Los endpoints de cada grupo de requisitos, a la vez, sobre una copia con esas convenciones y sin endpoints.
        copia = self.proyecto.model_copy(deep=True)
        copia.etapas[etapa].artefacto = {"convenciones": convenciones, "endpoints": []}
        modelo = crear_modelo_endpoints()
        pedidos = [
            construir_mensajes(copia, etapa, INSTRUCCION_PROPONER_GRUPO_API.format(ids=", ".join(g)), 0, agente)
            for g in grupos
        ]

        def una_parte(mensajes_parte: list[dict]):
            try:
                return self._llamar(modelo, sistema, mensajes_parte, "propuesta_api", sin_validar, agente, avisar=False)
            except (ErrorIdeator, ErrorProveedor) as error:
                return error

        paralelo = self._paralelo()
        if getattr(self.proveedor_de(agente), "admite_paralelo", False) and paralelo > 1:
            with ThreadPoolExecutor(max_workers=min(paralelo, len(pedidos))) as grupo_de_hilos:
                partes = list(grupo_de_hilos.map(una_parte, pedidos))
        else:
            partes = [una_parte(m) for m in pedidos]
        errores = [p for p in partes if isinstance(p, Exception)]
        if len(errores) == len(partes):
            raise errores[-1]

        # 3. Se juntan: sin repetidos (mismo método y ruta: se suman sus requisitos) y con IDs seguidos.
        endpoints: list[dict] = []
        por_ruta: dict[tuple[str, str], dict] = {}
        preguntas = list(base.preguntas_nuevas)
        supuestos = list(base.supuestos_nuevos)
        fallidos: list[str] = []
        locales: list[tuple[list[dict], dict[str, dict]]] = []  # T170: los EP de cada parte y su ID local
        for grupo, parte in zip(grupos, partes):
            if isinstance(parte, Exception):
                fallidos.extend(grupo)
                continue
            respuesta, _, intentos = parte
            reintentos = max(reintentos, intentos)
            preguntas.extend(respuesta.preguntas_nuevas)
            supuestos.extend(x for x in respuesta.supuestos_nuevos if x not in supuestos)
            de_la_parte: list[dict] = []
            por_id_local: dict[str, dict] = {}
            for ep in respuesta.endpoints:
                datos = ep.model_dump(mode="json")
                id_local = _id_ep(datos.get("id"))
                clave = (str(datos["metodo"]).upper(), clave_de_ruta(datos["ruta"], convenciones.get("ruta_base")))
                if clave in por_ruta:
                    existente = por_ruta[clave]
                    existente["requisitos"] += [r for r in datos.get("requisitos") or [] if r not in existente["requisitos"]]
                    if id_local:
                        por_id_local.setdefault(id_local, existente)
                    continue
                datos["requisitos"] = list(datos.get("requisitos") or [])
                por_ruta[clave] = datos
                endpoints.append(datos)
                de_la_parte.append(datos)
                if id_local:
                    por_id_local.setdefault(id_local, datos)
            locales.append((de_la_parte, por_id_local))
        for numero, ep in enumerate(endpoints, start=1):
            ep["id"] = f"EP-{numero:02d}"
        # T170 (ensayo 3): cada parte numera sus endpoints desde EP-01, y sus descripciones citan esos números
        # («se confirma con EP-13», «para revocar, usa EP-14»). Al renumerar, esas citas apuntaban a otro endpoint.
        for de_la_parte, por_id_local in locales:
            mapa = {local: ep["id"] for local, ep in por_id_local.items()}
            for ep in de_la_parte:
                _renumerar_citas(ep, mapa)
        artefacto = {"convenciones": convenciones, "endpoints": endpoints}
        descartados: list[str] = []
        if etapa in ETAPAS_CONSERVADAS:
            artefacto, descartados = conservar.completar_propuesta(self.proyecto.etapas[etapa].artefacto, artefacto)
        mensaje = (base.mensaje or "").strip()
        mensaje = f"{mensaje} Escribí {len(endpoints)} endpoints para los {sum(len(g) for g in grupos)} requisitos.".strip()
        if fallidos:
            mensaje += (
                f" No alcancé a escribir los endpoints de {', '.join(fallidos)}: pídemelos en el chat, por ejemplo "
                f"«agrega los endpoints de {fallidos[0]}»."
            )
        respuesta = RespuestaTurno(
            mensaje=mensaje, preguntas_nuevas=preguntas, supuestos_nuevos=supuestos,
            supuestos_retirados=base.supuestos_retirados,
        )
        self._retirar_supuestos_de_la_propuesta(etapa)
        plan = ({etapa: (artefacto, list(ARTEFACTOS[etapa].model_fields))}, descartados)
        pedido = MENSAJE_PROPUESTA_AUTOMATICA if automatica else "[Pedí una propuesta completa de esta etapa]"
        antes = self._foto()
        resultado = self._registrar(etapa, pedido, respuesta, plan, reintentos, agente)
        self._cerrar_turno(antes, resultado, etapa)
        return resultado

    def responder(self, id_pregunta: str, texto: str) -> ResultadoTurno:
        """Responde una pregunta concreta pasando la respuesta por la IA para que la registre.

        La pregunta queda respondida aunque la IA olvide incluirla en "preguntas_resueltas"
        (pasa seguido con modelos locales): quien respondió fue el usuario, no la IA.
        """
        pregunta = self.proyecto.pregunta(id_pregunta)
        if pregunta is None or pregunta.estado != EstadoPregunta.ABIERTA:
            raise ErrorIdeator(f"No hay una pregunta abierta con ID {id_pregunta}.", "PREGUNTA_NO_ABIERTA")
        texto = repetidas.expandir_igual_que(self.proyecto, texto)  # T137 (error 12): «Igual que en P-015»
        # T183: si el texto habla claramente de otra pregunta abierta (llegó una nueva mientras se escribía), no se
        # cierra esta con una respuesta ajena: va como mensaje libre y la pregunta sigue abierta.
        otra = destino_respuesta.pregunta_de_la_que_habla(texto, pregunta, self.proyecto.preguntas_abiertas(self.etapa))
        if otra is not None and self.etapa != Etapa.REVISION:
            resultado = self.turno(texto)
            if pregunta.estado == EstadoPregunta.ABIERTA:
                resultado.mensaje = (
                    f"{resultado.mensaje}\n\n(Tu texto parece hablar de {otra.id} y no de {pregunta.id}, así que lo tomé "
                    f"como mensaje libre y {pregunta.id} sigue abierta.)"
                ).strip()
            return resultado
        mensaje = f"Respuesta a {pregunta.id} («{pregunta.texto}»): {texto}"
        antes = self._foto()
        self._respondiendo = pregunta.id.upper()
        try:
            resultado = self.turno(mensaje, texto_propio=texto, opciones=pregunta.opciones)
        except (ErrorIdeator, ErrorProveedor) as error:
            # T137 (error 5): en la Revisión, si la IA no puede procesar la respuesta (contexto excedido, LM Studio
            # caído, JSON inservible), la respuesta del equipo no se pierde: queda guardada tal cual y va a los
            # documentos (sección «Respuestas del equipo»). Antes desaparecía al recargar y, al «Generar igual»,
            # la pregunta se anotaba como «el equipo no respondió».
            if self.etapa != Etapa.REVISION or (isinstance(error, ErrorIdeator) and error.codigo != "IA_RESPUESTA_INVALIDA"):
                raise
            resultado = self._respuesta_sin_ia(pregunta, mensaje, texto, error)
        finally:
            self._respondiendo = None
        if not resultado.entendido:
            return resultado  # T105: la pregunta sigue abierta, esperando una respuesta que se entienda
        if pregunta.estado == EstadoPregunta.ABIERTA:
            pregunta.estado = EstadoPregunta.RESPONDIDA
            resultado.preguntas_resueltas.append(pregunta)
        # Como respuesta queda solo lo que escribió el usuario. El mensaje completo, con el código y el
        # texto de la pregunta, queda en la conversación para la IA (T63). Esto también reemplaza el
        # texto de cierre automático (T57) o el mensaje completo que guarda _registrar.
        pregunta.respuesta = texto[:1000]
        # T127: si la IA dijo haberlo registrado pero el campo de la pregunta sigue vacío (cita descartada,
        # otro campo o sin cambio), se guarda la respuesta del usuario tal cual. Así no se vuelve a preguntar.
        if self.etapa == Etapa.PRODUCTO:
            guardado = cobertura.registrar_respuesta(self.proyecto, pregunta, texto)
            if guardado and guardado not in resultado.campos_cambiados:
                resultado.campos_cambiados.append(guardado)
            if guardado:
                # El chat ya no dice «no se registró» de un campo que sí quedó guardado (con la respuesta).
                # T129: también si la IA lo escribió con otro nombre («nombre» → nombre_producto).
                resultado.campos_descartados = [
                    d for d in resultado.campos_descartados
                    if guardado not in {d.split(":", 1)[0].rstrip("+").strip(), cobertura.campo_de_producto(d.split(":", 1)[0])}
                ]
        self._completar_fila(self.etapa, resultado, recien=pregunta.id)  # la etapa en la que se conversa
        self._cerrar_turno(antes, resultado, self.etapa)
        return resultado

    def _respuesta_sin_ia(self, pregunta: Pregunta, mensaje: str, texto: str, error: Exception) -> ResultadoTurno:
        p = self.proyecto
        agente = agentes.agente_de_turno(self.etapa)
        aviso = (
            f"Tu respuesta a {pregunta.id} quedó tal como la escribiste («{texto.strip()[:300]}») y va en los documentos "
            "como respuesta del equipo. Esta vez no pude revisar con la IA si cambia algo más de la especificación."
        )
        p.registrar("respuesta_sin_ia", f"{pregunta.id}: {str(error)[:200]}", self.etapa)
        p.mensajes.append(Mensaje(rol="usuario", etapa=self.etapa, contenido=mensaje))
        p.mensajes.append(Mensaje(rol="asistente", etapa=self.etapa, contenido=aviso, agente=agente))
        return ResultadoTurno(mensaje=aviso, agente=agente)

    def _registrar(
        self,
        etapa: Etapa,
        mensaje_usuario: str,
        respuesta: RespuestaTurno,
        plan_y_descartes: tuple[dict[Etapa, tuple[dict, list[str]]], list[str]],
        reintentos: int,
        agente: Agente = Agente.ENTREVISTADOR,
    ) -> ResultadoTurno:
        from ideator.preparacion import preguntas_de_la_revision

        p = self.proyecto
        plan, descartados = plan_y_descartes
        resultado = ResultadoTurno(mensaje=respuesta.mensaje, reintentos=reintentos, campos_descartados=descartados, agente=agente)
        for detalle in descartados:
            # T133: lo que la IA quiso borrar y se mantuvo no es un dato descartado.
            p.registrar("cambio_conservado" if ": se mantuvo «" in detalle else "cambio_descartado", detalle, etapa)

        for destino, (artefacto, campos) in plan.items():
            if artefacto != p.etapas[destino].artefacto:
                p.guardar_artefacto(destino, artefacto, f"Campos: {', '.join(campos)}")
                resultado.campos_cambiados.extend(
                    campos if destino == etapa else [f"{destino.value}.{c}" for c in campos]
                )

        for id_pregunta in respuesta.preguntas_resueltas:
            pregunta = p.pregunta(id_pregunta)
            # La IA solo cierra preguntas de la etapa en la que se conversa (en la Revisión, de cualquiera),
            # igual que el usuario. Si no, una pregunta de Producto podía quedar "respondida" con un mensaje
            # escrito en Datos que no tenía nada que ver (T59).
            de_esta_etapa = pregunta is not None and (etapa == Etapa.REVISION or pregunta.etapa == etapa)
            if pregunta and de_esta_etapa and pregunta.estado == EstadoPregunta.ABIERTA:
                pregunta.estado = EstadoPregunta.RESPONDIDA
                # T117: solo lo que escribió el usuario, sin el «Respuesta a P-001 («…»):» de otra pregunta.
                pregunta.respuesta = sin_prefijo_de_respuesta(mensaje_usuario)[:1000]
                resultado.preguntas_resueltas.append(pregunta)

        # La IA revisa la fila y retira lo que ya no aplica (T72). Solo preguntas abiertas de la etapa que
        # hizo la IA (las suyas o contradicciones); nunca las de la auditoría, que se cierran solas al
        # completarse el dato (T57), ni la que el usuario está respondiendo en este mensaje.
        for retiro in respuesta.preguntas_retiradas:
            pregunta = p.pregunta(retiro.id)
            if (
                pregunta is None
                or pregunta.estado != EstadoPregunta.ABIERTA
                or not cola.en_alcance(pregunta, etapa)
                or pregunta.origen == "preparacion"
                or pregunta.id.upper() == self._respondiendo
            ):
                continue
            motivo = " ".join((retiro.motivo or "").split())[:300]
            pregunta.estado = EstadoPregunta.DESCARTADA
            pregunta.respuesta = f"{cola.PREFIJO_RETIRADA}: {motivo}" if motivo else f"{cola.PREFIJO_RETIRADA}."
            p.registrar("pregunta_retirada", f"{pregunta.id}: {motivo or 'sin motivo'}", pregunta.etapa)
            resultado.preguntas_retiradas.append(pregunta)

        abiertas = {_normalizar(q.texto) for q in p.preguntas_abiertas()}
        # Una pregunta idéntica a una ya respondida o descartada en esta etapa tampoco se repite (T60).
        cerradas = {
            _normalizar(q.texto) for q in p.preguntas
            if q.estado != EstadoPregunta.ABIERTA and (etapa == Etapa.REVISION or q.etapa == etapa)
        }
        bloqueantes_aceptadas = 0
        textos_usuario = textos_del_usuario(p, mensaje_usuario) if etapa in ETAPAS_SIN_MARCAS else []

        def bloqueante_valida(nueva) -> bool:
            return nueva.bloqueante and bool((nueva.motivo or "").strip())

        # Una sola pregunta a la vez (T72): la IA solo completa la fila hasta cola.MAX_FILA. Si propone más,
        # se guardan las más prioritarias y el resto queda en la auditoría como omitida.
        disponibles = cola.cupo(p, etapa)
        for nueva in cola.ordenar_propuestas(etapa, respuesta.preguntas_nuevas, bloqueante_valida):
            texto_pregunta = acotar_pregunta(nueva.texto)
            if _normalizar(texto_pregunta) in abiertas or _normalizar(texto_pregunta) in cerradas:
                continue
            if etapa == Etapa.REVISION and (
                es_tecnica(texto_pregunta, nueva.opciones)
                or len(preguntas_de_la_revision(p)) >= MAX_PREGUNTAS_AUDITORIA_TOTAL
            ):
                # T87: la Revisión cierra la especificación. Un detalle de implementación no se le pregunta
                # al usuario, y pasado el tope de preguntas de la Revisión tampoco se abre otra: queda como
                # supuesto declarado con lo que se hace habitualmente.
                motivo = "detalle técnico" if es_tecnica(texto_pregunta, nueva.opciones) else "tope de preguntas de la Revisión"
                texto_supuesto = supuesto_de_vacio(nueva.motivo or texto_pregunta, nueva.sugerencia, nueva.opciones)
                if supuesto := p.agregar_supuesto(etapa, texto_supuesto):
                    resultado.supuestos_nuevos.append(supuesto)
                p.registrar("vacio_como_supuesto", f"{motivo}: {texto_pregunta[:200]}", etapa)
                continue
            if disponibles <= 0:
                p.registrar("pregunta_omitida", f"La fila ya tiene {cola.MAX_FILA} preguntas: {texto_pregunta[:200]}", etapa)
                continue
            disponibles -= 1
            bloqueante = (
                nueva.bloqueante
                and bool((nueva.motivo or "").strip())
                and bloqueantes_aceptadas < MAX_BLOQUEANTES_POR_TURNO
            )
            bloqueantes_aceptadas += bloqueante
            sugerencia, marcas = (nueva.sugerencia or "").strip() or None, []
            if etapa in ETAPAS_SIN_MARCAS:
                # Sin marcas ni servicios que el usuario no nombró (T68).
                sugerencia, marcas = limpiar_orientacion(sugerencia, textos_usuario)
            pregunta = p.agregar_pregunta(
                etapa=etapa,
                texto=texto_pregunta,
                opciones=nueva.opciones,
                bloqueante=bloqueante,
                campo_afectado=nueva.campo_afectado,
                motivo=nueva.motivo,
                sugerencia=sugerencia,
            )
            if etapa == Etapa.PRODUCTO and not sugerencia:
                # T129 (antes T126, con un texto fijo por campo): la orientación la escribe la IA en la consulta
                # de cobertura de este mismo turno.
                self._sin_orientacion.append(pregunta)
            if marcas:
                accion = "orientacion_recortada" if sugerencia else "orientacion_descartada"
                p.registrar(accion, f"{pregunta.id}: nombraba {', '.join(marcas)}, que el usuario no mencionó", etapa)
            if nueva.bloqueante and not bloqueante:
                p.registrar("pregunta_rebajada", f"{pregunta.id}: la IA la marcó bloqueante sin motivo o sobre el límite por turno", etapa)
            if texto_pregunta != nueva.texto.strip():
                p.registrar("pregunta_acotada", f"{pregunta.id}: se dejó solo la primera interrogación", etapa)
            repetidas.avisar_si_ya_se_respondio(p, pregunta)  # T137 (error 12)
            abiertas.add(_normalizar(texto_pregunta))
            resultado.preguntas_nuevas.append(pregunta)

        # Las contradicciones siguen las mismas reglas que las preguntas (T58): no se repite una que ya
        # está abierta, y comparten el máximo de bloqueantes nuevas por turno. Las de severidad "error"
        # son candidatas a bloqueante; si no traen sugerencia, el motivo explica por qué importan.
        for contradiccion in respuesta.contradicciones:
            texto = f"Contradicción: {contradicciones.legible(contradiccion.descripcion)}"
            # Solo se le pregunta al usuario un choque real entre dos afirmaciones (T73).
            descarte = contradicciones.motivo_descarte(contradiccion)
            if not descarte and contradicciones.correccion_del_mismo_mensaje(
                contradiccion, texto_propio(mensaje_usuario or ""), self._textos_previos(mensaje_usuario)
            ):
                # T137 (error 12): el cliente pidió esa corrección en este mismo mensaje.
                descarte = "es la corrección que el usuario pidió en este mensaje"
            if descarte:
                p.registrar("contradiccion_descartada", f"{descarte}: {contradiccion.descripcion[:200]}", etapa)
                continue
            if _normalizar(texto) in abiertas:
                continue
            if self._respondiendo and contradicciones.correccion_del_mismo_mensaje(
                contradiccion, texto_propio(mensaje_usuario or ""), self._textos_previos(mensaje_usuario), exige_pedido=False,
            ):
                # T155 (Salud Familiar, 4-dic): en P-024 el usuario eligió «El titular también lo ve» y ThinkIT abrió
                # la contradicción bloqueante P-025 sobre esa misma respuesta (contra EP-16, que escribió la IA). Lo
                # que el usuario acaba de responder es su decisión: la contradicción queda resuelta con «Vale lo
                # nuevo», y si lo anterior sigue escrito en otra etapa, el pendiente de T141 dice dónde cambiarlo.
                pregunta = p.agregar_pregunta(
                    etapa=etapa, texto=texto, bloqueante=False, motivo=contradicciones.detalle(contradiccion),
                    opciones=contradicciones.opciones(contradiccion), origen="contradiccion",
                )
                pregunta.estado = EstadoPregunta.RESPONDIDA
                pregunta.respuesta = f"Vale lo nuevo (lo respondiste en {self._respondiendo}): {contradiccion.ahora.strip()[:300]}"
                p.registrar("contradiccion_resuelta_por_respuesta", f"{pregunta.id}: {contradiccion.descripcion[:200]}", etapa)
                continue
            quiere_bloquear = contradiccion.severidad == "error"
            bloqueante = quiere_bloquear and bloqueantes_aceptadas < MAX_BLOQUEANTES_POR_TURNO
            bloqueantes_aceptadas += bloqueante
            pregunta = p.agregar_pregunta(
                etapa=etapa,
                texto=texto,
                bloqueante=bloqueante,
                motivo=contradicciones.detalle(contradiccion),
                opciones=contradicciones.opciones(contradiccion),
                origen="contradiccion",
            )
            if quiere_bloquear and not bloqueante:
                p.registrar("pregunta_rebajada", f"{pregunta.id}: contradicción sobre el límite de bloqueantes por turno", etapa)
            abiertas.add(_normalizar(texto))
            resultado.contradicciones.append(pregunta)

        # T180: primero se retiran los que la IA dio por obsoletos (si el cliente corrigió algo, el supuesto viejo deja
        # de valer); después se agregan los nuevos, que reemplazan a los vigentes que dicen casi lo mismo.
        for id_supuesto in respuesta.supuestos_retirados:
            if p.retirar_supuesto(id_supuesto, motivo="la IA lo dio por obsoleto"):
                resultado.supuestos_retirados.append(id_supuesto.strip().upper())
        for texto in respuesta.supuestos_nuevos:
            if texto.strip() and (supuesto := p.agregar_supuesto(etapa, texto.strip())):
                resultado.supuestos_nuevos.append(supuesto)
        # T180: la decisión de cada pregunta respondida, en una frase, para la sección 16 de la especificación.
        for decision in respuesta.decisiones:
            pregunta = p.pregunta(decision.pregunta)
            texto_decision = " ".join((decision.decision or "").split())[:400]
            if pregunta and pregunta.estado == EstadoPregunta.RESPONDIDA and texto_decision:
                pregunta.decision = texto_decision

        # T113: la IA no da por completa una etapa a la que todavía le falta algo (ver completitud.py).
        texto_ia, quitadas = completitud.quitar_falsa_completitud(respuesta.mensaje, self._faltas(etapa))
        if quitadas:
            p.registrar("afirmacion_quitada", f"la etapa no está completa: {' '.join(quitadas)[:200]}", etapa)
            resultado.mensaje = texto_ia
        # T127: tampoco anuncia preguntas que no mandó.
        # T129: cuentan las que quedaron, no las que mandó: una contradicción descartada o una pregunta repetida
        # no llega al usuario.
        texto_ia, quitadas = completitud.quitar_preguntas_no_hechas(
            texto_ia, len(resultado.preguntas_nuevas) + len(resultado.contradicciones)
        )
        if quitadas:
            p.registrar("afirmacion_quitada", f"la IA no mandó preguntas: {' '.join(quitadas)[:200]}", etapa)
            resultado.mensaje = texto_ia

        p.mensajes.append(Mensaje(rol="usuario", etapa=etapa, contenido=mensaje_usuario))
        p.mensajes.append(Mensaje(rol="asistente", etapa=etapa, contenido=texto_ia, agente=agente))
        resultado.preguntas_resueltas.extend(self.cerrar_auditoria_cumplida())
        return resultado

    def _faltas(self, etapa: Etapa) -> list[str]:
        """Lo que le falta a la etapa según el programa (checklist y errores), sin contar la Revisión."""
        try:
            return pendientes(self.proyecto, etapa)
        except (ValidationError, KeyError):  # un artefacto a medio armar: no se puede afirmar que esté completo
            return ["La etapa no se pudo revisar."]

    def cerrar_auditoria_cumplida(self) -> list[Pregunta]:
        """Cierra las preguntas de la auditoría final cuyo dato ya se completó (T57).

        Se llama después de cada turno con la IA y, desde el backend, después de editar a mano.
        Devuelve las preguntas que se cerraron.
        """
        from ideator.preparacion import preguntas_estructurales_resueltas

        cerradas = preguntas_estructurales_resueltas(self.proyecto)
        for pregunta in cerradas:
            pregunta.estado = EstadoPregunta.RESPONDIDA
            pregunta.respuesta = RESPUESTA_CERRADA_SOLA
            self.proyecto.registrar("pregunta_cerrada_sola", pregunta.id, pregunta.etapa)
        return cerradas

    # ------------------------------------------------------------------
    # Gestión de preguntas
    # ------------------------------------------------------------------

    def descartar(self, id_pregunta: str) -> Pregunta:
        pregunta = self.proyecto.pregunta(id_pregunta)
        if pregunta is None or pregunta.estado != EstadoPregunta.ABIERTA:
            raise ErrorIdeator(f"No hay una pregunta abierta con ID {id_pregunta}.", "PREGUNTA_NO_ABIERTA")
        pregunta.estado = EstadoPregunta.DESCARTADA
        self.proyecto.registrar("pregunta_descartada", pregunta.id, pregunta.etapa)
        return pregunta

    def marcar_bloqueante(self, id_pregunta: str, bloqueante: bool) -> Pregunta:
        pregunta = self.proyecto.pregunta(id_pregunta)
        if pregunta is None:
            raise ErrorIdeator(f"No existe la pregunta {id_pregunta}.", "PREGUNTA_NO_ENCONTRADA")
        pregunta.bloqueante = bloqueante
        self.proyecto.registrar("pregunta_reclasificada", f"{pregunta.id} bloqueante={bloqueante}", pregunta.etapa)
        return pregunta

    def fila(self) -> list[Pregunta]:
        """Fila de preguntas de la etapa actual (T72); la primera es la que se muestra."""
        return cola.fila(self.proyecto, self.etapa)

    def en_pantalla(self) -> Pregunta | None:
        """La única pregunta que se muestra ahora en la etapa actual (T72)."""
        return cola.en_pantalla(self.proyecto, self.etapa)

    # ------------------------------------------------------------------
    # Transiciones entre etapas
    # ------------------------------------------------------------------

    def pendientes(self, etapa: Etapa | None = None) -> list[str]:
        """Pendientes de una etapa (por defecto, la actual): no impiden aprobar, sí generar."""
        return pendientes(self.proyecto, etapa or self.etapa)

    def aprobar(self) -> list[str]:
        """Aprueba la etapa actual. Devuelve la lista de problemas; vacía si se aprobó.

        Solo impiden aprobar las bloqueantes abiertas y las etapas anteriores sin aprobar. Los
        pendientes quedan registrados en la auditoría y se exigen antes de generar los documentos.
        """
        etapa = self.etapa
        if etapa == Etapa.REVISION:
            raise ErrorIdeator("La revisión final no se aprueba: usa /generar para producir los documentos.", "ETAPA_NO_APROBABLE")
        problemas = problemas_para_aprobar(self.proyecto, etapa)
        if problemas:
            return problemas
        estado = self.proyecto.etapas[etapa]
        estado.estado = EstadoEtapa.APROBADA
        estado.aprobada_en = ahora()
        estado.versiones_aprobadas.append(VersionArtefacto(version=estado.version, artefacto=estado.artefacto))
        faltan = pendientes(self.proyecto, etapa)
        detalle = f"versión {estado.version}" + (f", con {len(faltan)} pendientes" if faltan else "")
        self.proyecto.registrar("etapa_aprobada", detalle, etapa)
        siguiente = ORDEN_ETAPAS[ORDEN_ETAPAS.index(etapa) + 1]
        if self.proyecto.estado(siguiente) != EstadoEtapa.APROBADA:
            if self.proyecto.estado(siguiente) == EstadoEtapa.BLOQUEADA:
                self.proyecto.etapas[siguiente].estado = EstadoEtapa.EN_CURSO
        self.proyecto.etapa_actual = siguiente
        return []

    def reabrir(self, etapa: Etapa) -> list[Etapa]:
        """Reabre una etapa. Las posteriores ya trabajadas quedan desactualizadas. Devuelve esas etapas."""
        if etapa == Etapa.REVISION:
            raise ErrorIdeator("La revisión final no se reabre; reabre la etapa que quieras cambiar.", "ETAPA_NO_REABRIBLE")
        if self.proyecto.estado(etapa) == EstadoEtapa.BLOQUEADA:
            raise ErrorIdeator(f"La etapa {NOMBRES_ETAPA[etapa]} todavía no se ha trabajado.", "ETAPA_NO_REABRIBLE")
        # Reabrir una etapa con una anterior sin aprobar dejaría el proyecto sin salida: la etapa
        # reabierta no se podría aprobar y la anterior no sería la actual (T54).
        for anterior in ORDEN_ETAPAS[: ORDEN_ETAPAS.index(etapa)]:
            if self.proyecto.estado(anterior) != EstadoEtapa.APROBADA:
                raise ErrorIdeator(
                    f"Primero aprueba la etapa {NOMBRES_ETAPA[anterior]}: solo se puede reabrir "
                    f"{NOMBRES_ETAPA[etapa]} cuando todas las anteriores están aprobadas.",
                    "ETAPA_NO_REABRIBLE",
                )
        self.proyecto.etapas[etapa].estado = EstadoEtapa.EN_CURSO
        self.proyecto.etapas[etapa].aprobada_en = None
        afectadas = []
        for posterior in ORDEN_ETAPAS[ORDEN_ETAPAS.index(etapa) + 1 :]:
            if self.proyecto.estado(posterior) in (EstadoEtapa.APROBADA, EstadoEtapa.EN_CURSO):
                self.proyecto.etapas[posterior].estado = EstadoEtapa.DESACTUALIZADA
                afectadas.append(posterior)
        self.proyecto.etapa_actual = etapa
        # T87: con una etapa reabierta, la especificación cambia de verdad: la auditoría se vuelve a hacer
        # (con el mismo tope total de preguntas de la Revisión, que cuenta las ya hechas).
        self.proyecto.preparacion_en_version = None
        self.proyecto.registrar("etapa_reabierta", ", ".join(e.value for e in afectadas), etapa)
        return afectadas

    # ------------------------------------------------------------------
    # Revisión final (módulo 5) y exportación (módulo 1)
    # ------------------------------------------------------------------

    def preparar(self, automatica: bool = False):
        from ideator.preparacion import revisar_con_ia

        return revisar_con_ia(self, automatica)

    def generar(self, carpeta: str, forzar: bool = False):
        """Genera los .md. `forzar` omite solo el requisito de auditoría al día, no las bloqueantes."""
        from ideator.exportar import exportar
        from ideator.preparacion import cerrar_con_supuestos, problemas_para_generar

        problemas = problemas_para_generar(self.proyecto, forzar=forzar)
        if problemas:
            raise ErrorIdeator(
                "No se pueden generar los documentos todavía:\n- " + "\n- ".join(problemas),
                "NO_LISTO_PARA_GENERAR",
                problemas,
            )
        cerrar_con_supuestos(self.proyecto)  # T87: lo que quedó sin responder queda como supuesto
        rutas = exportar(self.proyecto, carpeta)
        self.proyecto.registrar("documentos_generados", ", ".join(str(r) for r in rutas), Etapa.REVISION)
        return rutas


_CITA_EP = re.compile(r"\bEP-(\d{1,3})\b")


def _aviso_menos_pruebas(antes: int, ahora: int) -> str:
    """T182: en Salud Familiar, volver a proponer bajó de 520 a 440 pruebas sin que nadie lo notara."""
    if antes and ahora < antes:
        return (
            f" Ojo: antes había {antes} pruebas y ahora hay {ahora}. Revisa la cobertura; el Historial guarda la versión "
            "anterior si quieres compararla."
        )
    return ""


def _id_ep(valor) -> str:
    """«EP-3», «ep-03» o «EP-003» → «EP-03» (T170)."""
    coincidencia = _CITA_EP.fullmatch(str(valor or "").strip().upper())
    return f"EP-{int(coincidencia.group(1)):02d}" if coincidencia else ""


def _renumerar_citas(valor, mapa: dict[str, str]):
    """Cambia, en todos los textos de un endpoint (menos su «id»), las citas EP-xx locales por las finales (T170)."""
    if not mapa:
        return valor
    if isinstance(valor, dict):
        for clave, contenido in list(valor.items()):
            if clave != "id":
                valor[clave] = _renumerar_citas(contenido, mapa)
        return valor
    if isinstance(valor, list):
        return [_renumerar_citas(x, mapa) for x in valor]
    if isinstance(valor, str):
        return _CITA_EP.sub(lambda m: mapa.get(f"EP-{int(m.group(1)):02d}", m.group(0)), valor)
    return valor
