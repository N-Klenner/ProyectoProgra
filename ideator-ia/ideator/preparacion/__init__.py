"""Módulo 5: preparación para generar.

Antes de producir los documentos se buscan las decisiones que la IA implementadora
tendría que inventar. Hay dos fuentes:

- Vacíos estructurales: campos que las plantillas necesitan y siguen vacíos (sin IA).
- Auditoría con IA: un prompt «auditor» lee toda la especificación y lista lo que falta definir.

Los vacíos se convierten en preguntas de la etapa Revisión. Solo se puede generar cuando
no quedan preguntas bloqueantes ni pendientes de las etapas, y la auditoría ya se hizo.

Desde T87 la auditoría con IA corre una sola vez (hasta que se reabra una etapa): responder sus
preguntas no la invalida, una segunda ejecución solo revisa sin IA lo estructural, las preguntas de la
Revisión tienen un tope y lo que quede sin responder se cierra como supuesto al generar.

Desde T116 la auditoría corre sola al entrar a la Revisión (`necesita_auditoria`), su resultado queda en el
chat y `estado_revision` da un solo estado (sin auditar, faltan, preguntas, lista) para el panel y el chat.
"""

from ideator.preparacion.preparacion import (
    MENSAJE_AUDITORIA_AUTOMATICA,
    MENSAJE_AUDITORIA_PEDIDA,
    EstadoRevision,
    Punto,
    estado_revision,
    necesita_auditoria,
    puntos_para_generar,
    ResultadoPreparacion,
    Vacio,
    auditoria_hecha,
    cerrar_con_supuestos,
    preguntas_de_la_revision,
    es_pregunta_estructural,
    preguntas_estructurales_resueltas,
    problemas_para_generar,
    revisar_con_ia,
    vacios_estructurales,
)

__all__ = [
    "MENSAJE_AUDITORIA_AUTOMATICA",
    "MENSAJE_AUDITORIA_PEDIDA",
    "EstadoRevision",
    "Punto",
    "estado_revision",
    "necesita_auditoria",
    "puntos_para_generar",
    "ResultadoPreparacion",
    "Vacio",
    "auditoria_hecha",
    "cerrar_con_supuestos",
    "preguntas_de_la_revision",
    "es_pregunta_estructural",
    "preguntas_estructurales_resueltas",
    "problemas_para_generar", "revisar_con_ia", "vacios_estructurales"]
