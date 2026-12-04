"""T163 (ensayo 2 Salud Familiar, 4-dic): en la Revisión, «vuelve a agregar EP-29 y que PR-03 tenga origen EP-29» en
un solo turno. Las pruebas se validaban contra la API de antes del turno (sin EP-29): se descartaban y, como el
mensaje decía «quitar», además se borraban."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import ORDEN_ETAPAS, EstadoEtapa, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.orquestador.origen import combinar_casos
from ideator.proveedores import ProveedorFalso

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0412.json").read_text(encoding="utf-8"))


def en_revision() -> Proyecto:
    p = Proyecto.nuevo("Salud Familiar", DATOS["idea"])
    for etapa in ORDEN_ETAPAS:
        if etapa.value in DATOS:
            p.guardar_artefacto(etapa, ARTEFACTOS[etapa].model_validate(DATOS[etapa.value]).model_dump(mode="json"), "fixture")
            p.etapas[etapa].estado = EstadoEtapa.APROBADA
    p.etapas[Etapa.REVISION].estado = EstadoEtapa.EN_CURSO
    p.etapa_actual = Etapa.REVISION
    return p


def test_prueba_apunta_a_endpoint_agregado_en_el_mismo_turno():
    p = en_revision()
    ep = copy.deepcopy(next(e for e in p.etapas[Etapa.API].artefacto["endpoints"] if e["id"] == "EP-12"))
    ep["id"], ep["ruta"] = "EP-99", "/perfiles/{perfil_id}/medicamentos/{medicamento_id}/unidades-restantes"
    caso = copy.deepcopy(next(c for c in p.etapas[Etapa.PRUEBAS].artefacto["casos"] if c["id"] == "PR-03"))
    caso["origen"] = "EP-99"
    total = len(p.etapas[Etapa.PRUEBAS].artefacto["casos"])
    falso = ProveedorFalso([{"mensaje": "Listo.", "cambios": [
        {"etapa": "api", "campo": "endpoints+", "respaldo": "", "valor": [ep]},
        {"etapa": "pruebas", "campo": "casos+", "respaldo": "", "valor": [caso]},
    ]}])
    r = Orquestador(p, falso).turno("Vuelve a agregar EP-99, se borró por error; solo había que quitar EP-38. PR-03 ahora tiene origen EP-99.")
    casos = p.etapas[Etapa.PRUEBAS].artefacto["casos"]
    assert len(casos) == total, r.campos_descartados
    assert next(c for c in casos if c["id"] == "PR-03")["origen"] == "EP-99", r.campos_descartados


def test_prueba_descartada_no_se_borra():
    actuales = [{"id": "PR-01"}, {"id": "PR-02"}]
    assert combinar_casos(actuales, [], True, "quita lo de PR-02", protegidas={"PR-02"}) == actuales
