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


def filtrar_cambios(
    destino: Etapa,
    cambios: list[Cambio],
    textos_normalizados: list[str],
    campos_permitidos: set[str] | None = None,
) -> tuple[list[Cambio], list[tuple[Cambio, str]]]:
    """Separa los cambios que se aplican de los que se descartan, con el motivo de cada descarte."""
    aceptados: list[Cambio] = []
    descartados: list[tuple[Cambio, str]] = []
    for cambio in cambios:
        raiz = campo_base(cambio.campo).split(".")[0]  # «seguridad+» (T115) es el campo «seguridad»
        if campos_permitidos is not None and raiz not in campos_permitidos:
            descartados.append((cambio, "la idea inicial no alcanza para definirlo: se pregunta"))
        elif destino in ETAPAS_CON_RESPALDO and not esta_respaldado(cambio.respaldo, textos_normalizados):
            motivo = "sin respaldo" if not (cambio.respaldo or "").strip() else "cita algo que el usuario no escribió"
            descartados.append((cambio, motivo))
        else:
            aceptados.append(cambio)
    return aceptados, descartados
