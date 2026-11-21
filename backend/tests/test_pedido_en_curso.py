"""T124: mientras la IA trabaja, el resumen dice qué se pidió y lo que escribió el usuario.

Caso de Nico (21-11): creó un proyecto, ThinkIT empezó a leer la idea, fue a «Miembros» y volvió: el
mensaje «Idea inicial: …» ya no estaba y solo quedaba «ThinkIT sigue trabajando…». La interfaz lo sacaba
del pedido en curso de esa pestaña, que se pierde al salir de la página. Ahora la API lo devuelve en
`resumen.ocupado` (acción, etapa y mensaje), así que cualquier pestaña, una recarga u otro integrante lo ven.
"""

import pytest

from app.servicios import progreso

from conftest import agregar_miembro
from test_ideator import url
from test_inicio_conversacion import PRIMER_TURNO


@pytest.fixture(autouse=True)
def _limpio():
    progreso.reiniciar()
    yield
    progreso.reiniciar()


def _mirar_mientras_trabaja(ia, cliente, proyecto):
    """Durante la llamada a la IA, `cliente` pide el resumen como lo haría otra pestaña."""
    vistos = []
    original = ia.generar_json

    def espia(*args, **kwargs):
        vistos.append(cliente.get(url(proyecto, "/ideator")).json()["ocupado"])
        return original(*args, **kwargs)

    ia.generar_json = espia
    return vistos


def test_el_inicio_en_curso_muestra_la_idea_en_otra_pestana(ana, proyecto, ia):
    vistos = _mirar_mientras_trabaja(ia, ana, proyecto)
    ia.agregar(PRIMER_TURNO)
    assert ana.post(url(proyecto, "/ideator/iniciar")).status_code == 200
    ocupado = vistos[0]
    assert ocupado["accion"] == "iniciar"
    assert ocupado["etapa"] == "producto"
    assert ocupado["mensaje"] == "Idea inicial: Comparar precios de farmacias"
    # Es el mismo texto que queda guardado cuando la IA termina: la interfaz no ve un salto.
    mensajes = ana.get(url(proyecto, "/etapas/producto/mensajes")).json()
    assert mensajes[0]["contenido"] == ocupado["mensaje"]
    # Terminó: ya no hay pedido en curso.
    assert ana.get(url(proyecto, "/ideator")).json()["ocupado"] is None


def test_otro_integrante_ve_el_mensaje_que_se_esta_respondiendo(ana, beto, proyecto, ia):
    agregar_miembro(ana, beto, proyecto["id"], "viewer")
    vistos = _mirar_mientras_trabaja(ia, beto, proyecto)
    ia.agregar({"mensaje": "Entendido."})
    assert ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Es para adultos mayores"}).status_code == 200
    assert vistos[0]["por"] == "Ana"
    assert (vistos[0]["accion"], vistos[0]["etapa"], vistos[0]["mensaje"]) == ("mensaje", "producto", "Es para adultos mayores")


def test_responder_una_pregunta_deja_el_mismo_texto_que_se_guarda(ana, proyecto, ia):
    ia.agregar(PRIMER_TURNO)
    turno = ana.post(url(proyecto, "/ideator/iniciar")).json()
    codigo = turno["resumen"]["pregunta_en_pantalla"]
    vistos = _mirar_mientras_trabaja(ia, ana, proyecto)
    ia.agregar({"mensaje": "Anotado.", "preguntas_resueltas": [codigo]})
    r = ana.post(url(proyecto, f"/preguntas/{codigo}/responder"), json={"respuesta": "Público sin cuenta"})
    assert r.status_code == 200, r.text
    assert vistos[0]["accion"] == "responder"
    guardados = [m["contenido"] for m in ana.get(url(proyecto, "/etapas/producto/mensajes")).json() if m["rol"] == "usuario"]
    assert vistos[0]["mensaje"] == guardados[-1]
    assert vistos[0]["mensaje"].startswith(f"Respuesta a {codigo} (")


def test_una_propuesta_no_tiene_mensaje(ana, proyecto, ia):
    progreso.empezar(proyecto_id := __import__("uuid").UUID(proyecto["id"]), "datos", "propuesta_automatica")
    estado = progreso.estado(proyecto_id)
    # Antes de la primera llamada a la IA ya se sabe qué se pidió (sin intento ni tiempo esperado).
    assert estado == {"etapa": "datos", "accion": "propuesta_automatica", "mensaje": None}


def test_si_la_ia_falla_el_pedido_desaparece(ana, proyecto, ia):
    ia.agregar("x", "x", "x")
    assert ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}).status_code == 422
    assert ana.get(url(proyecto, "/ideator")).json()["ocupado"] is None
    assert progreso.estado(__import__("uuid").UUID(proyecto["id"])) == {}
