"""La IA no anuncia que una etapa está completa si al programa le falta algo (T113).

En la prueba de Nico (21-11, Qwen 3.5 9B, Producto) el Entrevistador respondió «He registrado el nombre
provisional… La etapa Producto ahora está completa con todos los campos requeridos», y justo debajo
ThinkIT mostraba «A esta etapa le falta 1 punto» («Falta al menos un requisito funcional»). Quien dice si
una etapa está completa es el checklist del programa (`compuertas.pendientes`), no la IA.

Si a la etapa le falta algo, se quitan del mensaje las oraciones que la dan por completa o lista para
aprobar. El resto del mensaje (lo que se registró) queda igual. Si no falta nada, el mensaje no se toca.
Las frases son genéricas (de cualquier etapa y cualquier proyecto).
"""

from __future__ import annotations

import re
import unicodedata

MENSAJE_SI_NO_QUEDA_NADA = "Listo, lo registré."

_SUJETO = r"(la etapa|esta etapa|etapa|la especificacion|la definicion|el producto|todo|ya todo|el diseno|la propuesta)"
_COMPLETA = r"(complet[ao]s?|list[ao]s?|terminad[ao]s?|cerrad[ao]s?|finalizad[ao]s?)"

_PATRONES = [
    # «La etapa Producto ahora está completa», «todo quedó listo», «la especificación está terminada».
    re.compile(rf"\b{_SUJETO}\b[^.!?]{{0,40}}\b(esta|estan|queda|quedo|quedaron|quedan|ha quedado|se encuentra)\b"
               rf"( ahora| ya| practicamente| totalmente)? {_COMPLETA}\b"),
    # «con todos los campos requeridos», «todos los puntos están definidos».
    re.compile(r"\btodos los (campos|puntos|datos|elementos) (requeridos|necesarios|obligatorios|minimos)\b"),
    re.compile(r"\btodos los (campos|puntos|elementos)\b[^.!?]{0,30}\b(estan|quedaron|quedan|ya estan) "
               r"(complet|definid|cubiert|list)"),
    # «lista para aprobar», «puedes aprobar la etapa», «podemos pasar a la siguiente etapa».
    re.compile(r"\blist[ao]s? para (aprobar|aprobarse|ser aprobad|avanzar|pasar|la siguiente|el siguiente)"),
    re.compile(r"\b(ya )?(puedes|podemos|se puede) (aprobar|avanzar|pasar a la siguiente)"),
    # «ya no falta nada», «no quedan puntos pendientes».
    re.compile(r"\b(ya )?no (falta|faltan|queda|quedan) (nada|ningun|ninguna|puntos|campos|preguntas|pendientes)"),
]

# Una oración termina en «.», «!» o «?» seguidos de un espacio o del final, o en un salto de línea. T137 (error 8 de la
# corrida de la lavandería): antes terminaba en cualquier punto, y al quitar una afirmación falsa el corte cayó en el
# punto de «docker-compose.prod.yml»; el mensaje quedó empezando con «prod.yml en la estructura…». Un punto pegado a
# la palabra siguiente (archivos, versiones, «1.5», «p.ej») no corta la oración.
_ORACION = re.compile(r"(?:[^.!?\n]|[.!?]+(?=[^\s.!?]))+(?:[.!?]+|\n+|$)[ \t]*\n*|[.!?\n]+")


def _simple(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sin_tildes.lower().split())


def afirma_completa(oracion: str) -> bool:
    texto = _simple(oracion)
    return any(p.search(texto) for p in _PATRONES)


def quitar_falsa_completitud(mensaje: str, faltas: list[str]) -> tuple[str, list[str]]:
    """Devuelve (mensaje corregido, oraciones quitadas). Sin faltas no cambia nada."""
    if not faltas or not (mensaje or "").strip():
        return mensaje, []
    quedan, quitadas = [], []
    for oracion in _ORACION.findall(mensaje):
        (quitadas if afirma_completa(oracion) else quedan).append(oracion)
    if not quitadas:
        return mensaje, []
    limpio = "".join(quedan).strip()
    return (limpio or MENSAJE_SI_NO_QUEDA_NADA), [o.strip() for o in quitadas]


# T127: «Agregué preguntas sobre nombre del producto, alcance MVP y recorrido principal» cuando la IA no mandó
# ninguna pregunta. El usuario veía otra pregunta (la del programa) y el mensaje no calzaba con la pantalla.
_ANUNCIA_PREGUNTAS = re.compile(
    r"\b(agregue|agrego|anadi|anado|sume|sumo|deje|dejo|hice|hago|prepare|preparo|formule|incluyo|inclui|"
    r"te (hare|dejo|hago))\b[^.!?]{0,40}\bpreguntas?\b"
)


def quitar_preguntas_no_hechas(mensaje: str, preguntas_de_la_ia: int) -> tuple[str, list[str]]:
    """Si la IA no mandó ninguna pregunta nueva, quita las oraciones que dicen que agregó preguntas.
    Devuelve (mensaje corregido, oraciones quitadas). Con alguna pregunta de la IA no cambia nada."""
    if preguntas_de_la_ia or not (mensaje or "").strip():
        return mensaje, []
    quedan, quitadas = [], []
    for oracion in _ORACION.findall(mensaje):
        (quitadas if _ANUNCIA_PREGUNTAS.search(_simple(oracion)) else quedan).append(oracion)
    if not quitadas:
        return mensaje, []
    limpio = "".join(quedan).strip()
    return (limpio or MENSAJE_SI_NO_QUEDA_NADA), [o.strip() for o in quitadas]


