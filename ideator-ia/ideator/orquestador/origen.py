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
from ideator.orquestador.respaldo import _palabras_con_contenido, esta_respaldado, normalizar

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


# ---------------------------------------------------------------------------
# T139: las partes de una regla
# ---------------------------------------------------------------------------
# Corrida de la biblioteca con Haiku (24-11): «Un préstamo se puede renovar por 7 días, una sola vez, y solo si nadie
# reservó el libro» tenía UNA prueba (la de los 7 días). Nada probaba «una sola vez» ni «solo si nadie reservó», y
# una implementación que renovara siempre pasaba todas las pruebas. Lo mismo con «…se aparta 3 días; si no lo
# retira en ese plazo, pasa al siguiente de la fila»: la segunda mitad no tenía prueba. La cobertura solo pedía
# «una prueba por regla». Ahora una regla se separa en sus partes (cada oración y cada condición que agrega
# «; », «solo si», «salvo», «excepto», «siempre que», «hasta que», «si no») y cada parte necesita su prueba, igual
# que cada criterio de aceptación de un requisito. Son conectores del idioma, no de un rubro.
_FIN_DE_ORACION = re.compile(r"(?<=[.!?])\s+(?=[¿¡A-ZÁÉÍÓÚÑ])")
_CORTE_DE_PARTE = re.compile(
    r";\s*|,?\s+(?:y\s+)?(?=s[oó]lo\s+si\b)|,\s+(?=(?:salvo|excepto|siempre\s+que|hasta\s+que|si\s+no)\b)",
    re.IGNORECASE,
)


# T177 (ensayo 5 Salud Familiar, 5-dic): RN-08 «Cada cuidador (administrador o colaborador) tiene su propia cuenta con
# correo y contraseña» no tiene límite ni condición, pero se exigía «una de borde o de error». La prueba de error que
# se pidió por chat se descartaba porque su resultado (409 por correo repetido) no está en el texto de RN-08: punto
# muerto, y la Revisión no podía generar. Solo una regla con un número o una condición tiene un borde que probar.
_CONDICION = re.compile(
    r"\d|\b(?:si|cuando|mientras|solo|solamente|unicamente|excepto|salvo|antes|despues|hasta|desde|maximo|minimo|"
    r"mas de|menos de|no puede|no pueden|no se|nunca|ningun\w*|vence|expira|caduca|limite|al menos|como mucho|"
    r"siempre que|a menos|sin|orden|primer\w*|ultim\w*|prioridad\w*)\b",
)


def regla_con_condicion(descripcion: str) -> bool:
    return bool(_CONDICION.search(normalizar(descripcion or "")))


def partes_de_regla(texto: str) -> list[str]:
    """Las partes verificables de una regla, en orden. Una regla simple devuelve una sola parte (ella misma)."""
    partes: list[str] = []
    for oracion in _FIN_DE_ORACION.split((texto or "").strip()):
        for trozo in _CORTE_DE_PARTE.split(oracion):
            trozo = re.sub(r"^(?:y|e|pero)\s+", "", (trozo or "").strip(" ,;.:"), flags=re.IGNORECASE)
            if not trozo:
                continue
            # Un trozo de una palabra («una sola vez») no se prueba solo: va con el anterior.
            if partes and len(_palabras_con_contenido(normalizar(trozo))) < 2:
                partes[-1] = f"{partes[-1]}, {trozo}"
            else:
                partes.append(trozo)
    return partes or ([texto.strip()] if (texto or "").strip() else [])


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
        # T139: la IA ve cada parte de la regla por separado, para citar la que verifica cada prueba.
        partes = partes_de_regla(rn.descripcion)
        citables = partes if len(partes) > 1 else [rn.descripcion]
        salida[rn.id.upper()] = Fuente(rn.id, "regla", "usuario", rn.descripcion, [rn.descripcion, *partes], citables)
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
    if isinstance(valor, dict) and _parece_caso(valor):
        valor = [valor]  # T151: una sola prueba enviada como objeto, no como lista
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


def _parece_caso(valor: dict) -> bool:
    return bool(_ID_PRUEBA.fullmatch(str(valor.get("id", "")).strip().upper()))


