"""T148: dos cambios «casos+» en el mismo turno no se pisan (caso Salud Familiar, 4-dic: 11 pruebas perdidas)."""

from __future__ import annotations

from test_etapa_pruebas import _caso, _en_pruebas

from ideator.esquemas.comunes import Etapa
from ideator.orquestador import Orquestador
from ideator.proveedores import ProveedorFalso


def test_dos_listas_de_pruebas_en_un_turno_se_suman():
    proyecto = _en_pruebas()
    antes = [c["id"] for c in proyecto.etapas[Etapa.PRUEBAS].artefacto.get("casos") or []]
    falso = ProveedorFalso([{
        "mensaje": "Agregué pruebas en dos grupos.",
        "cambios": [
            {"campo": "casos+", "valor": [_caso(id="PR-41"), _caso(id="PR-42")]},
            {"campo": "casos+", "valor": [_caso(id="PR-43")]},
        ],
    }])
    Orquestador(proyecto, falso).turno("Agrega las pruebas de búsqueda")
    despues = [c["id"] for c in proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]]
    assert despues == [*antes, "PR-41", "PR-42", "PR-43"]
