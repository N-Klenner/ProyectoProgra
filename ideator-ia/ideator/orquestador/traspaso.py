"""Traspaso del Entrevistador al Constructor sin perder nada de lo que dijo el cliente (T108).

Pedido de Nico (21-11): «es imperativo que la comunicación entre entrevistador y constructor sea perfecta,
porque no puede perderse información digerida por el entrevistador en el trabajo del constructor».

Antes de T108, el agente de una etapa técnica veía lo aprobado (los campos que el Entrevistador llenó), los
supuestos y las preguntas cerradas DE ESA etapa. Lo que el cliente respondió o escribió en una etapa
anterior y que no quedó en un campo (por ejemplo «no quiero guardar la ubicación de nadie en el servidor»
dicho en Producto) no le llegaba: el Constructor podía suponer lo contrario.

Ahora el Constructor recibe en `decisiones_del_cliente`, palabra por palabra, todo lo que el cliente dijo en
las etapas anteriores a la que trabaja:
- cada pregunta respondida (también las contradicciones), con la respuesta guardada completa;
- cada mensaje libre del cliente, salvo los que ThinkIT no entendió (T105) y las instrucciones internas.
No se resume ni se recorta la lista: una respuesta guardada mide como máximo 1000 caracteres (lo que
guarda `Orquestador.responder`) y un mensaje libre se pasa entero hasta MAX_LARGO_MENSAJE.
"""

from __future__ import annotations

from ideator.esquemas.comunes import ORDEN_ETAPAS, EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto

MAX_LARGO_MENSAJE = 2000

# Mensajes del lado del usuario que no escribió el cliente: el registro de una respuesta (ya va con su
# pregunta), la idea inicial (va aparte en el contexto) y los pedidos de los botones.
_PREFIJOS_INTERNOS = ("Respuesta a P-", "Idea inicial:", "[", "(Corrijo mi respuesta")


def _no_entendidos(proyecto: Proyecto) -> set[int]:
    """Índices de los mensajes del usuario que ThinkIT respondió con «no entendí» (T105)."""
    try:
        from ideator.orquestador.entendimiento import MENSAJE_NO_ENTENDI
    except ImportError:  # pragma: no cover - sin T105
        return set()
    salida = set()
    for i, m in enumerate(proyecto.mensajes[:-1]):
        siguiente = proyecto.mensajes[i + 1]
        if m.rol == "usuario" and siguiente.rol == "asistente" and siguiente.contenido == MENSAJE_NO_ENTENDI:
            salida.add(i)
    return salida


def decisiones_del_cliente(proyecto: Proyecto, etapa: Etapa) -> list[dict]:
    """Todo lo que el cliente respondió o escribió en las etapas anteriores a `etapa`, en orden."""
    anteriores = set(ORDEN_ETAPAS[: ORDEN_ETAPAS.index(etapa)])
    salida: list[dict] = []
    for p in proyecto.preguntas:
        if p.etapa in anteriores and p.estado == EstadoPregunta.RESPONDIDA and (p.respuesta or "").strip():
            salida.append({"id": p.id, "etapa": p.etapa.value, "pregunta": p.texto, "respuesta": p.respuesta})
    ignorar = _no_entendidos(proyecto)
    for i, m in enumerate(proyecto.mensajes):
        texto = (m.contenido or "").strip()
        if m.rol != "usuario" or m.etapa not in anteriores or i in ignorar or not texto:
            continue
        if texto.startswith(_PREFIJOS_INTERNOS):
            continue
        salida.append({"etapa": m.etapa.value, "mensaje": texto[:MAX_LARGO_MENSAJE]})
    orden = {e.value: n for n, e in enumerate(ORDEN_ETAPAS)}
    return sorted(salida, key=lambda d: orden[d["etapa"]])  # estable: dentro de la etapa, el orden original
