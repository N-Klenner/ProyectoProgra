"""Aplica los cambios que propone la IA sobre un artefacto y valida el resultado."""

from __future__ import annotations

import copy
import json
import re

from pydantic import BaseModel, ValidationError

from ideator.numeracion import sin_numeracion
from ideator.esquemas.respuestas import Cambio


def extraer_json(texto: str) -> dict:
    """Obtiene el objeto JSON de la respuesta, tolerando bloques de código y razonamiento previo."""
    limpio = re.sub(r"<think>.*?</think>", "", texto, flags=re.DOTALL).strip()
    if limpio.startswith("```"):
        limpio = re.sub(r"^```[a-zA-Z]*\s*", "", limpio)
        limpio = re.sub(r"\s*```\s*$", "", limpio)
    try:
        datos = json.loads(limpio)
    except json.JSONDecodeError:
        inicio, fin = limpio.find("{"), limpio.rfind("}")
        if inicio == -1 or fin <= inicio:
            raise ValueError("La respuesta no contiene un objeto JSON.") from None
        datos = json.loads(limpio[inicio : fin + 1])
    if not isinstance(datos, dict):
        raise ValueError("La respuesta debe ser un objeto JSON, no una lista ni un valor suelto.")
    return datos


def describir_error_validacion(error: ValidationError, maximo: int = 10) -> list[str]:
    mensajes = []
    for detalle in error.errors()[:maximo]:
        ruta = ".".join(str(p) for p in detalle["loc"]) or "(raíz)"
        mensajes.append(f"{ruta}: {detalle['msg']}")
    if len(error.errors()) > maximo:
        mensajes.append(f"... y {len(error.errors()) - maximo} errores más.")
    return mensajes


# ---------------------------------------------------------------------------
# T137 (error 15): el error de validación en palabras del cliente
# ---------------------------------------------------------------------------
# Antes la edición manual mostraba «relaciones.2.cardinalidad: Input should be '1:1', '1:N' or 'N:M'».

_TIPO_ESPERADO = {
    "string_type": "tiene que ser un texto",
    "list_type": "tiene que ser una lista",
    "dict_type": "tiene que ser un grupo de datos",
    "model_type": "tiene que ser un grupo de datos",
    "bool_type": "tiene que ser sí o no",
    "bool_parsing": "tiene que ser sí o no",
    "int_type": "tiene que ser un número entero",
    "int_parsing": "tiene que ser un número entero",
    "int_from_float": "tiene que ser un número entero",
    "float_type": "tiene que ser un número",
    "float_parsing": "tiene que ser un número",
    "missing": "falta completarlo",
    "extra_forbidden": "no es un dato de esta etapa (sácalo)",
}


def _nombre_del_elemento(datos, ruta: list) -> str | None:
    """El id o el nombre del elemento de una lista, para decir «Relaciones › pedidos → usuarios» y no «2»."""
    actual = datos
    for paso in ruta:
        try:
            actual = actual[paso]
        except (KeyError, IndexError, TypeError):
            return None
    if isinstance(actual, dict):
        if actual.get("origen") and actual.get("destino"):
            return f"{actual['origen']} → {actual['destino']}"
        for clave in ("id", "nombre", "etiqueta", "metodo"):
            if isinstance(actual.get(clave), str) and actual[clave].strip():
                return actual[clave].strip()
    return None


def explicar_error_validacion(error: ValidationError, datos=None, maximo: int = 10) -> list[str]:
    """Los errores de validación en lenguaje de usuario: dónde (con nombres de campo y del elemento) y qué hacer."""
    from ideator.diferencias import nombre_campo

    mensajes = []
    for detalle in error.errors()[:maximo]:
        partes, recorrido = [], []
        for paso in detalle["loc"]:
            if isinstance(paso, int):
                partes.append(_nombre_del_elemento(datos, [*recorrido, paso]) or f"n.º {paso + 1}")
            else:
                partes.append(nombre_campo(str(paso)))
            recorrido.append(paso)
        donde = " › ".join(partes) or "El contenido"
        tipo = detalle.get("type", "")
        if tipo == "literal_error":
            permitidos = (detalle.get("ctx") or {}).get("expected", "")
            permitidos = permitidos.replace("'", "").replace(" or ", ", ")
            que = f"«{detalle.get('input')}» no es un valor permitido; usa uno de estos: {permitidos}"
        elif tipo in _TIPO_ESPERADO:
            que = _TIPO_ESPERADO[tipo]
        else:
            que = str(detalle.get("msg", "no es válido"))
        mensajes.append(f"{donde}: {que}.")
    if len(error.errors()) > maximo:
        mensajes.append(f"Y {len(error.errors()) - maximo} problemas más.")
    return mensajes


