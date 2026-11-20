"""T79: cada pantalla tiene una representación visual, aunque la IA no escriba un wireframe."""

from ideator.esquemas.artefactos import Pantalla
from ideator.esquemas.comunes import Etapa
from ideator.exportar import ANCHO_BOCETO, boceto_pantalla, renderizar
from ideator.orquestador.compuertas import pendientes


def _pantalla(**datos):
    base = {"id": "PANT-04", "nombre": "Resultados"}
    return Pantalla.model_validate({**base, **datos})


def test_boceto_dibuja_componentes_acciones_y_estados():
    texto = boceto_pantalla(_pantalla(
        roles=["Owner"],
        componentes=["Selector de orden: Precio / Distancia", "Lista de sucursales con precio y distancia"],
        acciones=[{"etiqueta": "Ver detalle", "endpoint": "EP-04", "navega_a": "PANT-05"}],
        estados_especiales=["Cargando", "Sin resultados"],
    ))
    assert "PANT-04 · Resultados" in texto
    assert "Visible para: Owner" in texto
    assert "▢ Selector de orden: Precio /" in texto
    assert "[ Ver detalle ] → PANT-05" in texto
    assert "Estados: Cargando; Sin resultados" in texto


def test_todas_las_lineas_tienen_el_mismo_ancho():
    texto = boceto_pantalla(_pantalla(componentes=["Un componente con un nombre largo que obliga a cortar en varias líneas"] * 2))
    anchos = {len(linea) for linea in texto.splitlines()}
    assert anchos == {ANCHO_BOCETO + 4}


def test_sin_componentes_lo_dice():
    assert "(sin componentes definidos)" in boceto_pantalla(_pantalla())


def test_pantalla_sin_componentes_ni_wireframe_es_pendiente(proyecto_completo):
    proyecto_completo.etapas[Etapa.FRONTEND].artefacto["pantallas"][0]["componentes"] = []
    assert "PANT-01 no tiene componentes: sin ellos su boceto queda vacío." in pendientes(proyecto_completo, Etapa.FRONTEND)
    proyecto_completo.etapas[Etapa.FRONTEND].artefacto["pantallas"][0]["wireframe"] = "+--+\n|  |\n+--+"
    assert not any("PANT-01 no tiene" in t for t in pendientes(proyecto_completo, Etapa.FRONTEND))


def test_documento_usa_el_wireframe_de_la_ia_o_el_boceto(proyecto_completo):
    pantallas = proyecto_completo.etapas[Etapa.FRONTEND].artefacto["pantallas"]
    pantallas[1]["wireframe"] = "+--------+\n| Mapa   |\n+--------+"
    texto = renderizar(proyecto_completo)["especificacion-producto.md"]
    assert "Boceto (armado con los componentes y acciones de la pantalla):" in texto
    assert "▢ Campo de búsqueda" in texto  # PANT-01: boceto automático
    assert "| Mapa   |" in texto  # PANT-02: el de la IA
    assert texto.count("```\n┌") == 1
