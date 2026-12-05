"""T173 (ensayo 4 Salud Familiar, 5-dic): la API propuesta por partes dejó GET /especialidades dos veces (EP-14 y
EP-24) y GET /perfiles/{perfil_id}/examenes/{examen_id} dos veces (EP-16 y EP-22). Una parte escribió las rutas con
la ruta base («/api/v1/especialidades») y otra sin ella; se juntaban antes de quitar la base, así que no se veían
como el mismo endpoint. Ahora se comparan sin la ruta base."""
from __future__ import annotations

import json
from pathlib import Path

from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import ORDEN_ETAPAS, EstadoEtapa, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.orquestador.orquestador import clave_de_ruta
from ideator.proveedores import ProveedorFalso

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0512_api.json").read_text(encoding="utf-8"))


class _EnOrden(ProveedorFalso):
    admite_paralelo = False


def _en_api_vacia() -> Proyecto:
    p = Proyecto.nuevo("Salud Familiar", DATOS["idea"])
    for etapa in ORDEN_ETAPAS[:ORDEN_ETAPAS.index(Etapa.API)]:
        p.guardar_artefacto(etapa, ARTEFACTOS[etapa].model_validate(DATOS[etapa.value]).model_dump(mode="json"), "fixture")
        p.etapas[etapa].estado = EstadoEtapa.APROBADA
    p.etapas[Etapa.API].estado = EstadoEtapa.EN_CURSO
    p.etapa_actual = Etapa.API
    return p


def _ep(id_, metodo, ruta, requisito):
    return {"id": id_, "metodo": metodo, "ruta": ruta, "descripcion": "x", "requisitos": [requisito], "entidades": [],
            "parametros": [], "respuestas": [{"codigo": 200, "cuando": "Ok.", "codigo_error": ""}]}


def test_clave_sin_la_ruta_base():
    assert clave_de_ruta("/api/v1/especialidades", "/api/v1") == clave_de_ruta("/especialidades", "/api/v1")
    assert clave_de_ruta("/api/v1/perfiles/{perfil_id}/examenes/{examen_id}", "/api/v1/") == clave_de_ruta(
        "/perfiles/{id}/examenes/{eid}", "/api/v1")
    assert clave_de_ruta("/api/v1/especialidades") != clave_de_ruta("/especialidades")  # sin base, no se adivina


def test_las_partes_con_y_sin_base_no_dejan_repetidos(monkeypatch):
    monkeypatch.setenv("IDEATOR_PARALELO", "2")
    p = _en_api_vacia()
    base = {"mensaje": "Convenciones.", "artefacto": {"convenciones": DATOS["api"]["convenciones"], "endpoints": []}}
    parte1 = {"endpoints": [
        _ep("EP-01", "GET", "/especialidades", "RF-02"),
        _ep("EP-02", "GET", "/perfiles/{perfil_id}/examenes/{examen_id}", "RF-02"),
        _ep("EP-03", "POST", "/perfiles/{perfil_id}/examenes", "RF-02"),
    ]}
    parte2 = {"endpoints": [
        _ep("EP-01", "GET", "/api/v1/perfiles/{perfil_id}/examenes", "RF-03"),
        _ep("EP-02", "GET", "/api/v1/perfiles/{perfil_id}/examenes/{examen_id}", "RF-03"),
        _ep("EP-03", "get", "/api/v1/especialidades", "RF-03"),
    ]}
    parte3 = {"endpoints": [_ep("EP-01", "POST", "/perfiles/{perfil_id}/resumenes", "RF-06")]}
    orq = Orquestador(p, _EnOrden([base, parte1, parte2, parte3]), paralelo=2)
    monkeypatch.setattr(orq, "_grupos_de_api", lambda: [["RF-01", "RF-02"], ["RF-03", "RF-04"], ["RF-05", "RF-06"]])
    orq.proponer()
    eps = p.etapas[Etapa.API].artefacto["endpoints"]
    claves = [(e["metodo"], e["ruta"]) for e in eps]
    assert len(claves) == len(set(claves)) == 5
    especialidades = [e for e in eps if e["ruta"] == "/especialidades"][0]
    assert especialidades["requisitos"] == ["RF-02", "RF-03"]
    assert [e["id"] for e in eps] == ["EP-01", "EP-02", "EP-03", "EP-04", "EP-05"]