def _decodificar_si_es_json(valor):
    """Algunos modelos locales envían listas u objetos como texto JSON: se decodifican."""
    if isinstance(valor, str) and valor.strip()[:1] in ("[", "{"):
        try:
            return json.loads(valor)
        except json.JSONDecodeError:
            return valor
    return valor


# T109: forma equivocada pero contenido correcto. Qwen 9B devolvió en resultados_esperados una «meta» como
# objeto ({"tipo": "tiempo", "unidad": "segundos", "valor_maximo": 120}) donde el esquema pide un texto, la
# repitió en los 3 intentos y el turno terminó en 502 con la respuesta del usuario perdida. Estos ajustes
# solo cambian la FORMA del valor en el punto exacto donde falló la validación, sin quitar ni agregar
# información: un objeto, una lista o un número donde va un texto se escribe como texto, y un texto suelto
# donde va una lista pasa a ser una lista de un elemento.
_TIPOS_TEXTO = {"string_type"}
_TIPOS_LISTA = {"list_type"}


def _como_texto(valor) -> str:
    if isinstance(valor, dict):
        return "; ".join(f"{k}: {_como_texto(v)}" for k, v in valor.items() if v not in (None, "", [], {}))
    if isinstance(valor, list):
        return "; ".join(_como_texto(v) for v in valor if v not in (None, "", [], {}))
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    return str(valor)


# T143 (corrida Salud Familiar): el Constructor mandó 20 endpoints con sus respuestas, pero ninguna con «cuando»
# (usó otro nombre), y se perdió la lista entera tras 158 s. Un campo obligatorio que falta dentro de un elemento
# se toma de un sinónimo que venga en ese mismo elemento; si no hay, y es el «cuando» de una respuesta HTTP, se
# escribe el significado estándar de su código. No se inventa nada del negocio.
_SINONIMOS_FALTANTES = {
    "cuando": ("condicion", "condición", "descripcion", "descripción", "caso", "motivo", "situacion", "situación",
               "escenario", "detalle", "mensaje", "significado", "when", "description"),
    "descripcion": ("detalle", "descripción", "resumen", "texto", "proposito", "propósito", "description"),
    "nombre": ("name", "titulo", "título", "campo"),
}
_SIGNIFICADO_HTTP = {
    200: "La operación se completó.", 201: "Se creó el recurso.", 202: "Se aceptó y se procesa después.",
    204: "Se completó sin contenido en la respuesta.", 400: "La solicitud tiene datos mal formados.",
    401: "No hay una sesión válida.", 403: "La sesión no tiene permiso para esta acción.",
    404: "El recurso no existe o no es visible para la sesión.", 409: "Choca con el estado o la versión actual.",
    410: "El recurso ya no está disponible.", 413: "El archivo supera el tamaño permitido.",
    415: "El formato del archivo no está admitido.", 422: "Los datos no cumplen las validaciones.",
    429: "Se superó el límite de solicitudes.", 500: "Error interno del servidor.",
    502: "Un servicio externo respondió con error.", 503: "Un servicio externo no está disponible.",
}


def _completar_faltante(contenedor, campo) -> bool:
    if not isinstance(contenedor, dict) or not isinstance(campo, str):
        return False
    for sinonimo in _SINONIMOS_FALTANTES.get(campo, ()):
        valor = contenedor.get(sinonimo)
        if valor not in (None, "", [], {}):
            contenedor[campo] = valor if isinstance(valor, str) else _como_texto(valor)
            return True
    if campo == "cuando" and isinstance(contenedor.get("codigo"), int) and contenedor["codigo"] in _SIGNIFICADO_HTTP:
        contenedor[campo] = _SIGNIFICADO_HTTP[contenedor["codigo"]]
        return True
    return False


