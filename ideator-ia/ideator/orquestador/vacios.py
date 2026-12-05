"""Vacíos entre etapas que la IA implementadora tenía que rellenar a mano (T142).

Nacen de construir el programa a partir de los 3 .md de la corrida del 02-12 (un club con reservas): el programa
funcionó, pero hubo que decidir a mano siete cosas que los documentos dejaban abiertas o contradictorias. Cada
función de aquí detecta una de esas formas de vacío sin nombrar ningún rubro: hablan de columnas con valores
permitidos, índices, endpoints con roles, códigos de error y registros de ejemplo con fecha de vencimiento.

Cada función devuelve una lista de `(severidad, descripción)`; `consistencia.py` las envuelve como `Problema`.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime

from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoDatos, ArtefactoFrontend
from ideator.orquestador.coherencia import Hallazgo, _norma, valores_permitidos

# ---------------------------------------------------------------------------
# 1. Un endpoint deja una columna en un valor que la restricción de Datos no permite
# ---------------------------------------------------------------------------
# Caso real: la API dejaba la cuenta en estado 'rechazado', pero la tabla solo aceptaba 'pendiente' o 'aprobado'.
# La migración tal cual habría fallado al primer rechazo. El chequeo de estados de la Revisión no lo vio porque
# solo miraba columnas con 3 o más valores, y solo avisaba.

_IDENTIFICADOR = re.compile(r"^[a-z0-9_]+$")


def _valores_json(texto: str | None, claves: set[str]) -> list[tuple[str, str, str | None]]:
    """(clave, valor, padre) de cada texto JSON cuya clave es una de las columnas buscadas. `padre` es la clave del
    objeto (o de la lista de objetos) que contiene el valor; None si está en el objeto de más afuera (T173)."""
    try:
        datos = json.loads(texto or "")
    except ValueError:
        return []
    salida: list[tuple[str, str, str | None]] = []

    def recorrer(nodo, padre: str | None) -> None:
        if isinstance(nodo, dict):
            for k, v in nodo.items():
                if k in claves and isinstance(v, str):
                    salida.append((k, v, padre))
                recorrer(v, k if isinstance(v, (dict, list)) else padre)
        elif isinstance(nodo, list):
            for x in nodo:
                recorrer(x, padre)

    recorrer(datos, None)
    return salida


def _singular(nombre: str) -> str:
    nombre = (nombre or "").lower()
    if nombre.endswith("es") and len(nombre) > 4 and nombre[-3] in "nrldz":
        return nombre[:-2]
    return nombre[:-1] if nombre.endswith("s") else nombre


def _entidades_del_objeto(padre: str | None, entidades_ep: list[str]) -> list[str]:
    """T173 (ensayo 4 Salud Familiar, 5-dic): EP-42 (crear resumen) respondía {"estado": "vigente", …}: un estado
    calculado del resumen, que no tiene esa columna. Como el endpoint también toca «examen», ThinkIT lo cruzó con
    examen.estado y pidió agregar 'vigente'. Un valor del objeto de más afuera es de la entidad principal del
    endpoint (la primera); uno anidado, de la entidad que nombra su clave («examenes»: [...] → examen). Si la clave
    no nombra una entidad del endpoint (`items`, `datos`…), también se toma la principal."""
    if padre:
        nombradas = [e for e in entidades_ep if _singular(e) == _singular(padre) or e.lower() == padre.lower()]
        if nombradas:
            return nombradas
    return entidades_ep[:1]


def _valores_en_texto(texto: str, claves: set[str]) -> list[tuple[str, str]]:
    """«queda en estado 'archivado'» → ('estado', 'archivado')."""
    salida = []
    for clave in claves:
        patron = rf"\b{re.escape(clave)}\s+(?:a\s+|en\s+|=\s*|:\s*)?['\"«]([^'\"»\n]{{2,40}})['\"»]"
        salida += [(clave, v) for v in re.findall(patron, texto or "", re.IGNORECASE)]
    return salida


def valores_fuera(datos: ArtefactoDatos, api: ArtefactoApi) -> list[tuple[str, str, str, str]]:
    """(endpoint, entidad, columna, valor) de cada valor que la API usa y Datos no permite (T142, T168)."""
    entidades = {e.nombre: e for e in datos.entidades}
    salida: list[tuple[str, str, str, str]] = []
    vistos: set[tuple[str, str]] = set()
    for ep in api.endpoints:
        columnas: dict[str, list[tuple[str, set[str]]]] = {}
        for nombre in ep.entidades:
            entidad = entidades.get(nombre)
            if entidad is None:
                continue
            for atributo in entidad.atributos:
                permitidos = valores_permitidos(entidad, atributo)
                if permitidos and all(_IDENTIFICADOR.match(v) for v in permitidos):
                    columnas.setdefault(atributo.nombre, []).append((entidad.nombre, permitidos))
        if not columnas:
            continue
        claves = set(columnas)
        en_json = _valores_json(ep.cuerpo_ejemplo, claves)
        for r in ep.respuestas:
            if r.codigo < 400:
                en_json += _valores_json(r.ejemplo, claves)
        encontrados: list[tuple[str, str, list[tuple[str, set[str]]]]] = []
        for clave, valor, padre in en_json:  # T173: solo la entidad a la que pertenece ese objeto
            dueñas = _entidades_del_objeto(padre, list(ep.entidades))
            encontrados.append((clave, valor, [c for c in columnas[clave] if c[0] in dueñas]))
        textos = [r.cuando for r in ep.respuestas if r.codigo < 400] + [ep.descripcion]
        # T178 (ensayo 5 Salud Familiar, 5-dic): EP-17 decía «La lectura se completó (estado 'propuesto')» y su
        # ejemplo traía "estado_revision": "propuesto", que documento acepta. Como la frase dice «estado» a secas,
        # se cruzó con examen.estado y se pidió agregar 'propuesto' ahí. En el texto libre, un valor que alguna
        # columna de las entidades del endpoint ya acepta no es un valor fuera de la restricción.
        aceptados_en_alguna = set()
        for nombre in ep.entidades:
            entidad = entidades.get(nombre)
            for atributo in (entidad.atributos if entidad else []):
                aceptados_en_alguna |= valores_permitidos(entidad, atributo) or set()
        for texto in textos:
            encontrados += [(clave, valor, columnas[clave]) for clave, valor in _valores_en_texto(texto, claves)
                            if valor not in aceptados_en_alguna]
        for clave, valor, candidatas in encontrados:
            if not candidatas or not _IDENTIFICADOR.match(valor) or any(valor in permitidos for _, permitidos in candidatas):
                continue
            entidad, _ = candidatas[0]
            if (f"{entidad}.{clave}", valor) in vistos:
                continue
            vistos.add((f"{entidad}.{clave}", valor))
            salida.append((ep.id, entidad, clave, valor))
    return salida


def agregar_valor_permitido(datos: dict, entidad: str, columna: str, valor: str) -> bool:
    """T168 (ensayo 3 Salud Familiar): agrega `valor` a la lista de valores permitidos de entidad.columna, en la
    descripción del atributo y en las restricciones que la enumeran. True si cambió algo."""
    cambio = False
    for e in datos.get("entidades") or []:
        if e.get("nombre") != entidad:
            continue
        def sumar(texto: str, exigir_columna: bool) -> str:
            nonlocal cambio
            partes = re.split(r"(?<=[.;\n])", texto)
            for i, frase in enumerate(partes):
                if exigir_columna and not re.search(rf"\b{re.escape(columna)}\b", frase):
                    continue
                citas = list(re.finditer(r"'([^']*)'", frase))
                if len(citas) >= 2 and f"'{valor}'" not in frase:
                    u = citas[-1]
                    partes[i] = frase[:u.end()] + f", '{valor}'" + frase[u.end():]
                    cambio = True
                    break
            return "".join(partes)
        e["restricciones"] = [sumar(r, True) for r in e.get("restricciones") or []]
        for a in e.get("atributos") or []:
            if a.get("nombre") == columna and a.get("descripcion"):
                a["descripcion"] = sumar(a["descripcion"], False)
    return cambio


def quitar_valor_permitido(datos: dict, entidad: str, columna: str, valor: str) -> bool:
    """T173 (ensayo 4 Salud Familiar, 5-dic): «En Datos, quita 'vigente' de examen.estado» desde la API se descartaba
    con «solo se modifica la etapa actual» aunque la IA decía «Ahora quedan…». ThinkIT lo quita sin pasar por la IA:
    de la descripción del atributo y de las restricciones que enumeran sus valores. True si cambió algo."""
    cambio = False
    patron = re.compile(rf"\s*,\s*'{re.escape(valor)}'|'{re.escape(valor)}'\s*,\s*|\s+(?:o|y)\s+'{re.escape(valor)}'")
    for e in datos.get("entidades") or []:
        if e.get("nombre") != entidad:
            continue
        def sacar(texto: str, exigir_columna: bool) -> str:
            nonlocal cambio
            if exigir_columna and not re.search(rf"\b{re.escape(columna)}\b", texto):
                return texto
            if f"'{valor}'" not in texto or len(re.findall(r"'[^']*'", texto)) < 2:
                return texto
            nuevo = patron.sub("", texto, count=1)
            # «'a', 'b' o 'c'» sin 'c' queda «'a', 'b'»: el último par vuelve a llevar «o».
            nuevo = re.sub(r"'([^']*)', '([^']*)'(\.?)$", r"'\1' o '\2'\3", nuevo) if not exigir_columna and " o '" not in nuevo else nuevo
            if nuevo != texto:
                cambio = True
            return nuevo
        e["restricciones"] = [sacar(r, True) for r in e.get("restricciones") or []]
        for a in e.get("atributos") or []:
            if a.get("nombre") == columna and a.get("descripcion"):
                a["descripcion"] = sacar(a["descripcion"], False)
    return cambio


_VERBO_AGREGAR = re.compile(r"\b(?:agrega\w*|agregue\w*|añad\w+|anad\w+|suma|sumar|incluye|incluir|permite|permitir|acepta|aceptar|admite)\b")
_VERBO_QUITAR = re.compile(r"\b(?:quita\w*|quite\w*|saca\w*|saque\w*|elimina\w*|elimine\w*|borra\w*|borre\w*)\b")


def frases_que_piden(texto: str, quitar: bool) -> list[str]:
    """T173: las frases del mensaje que piden agregar (o quitar) algo. Una frase con «quita» nunca cuenta como
    pedido de agregar, y una que solo nombra el valor («la respuesta no tiene examen.estado») no pide nada."""
    salida = []
    for frase in re.split(r"(?<=[.;!?])\s+|\n+", texto or ""):
        baja = frase.lower()
        if quitar and _VERBO_QUITAR.search(baja):
            salida.append(frase)
        elif not quitar and _VERBO_AGREGAR.search(baja) and not _VERBO_QUITAR.search(baja):
            salida.append(frase)
    return salida


def valores_a_quitar(datos: ArtefactoDatos, texto: str) -> list[tuple[str, str, str]]:
    """(entidad, columna, valor) de «quita 'x' de entidad.columna» o «en la tabla entidad, quita 'x' de columna»."""
    entidades = {e.nombre.lower(): e for e in datos.entidades}
    salida: list[tuple[str, str, str]] = []
    for frase in frases_que_piden(texto, quitar=True):
        valores = re.findall(r"['‘«\"]([a-z0-9_]{2,40})['’»\"]", frase)
        if not valores:
            continue
        pares = [(m.group(1).lower(), m.group(2).lower()) for m in re.finditer(r"\b(\w+)\.(\w+)\b", frase)]
        if not pares:
            tabla = re.search(r"\b(?:tabla|entidad)\s+(\w+)", frase.lower())
            if tabla and tabla.group(1) in entidades:
                pares = [(tabla.group(1), a.nombre.lower()) for a in entidades[tabla.group(1)].atributos
                         if re.search(rf"\b{re.escape(a.nombre.lower())}\b", frase.lower()) and a.nombre.lower() != tabla.group(1)]
        for entidad, columna in pares:
            e = entidades.get(entidad)
            if e is None or not any(a.nombre.lower() == columna for a in e.atributos):
                continue
            atributo = next(a for a in e.atributos if a.nombre.lower() == columna)
            permitidos = valores_permitidos(e, atributo) or set()
            salida += [(e.nombre, atributo.nombre, v) for v in valores if v in permitidos and (e.nombre, atributo.nombre, v) not in salida]
    return salida


def valores_fuera_de_restriccion(datos: ArtefactoDatos, api: ArtefactoApi) -> list[Hallazgo]:
    return [(
        "error",
        f"{ep} deja «{columna}» en '{valor}', pero en Datos «{entidad}.{columna}» solo acepta "
        f"{', '.join(repr(v) for v in sorted(_permitidos(datos, entidad, columna)))}: la base rechazaría ese valor. "
        f"Escribe «En Datos, agrega '{valor}' a {entidad}.{columna}» o usa uno de los valores permitidos.",
    ) for ep, entidad, columna, valor in valores_fuera(datos, api)]


def _permitidos(datos: ArtefactoDatos, entidad: str, columna: str) -> set[str]:
    for e in datos.entidades:
        if e.nombre == entidad:
            for a in e.atributos:
                if a.nombre == columna:
                    return valores_permitidos(e, a) or set()
    return set()


# ---------------------------------------------------------------------------
# 2. Un índice que se describe como parcial pero no tiene condición
# ---------------------------------------------------------------------------
# Caso real: «índice único parcial: solo aplica a las reservas activas», pero el DDL lo creaba sobre todas las
# filas. Una reserva cancelada habría bloqueado ese horario para siempre. El esquema no tenía dónde escribir la
# condición; desde T142 el índice tiene «condicion» y el DDL la escribe con WHERE.

_PARCIAL = re.compile(
    r"\bparcial\b|\bpartial\b|\bsolo (?:aplica|vale|cuenta|rige|cuando|para|si)\b|\bsolo (?:las|los) (?:filas|registros)\b"
    r"|\bexcepto\b|\bsalvo\b",
    re.IGNORECASE,
)


def indices_parciales(datos: ArtefactoDatos) -> list[Hallazgo]:
    salida: list[Hallazgo] = []
    for entidad in datos.entidades:
        columnas = {a.nombre for a in entidad.atributos}
        for indice in entidad.indices:
            nombre = f"{'único ' if indice.unico else ''}({', '.join(indice.columnas)}) de «{entidad.nombre}»"
            condicion = (indice.condicion or "").strip()
            if not condicion and _PARCIAL.search(indice.descripcion or ""):
                salida.append((
                    "error",
                    f"El índice {nombre} dice que solo vale para algunas filas («{indice.descripcion.strip()}»), pero no tiene "
                    "condición: así aplica a todas las filas. Escribe la condición en «condicion» (por ejemplo, "
                    "«estado IN ('activo', 'pendiente')») o corrige la descripción.",
                ))
            elif condicion and not any(re.search(rf"\b{re.escape(c)}\b", condicion) for c in columnas):
                salida.append((
                    "error",
                    f"La condición del índice {nombre} («{condicion}») no usa ninguna columna de «{entidad.nombre}».",
                ))
    return salida


# ---------------------------------------------------------------------------
# 3. Una acción que una persona hace (endpoint con roles) y que ninguna pantalla ofrece
# ---------------------------------------------------------------------------
# Caso real: el requisito «el administrador rechaza una cuenta» tenía su endpoint, pero ninguna pantalla lo usaba.
# Solo había una advertencia, y el administrador no tenía cómo rechazar a nadie.

_AUTOMATICO = re.compile(
    r"automatic|programad|webhook|callback|devoluci[oó]n de llamada|proceso interno|tarea|cron|integraci[oó]n|"
    r"otro sistema|servicio externo|notificaci[oó]n del proveedor",
    re.IGNORECASE,
)
_SIN_PERSONA = {"sistema", "system", "servicio", "proceso", "tarea", "worker"}


def acciones_sin_pantalla(api: ArtefactoApi, frontend: ArtefactoFrontend) -> tuple[list[Hallazgo], set[str]]:
    """(hallazgos, IDs señalados) para que la advertencia general «no se usa en ninguna pantalla» no se repita."""
    if not frontend.pantallas:
        return [], set()
    usados = {ac.endpoint for pa in frontend.pantallas for ac in pa.acciones if ac.endpoint}
    salida: list[Hallazgo] = []
    senalados: set[str] = set()
    for ep in api.endpoints:
        roles = [r for r in ep.roles if _norma(r) not in _SIN_PERSONA]
        if ep.id in usados or ep.metodo == "GET" or not roles or _AUTOMATICO.search(ep.descripcion or ""):
            continue
        senalados.add(ep.id)
        cubre = f" ({', '.join(ep.requisitos)})" if ep.requisitos else ""
        salida.append((
            "error",
            f"{ep.id} ({ep.metodo} {ep.ruta}){cubre} es una acción de {', '.join(roles)}, pero ninguna pantalla la ofrece: "
            "esa persona no tendría cómo hacerla. Agrega la acción (un botón con su endpoint) en la pantalla donde se ven "
            "esos datos o, si la hace un proceso automático, dilo en la descripción del endpoint.",
        ))
    return salida, senalados


# ---------------------------------------------------------------------------
# 4. Respuestas de error sin código, o un código para dos causas distintas
# ---------------------------------------------------------------------------
# Caso real: «409 · Ya existe una cuenta con ese email o con ese número de socio · EMAIL_EN_USO». Para el número
# repetido no había código, y la IA implementadora tuvo que inventar uno.

_PALABRAS_GENERICAS = {
    "invalido", "invalida", "encontrado", "encontrada", "existe", "permiso", "denegado", "fallida", "fallido",
    "valido", "error", "interno", "conflicto", "duplicado", "limite", "usado", "disponible", "requerido",
    "autenticado", "autorizado", "validacion", "formato", "estado", "datos",
}


def _palabras(texto: str) -> list[str]:
    return [p for p in re.split(r"[^a-z0-9]+", _norma(texto)) if p]


_OTRA_CAUSA = re.compile(
    # T156: sin «esta/este», que sin tilde es también «está» («Falta la sesión o está vencida»).
    r",?\s+o\s+(?:con\s+|por\s+|de\s+|en\s+)?(?=(?:el|la|los|las|ese|esa|esos|esas|un|una|otro|otra|su|sus|mismo|misma)\s)"
)

# T156 (Salud Familiar, 4-dic): 46 advertencias de ruido. «Falta la sesión o está vencida» con SESION_NO_VALIDA,
# «El cuerpo no es JSON válido o un campo tiene tipo incorrecto» con JSON_INVALIDO, «El perfil no es accesible o
# el medicamento no pertenece al perfil» con PERFIL_NO_ENCONTRADO: son variantes de UNA causa (sin sesión, petición
# mal formada, recurso que no existe o no es tuyo), y el frontend las trata igual. Solo se avisa si las partes son
# de familias distintas.
_FAMILIAS = {
    "sesion": re.compile(r"sesion|token|autentic|authorization|credencial|vencid|venci\b|expirad|cerrad|login"),
    "peticion": re.compile(r"json|cuerpo|tipo|formato|entero|numero|valido|invalid|incorrect|obligatori|falta un dato|parametro|campo"
                           r"|valor|permitid|negativ|incomplet|falta"),
    # T160: «El perfil no existe o la cuenta no tiene membresía activa en él» (404 que no revela si existe).
    "recurso": re.compile(r"no existe|existe|accesible|pertenece|encontrad|acceso|permiso|membresia|miembro"),
}


def _familias(texto: str) -> set[str]:
    return {nombre for nombre, patron in _FAMILIAS.items() if patron.search(texto)}


def _misma_causa(codigo: str, partes: list[str]) -> bool:
    """True si el código y todas las partes de «cuando» son de una misma familia de error."""
    comunes = _familias(_norma_frase(codigo.replace("_", " ")))
    for parte in partes:
        comunes &= _familias(parte)
    return bool(comunes)


def respuestas_sin_codigo(api: ArtefactoApi) -> list[Hallazgo]:
    errores = [(ep, r) for ep in api.endpoints for r in ep.respuestas if r.codigo >= 400]
    con_codigo = [x for x in errores if (x[1].codigo_error or "").strip()]
    salida: list[Hallazgo] = []
    if len(con_codigo) >= 3 and len(con_codigo) * 10 >= len(errores) * 6:
        for ep, r in errores:
            if not (r.codigo_error or "").strip():
                salida.append((
                    "error",
                    f"{ep.id} responde {r.codigo} («{r.cuando.strip()}») sin código de error, y las demás respuestas de error "
                    "sí lo traen. Escribe su «codigo_error» para que el frontend y las pruebas sepan qué esperar.",
                ))
    for ep, r in con_codigo:
        # Solo cuando lo que sigue a «o» nombra otra cosa («… o con ese RUT»); «ocupada o bloqueada» es la misma cosa.
        partes = [p for p in re.split(_OTRA_CAUSA, _norma_frase(r.cuando)) if len(p.split()) >= 2]
        # «como fecha_inicio, horario_tipo o las horas»: una enumeración de ejemplos, no otra causa.
        # T160: también «Falta la fecha, la finalidad o la forma de la autorización».
        enumeracion = len(partes) == 2 and "," in partes[0]
        if len(partes) < 2 or enumeracion or _misma_causa(r.codigo_error, partes):
            continue
        claves = [w for w in _palabras(r.codigo_error.replace("_", " ")) if len(w) >= 4 and w not in _PALABRAS_GENERICAS]
        for clave in claves:
            con = [p for p in partes if any(w.startswith(clave) for w in p.split())]
            if con and len(con) < len(partes):
                otra = next(p for p in partes if p not in con)
                salida.append((
                    "advertencia",
                    f"{ep.id} usa {r.codigo_error} para «{r.cuando.strip()}», pero ese código no habla de «{otra.strip()}». "
                    "Si son dos causas distintas, escribe una respuesta para cada una, con su propio código.",
                ))
                break
    return salida


def _norma_frase(texto: str) -> str:
    """Minúsculas y sin tildes, pero conservando espacios y comas."""
    import unicodedata

    sin = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9, ]+", " ", sin)


# ---------------------------------------------------------------------------
# 5. Una prueba que usa un registro de ejemplo que, a la hora simulada, ya venció
# ---------------------------------------------------------------------------
# Caso real: una prueba contaba como vigente un registro que vencía 5 minutos antes de la hora simulada de las
# pruebas. La implementación correcta cancelaba ese registro y la prueba fallaba.

_HORA_SIMULADA = re.compile(
    r"hora simulada\s*:?\s*(\d{4}-\d{2}-\d{2})[ T](\d{1,2}:\d{2})(?::\d{2})?\s*\(?\s*(Z|[+-]\d{2}:?\d{2})?",
    re.IGNORECASE,
)
_COLUMNA_VENCE = re.compile(r"venc|expir|caduc", re.IGNORECASE)
_MENCIONA_VENCE = re.compile(r"venc|expir|caduc|plazo", re.IGNORECASE)
_ESTADO_TERMINADO = re.compile(r"cancel|venc|expir|anul|rechaz|fall|cerr|termin|finaliz|complet|pagad|confirm", re.IGNORECASE)


def _momento(fecha: str, hora: str, zona: str | None) -> datetime | None:
    zona = (zona or "").replace("Z", "+00:00")
    if zona and ":" not in zona:
        zona = zona[:3] + ":" + zona[3:]
    try:
        return datetime.fromisoformat(f"{fecha}T{hora.zfill(5)}{zona}")
    except ValueError:
        return None


def _comparar(a: datetime, b: datetime) -> bool:
    """a < b; si solo uno trae zona horaria, compara la hora de reloj."""
    if (a.tzinfo is None) != (b.tzinfo is None):
        a, b = a.replace(tzinfo=None), b.replace(tzinfo=None)
    return a < b


def registros_vencidos(datos: ArtefactoDatos, casos: list, conjuntos: list) -> list[Hallazgo]:
    entidades = {e.nombre: e for e in datos.entidades}
    registros: dict[str, list[dict]] = {}
    for conjunto in conjuntos:
        try:
            filas = json.loads(conjunto.registros)
        except ValueError:
            continue
        if isinstance(filas, list):
            registros.setdefault(conjunto.entidad, []).extend(f for f in filas if isinstance(f, dict))
    # Entidades con una columna de vencimiento y registros de ejemplo.
    candidatas = []
    for nombre, filas in registros.items():
        entidad = entidades.get(nombre)
        if entidad is None:
            continue
        columnas = [a.nombre for a in entidad.atributos if _COLUMNA_VENCE.search(a.nombre)]
        pk = next((a.nombre for a in entidad.atributos if a.pk), "id")
        if columnas:
            candidatas.append((entidad, columnas, pk, filas))
    if not candidatas:
        return []
    iniciales = Counter(e.nombre[0].upper() for e in datos.entidades)
    simuladas = [m for c in casos for m in _HORA_SIMULADA.findall(c.dado or "")]
    general = Counter(simuladas).most_common(1)[0][0] if simuladas else None
    salida: list[Hallazgo] = []
    for caso in casos:
        propia = _HORA_SIMULADA.findall(caso.dado or "")
        hora = propia[0] if propia else general
        texto = " ".join([caso.dado or "", caso.cuando or "", caso.entonces or ""])
        if hora is None or _MENCIONA_VENCE.search(texto):
            continue
        ahora = _momento(*hora)
        if ahora is None:
            continue
        for entidad, columnas, pk, filas in candidatas:
            legible = entidad.nombre.replace("_", " ")
            ids = set(re.findall(rf"\b{re.escape(legible)}\s+(?:id\s+|n[°º.]?\s*)?(\d+)\b", caso.dado or "", re.IGNORECASE))
            inicial = entidad.nombre[0].upper()
            if iniciales[inicial] == 1:
                ids |= set(re.findall(rf"\b{inicial}(\d+)\b", caso.dado or ""))
            for ident in sorted(ids):
                fila = next((f for f in filas if str(f.get(pk)) == ident), None)
                if fila is None or any(_ESTADO_TERMINADO.search(str(v)) for k, v in fila.items() if "estado" in k.lower() or "status" in k.lower()):
                    continue
                for columna in columnas:
                    valor = fila.get(columna)
                    try:
                        vence = datetime.fromisoformat(str(valor).replace("Z", "+00:00")) if valor else None
                    except ValueError:
                        vence = None
                    if vence and _comparar(vence, ahora):
                        salida.append((
                            "error",
                            f"{caso.id} usa {legible} {ident}, pero en los datos de prueba vence ({columna} {valor}) antes de la "
                            f"hora simulada ({hora[0]} {hora[1]}): a esa hora ya venció y la implementación correcta la trataría "
                            f"como vencida. Cambia «{columna}» en los datos, usa otro registro o, si la prueba es sobre el "
                            "vencimiento, dilo en el «dado».",
                        ))
                        break
    return salida
