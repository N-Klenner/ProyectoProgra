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
    try:
        validado = modelo.model_validate(nuevo)
    except ValidationError as error:
        return artefacto, describir_error_validacion(error), []
    return validado.model_dump(mode="json"), [], campos