# T143: valores de una lista cerrada escritos en inglés o con otra palabra («path» por «ruta»). Solo se traduce
# cuando el valor traducido está entre los permitidos de ese campo.
_SINONIMOS_VALOR = {
    "path": "ruta", "url": "ruta", "route": "ruta", "ruta de la url": "ruta", "parametro de ruta": "ruta",
    "body": "cuerpo", "json": "cuerpo", "payload": "cuerpo", "form": "cuerpo", "multipart": "cuerpo",
    "querystring": "query", "query string": "query", "consulta": "query", "parametros de consulta": "query",
    "headers": "header", "cabecera": "header", "cabeceras": "header", "encabezado": "header", "cookie": "header",
}


def _permitidos(detalle) -> list[str]:
    esperado = (detalle.get("ctx") or {}).get("expected", "")
    return re.findall(r"'([^']*)'", esperado)


def _ajustar_valor_permitido(datos: dict, detalle) -> bool:
    contenedor = datos
    try:
        for paso in detalle["loc"][:-1]:
            contenedor = contenedor[paso]
        actual = contenedor[detalle["loc"][-1]]
    except (KeyError, IndexError, TypeError):
        return False
    if not isinstance(actual, str):
        return False
    permitidos = _permitidos(detalle)
    limpio = " ".join(actual.strip().lower().split())
    for candidato in (limpio, _SINONIMOS_VALOR.get(limpio)):
        for permitido in permitidos:
            if candidato and candidato == permitido.lower() and actual != permitido:
                contenedor[detalle["loc"][-1]] = permitido
                return True
    return False


# T149: «decisiones_finales: ["Cuerpo de EP-41: sin cuerpo"]» (texto donde va {tema, decision}). Los objetos de
# dos textos se arman partiendo en «:»; los de un texto, con el texto entero.
_OBJETOS_DE_TEXTO = {"DecisionFinal": ("tema", "decision")}


def _texto_como_objeto(datos, detalle) -> bool:
    campos = _OBJETOS_DE_TEXTO.get(str((detalle.get("ctx") or {}).get("class_name", "")))
    if campos is None:
        return False
    contenedor, ruta = datos, list(detalle["loc"])
    try:
        for paso in ruta[:-1]:
            contenedor = contenedor[paso]
        texto = contenedor[ruta[-1]]
    except (KeyError, IndexError, TypeError):
        return False
    if not isinstance(texto, str) or not texto.strip():
        return False
    tema, separador, resto = texto.partition(":")
    if not separador or not resto.strip() or len(tema) > 80:
        tema, resto = "General", texto
    contenedor[ruta[-1]] = {campos[0]: tema.strip(), campos[1]: resto.strip()}
    return True


def _ajustar_formas(datos: dict, error: ValidationError) -> list[str]:
    """Corrige en `datos` los errores de forma ajustables. Devuelve la ruta de cada ajuste ([] si ninguno)."""
    ajustes = []
    for detalle in error.errors():
        if detalle["type"] == "literal_error" and detalle["loc"]:
            if _ajustar_valor_permitido(datos, detalle):
                ajustes.append(".".join(str(p) for p in detalle["loc"]))
            continue
        if detalle["type"] == "missing" and len(detalle["loc"]) >= 2:
            contenedor = datos
            try:
                for paso in detalle["loc"][:-1]:
                    contenedor = contenedor[paso]
            except (KeyError, IndexError, TypeError):
                continue
            if _completar_faltante(contenedor, detalle["loc"][-1]):
                ajustes.append(".".join(str(p) for p in detalle["loc"]))
            continue
        if detalle["type"] in ("model_type", "dict_type") and detalle["loc"] and isinstance(detalle.get("input"), str):
            if _texto_como_objeto(datos, detalle):
                ajustes.append(".".join(str(p) for p in detalle["loc"]))
            continue
        if detalle["type"] not in _TIPOS_TEXTO | _TIPOS_LISTA or not detalle["loc"]:
            continue
        contenedor, ruta = datos, list(detalle["loc"])
        try:
            for paso in ruta[:-1]:
                contenedor = contenedor[paso]
            actual = contenedor[ruta[-1]]
        except (KeyError, IndexError, TypeError):
            continue
        if detalle["type"] in _TIPOS_TEXTO and isinstance(actual, (dict, list)) and ("ejemplo" in str(ruta[-1]) or ruta[-1] == "registros"):
            # T143: un ejemplo JSON que llega como objeto se escribe como JSON, no como «clave: valor; …» (que
            # después el chequeo de T117 marca como «no es un JSON completo»).
            contenedor[ruta[-1]] = json.dumps(actual, ensure_ascii=False)
        elif detalle["type"] in _TIPOS_TEXTO and isinstance(actual, (dict, list, int, float, bool)):
            contenedor[ruta[-1]] = _como_texto(actual)
        elif detalle["type"] in _TIPOS_LISTA and isinstance(actual, (str, dict)):
            contenedor[ruta[-1]] = [actual]
        else:
            continue
        ajustes.append(".".join(str(p) for p in ruta))
    return ajustes


