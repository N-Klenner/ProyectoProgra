"""T151: responder una contradicción en la Revisión borró 168 de las 169 pruebas (Salud Familiar, 4-dic-2026).

La IA mandó la prueba PR-33 corregida como un objeto suelto (no como lista). `combinar_casos` devolvía ese valor
tal cual y la lista entera de pruebas quedaba reemplazada por una sola prueba. Además, «quitar» en el texto de la
pregunta (escrito por ThinkIT) contaba como si el usuario hubiera pedido quitar pruebas.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import ORDEN_ETAPAS, EstadoEtapa, Etapa, Pregunta
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador, origen
from ideator.proveedores import ProveedorFalso

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0412.json").read_text(encoding="utf-8"))


def proyecto_en_revision() -> Proyecto:
    p = Proyecto.nuevo("Salud Familiar", DATOS["idea"])
    for etapa in ORDEN_ETAPAS[:-1]:
        p.guardar_artefacto(etapa, ARTEFACTOS[etapa].model_validate(DATOS[etapa.value]).model_dump(mode="json"), "fixture")
        p.etapas[etapa].estado = EstadoEtapa.APROBADA
    p.etapas[Etapa.REVISION].estado = EstadoEtapa.EN_CURSO
    p.etapa_actual = Etapa.REVISION
    return p


P031 = Pregunta(
    id="P-031", etapa=Etapa.REVISION, origen="contradiccion", opciones=["Vale lo anterior", "Vale lo nuevo"],
    texto="Contradicción: La prueba PR-33 espera un 403 para el titular, pero la descripción actual de EP-16 dice que "
          "el titular sí ve el historial. El resultado esperado debe revisarse.",
    motivo="Antes: «PR-33: 403; no se devuelve ningún examen». Ahora: «Lo ven el cuidador administrador, el colaborador "
           "y el titular». Cambiar el resultado esperado de PR-33 a 200 con el historial, o quitar la prueba.",
)
RESPUESTA = "Vale lo nuevo: PR-33 debe probar que el titular SÍ ve el historial (200 con sus exámenes)."


def _pr33_corregida() -> dict:
    caso = next(c for c in DATOS["pruebas"]["casos"] if c["id"] == "PR-33")
    return {**caso, "nombre": "Titular ve el historial de exámenes", "clase": "normal", "entonces": "200; lista paginada"}


@pytest.mark.parametrize("campo, valor", [
    ("casos", "objeto"), ("casos+", "objeto"), ("casos", "lista"), ("casos+", "lista"),
])
def test_responder_la_contradiccion_no_borra_las_demas_pruebas(campo, valor):
    p = proyecto_en_revision()
    p.preguntas.append(P031.model_copy())
    caso = _pr33_corregida()
    falso = ProveedorFalso([{"mensaje": "Listo", "cambios": [
        {"etapa": "pruebas", "campo": campo, "valor": caso if valor == "objeto" else [caso]}]}])
    Orquestador(p, falso).responder("P-031", RESPUESTA)
    casos = p.etapas[Etapa.PRUEBAS].artefacto["casos"]
    assert len(casos) == 169
    assert next(c for c in casos if c["id"] == "PR-33")["nombre"] == "Titular ve el historial de exámenes"


def _casos(*ids):
    return [{"id": i, "nombre": i} for i in ids]


def test_pedir_quitar_una_prueba_quita_solo_esa():
    actuales = _casos("PR-01", "PR-02", "PR-03", "PR-04")
    salida = origen.combinar_casos(actuales, _casos("PR-05"), True, "Quita la PR-03, está repetida, y agrega una de búsqueda")
    assert [c["id"] for c in salida] == ["PR-01", "PR-02", "PR-04", "PR-05"]


def test_pedir_quitar_sin_nombrar_y_la_ia_manda_la_lista_completa():
    actuales = _casos("PR-01", "PR-02", "PR-03", "PR-04")
    salida = origen.combinar_casos(actuales, _casos("PR-01", "PR-02", "PR-04"), True, "Quita la prueba repetida")
    assert [c["id"] for c in salida] == ["PR-01", "PR-02", "PR-04"]


def test_pedir_quitar_sin_nombrar_y_la_ia_manda_pocas_no_borra_el_resto():
    actuales = _casos(*[f"PR-{i:02d}" for i in range(1, 11)])
    salida = origen.combinar_casos(actuales, _casos("PR-03"), True, "Elimina lo que sobra")
    assert len(salida) == 10


def test_un_valor_que_no_es_prueba_no_borra_la_lista():
    actuales = _casos("PR-01", "PR-02")
    assert origen.combinar_casos(actuales, "texto suelto", False) == actuales