_ID_PRUEBA = re.compile(r"PR-\d+")
# T151: si la IA manda al menos esta parte de las pruebas que había, su lista se toma como la lista completa.
PARTE_LISTA_COMPLETA = 0.5


def combinar_casos(
    actuales: list, nuevos, reemplazar: bool, texto_usuario: str | None = None, protegidas: set[str] | None = None,
) -> list:
    """Une las pruebas que envió la IA con las que ya había, por ID.

    Una prueba con un ID existente reemplaza a la anterior; una con ID nuevo se agrega al final. Las que la IA
    no envió se mantienen. Si el usuario pidió quitar pruebas (`reemplazar`), se quitan solo las que él nombró
    por su ID; o todas las que faltan si la IA mandó la lista completa (al menos la mitad de las que había).

    T151 (Salud Familiar, 4-dic): en la Revisión, la IA mandó la prueba PR-33 corregida como un objeto suelto
    (no como lista) y esa prueba reemplazó a las 169: se borraron 168 pruebas sin que nadie lo pidiera.
    """
    if isinstance(nuevos, dict) and _parece_caso(nuevos):
        nuevos = [nuevos]
    if not isinstance(nuevos, list):
        return actuales

    def clave(caso) -> str:
        return str(caso.get("id", "")).strip().upper() if isinstance(caso, dict) else ""

    por_id = {clave(c): c for c in nuevos if clave(c)}
    quitar: set[str] = set()
    if reemplazar:
        enviados = {clave(c) for c in actuales} & set(por_id)
        if actuales and len(enviados) >= PARTE_LISTA_COMPLETA * len(actuales):
            quitar = {clave(c) for c in actuales} - set(por_id)
        else:
            nombrados = {m.upper() for m in re.findall(r"PR-\d+", texto_usuario or "", re.IGNORECASE)}
            quitar = (nombrados - set(por_id)) if nombrados else set()
    quitar -= protegidas or set()
    salida, usados = [], set()
    for caso in actuales:
        k = clave(caso)
        usados.add(k)
        if k in quitar:
            continue
        salida.append(por_id.get(k, caso))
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
    # (criterio, pruebas que lo cubren). En un requisito, sus criterios de aceptación; en una regla con varias
    # partes (T139), cada parte.
    criterios: list[tuple[str, list[str]]] = field(default_factory=list)
    faltas: list[str] = field(default_factory=list)  # T139: lo que falta, en frases para «Para aprobar»
    resumen: str = ""  # T139: lo que falta en pocas palabras, para la tabla de cobertura ("" = cubierto)


def _cubre(cita: str, texto: str) -> bool:
    """True si la cita de una prueba corresponde a ese texto (criterio, regla...)."""
    return esta_respaldado(cita, [normalizar(texto)]) or esta_respaldado(texto, [normalizar(cita)])


def _posiciones_respecto_del_limite(casos: list[CasoPrueba], limites: list[str]) -> set[int]:
    """En qué lado del límite (-1 debajo, 0 justo, 1 encima) cae el valor de las cuentas de las pruebas de borde."""
    posiciones: set[int] = set()
    numeros = {float(n) for n in limites if re.fullmatch(r"\d+(?:\.\d+)?", n)}
    for caso in casos:
        if caso.clase != "borde":
            continue
        for c in coherencia._COMPARACION.finditer(coherencia.juntar_miles(caso.calculo or "")):
            izq, _u1, _signo, der, _u2 = c.groups()
            a, b = coherencia._numero(izq), coherencia._numero(der)
            if b in numeros:
                posiciones.add((a > b) - (a < b))
            elif a in numeros:
                posiciones.add((b > a) - (b < a))
    return posiciones


def _raices(texto: str) -> set[str]:
    return {p[:5] for p in _palabras_con_contenido(normalizar(texto or ""))}


def _trata_de(caso: CasoPrueba, criterio: str) -> bool:
    """T161: la prueba habla de lo mismo que el criterio (la mitad de sus palabras, por raíz)."""
    raices = _raices(criterio)
    texto = _raices(" ".join(x or "" for x in (caso.nombre, caso.dado, caso.cuando, caso.entonces, caso.cita)))
    return len(raices) >= 2 and len(raices & texto) / len(raices) >= 0.5


