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

# T137 (error 2 de la corrida de la lavandería): en las etapas técnicas la lista anterior de palabras apagaba la
# protección para TODO el turno. «agrega la respuesta 403 en los que son solo para un rol» (por «solo») o «agrega el
# endpoint para cambiar el estado» (por «cambi…») dejaban que la IA reemplazara la lista entera, y se borraron EP-01 a
# EP-09 y tres de las cuatro tablas. En esas etapas un elemento solo se quita si el usuario lo nombra (su id o su
# nombre) y pide quitar algo, o si pide rehacer la lista completa.
_PIDE_QUITAR = re.compile(r"\b(quit\w*|elimin\w*|borr\w*|sac\w*|retir\w*|sobra\w*|reemplaz\w*|ya no|no va|no van)\b")
# T162 (Salud Familiar, 4-dic): «Quita EP-38 de la API: es un duplicado de EP-29» borró EP-38 y EP-29, porque bastaba
# con nombrar un elemento en un mensaje que pide quitar algo. Ahora solo cuenta lo que se nombra en la misma frase que
# el verbo de quitar y antes de que la frase pase a explicar el motivo o a lo que se queda.
_FIN_DE_LO_QUE_SE_QUITA = re.compile(
    r"\b(porque|ya que|pues|por ser|es un|es una|son|duplicad\w*|igual\w*|mismo|misma|en vez|en lugar|"
    r"deja\w*|manten\w*|conserv\w*|usa|usan|usar|queda\w*|sigue\w*|reemplaz\w* por|por el|por la)\b"
)


def _lo_que_se_pide_quitar(mensaje: str) -> str:
    """El trozo normalizado de cada frase que va desde «quita/elimina/…» hasta el motivo o el fin de la frase."""
    trozos = []
    for frase in re.split(r"[.;:\n()¿?!¡]", mensaje):
        frase_n = normalizar(frase)
        for verbo in _PIDE_QUITAR.finditer(frase_n):
            resto = frase_n[verbo.start():]
            fin = _FIN_DE_LO_QUE_SE_QUITA.search(resto, len(verbo.group(0)))
            trozos.append(resto[: fin.start()] if fin else resto)
    return " ".join(trozos)


_PIDE_TODO_DE_NUEVO = re.compile(
    r"\b(los demas|las demas|el resto|todo lo demas|desde cero|de cero|(quita|elimina|borra|reemplaza|rehace|rehaz)\w* todo|"
    r"todos los demas|todas las demas|deja solo|deja solamente|deja unicamente|solo deja)\b"
)

# Un elemento de texto se considera reenviado (aunque con otras palabras) si comparte esta fracción de sus
# palabras con contenido con algún elemento nuevo.
_PARECIDO = 0.6
# T159: fracción de palabras en común para considerar que un elemento con el mismo id sigue siendo el mismo.
_MISMO_TEMA = 0.3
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


def _mismo_elemento(viejo: dict, nuevo) -> bool:
    """T137: el mismo endpoint, tabla o pantalla aunque la IA le haya cambiado el id (mismo método y ruta, o mismo
    nombre). Así una propuesta que renumera no deja el elemento repetido."""
    if not isinstance(nuevo, dict):
        return False
    if viejo.get("metodo") and viejo.get("ruta"):
        return (str(viejo["metodo"]).upper(), normalizar(str(viejo["ruta"]))) == (
            str(nuevo.get("metodo", "")).upper(), normalizar(str(nuevo.get("ruta", ""))))
    nombre = normalizar(str(viejo.get("nombre") or ""))
    return bool(nombre) and nombre == normalizar(str(nuevo.get("nombre") or ""))


def _mismo_contenido(anterior: dict, nuevo: dict) -> bool:
    """El elemento sigue hablando de lo mismo (su nombre o descripción se parece a la anterior)."""
    a, b = _texto_de(anterior), _texto_de(nuevo)
    if a == str(anterior) or b == str(nuevo):
        return True  # sin texto con qué comparar: se trata como el mismo
    # Más laxo que _PARECIDO: una descripción reescrita del mismo requisito comparte pocas palabras, pero alguna.
    pa, pb = set(_palabras_con_contenido(normalizar(a))), set(_palabras_con_contenido(normalizar(b)))
    if not pa or not pb:
        return True
    comunes = len(pa & pb)
    return comunes / min(len(pa), len(pb)) >= _MISMO_TEMA


def _sigue(viejo, nuevos: list) -> bool:
    """El elemento `viejo` está en `nuevos`: mismo id o nombre, o (si es texto) con palabras parecidas."""
    clave = _clave(viejo)
    if clave is not None and any(_clave(n) == clave for n in nuevos):
        return True
    if isinstance(viejo, dict) and any(_mismo_elemento(viejo, n) for n in nuevos):
        return True
    if isinstance(viejo, str):
        return any(isinstance(n, str) and _parecidos(viejo, n) for n in nuevos)
    if isinstance(viejo, dict) and clave is None:
        return True  # sin id ni nombre no se puede saber cuál es: se respeta lo que hizo la IA
    return False


def _en_el_orden_de_antes(viejos: list, salida: list) -> list:
    """T137: lo que ya estaba conserva su lugar (EP-01 a EP-09 siguen primero) y lo nuevo va al final."""
    ordenada, usados = [], set()
    for viejo in viejos:
        for i, elemento in enumerate(salida):
            if i not in usados and (elemento is viejo or (isinstance(viejo, dict) and (
                (_clave(viejo) is not None and _clave(viejo) == _clave(elemento)) or _mismo_elemento(viejo, elemento)))):
                ordenada.append(elemento)
                usados.add(i)
                break
    return ordenada + [e for i, e in enumerate(salida) if i not in usados]