# T115: «campo+» agrega a una lista solo lo nuevo, sin reenviar lo que ya estaba. Con un modelo local cada
# token de salida cuesta (~17 por segundo con Qwen 9B): reescribir una lista de Arquitectura completa para
# sumarle una línea tomaba minutos. Un elemento con el mismo id, nombre o capa que uno existente lo reemplaza
# (así se corrige uno solo); un texto que ya está no se repite; lo demás se agrega al final.
SUFIJO_AGREGAR = "+"
# T160 (ensayo Salud Familiar, 4-dic): para QUITAR elementos de una lista sin reenviarla entera. En Frontend se pidió
# quitar EP-38 (duplicado de EP-29) y la IA no pudo: tenía que reenviar los 48 endpoints. «endpoints-» con
# ["EP-38"] quita los elementos con ese id o nombre (o ese texto, en una lista de textos).
SUFIJO_QUITAR = "-"
_CLAVES_ELEMENTO = ("id", "nombre", "capa", "tema", "termino", "ruta")


def campo_base(campo: str) -> str:
    """El nombre del campo sin el «+» de agregar (T115): «seguridad+» → «seguridad»."""
    return campo.strip().rstrip(SUFIJO_AGREGAR + SUFIJO_QUITAR).strip()


def _clave(elemento) -> str | None:
    if isinstance(elemento, dict):
        for nombre in _CLAVES_ELEMENTO:
            valor = elemento.get(nombre)
            if isinstance(valor, str) and valor.strip():
                return f"{nombre}:{' '.join(valor.lower().split())}"
        return None
    if isinstance(elemento, str):
        return "texto:" + " ".join(elemento.lower().split())
    return None


def agregar_a_lista(actual, nuevos) -> list:
    """Combina `nuevos` con la lista `actual` (ver SUFIJO_AGREGAR). No quita nada de lo que ya estaba."""
    lista = list(actual) if isinstance(actual, list) else []
    if not isinstance(nuevos, list):
        nuevos = [nuevos]
    posiciones = {c: i for i, e in enumerate(lista) if (c := _clave(e)) is not None}
    for elemento in nuevos:
        clave = _clave(elemento)
        if clave is not None and clave in posiciones:
            if not clave.startswith("texto:"):
                lista[posiciones[clave]] = elemento
            continue
        if clave is not None:
            posiciones[clave] = len(lista)
        lista.append(elemento)
    return lista


def quitar_de_lista(actual, quitar) -> tuple[list, list[str]]:
    """(lista sin los elementos nombrados en `quitar`, los nombres que no se encontraron)."""
    lista = list(actual) if isinstance(actual, list) else []
    if not isinstance(quitar, list):
        quitar = [quitar]
    nombres = []
    for q in quitar:
        if isinstance(q, dict):
            q = next((q[k] for k in _CLAVES_ELEMENTO if isinstance(q.get(k), str) and q[k].strip()), None)
        if isinstance(q, str) and q.strip():
            nombres.append(" ".join(q.lower().split()))
    encontrados: set[str] = set()

    def coincide(elemento) -> bool:
        if isinstance(elemento, dict):
            valores = {" ".join(str(elemento[k]).lower().split()) for k in _CLAVES_ELEMENTO if elemento.get(k)}
        else:
            valores = {" ".join(str(elemento).lower().split())}
        hit = valores & set(nombres)
        encontrados.update(hit)
        return bool(hit)

    salida = [e for e in lista if not coincide(e)]
    return salida, [n for n in nombres if n not in encontrados]