def _partes_cubiertas(partes: list[str], casos: list[CasoPrueba]) -> list[tuple[str, list[str]]]:
    """Qué pruebas cubren cada parte de una regla (T139).

    Una cita que está dentro de una parte la cubre. Una cita que copia la regla entera (o varias partes) cuenta
    solo para la primera parte que contiene: si contara para todas, una sola prueba con la regla completa
    «cubriría» la regla sin probar sus condiciones, que es justo lo que se quiere evitar.
    """
    cubren: dict[int, list[str]] = {i: [] for i in range(len(partes))}
    for caso in casos:
        dentro = [i for i, parte in enumerate(partes) if esta_respaldado(caso.cita, [normalizar(parte)])]
        if not dentro:
            contiene = [i for i, parte in enumerate(partes) if esta_respaldado(parte, [normalizar(caso.cita)])]
            dentro = contiene[:1]
        for i in dentro:
            cubren[i].append(caso.id)
    return [(parte, cubren[i]) for i, parte in enumerate(partes)]


def _veredictos_de(caso: CasoPrueba) -> set[str]:
    """«acepta» y/o «rechaza» según la cuenta del borde o, si no la trae, según el «Entonces».

    T154 (Salud Familiar, 4-dic): una prueba puede verificar los dos lados del límite («0 < 1 → rechaza; 1 ≥ 1 →
    acepta; 168 ≤ 168 → acepta; 169 > 168 → rechaza»). Antes solo contaba el último «→», y se pedía «una que se
    acepte justo en el límite» aunque la prueba ya la traía. Ahora cuenta cada «… → resultado» de la cuenta.
    """
    salida: set[str] = set()
    for tramo in re.split(r"[;.]\s+|\n", caso.calculo or ""):
        v = coherencia._veredicto_del_calculo(tramo)
        if v:
            salida.add(v)
    if not salida and (v := coherencia.veredicto(caso.entonces)):
        salida.add(v)
    return salida


def lado_que_falta(texto: str, casos: list[CasoPrueba]) -> str | None:
    """T139: con un límite numérico, el lado del límite que ninguna prueba de borde verifica.

    Caso real: «máximo 2 reservas activas» tenía solo la prueba de la tercera reserva rechazada; una implementación
    con «menos de 2» (que rechaza también la segunda) la pasaba. Probar los dos lados (justo en el límite y pasándolo
    por poco) es lo que fija dónde está el límite. Solo se exige cuando una prueba de borde ya dice qué pasa
    («se acepta» o «se rechaza»): en un límite que no acepta ni rechaza nada («un préstamo dura 14 días») el
    programa no puede saber cuál es «el otro lado», y no pide lo que no sabe comprobar.
    """
    if not coherencia.umbrales(texto):
        return None
    vistos = {v for c in casos if c.clase == "borde" for v in _veredictos_de(c)}
    if len(vistos) != 1:
        return None
    if len(_posiciones_respecto_del_limite(casos, coherencia.umbrales(texto))) >= 2:
        # T161: «5 ≤ 5 → aviso» y «6 > 5 → sin aviso» prueban los dos lados aunque «aviso» no diga acepta/rechaza.
        return None
    return "rechaza" if vistos == {"acepta"} else "acepta"


_OTRO_LADO = {
    "acepta": "ya hay una prueba de lo que se rechaza al pasar el límite; falta la del otro lado: una que se acepte justo en el límite",
    "rechaza": "ya hay una prueba de lo que se acepta en el límite; falta la del otro lado: una que se rechace al pasarlo por poco",
}


