"""Lo que el usuario ya definió no se borra si no pidió quitarlo (T133).

Informe de un compañero (21-11, proyecto EventoTruck): el Historial mostraba que la IA había quitado los
objetivos «Gestionar sus reservas» y «Confirmar o rechazar reservas» de un tipo de usuario sin que nadie lo
pidiera. Pasa porque un cambio con el nombre del campo tal cual (sin «+», T115) REEMPLAZA la lista completa, y
un modelo chico a veces reenvía la lista con menos elementos de los que tenía (los olvida, no los quita).

En la etapa Producto, donde todo lo decide el usuario, un elemento que ya estaba y que la IA no reenvió se
mantiene, salvo que el mensaje del usuario pida quitar o cambiar algo («quita», «saca», «solo», «en vez de»,
«ya no»...) o hable de ese elemento. Lo mismo dentro de cada elemento (los objetivos de un tipo de usuario, los
criterios de un requisito). Lo mantenido se avisa en el chat para que el usuario lo quite si de verdad sobra.

T136: en las etapas técnicas pasa lo mismo con los endpoints, pantallas, entidades y servicios (caso
TaskFlow AI, 22-11: quedó EP-08 solo y las pantallas seguían usando EP-02 y EP-03). Ahí solo se mantienen
los elementos con id o nombre: las listas de textos (seguridad, observabilidad) el Constructor las reescribe.

Es genérico: no depende del rubro ni de los nombres de los campos, solo de la forma (listas y elementos con id
o nombre).
"""

from __future__ import annotations

import re

from ideator.esquemas.respuestas import Cambio
from ideator.orquestador.aplicar import SUFIJO_AGREGAR, _clave, _decodificar_si_es_json, campo_base
from ideator.orquestador.respaldo import _NOTA_CORRECCION, _palabras_con_contenido, normalizar, texto_propio

# Palabras con que el usuario pide quitar, cambiar o acotar algo. Con cualquiera de ellas la IA puede reemplazar
# listas como hasta ahora (ante la duda se respeta lo que hizo la IA, como antes de T133).
_PIDE_CAMBIO = re.compile(
    r"\b(quit\w*|elimin\w*|borr\w*|sac\w*|retir\w*|sobra\w*|reemplaz\w*|cambi\w*|corrig\w*|correg\w*|"
    r"solo|solamente|unicamente|excepto|salvo|fuera|excluy\w*|en vez|en lugar|ya no|no va|no van|"
    r"ninguno|ninguna|nada de|tampoco|mejor)\b"
)

# Un elemento de texto se considera reenviado (aunque con otras palabras) si comparte esta fracción de sus
# palabras con contenido con algún elemento nuevo.
_PARECIDO = 0.6
_MAX_AVISO = 120


def _parecidos(a: str, b: str) -> bool:
    pa, pb = set(_palabras_con_contenido(normalizar(a))), set(_palabras_con_contenido(normalizar(b)))
    if not pa or not pb:
        return normalizar(a) == normalizar(b)
    comunes = len(pa & pb)
    return comunes / len(pa) >= _PARECIDO or comunes / len(pb) >= _PARECIDO


def _mencionado(texto: str, mensaje_normalizado: str) -> bool:
    """El usuario habló de este elemento en su mensaje (puede estar pidiendo quitarlo)."""
    palabras = _palabras_con_contenido(normalizar(texto))
    if not palabras or not mensaje_normalizado:
        return False
    presentes = set(mensaje_normalizado.split())
    return sum(p in presentes for p in palabras) / len(palabras) >= 0.5


def _texto_de(elemento) -> str:
    if isinstance(elemento, str):
        return elemento
    if isinstance(elemento, dict):
        for clave in ("nombre", "descripcion", "termino", "situacion", "criterio", "id"):
            if isinstance(elemento.get(clave), str) and elemento[clave].strip():
                return elemento[clave]
    return str(elemento)