def aplicar_uno_por_uno(
    artefacto: dict, cambios: list[Cambio], modelo: type[BaseModel]
) -> tuple[dict, list[tuple[Cambio, str]], list[str]]:
    """Aplica los cambios de a uno: el que no se puede aplicar se descarta con su motivo y los demás se
    guardan (T115). Antes un solo cambio con error hacía repetir el turno entero, y con un modelo local cada
    intento toma minutos. Devuelve (artefacto_nuevo, descartados, campos_cambiados)."""
    actual, descartados, campos = artefacto, [], []
    for cambio in cambios:
        nuevo, errores, cambiados = aplicar_cambios(actual, [cambio], modelo)
        if errores and isinstance(_decodificar_si_es_json(cambio.valor), list):
            nuevo, errores, cambiados = _aplicar_lista_por_elementos(actual, cambio, modelo, descartados)
        if errores:
            descartados.append((cambio, "; ".join(errores)[:300]))
        else:
            actual = nuevo
            campos.extend(c for c in cambiados if c not in campos)
    return actual, descartados, campos


def _aplicar_lista_por_elementos(actual: dict, cambio: Cambio, modelo, descartados: list) -> tuple[dict, list[str], list[str]]:
    """T143: en la corrida Salud Familiar el Constructor mandó 20 endpoints y uno traía un valor que no calzaba:
    se perdían los 20 (y 100 s de espera). Si una lista falla entera, se guarda con los elementos que sí son
    válidos y cada uno de los que no se informa aparte, con su motivo."""
    elementos = _decodificar_si_es_json(cambio.valor)
    buenos: list = []
    malos: list[str] = []
    for elemento in elementos:
        prueba = cambio.model_copy(update={"valor": [*buenos, elemento]})
        _, errores, _ = aplicar_cambios(actual, [prueba], modelo)
        if errores:
            nombre = next((str(elemento[k]) for k in _CLAVES_ELEMENTO if isinstance(elemento, dict) and elemento.get(k)),
                          f"elemento {len(buenos) + len(malos) + 1}")
            malos.append(f"{nombre}: {'; '.join(errores)[:200]}")
        else:
            buenos.append(elemento)
    if not buenos:
        return actual, ["; ".join(malos)[:300] or "ningún elemento es válido"], []
    nuevo, errores, campos = aplicar_cambios(actual, [cambio.model_copy(update={"valor": buenos})], modelo)
    for motivo in malos:
        descartados.append((cambio, f"se guardó la lista sin este elemento: {motivo}"))
    return nuevo, errores, campos


def _desenvolver(cambios: list[Cambio], validos: set[str]) -> list[Cambio]:
    """T149: «{"campo": "api", "valor": {"endpoints": [EP-41 corregido]}}» es un cambio de «endpoints».

    Caso Salud Familiar (4-dic): en la Revisión, al responder cómo se llama EP-41, la IA envolvió el cambio en el
    nombre de la etapa y se descartó («El campo 'api' no existe»): la respuesta quedó registrada, pero EP-41 siguió
    igual. Se abre el envoltorio. Las listas se combinan por id (como «campo+», sin borrar lo que no vino) y los
    objetos, clave por clave, para que un envoltorio con un solo endpoint no reemplace a los otros 49."""
    salida: list[Cambio] = []
    for cambio in cambios:
        partes = [p for p in campo_base(cambio.campo).split(".") if p]
        valor = _decodificar_si_es_json(cambio.valor)
        if (
            len(partes) == 1 and partes[0] not in validos and isinstance(valor, dict) and valor
            and set(valor) <= validos
        ):
            for clave, interno in valor.items():
                if isinstance(interno, list):
                    salida.append(cambio.model_copy(update={"campo": clave + SUFIJO_AGREGAR, "valor": interno}))
                elif isinstance(interno, dict) and interno:
                    salida.extend(
                        cambio.model_copy(update={"campo": f"{clave}.{sub}", "valor": v}) for sub, v in interno.items()
                    )
                else:
                    salida.append(cambio.model_copy(update={"campo": clave, "valor": interno}))
            continue
        salida.append(cambio)
    return salida


