"""T166 (ensayo 2 Salud Familiar, 4-dic): la Revisión decía «Antes de generar falta resolver una punto»."""
from ideator.preparacion.preparacion import _cantidad


def test_un_punto_y_una_pregunta():
    assert _cantidad(1, "punto", "puntos") == "un punto"
    assert _cantidad(1, "detalle técnico como supuesto", "detalles técnicos como supuestos") == "un detalle técnico como supuesto"
    assert _cantidad(1, "pregunta", "preguntas") == "una pregunta"
    assert _cantidad(3, "punto", "puntos") == "3 puntos"
