"""T105: un mensaje sin sentido recibe «Lo siento, no entendí…» y no deja nada registrado."""

from test_ideator import url
from test_respuestas_en_el_chat import PREGUNTA, _acciones, _con_pregunta_respondida, _pregunta


def test_mensaje_libre_sin_sentido(ana, proyecto, ia):
    r = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "adsada"})
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["entendido"] is False
    assert cuerpo["mensaje"].startswith("Lo siento, no entendí")
    assert cuerpo["campos_cambiados"] == [] and cuerpo["preguntas_nuevas"] == []
    assert ia.llamadas == []  # el filtro respondió sin gastar una llamada a la IA


def test_mensaje_coherente_se_entiende(ana, proyecto, ia):
    ia.agregar({"mensaje": "Hola, cuéntame la idea."})
    r = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "sí"})
    assert r.json()["entendido"] is True


def test_responder_sin_sentido_deja_la_pregunta_abierta(app, ana, proyecto, ia):
    ia.agregar(PREGUNTA)
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    r = ana.post(url(proyecto, "/preguntas/P-001/responder"), json={"respuesta": "asdasdasd"})
    assert r.status_code == 200, r.text
    assert r.json()["entendido"] is False
    assert _pregunta(ana, proyecto)["estado"] == "abierta"
    assert _acciones(app, proyecto, "pregunta_respondida") == []


def test_modificar_con_garabatos_no_cambia_la_respuesta(app, ana, proyecto, ia):
    _con_pregunta_respondida(ana, proyecto, ia)
    r = ana.put(url(proyecto, "/preguntas/P-001/respuesta"), json={"respuesta": "qwerty", "respuesta_anterior": "Android"})
    assert r.status_code == 200, r.text
    assert r.json()["entendido"] is False
    assert _pregunta(ana, proyecto)["respuesta"] == "Android"
    assert _acciones(app, proyecto, "respuesta_modificada") == []
