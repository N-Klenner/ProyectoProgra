"""Diferencias entre dos versiones del artefacto de una etapa (T82).

Sirve para que el Historial muestre QUÉ cambió («agregó la entidad reserva», «cambió el tipo de
reserva.fecha: DATE → TIMESTAMPTZ») y para comparar dos versiones aprobadas de una etapa.

Es determinista y no depende del esquema de cada etapa: compara diccionarios. Las listas de elementos
se emparejan por su identificador estable (id, nombre, término, origen → destino…), así un cambio de
orden no aparece como cambio.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

MAX_CAMBIOS = 40
LARGO_VALOR = 70

# Nombre legible de los campos que no se leen bien solo cambiando "_" por espacio.
NOMBRES = {
    "mvp_incluye": "MVP incluye",
    "mvp_excluye": "MVP excluye",
    "requisitos_funcionales": "Requisitos funcionales",
    "reglas_negocio": "Reglas de negocio",
    "casos_borde": "Casos borde",
    "detalle_componentes": "Diseño de los componentes",
    "despliegue": "Servicios (Docker Compose)",
    "despliegue_produccion": "Despliegue a producción",
    "variables_entorno": "Variables de entorno",
    "riesgos_tecnicos": "Riesgos técnicos",
    "decisiones_finales": "Decisiones finales",
    "arquitectura_base": "Arquitectura base",
    "estados_especiales": "Estados especiales",
    "criterios_aceptacion": "Criterios de aceptación",
    "requiere_autenticacion": "Requiere autenticación",
    "cuerpo_ejemplo": "Cuerpo de ejemplo",
    "codigo_error": "Código de error",
    "navega_a": "Navega a",
    "tabla_intermedia": "Tabla intermedia",
    "nombre_producto": "Nombre del producto",
    "resultados_esperados": "Resultados esperados",
    "recorrido_principal": "Recorrido principal",
    "health_check": "Health check",
    "pk": "PK",
    "fk": "FK",
    "unico": "Único",
    "nulo": "Acepta nulo",
    "formato_error": "Formato de error",
    "ruta_base": "Ruta base",
    "depende_de": "Depende de",
    "explicacion": "Explicación",
    "autenticacion": "Autenticación",
    "descripcion": "Descripción",
    "proposito": "Propósito",
    "situacion": "Situación",
    "definicion": "Definición",
    "definiciones": "Definiciones",
    "termino": "Término",
    "donde": "Dónde",
    "ubicacion": "Ubicación",
    "validacion": "Validación",
    "decision": "Decisión",
    "version": "Versión",
    "tecnologia": "Tecnología",
    "librerias": "Librerías",
    "metodo": "Método",
    "codigo": "Código",
    "navegacion": "Navegación",
    "volumenes": "Volúmenes",
    "indices": "Índices",
}


class Cambio(BaseModel):
    tipo: Literal["agregado", "quitado", "modificado"]
    seccion: str
    elemento: str | None = None
    detalle: str | None = None
    texto: str


def nombre_campo(campo: str) -> str:
    return NOMBRES.get(campo, campo.replace("_", " ").capitalize())


def _corto(valor: Any) -> str:
    if valor is None or valor == "" or valor == []:
        return "(vacío)"
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    if isinstance(valor, list):
        texto = ", ".join(_corto(v) for v in valor)
    elif isinstance(valor, dict):
        texto = _etiqueta(valor) or "…"
    else:
        texto = " ".join(str(valor).split())
    return texto if len(texto) <= LARGO_VALOR else texto[: LARGO_VALOR - 1] + "…"


def _clave(elemento: Any) -> str | None:
    """Identificador estable de un elemento de lista, o None si no tiene."""
    if not isinstance(elemento, dict):
        return None
    for campo in ("id", "nombre", "termino", "tema", "situacion", "criterio", "capa", "etiqueta"):
        if elemento.get(campo):
            return str(elemento[campo])
    if elemento.get("origen") and elemento.get("destino"):
        return f"{elemento['origen']} → {elemento['destino']}"
    if elemento.get("desde") and elemento.get("hacia"):
        return f"{elemento['desde']} → {elemento['hacia']}"
    if elemento.get("codigo") is not None:
        return str(elemento["codigo"])
    if elemento.get("columnas"):
        return ", ".join(map(str, elemento["columnas"]))
    return None


def _etiqueta(elemento: Any) -> str:
    """Cómo se nombra un elemento en el texto: «EP-03 (GET /sucursales)», «reserva», «404»."""
    if not isinstance(elemento, dict):
        return _corto(elemento)
    clave = _clave(elemento) or ""
    if elemento.get("metodo") and elemento.get("ruta"):
        return f"{clave} ({elemento['metodo']} {elemento['ruta']})" if elemento.get("id") else f"{elemento['metodo']} {elemento['ruta']}"
    if elemento.get("id") and elemento.get("nombre"):
        return f"{elemento['id']} ({elemento['nombre']})"
    return clave


def _por_clave(lista: list) -> dict[str, Any] | None:
    """Indexa una lista por clave; None si algún elemento no tiene clave o hay claves repetidas."""
    indice: dict[str, Any] = {}
    for elemento in lista:
        clave = _clave(elemento)
        if clave is None or clave in indice:
            return None
        indice[clave] = elemento
    return indice


def _resumen_elemento(antes: dict, despues: dict) -> str:
    """Qué cambió dentro de un elemento, en una línea: «tipo: DATE → TIMESTAMPTZ; agregó el atributo «x»»."""
    partes: list[str] = []
    for campo in list(dict.fromkeys([*antes.keys(), *despues.keys()])):
        a, d = antes.get(campo), despues.get(campo)
        if a == d or (not a and not d):
            continue
        nombre = nombre_campo(campo).lower() if campo not in ("pk", "fk") else nombre_campo(campo)
        if isinstance(a, list) or isinstance(d, list):
            a, d = a or [], d or []
            indice_a, indice_d = _por_clave(a), _por_clave(d)
            if indice_a is not None and indice_d is not None and (a and isinstance(a[0], dict) or d and isinstance(d[0], dict)):
                agregados = [_etiqueta(indice_d[k]) for k in indice_d if k not in indice_a]
                quitados = [_etiqueta(indice_a[k]) for k in indice_a if k not in indice_d]
                cambiados = [k for k in indice_d if k in indice_a and indice_a[k] != indice_d[k]]
                detalle = []
                if agregados:
                    detalle.append("agregó " + ", ".join(f"«{x}»" for x in agregados))
                if quitados:
                    detalle.append("quitó " + ", ".join(f"«{x}»" for x in quitados))
                for k in cambiados:
                    detalle.append(f"cambió «{k}» ({_resumen_elemento(indice_a[k], indice_d[k])})")
                if detalle:
                    partes.append(f"{nombre}: {'; '.join(detalle)}")
            else:
                agregados = [x for x in d if x not in a]
                quitados = [x for x in a if x not in d]
                detalle = []
                if agregados:
                    detalle.append("agregó " + ", ".join(f"«{_corto(x)}»" for x in agregados))
                if quitados:
                    detalle.append("quitó " + ", ".join(f"«{_corto(x)}»" for x in quitados))
                partes.append(f"{nombre}: {'; '.join(detalle) or 'cambió el orden'}")
        elif isinstance(a, dict) or isinstance(d, dict):
            partes.append(f"{nombre}: {_resumen_elemento(a or {}, d or {})}")
        else:
            partes.append(f"{nombre}: {_corto(a)} → {_corto(d)}")
    return "; ".join(partes) or "cambió"


def _cambios_lista(seccion: str, antes: list, despues: list) -> list[Cambio]:
    indice_a, indice_d = _por_clave(antes), _por_clave(despues)
    cambios: list[Cambio] = []
    if indice_a is None or indice_d is None:
        # Listas de textos (MVP, restricciones…) o elementos sin identificador: se compara por valor.
        for valor in despues:
            if valor not in antes:
                cambios.append(Cambio(tipo="agregado", seccion=seccion, elemento=_corto(valor), texto=f"{seccion}: agregó «{_corto(valor)}»"))
        for valor in antes:
            if valor not in despues:
                cambios.append(Cambio(tipo="quitado", seccion=seccion, elemento=_corto(valor), texto=f"{seccion}: quitó «{_corto(valor)}»"))
        return cambios
    for clave, elemento in indice_d.items():
        if clave not in indice_a:
            etiqueta = _etiqueta(elemento)
            cambios.append(Cambio(tipo="agregado", seccion=seccion, elemento=etiqueta, texto=f"{seccion}: agregó «{etiqueta}»"))
        elif indice_a[clave] != elemento:
            etiqueta = _etiqueta(elemento)
            detalle = _resumen_elemento(indice_a[clave], elemento)
            cambios.append(Cambio(
                tipo="modificado", seccion=seccion, elemento=etiqueta, detalle=detalle,
                texto=f"{seccion}: cambió «{etiqueta}» ({detalle})",
            ))
    for clave, elemento in indice_a.items():
        if clave not in indice_d:
            etiqueta = _etiqueta(elemento)
            cambios.append(Cambio(tipo="quitado", seccion=seccion, elemento=etiqueta, texto=f"{seccion}: quitó «{etiqueta}»"))
    return cambios


def diferencias(antes: dict | None, despues: dict | None) -> list[Cambio]:
    """Cambios entre dos versiones de un artefacto, en el orden de sus campos."""
    antes, despues = antes or {}, despues or {}
    cambios: list[Cambio] = []
    for campo in list(dict.fromkeys([*despues.keys(), *antes.keys()])):
        a, d = antes.get(campo), despues.get(campo)
        if a == d or (not a and not d):
            continue
        seccion = nombre_campo(campo)
        if isinstance(a, list) or isinstance(d, list):
            cambios.extend(_cambios_lista(seccion, a or [], d or []))
        elif isinstance(a, dict) or isinstance(d, dict):
            for sub in list(dict.fromkeys([*(d or {}).keys(), *(a or {}).keys()])):
                va, vd = (a or {}).get(sub), (d or {}).get(sub)
                if va != vd and (va or vd):
                    texto = f"{seccion} › {nombre_campo(sub).lower()}: {_corto(va)} → {_corto(vd)}"
                    cambios.append(Cambio(tipo="modificado", seccion=seccion, elemento=nombre_campo(sub), detalle=f"{_corto(va)} → {_corto(vd)}", texto=texto))
        elif not a:
            cambios.append(Cambio(tipo="agregado", seccion=seccion, detalle=_corto(d), texto=f"{seccion}: definió «{_corto(d)}»"))
        elif not d:
            cambios.append(Cambio(tipo="quitado", seccion=seccion, detalle=_corto(a), texto=f"{seccion}: borró «{_corto(a)}»"))
        else:
            cambios.append(Cambio(
                tipo="modificado", seccion=seccion, detalle=f"{_corto(a)} → {_corto(d)}",
                texto=f"{seccion}: {_corto(a)} → {_corto(d)}",
            ))
    return cambios


def resumen(antes: dict | None, despues: dict | None, maximo: int = MAX_CAMBIOS) -> dict:
    """Lo que se guarda en el registro de auditoría: los primeros `maximo` cambios y cuántos quedaron fuera."""
    todos = diferencias(antes, despues)
    return {"cambios": [c.model_dump(exclude_none=True) for c in todos[:maximo]], "cambios_omitidos": max(0, len(todos) - maximo)}


def normalizar(etapa, artefacto: dict | None) -> dict:
    """Completa los valores por defecto con el esquema de la etapa, para que un campo omitido y uno
    con su valor por defecto no aparezcan como cambio. Si no valida, se compara tal cual."""
    from ideator.esquemas.artefactos import ARTEFACTOS

    if not artefacto:
        return {}
    try:
        return ARTEFACTOS[etapa].model_validate(artefacto).model_dump(mode="json")
    except Exception:  # un artefacto viejo o a medias igual se puede comparar
        return artefacto


def resumen_etapa(etapa, antes: dict | None, despues: dict | None, maximo: int = MAX_CAMBIOS) -> dict:
    return resumen(normalizar(etapa, antes), normalizar(etapa, despues), maximo)


def diferencias_etapa(etapa, antes: dict | None, despues: dict | None) -> list[Cambio]:
    return diferencias(normalizar(etapa, antes), normalizar(etapa, despues))