def cobertura(proyecto: Proyecto) -> list[CoberturaElemento]:
    """Requisitos, reglas y casos borde de Producto con las pruebas que los verifican y lo que les falta."""
    producto = proyecto.artefacto(Etapa.PRODUCTO)
    pruebas = ArtefactoPruebas.model_validate(proyecto.etapas[Etapa.PRUEBAS].artefacto)
    catalogo = fuentes(proyecto)
    validas = [c for c in pruebas.casos if motivo_rechazo(c, catalogo) is None]

    def de(ident: str) -> list[CasoPrueba]:
        return [c for c in validas if c.origen.strip().upper() == ident.upper()]

    # T161 (Salud Familiar, 4-dic, tarde): 120 de 262 pruebas tenían como origen un endpoint (EP-02 «Inicio de sesión
    # correcto», EP-03 «Cerrar sesión invalida el token») y no contaban para el requisito que ese endpoint cubre: salían
    # 14 criterios «sin prueba» que sí estaban probados. Una prueba de un endpoint cuenta para los requisitos de ese
    # endpoint, y cubre un criterio si habla de lo mismo.
    try:
        api = proyecto.artefacto(Etapa.API)
        requisitos_de = {ep.id.upper(): {r.upper() for r in ep.requisitos} for ep in api.endpoints}
    except Exception:  # noqa: BLE001 - sin API todavía
        requisitos_de = {}

    def de_sus_endpoints(ident: str) -> list[CasoPrueba]:
        return [c for c in validas if ident.upper() in requisitos_de.get(c.origen.strip().upper(), set())]

    salida: list[CoberturaElemento] = []
    for rf in producto.requisitos_funcionales:
        directos = de(rf.id)
        indirectos = de_sus_endpoints(rf.id)
        casos = directos + [c for c in indirectos if c not in directos]
        elemento = CoberturaElemento(rf.id, "requisito", rf.descripcion, [c.id for c in casos], any(c.clase in CLASES_DE_BORDE for c in casos))
        lados: list[str] = []
        for criterio in rf.criterios_aceptacion:
            cubren = [c for c in directos if _cubre(c.cita, criterio)] + [
                c for c in indirectos if c not in directos and (_cubre(c.cita, criterio) or _trata_de(c, criterio))]
            # Una prueba de borde cuya cuenta usa un número del criterio también es de ese límite (PR-40: 10 MB).
            numeros = set(re.findall(r"\d+", criterio))
            cubren += [c for c in casos if c not in cubren and c.clase == "borde" and numeros
                       and numeros & set(re.findall(r"\d+", coherencia.juntar_miles(c.calculo or "")))]
            elemento.criterios.append((criterio, [c.id for c in cubren]))
            if cubren and (lado := lado_que_falta(criterio, cubren)):
                lados.append(f"{rf.id}, criterio «{criterio}»: {_OTRO_LADO[lado]}.")
        if not casos:
            elemento.faltas.append(f"{rf.id} no tiene pruebas.")
        else:
            if not elemento.con_borde:
                elemento.faltas.append(f"{rf.id} solo tiene pruebas del caso normal: falta un caso borde o de error.")
            elemento.faltas.extend(f"{rf.id}: el criterio «{criterio}» no tiene prueba." for criterio, ids in elemento.criterios if not ids)
            elemento.faltas.extend(lados)
        salida.append(_con_resumen(elemento, "criterio(s)"))
    for rn in producto.reglas_negocio:
        casos = de(rn.id)
        elemento = CoberturaElemento(rn.id, "regla", rn.descripcion, [c.id for c in casos], any(c.clase in CLASES_DE_BORDE for c in casos))
        partes = partes_de_regla(rn.descripcion)
        if len(partes) > 1:
            elemento.criterios = _partes_cubiertas(partes, casos)
        if not casos:
            elemento.faltas.append(f"{rn.id} ({rn.descripcion}) no tiene pruebas.")
        else:
            elemento.faltas.extend(
                f"{rn.id}: la parte «{parte}» no tiene prueba." for parte, ids in elemento.criterios if not ids
            )
            if not elemento.con_borde and regla_con_condicion(rn.descripcion):
                elemento.faltas.append(
                    f"{rn.id} solo tiene pruebas del caso en que la regla se cumple: falta una de borde o de error "
                    "(justo en el límite, o cuando la condición no se cumple)."
                )
            if lado := lado_que_falta(rn.descripcion, casos):
                elemento.faltas.append(f"{rn.id}: {_OTRO_LADO[lado]}.")
        salida.append(_con_resumen(elemento, "parte(s) de la regla"))
    for indice, caso_borde in enumerate(producto.casos_borde):
        ident = id_caso_borde(indice)
        casos = de(ident)
        elemento = CoberturaElemento(ident, "caso borde", caso_borde.situacion, [c.id for c in casos], bool(casos))
        if not casos:
            elemento.faltas.append(f"{ident} ({caso_borde.situacion}) no tiene pruebas.")
        salida.append(_con_resumen(elemento, ""))
    return salida


