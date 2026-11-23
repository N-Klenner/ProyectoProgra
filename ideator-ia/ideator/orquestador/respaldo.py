"""Respaldo de los cambios en las palabras del usuario (T65).

En la etapa Producto todo es una decisión del usuario: qué problema resuelve, para quién, qué incluye el
MVP. Los modelos chicos tienden a «completar» esos campos con lo que suena razonable, y lo inventado queda
como si el usuario lo hubiera dicho. Por eso cada cambio trae en "respaldo" una cita de lo que escribió el
usuario, y aquí se verifica que esa cita exista de verdad en sus textos. El cambio que no la trae, o que
cita algo que el usuario nunca escribió, se descarta antes de aplicarse.

La verificación es en código y no solo en el prompt porque un modelo de 9B no siempre obedece el prompt,
pero no puede hacer aparecer palabras que el usuario no escribió.
"""

from __future__ import annotations

import re
import unicodedata

from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.esquemas.respuestas import Cambio
from ideator.orquestador.aplicar import campo_base

# Etapas donde un cambio necesita respaldo. Las demás son técnicas: la IA las deduce de lo aprobado y
# deja sus decisiones como supuestos visibles (regla 3 del prompt).
ETAPAS_CON_RESPALDO = {Etapa.PRODUCTO}

# En el primer turno automático la IA solo lee la idea inicial. Únicamente estos campos pueden salir de
# una idea de pocas frases; el resto (usuarios, plataformas, MVP, requisitos...) se pregunta.
CAMPOS_INICIO = {"nombre_producto", "resumen", "problema", "contexto"}

# Una cita parafraseada se acepta si al menos esta fracción de sus palabras con contenido aparece en un
# mismo texto del usuario. Solo aplica a citas de 3 palabras con contenido o más; las más cortas
# («sí», «Android») tienen que aparecer tal cual.
COBERTURA_MINIMA = 0.8
PALABRAS_MINIMAS_PARAFRASIS = 3

# Mensaje que guarda Orquestador.responder: «Respuesta a P-001 («texto de la pregunta»): lo escrito».
# El texto de la pregunta lo escribió la IA, así que no cuenta como palabras del usuario.
_PREFIJO_RESPUESTA = re.compile(r"^Respuesta a P-\d+ \(«.*?»\):\s*", re.DOTALL)
def sin_prefijo_de_respuesta(mensaje: str) -> str:
    """El mensaje del usuario sin el encabezado «Respuesta a P-001 («…»): » que le pone `responder` (T117)."""
    return _PREFIJO_RESPUESTA.sub("", mensaje or "", count=1)


# Al modificar una respuesta (chat con tarjetas, T70+) se agrega la respuesta anterior: el usuario la está
# corrigiendo, así que tampoco respalda nada.
_NOTA_CORRECCION = re.compile(
    r"\n\n\(Corrijo mi respuesta anterior, que era «[\s\S]*»\. Actualiza lo que dependía de ella\.\)$"
)
_PREFIJO_IDEA = "Idea inicial:"
# Respuesta que deja el orquestador al cerrar sola una pregunta de la auditoría (T57): no la escribió nadie.
_CERRADA_SOLA = "Se cerró sola"

_VACIAS = {
    "para", "pero", "como", "porque", "cuando", "donde", "desde", "hasta", "sobre", "entre", "este",
    "esta", "esto", "estos", "estas", "tiene", "tengo", "quiero", "puede", "pueden", "debe", "deben",
    "todo", "todos", "cada", "otro", "otra", "muy", "mas", "menos", "solo", "tambien", "ser", "que",
    "los", "las", "una", "uno", "unos", "unas", "del", "con", "sin", "por", "son", "hay",
}


