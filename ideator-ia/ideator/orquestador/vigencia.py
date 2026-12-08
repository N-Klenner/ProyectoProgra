"""Revisión de cierre: lo que no puede llegar a los .md porque deja dos respuestas para lo mismo (T181).

Evaluación del caso Salud Familiar (7-dic, compañeros de Nico). Los documentos salieron con:
- «queda pendiente de confirmar» quién opera las solicitudes internas, «a confirmar por escrito», «Expo SDK 52 a
  verificar» y «reabrir Datos», aunque la auditoría final dijo «nada pendiente»;
- el aviso de reposición «cuando quedan menos de 5 días» en un lugar y «5 días o menos» en otro (y una prueba que
  esperaba «sin aviso» justo a los 5 días);
- «un perfil al que no pertenece responde 403» en un supuesto, con los endpoints en 404;
- `comuna` en el cuerpo de crear perfil, sin la columna en la tabla.

Una IA implementadora que recibe eso tiene que elegir sola qué versión obedecer. Aquí se buscan esos casos con
reglas de forma, sin depender del rubro. Cada hallazgo es un pendiente de la etapa donde hay que corregirlo
(`compuertas.pendientes`): la IA lo ve en su contexto y lo corrige, y mientras exista no se pueden generar los
documentos. El owner puede darlo por cumplido a mano si es un falso positivo (no está en `no_se_aceptan_a_mano`).
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

from ideator.esquemas.comunes import ORDEN_ETAPAS, Etapa
from ideator.esquemas.proyecto import Proyecto

PREFIJO = "Inconsistencia: "


@dataclass(frozen=True)
class Hallazgo:
    etapa: Etapa
    texto: str


@dataclass(frozen=True)
class Fragmento:
    etapa: Etapa
    donde: str  # «RN-05», «EP-12», «S-040», «PR-120», «convenciones»…
    texto: str


def _plano(texto: str) -> str:
    """Minúsculas y sin tildes, pero con la puntuación y los símbolos (<, ≤, comas decimales)."""
    sin = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in sin if not unicodedata.combining(c)).lower()


# ---------------------------------------------------------------------------
# Qué textos van a los documentos y dónde está cada uno
# ---------------------------------------------------------------------------

_CLAVES_ID = ("id", "nombre", "termino", "tema")


def _recorrer(valor, donde: str, salida: list[tuple[str, str]]) -> None:
    if isinstance(valor, str):
        if valor.strip():
            salida.append((donde, valor))
    elif isinstance(valor, dict):
        propio = next((str(valor[k]) for k in _CLAVES_ID if isinstance(valor.get(k), str) and valor.get(k)), None)
        for clave, sub in valor.items():
            if clave in _CLAVES_ID:
                continue
            _recorrer(sub, propio or donde or clave, salida)
    elif isinstance(valor, list):
        for sub in valor:
            _recorrer(sub, donde, salida)


def fragmentos(proyecto: Proyecto) -> list[Fragmento]:
    """Los textos de todas las etapas y de los supuestos vigentes, con su etapa y su ubicación legible."""
    salida: list[Fragmento] = []
    for etapa in ORDEN_ETAPAS:
        artefacto = proyecto.etapas[etapa].artefacto or {}
        for campo, valor in artefacto.items():
            pares: list[tuple[str, str]] = []
            if etapa == Etapa.PRODUCTO and campo in ("casos_borde", "definiciones") and isinstance(valor, list):
                prefijo = "CB" if campo == "casos_borde" else "DEF"
                for i, elemento in enumerate(valor):
                    _recorrer(elemento, f"{prefijo}-{i + 1:02d}", pares)
            else:
                _recorrer(valor, campo, pares)
            salida.extend(Fragmento(etapa, donde, texto) for donde, texto in pares)
    for s in proyecto.supuestos_vigentes():
        salida.append(Fragmento(s.etapa, s.id, s.texto))
    return salida


def _etapa_que_corrige(etapas: set[Etapa]) -> Etapa:
    """El hallazgo se corrige en la última etapa involucrada: las anteriores son la fuente. Lo que solo está en la
    Revisión se muestra en Arquitectura (la Revisión no tiene pendientes propios)."""
    tecnicas = [e for e in ORDEN_ETAPAS[:-1] if e in etapas]
    return tecnicas[-1] if tecnicas else Etapa.ARQUITECTURA


def _lugares(frags: list[Fragmento], maximo: int = 4) -> str:
    vistos: list[str] = []
    for f in frags:
        if f.donde not in vistos:
            vistos.append(f.donde)
    extra = f" y {len(vistos) - maximo} más" if len(vistos) > maximo else ""
    return ", ".join(vistos[:maximo]) + extra


# ---------------------------------------------------------------------------
# 1. Decisiones que quedaron abiertas
# ---------------------------------------------------------------------------

_ABIERTO = re.compile(
    r"\b(?:queda|quedan|quedo|sigue|siguen|esta|estan) (?:aun |todavia )?(?:pendientes? de|por|a) "
    r"(?:confirmar|definir|decidir|resolver|verificar|validar)\b"
    r"|\b(?:pendientes?|a|por) (?:de )?(?:confirmar|verificar|definir) (?:por escrito|con el (?:equipo|cliente|proveedor))\b"
    r"|\((?:a|por) (?:confirmar|verificar|definir)\)"
    r"|\bpendientes? de (?:la etapa|la etapa de \w+|datos|confirmacion del (?:equipo|cliente))\b"
    r"|\bpor (?:definir|decidir)\b"
    r"|\b(?:a|por) verificar\s*(?:[.;:)]|$)"
    r"|\bhay que (?:revisar|confirmar|definir)(?:lo|la)? antes de implementar\b"
    r"|\breabrir (?:la etapa (?:de )?)?(?:producto|datos|api|frontend|pruebas|arquitectura)\b"
    r"|\bsin definir todavia\b"
)
_ABIERTO_MAYUSCULAS = re.compile(r"\b(?:TBD|TODO|POR DEFINIR)\b")


def decisiones_abiertas(frags: list[Fragmento]) -> list[Hallazgo]:
    salida: list[Hallazgo] = []
    for f in frags:
        m = _ABIERTO.search(_plano(f.texto))
        texto_m = m.group(0) if m else (m2.group(0) if (m2 := _ABIERTO_MAYUSCULAS.search(f.texto)) else None)
        if not texto_m:
            continue
        salida.append(Hallazgo(
            f.etapa if f.etapa != Etapa.REVISION else Etapa.ARQUITECTURA,
            f"{PREFIJO}{f.donde} deja una decisión abierta («{texto_m}»). Decide y deja escrita solo la decisión"
            + (", o retira el supuesto." if f.donde.startswith("S-") else "."),
        ))
    return salida


# ---------------------------------------------------------------------------
# 2. Un mismo umbral escrito con dos sentidos («menos de 5 días» y «5 días o menos»)
# ---------------------------------------------------------------------------

_UNIDADES = {
    "dia": "días", "dias": "días", "hora": "horas", "horas": "horas", "h": "horas", "minuto": "minutos",
    "minutos": "minutos", "min": "minutos", "segundo": "segundos", "segundos": "segundos", "s": "segundos",
    "semana": "semanas", "semanas": "semanas", "mes": "meses", "meses": "meses", "ano": "años", "anos": "años",
    "km": "km", "kilometros": "km", "metro": "metros", "metros": "metros", "m": "metros", "mb": "MB", "kb": "KB",
    "gb": "GB", "caracter": "caracteres", "caracteres": "caracteres", "%": "%", "porciento": "%",
    "intento": "intentos", "intentos": "intentos", "pagina": "páginas", "paginas": "páginas", "vez": "veces",
    "veces": "veces", "persona": "personas", "personas": "personas", "unidad": "unidades", "unidades": "unidades",
}
_U = r"(?P<u>dias?|horas?|h|minutos?|min|segundos?|s|semanas?|mes(?:es)?|anos?|km|kilometros|metros?|m|mb|kb|gb|caracter(?:es)?|%|intentos?|paginas?|vez|veces|personas?|unidad(?:es)?)(?!\w)"
_N = r"(?<![\d.,])(?P<n>\d+(?:[.,]\d+)?)"
# (patrón, sentido, estricto): «max» es un tope (menos de, hasta…), «min» un piso (más de, al menos…).
_FORMAS = [
    (re.compile(rf"\b(?:menos de|menor (?:a|que)|inferior a|por debajo de)\s+(?:los |las )?{_N}\s*{_U}"), "max", True),
    (re.compile(rf"(?<![<>=≤≥])<(?!=)\s*{_N}\s*{_U}"), "max", True),
    (re.compile(rf"\b{_N}\s*{_U}\s+o menos\b"), "max", False),
    (re.compile(rf"\b(?:hasta|como maximo|maximo|a lo mas|como mucho)\s+(?:de )?(?:los |las )?{_N}\s*{_U}"), "max", False),
    (re.compile(rf"(?:<=|≤)\s*{_N}\s*{_U}"), "max", False),
    (re.compile(rf"\b(?:mas de|mayor (?:a|que)|superior a|por encima de)\s+(?:los |las )?{_N}\s*{_U}"), "min", True),
    (re.compile(rf"(?<![-=<>])>(?!=)\s*{_N}\s*{_U}"), "min", True),
    (re.compile(rf"\b{_N}\s*{_U}\s+o mas\b"), "min", False),
    (re.compile(rf"\b(?:al menos|como minimo|minimo|por lo menos)\s+(?:de )?(?:los |las )?{_N}\s*{_U}"), "min", False),
    (re.compile(rf"(?:>=|≥)\s*{_N}\s*{_U}"), "min", False),
]


@dataclass(frozen=True)
class Umbral:
    numero: str
    unidad: str
    sentido: str
    estricto: bool
    frase: str
    tema: frozenset = frozenset()  # raíces de la cláusula donde está, para no cruzar temas distintos


_NO_TEMA = {
    "menos", "hasta", "maximo", "minimo", "como", "mas", "mayor", "menor", "mucho", "lo", "al", "por", "debajo",
    "encima", "inferior", "superior", "cuando", "debe", "deben", "puede", "pueden", "solo", "sea", "son", "esta",
}


def _tema(clausula: str) -> frozenset:
    palabras = re.findall(r"[a-z]{4,}", clausula)
    return frozenset(p[:4] for p in palabras if p not in _NO_TEMA and p not in _UNIDADES)


def umbrales(texto: str) -> list[Umbral]:
    # «1.000 caracteres» es mil, no uno: se juntan los miles antes de leer los números.
    plano = re.sub(r"(?<![\d.,])(\d{1,3})((?:\.\d{3})+)(?![\d,])", lambda m: m.group(1) + m.group(2).replace(".", ""), _plano(texto))
    salida: list[Umbral] = []
    ocupado: list[tuple[int, int]] = []
    for patron, sentido, estricto in _FORMAS:
        for m in patron.finditer(plano):
            if any(a < m.end() and m.start() < b for a, b in ocupado):
                continue
            if m.group(0)[0] in "<>≤≥" and re.search(r"\d", plano[max(0, m.start() - 14) : m.start()]):
                continue  # «23 h 59 min < 24 h»: es la cuenta de una prueba, no la regla
            if re.match(r"\s*(?:antes|de anticipacion|de antelacion)\b", plano[m.end() :]):
                continue  # «hasta 24 horas antes» es un plazo hacia atrás, no un tope
            ocupado.append((m.start(), m.end()))
            unidad = _UNIDADES.get(m.group("u"), m.group("u"))
            numero = m.group("n").replace(",", ".")
            numero = numero.rstrip("0").rstrip(".") if "." in numero else numero
            inicio = max(plano.rfind(c, 0, m.start()) for c in ".;\n")
            fin = min((x for x in (plano.find(c, m.end()) for c in ".;\n") if x >= 0), default=len(plano))
            tema = _tema(plano[inicio + 1 : m.start()] + " " + plano[m.end() : fin])
            salida.append(Umbral(numero, unidad, sentido, estricto, m.group(0).strip(), tema))
    return salida


def umbrales_distintos(frags: list[Fragmento]) -> list[Hallazgo]:
    grupos: dict[tuple[str, str, str], dict[bool, list[tuple[Fragmento, Umbral]]]] = defaultdict(lambda: defaultdict(list))
    for f in frags:
        for u in umbrales(f.texto):
            grupos[(u.numero, u.unidad, u.sentido)][u.estricto].append((f, u))
    salida: list[Hallazgo] = []
    for (numero, unidad, sentido), por_tipo in grupos.items():
        if not por_tipo.get(True) or not por_tipo.get(False):
            continue
        # Solo cuando hablan de lo mismo (comparten alguna palabra): «hasta 48 horas» para la invitación y «menos de
        # 48 horas» para otra cosa no se contradicen.
        pares = [(e, i) for e in por_tipo[True] for i in por_tipo[False] if len(e[1].tema & i[1].tema) >= 2]
        if not pares:
            continue
        estrictos = list(dict.fromkeys(e for e, _ in pares))
        inclusivos = list(dict.fromkeys(i for _, i in pares))
        estrictos = [(f, u.frase) for f, u in estrictos]
        inclusivos = [(f, u.frase) for f, u in inclusivos]
        todos = [f for f, _ in estrictos + inclusivos]
        etapa = _etapa_que_corrige({f.etapa for f in todos})
        salida.append(Hallazgo(
            etapa,
            f"{PREFIJO}el límite de {numero} {unidad} aparece con dos sentidos: «{estrictos[0][1]}» "
            f"({_lugares([f for f, _ in estrictos])}) y «{inclusivos[0][1]}» ({_lugares([f for f, _ in inclusivos])}). "
            f"Con exactamente {numero} {unidad}, uno lo cuenta y el otro no. Deja un solo sentido en todos esos lugares "
            "(reglas, endpoints, pantallas, pruebas y supuestos).",
        ))
    return salida


# ---------------------------------------------------------------------------
# 3. Códigos HTTP que se contradicen
# ---------------------------------------------------------------------------

_AJENO = re.compile(
    r"\b(?:ajen[oa]s?|no (?:le )?pertenece|no es (?:miembro|parte)|no tiene (?:ningun )?(?:acceso|permiso|vinculo) "
    r"(?:a|al|sobre|con)|sin (?:acceso|vinculo|permiso) (?:a|al|sobre|con)|de otr[oa] (?:familia|usuari[oa]|perfil|paciente|"
    r"titular|cuenta|persona))\b"
)
_ROL = re.compile(r"\b(?:su rol|rol (?:no|insuficiente|sin)|sin el rol|no tiene el rol|rol que no)\b")
_CODIGOS_ACCESO = re.compile(r"(?<![\d.])(40[34])(?![\d])")


def _clausulas(texto: str) -> list[str]:
    return [c for c in re.split(r"[.;\n]|\s—\s|\(|\)", texto) if c.strip()]


def codigos_contradictorios(proyecto: Proyecto, frags: list[Fragmento]) -> list[Hallazgo]:
    api = proyecto.artefacto(Etapa.API)
    salida: list[Hallazgo] = []

    # a) El mismo código de error con dos estados HTTP distintos.
    por_codigo: dict[str, dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))
    for ep in api.endpoints:
        for r in ep.respuestas:
            codigo = (r.codigo_error or "").strip()
            if codigo and r.codigo >= 400:
                por_codigo[codigo][r.codigo].append(ep.id)
    for codigo, estados in por_codigo.items():
        if len(estados) > 1:
            detalle = "; ".join(f"{e} en {', '.join(ids[:4])}{'…' if len(ids) > 4 else ''}" for e, ids in sorted(estados.items()))
            salida.append(Hallazgo(
                Etapa.API,
                f"{PREFIJO}el código de error {codigo} sale con estados HTTP distintos ({detalle}). Usa uno solo.",
            ))

    # b) Un recurso ajeno: la API responde con un código y otro texto dice otro.
    usados: dict[str, list[str]] = defaultdict(list)
    for ep in api.endpoints:
        for r in ep.respuestas:
            cuando = _plano(r.cuando or "")
            if r.codigo in (403, 404) and _AJENO.search(cuando) and not _ROL.search(cuando):
                usados[str(r.codigo)].append(ep.id)
    if len(usados) != 1:
        return salida  # sin política única en la API (o con las dos) no hay contra qué comparar
    vigente = next(iter(usados))
    contrarios: list[Fragmento] = []
    for f in frags:
        if f.etapa == Etapa.API and f.donde.startswith("EP-"):
            continue  # los endpoints son la política
        if f.etapa == Etapa.PRUEBAS and f.donde.startswith("PR-"):
            continue  # las pruebas se revisan abajo, con su escenario completo
        for clausula in _clausulas(_plano(f.texto)):
            codigos = set(_CODIGOS_ACCESO.findall(clausula))
            if len(codigos) == 1 and vigente not in codigos and _AJENO.search(clausula) and not _ROL.search(clausula):
                contrarios.append(f)
                break
    for caso in proyecto.artefacto(Etapa.PRUEBAS).casos:
        escenario = _plano(f"{caso.dado} {caso.cuando}")
        codigos = set(_CODIGOS_ACCESO.findall(_plano(caso.entonces)))
        if len(codigos) == 1 and vigente not in codigos and _AJENO.search(escenario) and not _ROL.search(escenario):
            contrarios.append(Fragmento(Etapa.PRUEBAS, caso.id, caso.entonces))
    if contrarios:
        otro = "403" if vigente == "404" else "404"
        salida.append(Hallazgo(
            _etapa_que_corrige({f.etapa for f in contrarios}),
            f"{PREFIJO}para un recurso ajeno la API responde {vigente} ({_lugares([Fragmento(Etapa.API, i, '') for i in usados[vigente]])}), "
            f"pero {_lugares(contrarios)} dice{'n' if len({f.donde for f in contrarios}) > 1 else ''} {otro}. "
            f"Deja {vigente} en todos (o retira el supuesto que dice otra cosa).",
        ))
    return salida


# ---------------------------------------------------------------------------
# 4. Datos que la API recibe y la base no guarda
# ---------------------------------------------------------------------------

# Claves que son de la operación y no se guardan tal cual (contraseñas, tokens, paginación, confirmaciones).
_SOLO_API = {
    "version", "password", "contrasena", "clave", "password_actual", "password_nueva", "contrasena_actual",
    "contrasena_nueva", "token", "codigo", "confirmar", "confirmacion", "motivo", "archivo", "archivos", "file",
    "pagina", "por_pagina", "limite", "offset", "orden", "filtro", "q", "busqueda", "accion", "operacion",
    "idempotency_key", "clave_idempotencia", "recordar", "acepta", "acepto", "consentimiento", "captcha",
    "refresh_token", "access_token", "id_token", "state", "nonce", "redirect_uri", "email", "correo",
}


def _segmentos(nombre: str) -> set[str]:
    return {p for p in nombre.lower().split("_") if p}


def _guardado(clave: str, atributos: set[str]) -> bool:
    clave = clave.lower()
    if clave in atributos or clave in _SOLO_API or clave.endswith("_id") or clave == "id":
        return True
    # «password» y «password_hash», «fecha» y «fecha_nacimiento», «roles» y «rol».
    singular = clave[:-2] if clave.endswith("es") else clave[:-1] if clave.endswith("s") else clave
    for atributo in atributos:
        if atributo.startswith(clave + "_") or atributo.startswith(singular + "_") or atributo == singular:
            return True
        if clave.startswith(atributo + "_") or clave.endswith("_" + atributo):
            return True
    return False


def atributos_sin_columna(proyecto: Proyecto) -> list[Hallazgo]:
    datos, api = proyecto.artefacto(Etapa.DATOS), proyecto.artefacto(Etapa.API)
    todas = {a.nombre.lower() for e in datos.entidades for a in e.atributos}
    if not todas:
        return []
    salida: list[Hallazgo] = []
    for ep in api.endpoints:
        if ep.metodo not in ("POST", "PUT", "PATCH") or not ep.entidades or not ep.cuerpo_ejemplo:
            continue
        try:
            cuerpo = json.loads(ep.cuerpo_ejemplo)
        except (TypeError, ValueError):
            continue
        if not isinstance(cuerpo, dict):
            continue
        faltan = [
            clave for clave, valor in cuerpo.items()
            if re.fullmatch(r"[a-z][a-z0-9_]*", clave) and not isinstance(valor, (dict, list)) and not _guardado(clave, todas)
        ]
        if faltan:
            nombres = ", ".join(f"«{c}»" for c in faltan[:5])
            salida.append(Hallazgo(
                Etapa.API,
                f"{PREFIJO}{ep.id} ({ep.metodo} {ep.ruta}) recibe {nombres}, pero ninguna tabla del modelo de datos tiene "
                f"esa columna. Agrégala en Datos (con su tipo) o quítala del cuerpo.",
            ))
    return salida


# ---------------------------------------------------------------------------
# 5. Pruebas: una sola hora base y una sola base de datos de ejemplo (T182)
# ---------------------------------------------------------------------------

_HORA_BASE = re.compile(
    r"\bhora (?:simulada|base|de referencia|actual simulada|fija)\b[^.\n]{0,60}?(\d{4}-\d{2}-\d{2})"
    r"|(\d{4}-\d{2}-\d{2})[^.\n]{0,20}?\bcomo hora (?:simulada|base|de referencia)\b"
)


def horas_base_distintas(proyecto: Proyecto) -> list[Hallazgo]:
    pruebas = proyecto.artefacto(Etapa.PRUEBAS)
    oficial = (re.search(r"\d{4}-\d{2}-\d{2}", pruebas.hora_base or "") or [None])[0]
    fuentes = [("enfoque", pruebas.enfoque or "")] + [(s.id, s.texto) for s in proyecto.supuestos_vigentes(Etapa.PRUEBAS)]
    fechas: dict[str, list[str]] = defaultdict(list)
    for donde, texto in fuentes:
        for m in _HORA_BASE.finditer(_plano(texto)):
            fechas[m.group(1) or m.group(2)].append(donde)
    distintas = {f: d for f, d in fechas.items() if f != oficial} if oficial else (fechas if len(fechas) > 1 else {})
    if not distintas:
        return []
    detalle = "; ".join(f"{f} en {', '.join(d)}" for f, d in distintas.items())
    base = f"La hora base es {pruebas.hora_base}, pero aparece otra: {detalle}." if oficial else f"Hay más de una hora base: {detalle}."
    return [Hallazgo(Etapa.PRUEBAS, f"{PREFIJO}{base} Deja una sola (en «hora_base») y retira el supuesto viejo.")]


def semillas_distintas(proyecto: Proyecto) -> list[Hallazgo]:
    """El mismo registro (misma tabla e id) con otros valores en dos conjuntos de datos de ejemplo."""
    vistos: dict[tuple[str, str], tuple[str, dict]] = {}
    salida: list[Hallazgo] = []
    for conjunto in proyecto.artefacto(Etapa.PRUEBAS).datos_prueba:
        try:
            registros = json.loads(conjunto.registros)
        except (TypeError, ValueError):
            continue
        for registro in registros if isinstance(registros, list) else []:
            if not isinstance(registro, dict) or registro.get("id") in (None, ""):
                continue
            clave = (conjunto.entidad.strip().lower(), str(registro["id"]))
            if clave not in vistos:
                vistos[clave] = (conjunto.nombre, registro)
                continue
            otro_conjunto, otro = vistos[clave]
            distintos = [k for k in registro if k in otro and registro[k] is not None and otro[k] is not None and registro[k] != otro[k]]
            if distintos:
                salida.append(Hallazgo(
                    Etapa.PRUEBAS,
                    f"{PREFIJO}el registro {clave[1]} de «{conjunto.entidad}» tiene otros valores en «{conjunto.nombre}» y en "
                    f"«{otro_conjunto}» ({', '.join(distintos[:4])}). Los datos de ejemplo son una sola base: deja un valor, "
                    "o usa otro id si es otro registro.",
                ))
    return salida


# ---------------------------------------------------------------------------
# Todo junto
# ---------------------------------------------------------------------------


def hallazgos(proyecto: Proyecto) -> list[Hallazgo]:
    frags = fragmentos(proyecto)
    salida = (
        decisiones_abiertas(frags)
        + umbrales_distintos(frags)
        + codigos_contradictorios(proyecto, frags)
        + atributos_sin_columna(proyecto)
        + horas_base_distintas(proyecto)
        + semillas_distintas(proyecto)
    )
    vistos: set[str] = set()
    unicos = []
    for h in salida:
        if h.texto not in vistos:
            vistos.add(h.texto)
            unicos.append(h)
    return unicos


def pendientes_de(proyecto: Proyecto, etapa: Etapa) -> list[str]:
    """Los hallazgos que se corrigen en `etapa` (ver `compuertas.pendientes`)."""
    if etapa == Etapa.REVISION:
        return []
    return [h.texto for h in hallazgos(proyecto) if h.etapa == etapa]
