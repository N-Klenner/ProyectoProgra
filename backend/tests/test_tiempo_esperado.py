"""T115: el indicador muestra en qué intento va la IA y cuánto tardaron los pedidos anteriores (medido)."""

import logging
import uuid

import pytest
from sqlalchemy import update

from app.modelos import ahora
from app.modelos_ideator import EstadoIdeator
from app.servicios import progreso

from test_ideator import url


@pytest.fixture(autouse=True)
def _limpio():
    progreso.reiniciar()
    yield
    progreso.reiniciar()


def test_mientras_la_ia_trabaja_se_sabe_el_intento(app, ana, proyecto, ia):
    pid = uuid.UUID(proyecto["id"])
    vistos = []
    original = ia.generar_json

    def espia(*args, **kwargs):
        if args[3] != "consulta_cobertura":  # T129: la consulta corta de cobertura no es un intento del turno
            vistos.append(progreso.estado(pid))
        return original(*args, **kwargs)

    ia.generar_json = espia
    ia.agregar("no es JSON", {"mensaje": "Ahora sí."})
    assert ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}).status_code == 200
    assert [(v["tipo"], v["intento"], v["intentos"]) for v in vistos] == [("conversacion", 1, 3), ("conversacion", 2, 3)]
    assert vistos[0]["estimado_segundos"] is None and vistos[0]["muestras"] == 0  # sin mediciones no se inventa
    assert progreso.estado(pid) == {}  # terminó: ya no hay pedido en curso


def test_el_tiempo_esperado_sale_de_los_pedidos_anteriores(app, ana, proyecto, ia):
    ia.agregar({"mensaje": "Uno."})
    assert ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}).status_code == 200
    segundos, muestras = progreso.estimado("conversacion", "producto")
    assert segundos is not None and muestras == 1
    # Otra etapa sin mediciones propias usa las del mismo tipo de pedido.
    assert progreso.estimado("conversacion", "arquitectura")[1] == 1
    assert progreso.estimado("propuesta", "arquitectura") == (None, 0)


def test_un_pedido_fallido_no_cuenta_como_medicion(app, ana, proyecto, ia):
    ia.agregar("x", "x", "x")
    assert ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}).status_code == 422
    assert progreso.estimado("conversacion", "producto") == (None, 0)


def test_el_resumen_lleva_el_intento_y_el_tiempo_esperado(app, ana, proyecto):
    yo = uuid.UUID(ana.get("/auth/me").json()["id"])
    pid = uuid.UUID(proyecto["id"])
    ana.get(url(proyecto, "/ideator"))
    for _ in range(3):  # tres conversaciones anteriores medidas
        progreso.empezar(pid, "arquitectura")
        progreso.intento(pid, 1, 3, "respuesta_turno")
        progreso.terminar(pid, True)
    with app.state.fabrica_sesiones() as db:
        db.execute(update(EstadoIdeator).values(ocupado_desde=ahora(), ocupado_por=yo))
        db.commit()
    progreso.empezar(pid, "arquitectura")
    progreso.intento(pid, 2, 3, "respuesta_turno")
    ocupado = ana.get(url(proyecto, "/ideator")).json()["ocupado"]
    assert ocupado["tipo"] == "conversacion" and ocupado["intento"] == 2 and ocupado["intentos"] == 3
    assert ocupado["muestras"] == 3 and ocupado["estimado_segundos"] is not None


def test_cada_pedido_deja_una_linea_con_lo_medido(app, ana, proyecto, ia):
    registros = []

    class Junta(logging.Handler):
        def emit(self, record):
            registros.append(record.getMessage())

    registro = logging.getLogger("ideator")
    junta, nivel, apagado = Junta(), registro.level, registro.disabled
    registro.addHandler(junta)
    registro.setLevel(logging.INFO)
    registro.disabled = False  # las pruebas de migraciones (fileConfig de Alembic) lo dejan apagado
    try:
        ia.agregar({"mensaje": "Listo."})
        ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    finally:
        registro.removeHandler(junta)
        registro.setLevel(nivel)
        registro.disabled = apagado
    lineas = [m for m in registros if m.startswith("IA terminó")]
    assert lineas and "respuesta_turno intento 1" in lineas[0]
    # T129: la fila quedó vacía con Producto sin datos: también se mide la consulta corta de cobertura.
    # T137 (error 13): la consulta de cobertura respondió sin pregunta, así que hay una segunda para la orientación.
    assert "3 llamada(s)" in lineas[0] and "consulta_cobertura intento 1" in lineas[0]
