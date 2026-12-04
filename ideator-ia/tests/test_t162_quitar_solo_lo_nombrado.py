"""T162: al pedir quitar un elemento, otro nombrado solo como referencia («duplicado de EP-29») no se borra."""
from ideator.esquemas.respuestas import Cambio
from ideator.orquestador.conservar import mantener_lo_definido

EPS = [{"id": f"EP-{i:02d}", "metodo": "GET", "ruta": f"/r{i}"} for i in (28, 29, 30, 38)]


def _ids(mensaje):
    cambio = Cambio(campo="endpoints", valor=[e for e in EPS if e["id"] in ("EP-28", "EP-30")])
    salida, _ = mantener_lo_definido({"endpoints": EPS}, [cambio], mensaje, solo_con_clave=True)
    return [e["id"] for e in salida[0].valor]


def test_la_referencia_se_mantiene():
    assert _ids("Quita EP-38 de la API: es un duplicado de EP-29. Las pantallas usan EP-29.") == ["EP-28", "EP-29", "EP-30"]
    assert _ids("Quita EP-38 porque hace lo mismo que EP-29") == ["EP-28", "EP-29", "EP-30"]


def test_se_quitan_los_nombrados():
    assert _ids("Elimina EP-29 y EP-38") == ["EP-28", "EP-30"]
