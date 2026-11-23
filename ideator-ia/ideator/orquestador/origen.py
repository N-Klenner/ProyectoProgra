"""Origen verificado de las pruebas (T94).

Una prueba solo sirve si verifica algo que el equipo pidió. Si la IA la inventa, la IA implementadora
termina programando un comportamiento que nadie decidió (y que la prueba «confirma»). Por eso cada prueba
de la etapa Pruebas trae:

- `origen`: el ID de lo que la justifica (RF-02, RN-01, CB-03, DEF-01, EP-04, P-012 o «usuario»), y
- `cita`: la copia textual del criterio, regla, caso borde o respuesta que verifica.

Aquí se comprueba, en código y sin IA, que ese ID exista en la especificación aprobada y que la cita esté
de verdad en ese elemento (con la misma tolerancia que el respaldo de T65). Lo que no pasa la verificación
se descarta antes de guardarse (si lo propuso la IA) o queda como pendiente (si se editó a mano).

También se calcula la cobertura: qué requisitos, criterios de aceptación, reglas y casos borde tienen
pruebas, y si cada requisito tiene además un caso borde o de error. Eso evita el sobreajuste: una
implementación que solo cumple el ejemplo feliz no pasa las pruebas de borde y error.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Literal

from ideator.esquemas.artefactos import ArtefactoPruebas, CasoPrueba
from ideator.orquestador import coherencia
from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador.respaldo import esta_respaldado, normalizar

# «usuario»: lo pidió el equipo en el chat de la etapa Pruebas; la cita se busca en sus propios mensajes.
ORIGEN_USUARIO = "usuario"

# Nivel de confianza del origen, para mostrarlo en la interfaz y en el documento:
# - "usuario": sale de algo que el equipo dijo o confirmó (Producto se registra con su respaldo, T65).
# - "diseño": sale del diseño técnico aprobado (endpoints de la etapa API).
Nivel = Literal["usuario", "diseño"]

# Respuestas que no escribió nadie: no certifican una prueba.
RESPUESTAS_AUTOMATICAS = ("Se cerró sola", "Sin respuesta al generar", "Retirada")
_RESPUESTAS_AUTOMATICAS = RESPUESTAS_AUTOMATICAS

CLASES_DE_BORDE = {"borde", "error", "permiso"}


@dataclass
class Fuente:
    """Un elemento aprobado del que puede salir una prueba."""

    id: str
    tipo: str  # "requisito", "regla", "caso borde", "definición", "endpoint", "respuesta"
    nivel: Nivel
    titulo: str
    textos: list[str] = field(default_factory=list)  # lo que se acepta como cita
    citables: list[str] = field(default_factory=list)  # lo que se le muestra a la IA para citar (vacío = textos)


def id_caso_borde(indice: int) -> str:
    """Los casos borde no tienen ID propio en Producto: se numeran por su orden (CB-01, CB-02...)."""
    return f"CB-{indice + 1:02d}"


def id_definicion(indice: int) -> str:
    return f"DEF-{indice + 1:02d}"


def fuentes(proyecto: Proyecto) -> dict[str, Fuente]:
    """Catálogo de lo que puede justificar una prueba, por ID en mayúsculas.

    Cuenta la especificación (cuando se trabaja la etapa Pruebas, las anteriores ya están aprobadas):
    Producto (requisitos, reglas, casos borde, definiciones), los endpoints de la API y las respuestas del
    usuario. Los supuestos no: los decidió la IA, no el equipo. Si después se reabre Producto y cambia un
    requisito, las pruebas que citaban el texto anterior dejan de verificarse y aparecen como pendientes.
    """
    salida: dict[str, Fuente] = {}
    producto = proyecto.artefacto(Etapa.PRODUCTO)
    for rf in producto.requisitos_funcionales:
        salida[rf.id.upper()] = Fuente(rf.id, "requisito", "usuario", rf.descripcion, [rf.descripcion, *rf.criterios_aceptacion])
    for rn in producto.reglas_negocio:
        salida[rn.id.upper()] = Fuente(rn.id, "regla", "usuario", rn.descripcion, [rn.descripcion])
    for indice, caso in enumerate(producto.casos_borde):
        ident = id_caso_borde(indice)
        completo = f"{caso.situacion}: {caso.comportamiento}"
        salida[ident] = Fuente(
            ident, "caso borde", "usuario", caso.situacion, [caso.situacion, caso.comportamiento, completo], [completo],
        )
    for indice, definicion in enumerate(producto.definiciones):
        ident = id_definicion(indice)
        completo = f"{definicion.termino}: {definicion.definicion}"
        salida[ident] = Fuente(
            ident, "definición", "usuario", definicion.termino, [definicion.definicion, completo], [completo],
        )
    for ep in proyecto.artefacto(Etapa.API).endpoints:
        citables = [ep.descripcion, *(f"{r.codigo} {r.cuando}" for r in ep.respuestas)]
        textos = [*citables, f"{ep.metodo} {ep.ruta}", *(r.cuando for r in ep.respuestas)]
        salida[ep.id.upper()] = Fuente(ep.id, "endpoint", "diseño", f"{ep.metodo} {ep.ruta}", textos, citables)
    # T137 (error 7 de la corrida de la lavandería): «casos.PR-04-B: su origen PANT-03 no existe en la especificación
    # aprobada», aunque PANT-03 existía. Las pantallas no estaban en el catálogo (solo los endpoints), y el esquema
    # le sugiere a la IA «componente: PANT-02», así que la IA las usaba también como origen. Una pantalla aprobada es
    # parte del diseño, igual que un endpoint: su propósito, sus acciones y sus estados especiales se pueden citar.
    for pantalla in proyecto.artefacto(Etapa.FRONTEND).pantallas:
        citables = [t for t in [pantalla.proposito, *pantalla.estados_especiales, *(a.etiqueta for a in pantalla.acciones)] if t]
        textos = [*citables, pantalla.nombre, *pantalla.componentes]
        salida[pantalla.id.upper()] = Fuente(pantalla.id, "pantalla", "diseño", pantalla.nombre, textos, citables)
    for pregunta in proyecto.preguntas:
        respuesta = (pregunta.respuesta or "").strip()
        if pregunta.estado == EstadoPregunta.RESPONDIDA and respuesta and not respuesta.startswith(_RESPUESTAS_AUTOMATICAS):
            salida[pregunta.id.upper()] = Fuente(pregunta.id, "respuesta", "usuario", pregunta.texto, [respuesta])
    return salida


def fuentes_para_la_ia(proyecto: Proyecto) -> list[dict]:
    """El catálogo en forma compacta para el prompt: la IA cita de aquí, con el ID exacto."""
    salida = []
    for fuente in fuentes(proyecto).values():
        item = {"id": fuente.id, "tipo": fuente.tipo, "citables": fuente.citables or fuente.textos}
        if fuente.tipo == "respuesta":
            item["pregunta"] = fuente.titulo
        salida.append(item)
    return salida


def motivo_rechazo(caso: CasoPrueba, catalogo: dict[str, Fuente], textos_usuario: list[str] | None = None) -> str | None:
    """Por qué la prueba no tiene un origen verificable; None si lo tiene.

    `textos_usuario` (normalizados) permite el origen «usuario»: la cita tiene que estar en lo que el equipo
    escribió. Sin ellos (edición manual), una prueba con origen «usuario» se acepta: la escribió el equipo.
    """
    origen = (caso.origen or "").strip()
    cita = (caso.cita or "").strip()
    if not origen:
        return "no indica su origen"
    if origen.lower() == ORIGEN_USUARIO:
        if textos_usuario is None:
            return None
        if not cita:
            return "no trae la cita de lo que pidió el equipo"
        return None if esta_respaldado(cita, textos_usuario) else "cita algo que el equipo no escribió"
    fuente = catalogo.get(origen.upper())
    if fuente is None:
        return f"su origen {origen} no existe en la especificación aprobada"
    if not cita:
        return f"no trae la cita de {fuente.id} que verifica"
    if not esta_respaldado(cita, [normalizar(t) for t in fuente.textos]):
        return f"la cita no aparece en {fuente.id}"
    return None


def _decodificar(valor):
    if isinstance(valor, str) and valor.strip()[:1] == "[":
        try:
            return json.loads(valor)
        except json.JSONDecodeError:
            return valor
    return valor


def filtrar_casos(valor, catalogo: dict[str, Fuente], textos_usuario: list[str]) -> tuple[list, list[str]]:
    """Separa las pruebas que propuso la IA: devuelve (las que se guardan, motivos de las descartadas).

    Una prueba que ni siquiera tiene la forma de una prueba se deja pasar: la validación del esquema la
    rechaza después y la IA reintenta con el error.
    """
    valor = _decodificar(valor)
    if not isinstance(valor, list):
        return valor, []
    aceptados, descartados = [], []
    for item in valor:
        try:
            caso = CasoPrueba.model_validate(item)
        except Exception:
            aceptados.append(item)
            continue
        motivo = motivo_rechazo(caso, catalogo, textos_usuario)
        if motivo:
            descartados.append(f"{caso.id}: {motivo}")
        else:
            aceptados.append(item)
    return aceptados, descartados


# Palabras con que el usuario pide quitar pruebas. Sin ellas, una prueba que la IA no reenvió se mantiene:
# un modelo chico suele mandar solo las pruebas nuevas, y reemplazar la lista borraría las anteriores.
_QUITAR = re.compile(r"\b(quita\w*|elimin\w*|borr\w*|saca\w*|retir\w*|sobra\w*)\b", re.IGNORECASE)


def pide_quitar(mensaje_usuario: str | None) -> bool:
    return bool(_QUITAR.search(mensaje_usuario or ""))


def combinar_casos(actuales: list, nuevos: list, reemplazar: bool) -> list:
    """Une las pruebas que envió la IA con las que ya había, por ID.

    Una prueba con un ID existente reemplaza a la anterior; una con ID nuevo se agrega al final. Las que la IA
    no envió se mantienen, salvo que `reemplazar` (el usuario pidió quitar pruebas): entonces la lista de la
    IA es la lista completa.
    """
    if reemplazar or not isinstance(nuevos, list):
        return nuevos

    def clave(caso) -> str:
        return str(caso.get("id", "")).strip().upper() if isinstance(caso, dict) else ""

    por_id = {clave(c): c for c in nuevos if clave(c)}
    salida, usados = [], set()
    for caso in actuales:
        k = clave(caso)
        salida.append(por_id.get(k, caso))
        usados.add(k)
    for caso in nuevos:
        k = clave(caso)
        if not k or k not in usados:
            salida.append(caso)
            usados.add(k)
    return salida


# ---------------------------------------------------------------------------
# Cobertura
# ---------------------------------------------------------------------------


@dataclass
class CoberturaElemento:
    id: str
    tipo: str
    titulo: str
    pruebas: list[str] = field(default_factory=list)
    con_borde: bool = False  # tiene al menos una prueba de borde, error o permiso
    criterios: list[tuple[str, list[str]]] = field(default_factory=list)  # (criterio, pruebas que lo cubren)


def _cubre(cita: str, texto: str) -> bool:
    """True si la cita de una prueba corresponde a ese texto (criterio, regla...)."""
    return esta_respaldado(cita, [normalizar(texto)]) or esta_respaldado(texto, [normalizar(cita)])


def cobertura(proyecto: Proyecto) -> list[CoberturaElemento]:
    """Requisitos, reglas y casos borde de Producto con las pruebas que los verifican."""
    producto = proyecto.artefacto(Etapa.PRODUCTO)
    pruebas = ArtefactoPruebas.model_validate(proyecto.etapas[Etapa.PRUEBAS].artefacto)
    catalogo = fuentes(proyecto)
    validas = [c for c in pruebas.casos if motivo_rechazo(c, catalogo) is None]

    def de(ident: str) -> list[CasoPrueba]:
        return [c for c in validas if c.origen.strip().upper() == ident.upper()]

    salida: list[CoberturaElemento] = []
    for rf in producto.requisitos_funcionales:
        casos = de(rf.id)
        elemento = CoberturaElemento(rf.id, "requisito", rf.descripcion, [c.id for c in casos], any(c.clase in CLASES_DE_BORDE for c in casos))
        for criterio in rf.criterios_aceptacion:
            elemento.criterios.append((criterio, [c.id for c in casos if _cubre(c.cita, criterio)]))
        salida.append(elemento)
    for rn in producto.reglas_negocio:
        casos = de(rn.id)
        salida.append(CoberturaElemento(rn.id, "regla", rn.descripcion, [c.id for c in casos], any(c.clase in CLASES_DE_BORDE for c in casos)))
    for indice, caso_borde in enumerate(producto.casos_borde):
        ident = id_caso_borde(indice)
        casos = de(ident)
        salida.append(CoberturaElemento(ident, "caso borde", caso_borde.situacion, [c.id for c in casos], bool(casos)))
    return salida


def faltas_de_cobertura(proyecto: Proyecto) -> list[str]:
    """Pendientes de la etapa Pruebas por cobertura: lo aprobado que todavía no se prueba."""
    faltas: list[str] = []
    for elemento in cobertura(proyecto):
        if elemento.tipo == "requisito":
            if not elemento.pruebas:
                faltas.append(f"{elemento.id} no tiene pruebas.")
                continue
            if not elemento.con_borde:
                faltas.append(f"{elemento.id} solo tiene pruebas del caso normal: falta un caso borde o de error.")
            for criterio, cubren in elemento.criterios:
                if not cubren:
                    faltas.append(f"{elemento.id}: el criterio «{criterio}» no tiene prueba.")
        elif not elemento.pruebas:
            faltas.append(f"{elemento.id} ({elemento.titulo}) no tiene pruebas.")
    return faltas


# ---------------------------------------------------------------------------
# Consistencia de la etapa (errores y advertencias)
# ---------------------------------------------------------------------------


def problemas_pruebas(proyecto: Proyecto) -> list[tuple[str, str]]:
    """(severidad, descripción) de la etapa Pruebas. Los errores son pendientes; las advertencias se muestran."""
    pruebas = ArtefactoPruebas.model_validate(proyecto.etapas[Etapa.PRUEBAS].artefacto)
    catalogo = fuentes(proyecto)
    problemas: list[tuple[str, str]] = []
    vistos: dict[str, int] = {}
    for caso in pruebas.casos:
        vistos[caso.id] = vistos.get(caso.id, 0) + 1
        motivo = motivo_rechazo(caso, catalogo)
        if motivo:
            problemas.append(("error", f"{caso.id}: {motivo}. Corrige el origen o la cita, o quita la prueba."))
    for ident, veces in vistos.items():
        if veces > 1:
            problemas.append(("error", f"El ID de prueba '{ident}' está repetido."))

    # T117: el cálculo del borde y la clase «permiso».
    for caso in pruebas.casos:
        problemas.extend(coherencia.problemas_calculo(caso))
        problemas.extend(coherencia.problemas_clase(caso))
    problemas.extend(coherencia.problemas_datos_prueba(proyecto.artefacto(Etapa.DATOS), pruebas.datos_prueba))
    problemas.extend(coherencia.problemas_codigos_de_error(proyecto.artefacto(Etapa.API), pruebas.casos))

    # Sobreajuste: dos pruebas del mismo origen con los mismos datos prueban lo mismo dos veces.
    por_datos: dict[tuple[str, str], list[str]] = {}
    for caso in pruebas.casos:
        clave = (caso.origen.strip().upper(), normalizar(f"{caso.dado} {caso.cuando}"))
        por_datos.setdefault(clave, []).append(caso.id)
    for (origen, _), ids in por_datos.items():
        if len(ids) > 1:
            problemas.append(("advertencia", f"{' y '.join(ids)} prueban {origen} con los mismos datos: cambia los datos de una."))

    endpoints = {ep.id.upper() for ep in proyecto.artefacto(Etapa.API).endpoints}
    for caso in pruebas.casos:
        componente = (caso.componente or "").strip().upper()
        if re.fullmatch(r"EP-\d+", componente) and componente not in endpoints:
            problemas.append(("advertencia", f"{caso.id} prueba {caso.componente}, que no es un endpoint de la API."))

    entidades = {e.nombre: e for e in proyecto.artefacto(Etapa.DATOS).entidades}
    for conjunto in pruebas.datos_prueba:
        entidad = entidades.get(conjunto.entidad)
        if entidad is None:
            problemas.append(("error", f"Los datos «{conjunto.nombre}» usan la entidad '{conjunto.entidad}', que no está en el modelo de datos."))
            continue
        try:
            registros = json.loads(conjunto.registros)
        except json.JSONDecodeError:
            problemas.append(("error", f"Los datos «{conjunto.nombre}» no son un JSON válido."))
            continue
        if not isinstance(registros, list) or not all(isinstance(r, dict) for r in registros):
            problemas.append(("error", f"Los datos «{conjunto.nombre}» deben ser una lista de objetos JSON."))
            continue
        atributos = {a.nombre for a in entidad.atributos}
        extra = sorted({k for r in registros for k in r} - atributos)
        if extra:
            problemas.append(("advertencia", f"Los datos «{conjunto.nombre}» usan columnas que '{conjunto.entidad}' no tiene: {', '.join(extra)}."))
    return problemas


def resumen_origen(proyecto: Proyecto) -> dict[str, dict]:
    """Por cada prueba: si su origen está verificado, el tipo y nivel de la fuente y su motivo si no.

    Lo usan la interfaz (insignia «Origen verificado») y el documento de pruebas.
    """
    pruebas = ArtefactoPruebas.model_validate(proyecto.etapas[Etapa.PRUEBAS].artefacto)
    catalogo = fuentes(proyecto)
    salida: dict[str, dict] = {}
    for caso in pruebas.casos:
        motivo = motivo_rechazo(caso, catalogo)
        fuente = catalogo.get(caso.origen.strip().upper())
        if caso.origen.strip().lower() == ORIGEN_USUARIO:
            tipo, nivel, titulo = "pedido del equipo", "usuario", "Lo pidió el equipo"
        elif fuente:
            tipo, nivel, titulo = fuente.tipo, fuente.nivel, fuente.titulo
        else:
            tipo, nivel, titulo = None, None, None
        salida[caso.id] = {"verificado": motivo is None, "motivo": motivo, "tipo": tipo, "nivel": nivel, "titulo": titulo}
    return salida
