"""T149: cambios que la IA manda con otra forma en la Revisión (caso Salud Familiar, 4-dic).

- «{"campo": "api", "valor": {"endpoints": [EP-41]}}»: se descartaba y EP-41 seguía igual.
- «decisiones_finales: ["tema: decisión"]»: texto donde va un objeto, también se descartaba.
"""

from __future__ import annotations

from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoRevision
from ideator.esquemas.respuestas import Cambio
from ideator.orquestador.aplicar import aplicar_cambios, aplicar_uno_por_uno


def _ep(i, descripcion="x"):
    return {"id": f"EP-{i:02d}", "metodo": "GET", "ruta": f"/r{i}", "descripcion": descripcion}


def test_envoltorio_con_el_nombre_de_la_etapa_se_abre_sin_borrar_lo_demas():
    actual = {"convenciones": {"ruta_base": "/api/v1", "formato_error": "JSON"}, "endpoints": [_ep(1), _ep(2), _ep(3)]}
    cambio = Cambio(campo="api", valor={"endpoints": [_ep(2, "Sin cuerpo; usa la clave interna.")],
                                        "convenciones": {"autenticacion": "Bearer"}})
    nuevo, errores, campos = aplicar_cambios(actual, [cambio], ArtefactoApi)
    assert errores == []
    assert [e["id"] for e in nuevo["endpoints"]] == ["EP-01", "EP-02", "EP-03"]
    assert nuevo["endpoints"][1]["descripcion"] == "Sin cuerpo; usa la clave interna."
    assert nuevo["convenciones"]["ruta_base"] == "/api/v1" and nuevo["convenciones"]["autenticacion"] == "Bearer"


def test_un_campo_que_no_existe_sigue_siendo_error():
    _nuevo, descartados, _ = aplicar_uno_por_uno({}, [Cambio(campo="api", valor={"otra_cosa": 1})], ArtefactoApi)
    assert "no existe en este artefacto" in descartados[0][1]


def test_decision_final_como_texto():
    cambio = Cambio(campo="decisiones_finales+", valor=["Cuerpo de EP-41: no lleva cuerpo", "Se usa reloj del servidor"])
    nuevo, errores, _ = aplicar_cambios({}, [cambio], ArtefactoRevision)
    assert errores == []
    assert nuevo["decisiones_finales"] == [
        {"tema": "Cuerpo de EP-41", "decision": "no lleva cuerpo"},
        {"tema": "General", "decision": "Se usa reloj del servidor"},
    ]
