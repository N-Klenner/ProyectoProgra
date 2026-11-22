"""T131: la respuesta de un turno trae lo que quedó guardado de verdad, con su valor y en palabras de la persona."""

from test_ideator import url
from test_respuestas_en_el_chat import PREGUNTA


def test_el_turno_dice_lo_que_quedo_guardado(ana, proyecto, ia):
    ia.agregar(PREGUNTA, {"mensaje": "Anoté que es web.", "cambios": [{"campo": "plataformas", "respaldo": "Web", "valor": ["Web"]}]})
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    r = ana.post(url(proyecto, "/preguntas/P-001/responder"), json={"respuesta": "Web"})
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert {"tipo": "agregado", "texto": "Plataformas: agregó «Web»"} in cuerpo["cambios"]
    assert cuerpo["cambios_omitidos"] == 0


def test_si_no_se_guardo_nada_no_dice_que_registro(ana, proyecto, ia):
    ia.agregar({"mensaje": "Hola. Registré el contexto.", "cambios": [{"campo": "contexto", "respaldo": "en Marte", "valor": "Marte"}]})
    r = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    cuerpo = r.json()
    assert cuerpo["cambios"] == [] and "Registré" not in cuerpo["mensaje"]
    mensajes = ana.get(url(proyecto, "/etapas/producto/mensajes")).json()
    assert "Registré" not in mensajes[-1]["contenido"]