def aplicar_cambios(
    artefacto: dict, cambios: list[Cambio], modelo: type[BaseModel]
) -> tuple[dict, list[str], list[str]]:
    """Devuelve (artefacto_nuevo, errores, campos_cambiados). Si hay errores, el artefacto no cambia."""
    nuevo = copy.deepcopy(artefacto)
    validos = set(modelo.model_fields)
    errores: list[str] = []
    campos: list[str] = []

    for cambio in _desenvolver(cambios, validos):
        agregar = cambio.campo.strip().endswith(SUFIJO_AGREGAR)
        quitar = cambio.campo.strip().endswith(SUFIJO_QUITAR)
        partes = [p for p in campo_base(cambio.campo).split(".") if p]
        if not partes or partes[0] not in validos:
            errores.append(
                f"El campo '{cambio.campo}' no existe en este artefacto. Campos válidos: {', '.join(sorted(validos))}."
            )
            continue
        destino = nuevo
        ruta_valida = True
        for parte in partes[:-1]:
            if destino.get(parte) is None:
                destino[parte] = {}
            if not isinstance(destino[parte], dict):
                errores.append(f"No se puede entrar en '{parte}' dentro de '{cambio.campo}': no es un objeto.")
                ruta_valida = False
                break
            destino = destino[parte]
        if ruta_valida:
            # T113: una lista de pasos que ya trae «1.», «2.»… se guarda sin esos números (ver numeracion.py).
            valor = sin_numeracion(_decodificar_si_es_json(cambio.valor))
            existente = destino.get(partes[-1])
            if quitar:
                if not isinstance(existente, list):
                    errores.append(f"'{campo_base(cambio.campo)}' no es una lista: no se puede quitar elementos.")
                    continue
                valor, faltan = quitar_de_lista(existente, valor)
                if len(valor) == len(existente):
                    errores.append(f"No se encontró en '{campo_base(cambio.campo)}': {', '.join(faltan) or 'nada que quitar'}.")
                    continue
            elif agregar and (isinstance(existente, list) or (existente is None and isinstance(valor, list))):
                valor = agregar_a_lista(existente, valor)  # en un campo que no es lista, «+» reemplaza
            destino[partes[-1]] = valor
            nombre = campo_base(cambio.campo)
            if nombre not in campos:
                campos.append(nombre)

    if errores:
        return artefacto, errores, []
    for _ in range(3):  # cada ajuste puede destapar un error más adentro del mismo valor
        try:
            validado = modelo.model_validate(nuevo)
            break
        except ValidationError as error:
            if not _ajustar_formas(nuevo, error):
                return artefacto, describir_error_validacion(error), []
    else:
        try:
            validado = modelo.model_validate(nuevo)
        except ValidationError as error:
            return artefacto, describir_error_validacion(error), []
    return validado.model_dump(mode="json"), [], campos


def validar_ajustando(modelo: type[BaseModel], datos):
    """T143: valida la respuesta de la IA corrigiendo antes las formas ajustables (sinónimos de campos que faltan,
    valores en inglés de listas cerradas, objeto donde va texto). Antes un solo «path» en vez de «ruta» en uno de
    20 endpoints hacía repetir la propuesta completa (minutos). Si no se puede ajustar, levanta el mismo error."""
    try:
        return modelo.model_validate(datos)
    except ValidationError as error:
        if not isinstance(datos, (dict, list)):
            raise
        copia = copy.deepcopy(datos)
        ultimo = error
        for _ in range(3):
            if not _ajustar_formas(copia, ultimo):
                raise ultimo
            try:
                return modelo.model_validate(copia)
            except ValidationError as nuevo:
                ultimo = nuevo
        raise ultimo