def _sigue(viejo, nuevos: list) -> bool:
    """El elemento `viejo` está en `nuevos`: mismo id o nombre, o (si es texto) con palabras parecidas."""
    clave = _clave(viejo)
    if clave is not None and any(_clave(n) == clave for n in nuevos):
        return True
    if isinstance(viejo, str):
        return any(isinstance(n, str) and _parecidos(viejo, n) for n in nuevos)
    if isinstance(viejo, dict) and clave is None:
        return True  # sin id ni nombre no se puede saber cuál es: se respeta lo que hizo la IA
    return False


def _unir(
    viejos: list, nuevos: list, mensaje_n: str, ruta: str, mantenidos: list[str], solo_con_clave: bool = False
) -> list:
    """`nuevos` más los elementos de `viejos` que la IA no reenvió y que el usuario no mencionó. Dentro de los
    elementos que siguen, hace lo mismo con sus listas (objetivos, criterios...).

    Con `solo_con_clave` (etapas técnicas, T136) solo se mantienen elementos con id o nombre (un endpoint, una
    pantalla, una entidad, un servicio) y no se entra en sus listas internas."""
    salida = list(nuevos)
    for viejo in viejos:
        if solo_con_clave and (not isinstance(viejo, dict) or _clave(viejo) is None):
            continue
        if _sigue(viejo, nuevos):
            continue
        # En las etapas técnicas se habla de un elemento por su id o su nombre («EP-03», «usuarios»).
        referencia = str(viejo.get("id") or viejo.get("nombre") or "") if solo_con_clave else _texto_de(viejo)
        if _mencionado(referencia, mensaje_n):
            continue
        salida.append(viejo)
        mantenidos.append(f"{ruta}: se mantuvo «{_texto_de(viejo)[:_MAX_AVISO]}» porque no pediste quitarlo")
    if solo_con_clave:
        return salida
    for i, elemento in enumerate(salida):
        if not isinstance(elemento, dict):
            continue
        clave = _clave(elemento)
        anterior = next((v for v in viejos if isinstance(v, dict) and clave is not None and _clave(v) == clave), None)
        if anterior is None:
            continue
        copia = dict(elemento)
        for nombre, valor in anterior.items():
            if isinstance(valor, list) and valor and isinstance(copia.get(nombre), list):
                copia[nombre] = _unir(valor, copia[nombre], mensaje_n, ruta, mantenidos)
        salida[i] = copia
    return salida


def mantener_lo_definido(
    artefacto: dict, cambios: list[Cambio], mensaje_usuario: str | None, solo_con_clave: bool = False
) -> tuple[list[Cambio], list[str]]:
    """Devuelve (cambios ajustados, avisos «campo: se mantuvo «…» porque no pediste quitarlo»).

    Solo toca los cambios que reemplazan una lista completa (sin «+»). Si el mensaje del usuario pide quitar
    o cambiar algo, no toca nada."""
    # Modificar una respuesta (T70) es corregirla: lo que dependía de la respuesta anterior se puede quitar.
    if _NOTA_CORRECCION.search(mensaje_usuario or ""):
        return cambios, []
    mensaje_n = normalizar(texto_propio(mensaje_usuario or ""))
    if _PIDE_CAMBIO.search(mensaje_n):
        return cambios, []
    salida: list[Cambio] = []
    mantenidos: list[str] = []
    for cambio in cambios:
        nombre = campo_base(cambio.campo)
        actual = artefacto.get(nombre) if "." not in nombre else None
        valor = _decodificar_si_es_json(cambio.valor)
        if cambio.campo.strip().endswith(SUFIJO_AGREGAR) or not isinstance(actual, list) or not actual or not isinstance(valor, list):
            salida.append(cambio)
            continue
        unido = _unir(actual, valor, mensaje_n, nombre, mantenidos, solo_con_clave)
        salida.append(cambio.model_copy(update={"valor": unido}) if unido != valor else cambio)
    return salida, mantenidos