def _con_resumen(elemento: CoberturaElemento, nombre_criterios: str) -> CoberturaElemento:
    sin_prueba = sum(1 for _, ids in elemento.criterios if not ids)
    if not elemento.pruebas:
        elemento.resumen = "Sin pruebas"
    elif sin_prueba:
        elemento.resumen = f"{sin_prueba} {nombre_criterios} sin prueba"
    elif not elemento.con_borde:
        elemento.resumen = "Falta caso borde o de error"
    elif elemento.faltas:
        elemento.resumen = "Falta el otro lado del límite"
    return elemento


def faltas_de_cobertura(proyecto: Proyecto) -> list[str]:
    """Pendientes de la etapa Pruebas por cobertura: lo aprobado que todavía no se prueba."""
    return [falta for elemento in cobertura(proyecto) for falta in elemento.faltas]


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
    por_id = {c.id.upper(): c for c in pruebas.casos}
    for caso in pruebas.casos:
        problemas.extend(coherencia.problemas_calculo(caso, otras=por_id))
        problemas.extend(coherencia.problemas_clase(caso))
    problemas.extend(coherencia.problemas_datos_prueba(proyecto.artefacto(Etapa.DATOS), pruebas.datos_prueba))
    problemas.extend(coherencia.problemas_codigos_de_error(proyecto.artefacto(Etapa.API), pruebas.casos))
    # T142: un registro de ejemplo que, a la hora simulada, ya venció.
    from ideator.orquestador.vacios import registros_vencidos

    problemas.extend(registros_vencidos(proyecto.artefacto(Etapa.DATOS), pruebas.casos, pruebas.datos_prueba))

    # Sobreajuste: dos pruebas del mismo origen con los mismos datos prueban lo mismo dos veces.
    por_datos: dict[tuple[str, str], list[str]] = {}
    for caso in pruebas.casos:
        clave = (caso.origen.strip().upper(), normalizar(f"{caso.dado} {caso.cuando}"))
        por_datos.setdefault(clave, []).append(caso.id)
    for (origen, _), ids in por_datos.items():
        if len(ids) > 1:
            problemas.append(("advertencia", f"{' y '.join(ids)} prueban {origen} con los mismos datos: cambia los datos de una."))

    problemas.extend(problemas_unitarias(proyecto, pruebas.casos))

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


# T139: una prueba «unitaria» que hace «POST /api/v1/reservas» y espera «409» no es unitaria: es funcional con otro
# nombre. En la corrida de la biblioteca, de 73 pruebas solo 4 eran unitarias de verdad (fechas), y las reglas con
# condiciones («máximo 2», «una sola vez») se probaban solo a través de la API. La IA implementadora necesita las
# dos cosas: la regla aislada (rápida, sin base de datos, con varios valores) y el caso de uso completo.
_LLAMADA_HTTP = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+/", re.IGNORECASE)


def problemas_unitarias(proyecto: Proyecto, casos: list[CasoPrueba]) -> list[tuple[str, str]]:
    """Advertencias: unitarias que pasan por la API y reglas con número sin ninguna prueba unitaria."""
    salida: list[tuple[str, str]] = []
    for caso in casos:
        if caso.tipo != "unitaria":
            continue
        llamada = _LLAMADA_HTTP.search(f"{caso.dado} {caso.cuando}")
        if llamada:
            salida.append((
                "advertencia",
                f"{caso.id} es unitaria pero llama a la API ({llamada.group(0).strip()}…): una unitaria prueba la regla "
                "o el cálculo aislado (entradas y resultado, sin rutas ni códigos HTTP). Descríbela así o márcala funcional.",
            ))
    for rn in proyecto.artefacto(Etapa.PRODUCTO).reglas_negocio:
        limites = coherencia.umbrales(rn.descripcion)
        if not limites:
            continue
        propias = [c for c in casos if (c.origen or "").strip().upper() == rn.id.upper()]
        if propias and not any(c.tipo == "unitaria" for c in propias):
            salida.append((
                "advertencia",
                f"{rn.id} fija un número ({', '.join(limites)}) y ninguna prueba unitaria lo verifica aislado: agrega una "
                "que pruebe la regla sola con valores en el límite y al pasarlo.",
            ))
    return salida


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
