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


def _ajustar_formas(datos: dict, error: ValidationError) -> list[str]:
    """Corrige en `datos` los errores de forma ajustables. Devuelve la ruta de cada ajuste ([] si ninguno)."""
    ajustes = []
    for detalle in error.errors():
        if detalle["type"] not in _TIPOS_TEXTO | _TIPOS_LISTA or not detalle["loc"]:
            continue
        contenedor, ruta = datos, list(detalle["loc"])
        try:
            for paso in ruta[:-1]:
                contenedor = contenedor[paso]
            actual = contenedor[ruta[-1]]
        except (KeyError, IndexError, TypeError):
            continue
        if detalle["type"] in _TIPOS_TEXTO and isinstance(actual, (dict, list, int, float, bool)):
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
_CLAVES_ELEMENTO = ("id", "nombre", "capa", "tema", "termino", "ruta")


def campo_base(campo: str) -> str:
    """El nombre del campo sin el «+» de agregar (T115): «seguridad+» → «seguridad»."""
    return campo.strip().rstrip(SUFIJO_AGREGAR).strip()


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


def aplicar_uno_por_uno(
    artefacto: dict, cambios: list[Cambio], modelo: type[BaseModel]
) -> tuple[dict, list[tuple[Cambio, str]], list[str]]:
    """Aplica los cambios de a uno: el que no se puede aplicar se descarta con su motivo y los demás se
    guardan (T115). Antes un solo cambio con error hacía repetir el turno entero, y con un modelo local cada
    intento toma minutos. Devuelve (artefacto_nuevo, descartados, campos_cambiados)."""
    actual, descartados, campos = artefacto, [], []
    for cambio in cambios:
        nuevo, errores, cambiados = aplicar_cambios(actual, [cambio], modelo)
        if errores:
            descartados.append((cambio, "; ".join(errores)[:300]))
        else:
            actual = nuevo
            campos.extend(c for c in cambiados if c not in campos)
    return actual, descartados, campos


def aplicar_cambios(
    artefacto: dict, cambios: list[Cambio], modelo: type[BaseModel]
) -> tuple[dict, list[str], list[str]]:
    """Devuelve (artefacto_nuevo, errores, campos_cambiados). Si hay errores, el artefacto no cambia."""
    nuevo = copy.deepcopy(artefacto)
    validos = set(modelo.model_fields)
    errores: list[str] = []
    campos: list[str] = []

    for cambio in cambios:
        agregar = cambio.campo.strip().endswith(SUFIJO_AGREGAR)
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
            if agregar and (isinstance(existente, list) or (existente is None and isinstance(valor, list))):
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
