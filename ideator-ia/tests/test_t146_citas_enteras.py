"""T146: en un proyecto grande, lo que las pruebas citan llega entero a la IA.

Caso Salud Familiar (4-dic): el contexto de Pruebas se acortaba al nivel 3 y los criterios de RF-06 llegaban
cortados con «…»; la IA dijo que no podía citarlos sin cambiarlos y dejó sin prueba el enlace QR.
"""

from __future__ import annotations

from ideator.prompts.constructor import acortar_contexto

LARGO = "El enlace del resumen expira exactamente a las 24 horas desde que se genera y se puede revocar antes; " * 4


def _contexto():
    return {
        "fuentes_de_pruebas": [
            {"id": "RF-06", "tipo": "requisito", "citables": [LARGO]},
            {"id": "RN-03", "tipo": "regla", "citables": [LARGO]},
            {"id": "EP-07", "tipo": "endpoint", "citables": [LARGO]},
        ],
        "artefacto_actual": {"enfoque": LARGO},
    }


def test_las_fuentes_de_producto_no_se_cortan():
    for nivel in (3, 4, 5):
        c = acortar_contexto(_contexto(), nivel)
        fuentes = {f["id"]: f for f in c["fuentes_de_pruebas"]}
        assert fuentes["RF-06"]["citables"] == [LARGO]
        assert fuentes["RN-03"]["citables"] == [LARGO]
        assert fuentes["EP-07"]["citables"][0].endswith("…")  # lo de otras etapas sí se acorta
        assert c["artefacto_actual"]["enfoque"].endswith("…")


def test_sin_fuentes_el_recorte_sigue_igual():
    c = acortar_contexto({"artefacto_actual": {"enfoque": LARGO}}, 3)
    assert len(c["artefacto_actual"]["enfoque"]) == 240
