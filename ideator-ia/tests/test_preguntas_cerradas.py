"""T60: la IA ve las preguntas ya respondidas o descartadas de la etapa y no las repite."""

import json

from ideator.orquestador.cobertura import es_de_respaldo  # T107: la pregunta de cobertura no es de la IA
from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.prompts.constructor import MAX_PREGUNTAS_CERRADAS, contexto_proyecto


def _cerrar(pregunta, respuesta=None):
    pregunta.estado = EstadoPregunta.RESPONDIDA if respuesta else EstadoPregunta.DESCARTADA
    pregunta.respuesta = respuesta


def test_el_contexto_trae_las_cerradas_de_la_etapa(proyecto):
    _cerrar(proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Quiénes la usan?"), "Vecinos con cuenta")
    _cerrar(proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Tiene pagos?"))
    _cerrar(proyecto.agregar_pregunta(etapa=Etapa.DATOS, texto="¿Historial?"), "Sí")
    proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Nombre?")
    cerradas = contexto_proyecto(proyecto, Etapa.PRODUCTO)["preguntas_cerradas"]
    assert cerradas == [
        {"id": "P-001", "texto": "¿Quiénes la usan?", "estado": "respondida", "respuesta": "Vecinos con cuenta"},
        {"id": "P-002", "texto": "¿Tiene pagos?", "estado": "descartada"},
    ]


def test_se_limitan_a_las_mas_recientes(proyecto):
    for i in range(MAX_PREGUNTAS_CERRADAS + 5):
        _cerrar(proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto=f"Pregunta {i}"), "x" * 1000)
    cerradas = contexto_proyecto(proyecto, Etapa.PRODUCTO)["preguntas_cerradas"]
    assert len(cerradas) == MAX_PREGUNTAS_CERRADAS
    assert cerradas[-1]["texto"] == f"Pregunta {MAX_PREGUNTAS_CERRADAS + 4}"
    assert len(cerradas[0]["respuesta"]) == 300


def test_la_ia_recibe_las_cerradas_y_no_puede_repetirlas(orquestador, proyecto, falso):
    _cerrar(proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Quiénes la usan?"), "Vecinos")
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Quiénes la usan?", "bloqueante": False}]})
    resultado = orquestador.turno("hola")
    assert [q for q in resultado.preguntas_nuevas if not es_de_respaldo(q, proyecto)] == []
    enviado = falso.llamadas[0]["mensajes"][-1]["content"]
    contexto = json.loads(enviado.split("CONTEXTO DEL PROYECTO (JSON):\n")[1].split("\n\nMENSAJE DEL USUARIO")[0])
    assert contexto["preguntas_cerradas"][0]["respuesta"] == "Vecinos"
