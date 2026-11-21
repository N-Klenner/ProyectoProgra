"""Aplica los cambios que propone la IA sobre un artefacto y valida el resultado."""

from __future__ import annotations

import copy
import json
import re

from pydantic import BaseModel, ValidationError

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


def aplicar_cambios(
    artefacto: dict, cambios: list[Cambio], modelo: type[BaseModel]
) -> tuple[dict, list[str], list[str]]:
    """Devuelve (artefacto_nuevo, errores, campos_cambiados). Si hay errores, el artefacto no cambia."""
    nuevo = copy.deepcopy(artefacto)
    validos = set(modelo.model_fields)
    errores: list[str] = []
    campos: list[str] = []

    for cambio in cambios:
        partes = [p for p in cambio.campo.strip().split(".") if p]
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
            destino[partes[-1]] = _decodificar_si_es_json(cambio.valor)
            campos.append(cambio.campo)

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
