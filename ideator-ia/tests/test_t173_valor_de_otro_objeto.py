"""T173 (ensayo 4 Salud Familiar, 5-dic):
1. EP-42 (crear resumen) respondía {"estado": "vigente", …}: un estado calculado del resumen, que no tiene esa
   columna. Como el endpoint también toca «examen», ThinkIT pidió «En Datos, agrega 'vigente' a examen.estado».
2. «la respuesta no tiene examen.estado: cambia "estado": "vigente"…» bastó para que T168 agregara 'vigente' a
   examen.estado, y al pedir quitarlo lo volvía a agregar en el mismo turno. Ahora hace falta pedir agregarlo."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from ideator.esquemas.artefactos import ARTEFACTOS, ArtefactoApi
from ideator.esquemas.comunes import ORDEN_ETAPAS, EstadoEtapa, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador, vacios
from ideator.proveedores import ProveedorFalso

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0512_api.json").read_text(encoding="utf-8"))
RESPUESTA_EP42 = json.dumps({"id": 5, "perfil_id": 1, "creado_en": "15/06/2025 10:00", "estado": "vigente",
                             "examenes": [{"id": 1, "estado": "confirmado"}]})


def _api(ejemplo=RESPUESTA_EP42):
    api = copy.deepcopy(DATOS["api"])
    for ep in api["endpoints"]:
        if ep["id"] == "EP-42":
            ep["respuestas"][0]["ejemplo"] = ejemplo
    return api


def en_api(api=None) -> Proyecto:
    p = Proyecto.nuevo("Salud Familiar", DATOS["idea"])
    for etapa in ORDEN_ETAPAS[:ORDEN_ETAPAS.index(Etapa.API) + 1]:
        datos = (api or _api()) if etapa == Etapa.API else DATOS[etapa.value]
        p.guardar_artefacto(etapa, ARTEFACTOS[etapa].model_validate(datos).model_dump(mode="json"), "fixture")
        p.etapas[etapa].estado = EstadoEtapa.APROBADA
    p.etapas[Etapa.API].estado = EstadoEtapa.EN_CURSO
    p.etapa_actual = Etapa.API
    return p


def _fuera(p):
    datos = ARTEFACTOS[Etapa.DATOS].model_validate(p.etapas[Etapa.DATOS].artefacto)
    return [(ep, e, c, v) for ep, e, c, v in vacios.valores_fuera(datos, ArtefactoApi.model_validate(p.etapas[Etapa.API].artefacto))]


def _estado_examen(p):
    examen = [e for e in p.etapas[Etapa.DATOS].artefacto["entidades"] if e["nombre"] == "examen"][0]
    return [a["descripcion"] for a in examen["atributos"] if a["nombre"] == "estado"][0], examen["restricciones"]


def test_el_estado_del_resumen_no_se_cruza_con_el_del_examen():
    assert not [x for x in _fuera(en_api()) if x[0] == "EP-42"]


def test_un_valor_anidado_si_se_revisa_con_su_entidad():
    malo = json.dumps({"id": 5, "examenes": [{"id": 1, "estado": "perdido"}]})
    assert ("EP-42", "examen", "estado", "perdido") in _fuera(en_api(_api(malo)))


def test_un_valor_del_objeto_principal_se_revisa():
    api = _api()
    for ep in api["endpoints"]:
        if ep["id"] == "EP-20":  # archivar examen
            ep["respuestas"][0]["ejemplo"] = json.dumps({"id": 3, "estado": "eliminado"})
    assert ("EP-20", "examen", "estado", "eliminado") in _fuera(en_api(api))


def test_nombrar_el_valor_sin_pedir_agregarlo_no_toca_datos():
    p = en_api(_api(json.dumps({"id": 5, "examenes": [{"id": 1, "estado": "vigente"}]})))
    antes = _estado_examen(p)
    falso = ProveedorFalso([{"mensaje": "Cambié la respuesta.", "cambios": []}])
    Orquestador(p, falso).turno("En EP-42 la respuesta no tiene examen.estado: cambia «\"estado\": \"vigente\"» por «\"enlace_vigente\": true».")
    assert _estado_examen(p) == antes


def test_pedir_agregarlo_si_lo_agrega():
    p = en_api(_api(json.dumps({"id": 5, "examenes": [{"id": 1, "estado": "vigente"}]})))
    falso = ProveedorFalso([{"mensaje": "Ok.", "cambios": []}])
    Orquestador(p, falso).turno("En Datos, agrega 'vigente' a examen.estado.")
    assert "'vigente'" in _estado_examen(p)[0]


def test_frases_que_piden():
    assert vacios.frases_que_piden("En Datos, agrega 'x' a examen.estado. Y quita 'y'.", quitar=False) == ["En Datos, agrega 'x' a examen.estado."]
    assert vacios.frases_que_piden("Quita 'vigente' y agrega 'z'.", quitar=False) == []
