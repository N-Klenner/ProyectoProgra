"""El campo de un cambio tal como lo escribe un modelo chico (T137, error 4 de la corrida de la lavandería).

El encabezado del contexto dice «ETAPA ACTUAL: 2 de 7, Modelo de datos» y Qwen lo copió en el cambio: llegaron
`{"etapa": "2 de 7, Modelo de datos", "campo": "entidades"}` y `{"campo": "6.estructura_repositorio"}`. El programa
solo aceptaba la etapa con su nombre interno («datos»), así que los descartaba con «solo se modifica la etapa
actual» aunque la etapa ERA la actual. También llegó un campo «+» sin nombre en Pruebas.

Aquí se reconoce la etapa en cualquiera de esas formas (nombre interno, nombre visible, número de la etapa o el
encabezado completo) y se quita del campo. Un campo «+» sin nombre se asigna a la única lista de la etapa cuyos
elementos tienen la forma de lo que se mandó; si hay más de una posible, se descarta con un motivo claro.
Es genérico: no depende del rubro ni de un campo en particular.
"""

from __future__ import annotations

import re
import typing

from pydantic import BaseModel, ValidationError

from ideator.esquemas.comunes import NOMBRES_ETAPA, ORDEN_ETAPAS, Etapa
from ideator.orquestador.respaldo import normalizar

_NUMERO = re.compile(r"^(?:etapa\s+)?(\d)(?:\s+de\s+\d)?\b")


def etapa_de_texto(texto: str | None) -> Etapa | None:
    """«datos», «Modelo de datos», «2», «2 de 7, Modelo de datos», «Etapa 6» → la etapa; None si no es una etapa."""
    limpio = normalizar(texto or "")
    if not limpio:
        return None
    for etapa in ORDEN_ETAPAS:
        if limpio == etapa.value or limpio == normalizar(NOMBRES_ETAPA[etapa]):
            return etapa
    numero = _NUMERO.match(limpio)
    por_numero = ORDEN_ETAPAS[int(numero.group(1)) - 1] if numero and 1 <= int(numero.group(1)) <= len(ORDEN_ETAPAS) else None
    resto = limpio[numero.end():].strip() if numero else limpio
    por_nombre = next(
        (e for e in ORDEN_ETAPAS if resto and (resto == e.value or resto == normalizar(NOMBRES_ETAPA[e]))), None
    )
    if por_numero and por_nombre and por_numero != por_nombre:
        return None
    if numero and (not resto or por_nombre):
        return por_numero
    return por_nombre


def separar_etapa(campo: str, validos: set[str]) -> tuple[Etapa | None, str]:
    """Quita del campo una etapa antepuesta: «6.estructura_repositorio» → (arquitectura, «estructura_repositorio»).
    Si el campo ya empieza con un campo válido, no se toca (es una ruta como «convenciones.ruta_base»)."""
    texto = campo.strip()
    if texto.split(".")[0].rstrip("+").strip() in validos:
        return None, texto
    partes = texto.split(".")
    for corte in range(1, len(partes)):
        etapa = etapa_de_texto(".".join(partes[:corte]))
        resto = ".".join(partes[corte:]).strip()
        if etapa is not None and resto:
            return etapa, resto
    return None, texto


def _modelo_de_lista(anotacion) -> type[BaseModel] | None:
    if typing.get_origin(anotacion) is list:
        (item,) = typing.get_args(anotacion) or (None,)
        if isinstance(item, type) and issubclass(item, BaseModel):
            return item
    return None


def adivinar_lista(valor, modelo: type[BaseModel]) -> str | None:
    """El único campo lista de `modelo` cuyos elementos aceptan todo `valor` (un objeto o una lista de objetos)."""
    elementos = valor if isinstance(valor, list) else [valor]
    if not elementos or not all(isinstance(e, dict) for e in elementos):
        return None
    posibles = []
    for nombre, info in modelo.model_fields.items():
        item = _modelo_de_lista(info.annotation)
        if item is None:
            continue
        try:
            for elemento in elementos:
                item.model_validate(elemento)
        except ValidationError:
            continue
        posibles.append(nombre)
    return posibles[0] if len(posibles) == 1 else None