# T132: «Registré el nombre, el resumen, el problema y el contexto» cuando el programa no guardó nada (informe de
# un compañero, 21-11, proyecto EventoTruck): los cuatro cambios se descartaron y «Lo definido» seguía «Sin
# definir». Si en el turno no quedó guardado ningún cambio, se quitan las oraciones en que la IA dice que registró,
# anotó, guardó o actualizó algo. Lo que sí quedó guardado se muestra aparte, con su valor, bajo el mensaje.
_AFIRMA_REGISTRO = re.compile(
    r"\b(registre|he registrado|hemos registrado|registramos|anote|he anotado|guarde|he guardado|"
    r"actualice|he actualizado|agregue|he agregado|anadi|he anadido|incorpore|tome nota|deje registrad\w*|"
    r"queda registrad\w*|quedan registrad\w*|quedo registrad\w*|quedaron registrad\w*|"
    r"queda anotad\w*|quedo anotad\w*|quedaron anotad\w*|ya esta registrad\w*|ya estan registrad\w*|"
    # T137: la corrida de la lavandería (22-11) mostró 8 mensajes «Corregí…», «Cambié…», «Eliminé…»,
    # «Restauré EP-01 a EP-09», «He reconstruido la API» con el cambio descartado. Ninguno de esos verbos estaba
    # en la lista de T132, así que el mensaje quedaba intacto.
    # Las formas «cambié», «eliminé»… sin tilde son iguales al subjuntivo («que el vecino cambie»): esas se buscan
    # con su tilde en _AFIRMA_CON_TILDE. Aquí solo las que no se confunden.
    r"corregi|repuse|rehice|reconstrui|reescribi|"
    r"he (corregido|cambiado|modificado|eliminado|quitado|borrado|sacado|restaurado|repuesto|reemplazado|"
    r"ajustado|reconstruido|rehecho|completado|incluido|sumado|definido|reescrito|renombrado|reorganizado|"
    r"unido|separado|movido|creado|incorporado|dejado|puesto)|"
    r"(queda|quedo|quedan|quedaron|ya esta|ya estan) (corregid|cambiad|actualizad|guardad|definid|incluid|"
    r"eliminad|restaurad|agregad|anadid)\w*|"
    # T179 (ensayo 5 Salud Familiar, 5-dic): «…y se agregó una prueba de borde para las cuentas de cuidador» con
    # la prueba descartada (su origen no se pudo verificar). La forma impersonal no estaba en la lista, así que
    # el mensaje no llevaba el aviso de lo que no se guardó.
    r"se (agrego|agregaron|anadio|anadieron|incluyo|incluyeron|corrigio|corrigieron|quito|quitaron|cambio|"
    r"cambiaron|ajusto|ajustaron|registro|registraron|creo|crearon|elimino|eliminaron|actualizo|actualizaron|"
    r"modifico|modificaron|reemplazo|reemplazaron|completo|completaron|sumo|sumaron|guardo|guardaron))\b"
)


_AFIRMA_CON_TILDE = re.compile(
    r"(?<!\w)(cambié|modifiqué|eliminé|quité|borré|saqué|restauré|reemplacé|ajusté|completé|incluí|sumé|definí|"
    r"renombré|reorganicé|separé|moví|uní|dejé|puse|creé)(?!\w)"
)


def afirma_registro(oracion: str) -> bool:
    if _AFIRMA_CON_TILDE.search(oracion.lower()) and not re.search(r"\bpreguntas?\b", oracion.lower()):
        return True
    texto = _simple(oracion)
    # «Agregué una pregunta…» habla de la fila, no del artefacto (lo revisa quitar_preguntas_no_hechas).
    return bool(_AFIRMA_REGISTRO.search(texto)) and not re.search(r"\bpreguntas?\b", texto)


def quitar_registro_no_hecho(mensaje: str, hubo_cambios: bool) -> tuple[str, list[str]]:
    """Si el turno no guardó ningún cambio, quita las oraciones que dicen que se registró algo.
    Devuelve (mensaje corregido, oraciones quitadas). Si se guardó algo, no cambia nada."""
    if hubo_cambios or not (mensaje or "").strip():
        return mensaje, []
    quedan, quitadas = [], []
    for oracion in _ORACION.findall(mensaje):
        (quitadas if afirma_registro(oracion) else quedan).append(oracion)
    if not quitadas:
        return mensaje, []
    limpio = "".join(quedan).strip()
    return (limpio or MENSAJE_SIN_REGISTRO), [o.strip() for o in quitadas]


MENSAJE_SIN_REGISTRO = "Gracias. Esto todavía no quedó guardado en «Lo definido»."


def aviso_no_guardado(nombres: list[str]) -> str:
    """T137: la frase que se agrega al mensaje cuando la IA dice que cambió algo y una parte no quedó guardada.
    Queda escrita en la conversación (no solo en la nota del turno), así que se ve aunque se recargue la página
    o la respuesta llegue tarde (corte de Vercel a los 120 s)."""
    lista = ", ".join(dict.fromkeys(n for n in nombres if n))
    return (
        f"Ojo: no todo lo que digo arriba quedó guardado. No se guardó: {lista}. "
        "Revisa «Lo definido» y, si hace falta, pídemelo de nuevo con tus palabras."
    )


def afirma_cambios(mensaje: str) -> bool:
    return any(afirma_registro(o) for o in _ORACION.findall(mensaje or ""))