_NEGACIONES = {"no", "sin", "nunca", "ni", "tampoco", "ningun", "ninguna", "ninguno", "nada"}


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes y sin puntuación, para comparar citas sin exigir la misma ortografía."""
    sin_tildes = unicodedata.normalize("NFKD", texto)
    sin_tildes = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    return re.sub(r"\W+", " ", sin_tildes.lower()).strip()


def _palabras_con_contenido(texto_normalizado: str) -> list[str]:
    return [p for p in texto_normalizado.split() if len(p) >= 3 and p not in _VACIAS]


def texto_propio(mensaje: str) -> str:
    """Quita de un mensaje del usuario lo que no escribió él (el texto de la pregunta que responde)."""
    texto = _PREFIJO_RESPUESTA.sub("", mensaje, count=1)
    texto = _NOTA_CORRECCION.sub("", texto)
    if texto.startswith(_PREFIJO_IDEA):
        texto = texto[len(_PREFIJO_IDEA):]
    return texto.strip()


def textos_del_usuario(proyecto: Proyecto, mensaje_actual: str | None) -> list[str]:
    """Todo lo que el equipo escribió en el proyecto: la idea, sus mensajes, sus respuestas y el mensaje
    de este turno. Lo que el usuario dijo en una etapa anterior también respalda un cambio."""
    # T132: el nombre del proyecto también lo escribió el equipo. Antes no contaba: la IA citaba «EventoTruck»
    # (el nombre del proyecto) para nombre_producto, el cambio se descartaba y «Para aprobar» seguía pidiendo
    # el nombre del producto.
    textos = [proyecto.idea_inicial or "", proyecto.nombre or ""]
    textos += [texto_propio(m.contenido) for m in proyecto.mensajes if m.rol == "usuario"]
    textos += [
        p.respuesta for p in proyecto.preguntas
        if p.respuesta and p.estado == EstadoPregunta.RESPONDIDA and not p.respuesta.startswith(_CERRADA_SOLA)
    ]
    if mensaje_actual:
        textos.append(texto_propio(mensaje_actual))
    return [normalizar(t) for t in textos if t and t.strip()]


def esta_respaldado(cita: str | None, textos_normalizados: list[str]) -> bool:
    """True si la cita aparece en lo que escribió el usuario (tal cual o casi tal cual)."""
    cita_n = normalizar(cita or "")
    if not cita_n:
        return False
    con_espacios = f" {cita_n} "
    if any(con_espacios in f" {t} " for t in textos_normalizados):
        return True
    palabras = _palabras_con_contenido(cita_n)
    if not palabras:
        return False
    if len(palabras) < PALABRAS_MINIMAS_PARAFRASIS:
        # T127: una cita corta se acepta si TODAS sus palabras con contenido están en un mismo texto del
        # usuario y no agrega una negación que él no escribió. Qwen citó «solo celular» de la respuesta
        # «Desde el celular»: antes se exigía la cita exacta, el cambio se descartaba y el programa volvía a
        # preguntar lo que el usuario acababa de responder.
        negaciones = set(cita_n.split()) & _NEGACIONES
        for texto in textos_normalizados:
            presentes = set(texto.split())
            if all(p in presentes for p in palabras) and negaciones <= presentes:
                return True
        return False
    for texto in textos_normalizados:
        presentes = set(texto.split())
        if sum(p in presentes for p in palabras) / len(palabras) >= COBERTURA_MINIMA:
            return True
    return False


# T137 (error 3 de la corrida de la lavandería): «recorrido_principal: cita algo que el usuario no escribió» aunque el
# usuario lo había pedido con otras palabras, tres veces seguidas. Para corregir una lista, la IA reenvía la lista
# completa y cita ese valor completo (o lo parafrasea): la cita mezclaba pasos que el usuario dijo en otros mensajes
# y palabras de la IA («selecciona» por «elige»), y no alcanzaba el 80 % dentro de UN mismo texto. Ahora, si la cita
# no se encuentra, se revisa lo NUEVO del valor (lo que no estaba ya guardado): si sus palabras con contenido están
# en lo que escribió el equipo, el cambio se acepta. Lo que ya estaba guardado no necesita otra cita, y un cambio que
# solo quita o reordena no agrega nada que verificar. Un dato inventado sigue sin pasar: sus palabras no están en
# ningún texto del equipo.
COBERTURA_CONTENIDO = 0.75


def _raiz(palabra: str) -> str:
    """Comparación tolerante a plurales y conjugaciones: «notificaciones»/«notificación», «elige»/«elegir» no, pero
    «pedidos»/«pedido» sí."""
    return palabra[:5] if len(palabra) > 5 else palabra.rstrip("s")


def _textos_de(valor) -> list[str]:
    if isinstance(valor, str):
        return [valor]
    if isinstance(valor, dict):
        return [t for v in valor.values() for t in _textos_de(v)]
    if isinstance(valor, list):
        return [t for v in valor for t in _textos_de(v)]
    return []


def lo_nuevo(anterior, nuevo) -> list[str]:
    """Los textos de `nuevo` que no estaban en `anterior` (comparando sin tildes ni puntuación)."""
    ya = {normalizar(t) for t in _textos_de(anterior)}
    return [t for t in _textos_de(nuevo) if normalizar(t) and normalizar(t) not in ya]


def contenido_respaldado(anterior, nuevo, textos_normalizados: list[str]) -> bool:
    """True si lo nuevo del valor está en las palabras del equipo (ver COBERTURA_CONTENIDO)."""
    from ideator.orquestador.aplicar import _decodificar_si_es_json

    nuevos = lo_nuevo(anterior, _decodificar_si_es_json(nuevo))
    ya = {_raiz(p) for t in _textos_de(anterior) for p in _palabras_con_contenido(normalizar(t))}
    palabras = [p for t in nuevos for p in _palabras_con_contenido(normalizar(t)) if _raiz(p) not in ya]
    if not nuevos:
        return True  # quita, reordena o repite lo que ya estaba: no agrega nada que haya que respaldar
    if not palabras and any(_palabras_con_contenido(normalizar(t)) for t in nuevos):
        return True  # reordena palabras que ya estaban guardadas («Sistema asigna» → «asigna el sistema»)
    if not palabras:
        # Valores cortos sin palabras con contenido («Sí», «8», «Otro»): tienen que estar tal cual.
        return all(any(f" {normalizar(t)} " in f" {u} " for u in textos_normalizados) for t in nuevos if normalizar(t))
    del_equipo = {_raiz(p) for t in textos_normalizados for p in t.split()}
    return sum(_raiz(p) in del_equipo for p in palabras) / len(palabras) >= COBERTURA_CONTENIDO


def _valor_actual(actual: dict, campo: str):
    valor = actual
    for parte in [p for p in campo_base(campo).split(".") if p]:
        valor = valor.get(parte) if isinstance(valor, dict) else None
    return valor


def filtrar_cambios(
    destino: Etapa,
    cambios: list[Cambio],
    textos_normalizados: list[str],
    campos_permitidos: set[str] | None = None,
    actual: dict | None = None,
) -> tuple[list[Cambio], list[tuple[Cambio, str]]]:
    """Separa los cambios que se aplican de los que se descartan, con el motivo de cada descarte.

    `actual` (T137) es el artefacto antes del turno: con él se revisa lo nuevo del valor si la cita no aparece."""
    aceptados: list[Cambio] = []
    descartados: list[tuple[Cambio, str]] = []
    for cambio in cambios:
        raiz = campo_base(cambio.campo).split(".")[0]  # «seguridad+» (T115) es el campo «seguridad»
        if campos_permitidos is not None and raiz not in campos_permitidos:
            descartados.append((cambio, "la idea inicial no alcanza para definirlo: se pregunta"))
        elif (
            destino in ETAPAS_CON_RESPALDO
            and not esta_respaldado(cambio.respaldo, textos_normalizados)
            and not (
                actual is not None and campos_permitidos is None
                and contenido_respaldado(_valor_actual(actual, cambio.campo), cambio.valor, textos_normalizados)
            )
        ):
            motivo = "sin respaldo" if not (cambio.respaldo or "").strip() else "cita algo que el usuario no escribió"
            descartados.append((cambio, motivo))
        else:
            aceptados.append(cambio)
    return aceptados, descartados