def _unir(
    viejos: list, nuevos: list, mensaje_n: str, ruta: str, mantenidos: list[str], solo_con_clave: bool = False,
    quitar_n: str | None = None,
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
        # En las etapas técnicas se habla de un elemento por su id o su nombre («EP-03», «usuarios»), y solo se quita
        # si además se pide quitar (T137): «agrega teléfono a vecinos» nombra la tabla, pero no pide borrarla.
        if solo_con_clave:
            referencias = [str(viejo.get(k)) for k in ("id", "nombre") if viejo.get(k)]
            zona = mensaje_n if quitar_n is None else quitar_n
            nombrado = any(f" {normalizar(r)} " in f" {zona} " or _mencionado(r, zona) for r in referencias)
            if _PIDE_QUITAR.search(zona) and nombrado:
                continue
        elif _mencionado(_texto_de(viejo), mensaje_n):
            continue
        salida.append(viejo)
        mantenidos.append(f"{ruta}: se mantuvo «{_texto_de(viejo)[:_MAX_AVISO]}» porque no pediste quitarlo")
    if solo_con_clave:
        return _en_el_orden_de_antes(viejos, salida)
    for i, elemento in enumerate(salida):
        if not isinstance(elemento, dict):
            continue
        clave = _clave(elemento)
        anterior = next((v for v in viejos if isinstance(v, dict) and clave is not None and _clave(v) == clave), None)
        if anterior is None:
            continue
        if not _mismo_contenido(anterior, elemento):
            # T159 (Salud Familiar, 4-dic): la IA renumeró los requisitos (RF-01 era «Historial» y pasó a ser
            # «Cuenta y perfiles»). Con el mismo id, los criterios de la otra cosa se pegaban al requisito nuevo:
            # RF-01 quedó con los 4 criterios del historial y RF-02 con los 6 de la cuenta. Si con el mismo id
            # ahora es otra cosa, no se le pegan las listas de lo anterior.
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
    mensaje_n = normalizar(texto_propio(mensaje_usuario or ""))
    if solo_con_clave:
        # T137: en las etapas técnicas no hay una palabra que apague la protección de todo el turno (ver _PIDE_QUITAR).
        if _PIDE_TODO_DE_NUEVO.search(mensaje_n):
            return cambios, []
    else:
        # Modificar una respuesta (T70) es corregirla: lo que dependía de la respuesta anterior se puede quitar.
        if _NOTA_CORRECCION.search(mensaje_usuario or ""):
            return cambios, []
        if _PIDE_CAMBIO.search(mensaje_n):
            return cambios, []
    salida: list[Cambio] = []
    mantenidos: list[str] = []
    for cambio in cambios:
        nombre = campo_base(cambio.campo)
        actual = artefacto.get(nombre) if "." not in nombre else None
        valor = _decodificar_si_es_json(cambio.valor)
        if isinstance(actual, list) and actual and isinstance(valor, dict) and all(isinstance(e, dict) for e in actual):
            # T137: la IA mandó UN elemento (un objeto) donde va la lista. Antes el ajuste de forma de T109 lo
            # convertía en una lista de un solo elemento y reemplazaba la lista entera («quedaron solo pedidos»).
            # Es un elemento: se agrega o reemplaza al de su mismo id o nombre, como con «campo+».
            salida.append(cambio.model_copy(update={"campo": f"{nombre}{SUFIJO_AGREGAR}", "valor": [valor]}))
            continue
        if cambio.campo.strip().endswith((SUFIJO_AGREGAR, "-")) or not isinstance(actual, list) or not actual or not isinstance(valor, list):
            salida.append(cambio)
            continue
        quitar_n = _lo_que_se_pide_quitar(texto_propio(mensaje_usuario or "")) if solo_con_clave else None
        unido = _unir(actual, valor, mensaje_n, nombre, mantenidos, solo_con_clave, quitar_n)
        salida.append(cambio.model_copy(update={"valor": unido}) if unido != valor else cambio)
    return salida, mantenidos


def completar_propuesta(actual: dict, propuesta: dict) -> tuple[dict, list[str]]:
    """T137 (error 2): «Pedir una propuesta completa» reemplazaba el artefacto entero. Si el Constructor dejaba vacías
    las convenciones (ruta base, formato, error) o no reenviaba un endpoint, se perdían. Ahora un valor que la
    propuesta deja vacío no borra uno que ya estaba, y los elementos con id o nombre que la propuesta no trae se
    mantienen (con el mismo aviso «se mantuvo…», para que el usuario los quite si sobran). Devuelve
    (artefacto, avisos)."""
    avisos: list[str] = []

    def vacio(valor) -> bool:
        return valor is None or valor == "" or valor == [] or valor == {}

    def unir(antes, ahora, ruta: str):
        if vacio(ahora):
            return antes
        if isinstance(antes, dict) and isinstance(ahora, dict):
            return {**antes, **{k: unir(antes.get(k), v, f"{ruta}.{k}" if ruta else k) for k, v in ahora.items()}}
        if isinstance(antes, list) and isinstance(ahora, list) and antes:
            return _unir(antes, ahora, "", ruta, avisos, solo_con_clave=True)
        return ahora

    return unir(actual or {}, propuesta, ""), avisos
