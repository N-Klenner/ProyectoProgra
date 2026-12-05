"""T170 (ensayo 3 Salud Familiar, 4-dic): la API se propone por partes y cada parte numera sus endpoints a su modo.
Las descripciones citaban esos números locales y, al renumerar, quedaron apuntando a otro endpoint:
EP-30 «se confirma con EP-13» (era EP-32), EP-41 «reposición (EP-06)» (era EP-40), EP-47 «para revocar, usa EP-14»
(era EP-48). Ahora las citas se cambian junto con los IDs."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import ORDEN_ETAPAS, EstadoEtapa, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.orquestador.orquestador import _id_ep, _renumerar_citas
from ideator.proveedores import ProveedorFalso

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0412c_api.json").read_text(encoding="utf-8"))


class _Paralelo(ProveedorFalso):
    admite_paralelo = False  # en orden, para que cada respuesta vaya a su parte


def _en_api_vacia() -> Proyecto:
    p = Proyecto.nuevo("Salud Familiar", DATOS["idea"])
    for etapa in ORDEN_ETAPAS[:ORDEN_ETAPAS.index(Etapa.API)]:
        p.guardar_artefacto(etapa, ARTEFACTOS[etapa].model_validate(DATOS[etapa.value]).model_dump(mode="json"), "fixture")
        p.etapas[etapa].estado = EstadoEtapa.APROBADA
    p.etapas[Etapa.API].estado = EstadoEtapa.EN_CURSO
    p.etapa_actual = Etapa.API
    return p


def _ep(id_, metodo, ruta, descripcion, requisito):
    return {"id": id_, "metodo": metodo, "ruta": ruta, "descripcion": descripcion, "requisitos": [requisito],
            "entidades": [], "parametros": [], "respuestas": [{"codigo": 200, "cuando": "Ok.", "codigo_error": ""}]}


def test_las_citas_locales_pasan_a_los_ids_finales(monkeypatch):
    monkeypatch.setenv("IDEATOR_PARALELO", "2")
    p = _en_api_vacia()
    base = {"mensaje": "Convenciones.", "artefacto": {"convenciones": DATOS["api"]["convenciones"], "endpoints": []}}
    parte1 = {"endpoints": [
        _ep("EP-01", "POST", "/auth/registro", "Crea la cuenta; luego se inicia sesión con EP-02.", "RF-01"),
        _ep("EP-02", "POST", "/auth/sesion", "Inicia sesión.", "RF-01"),
    ]}
    parte2 = {"endpoints": [  # esta parte empezó en EP-07, como en el ensayo
        _ep("EP-07", "POST", "/perfiles/{perfil_id}/recetas/{receta_id}/medicamentos", "Agrega un borrador; se confirma con EP-08.", "RF-04"),
        _ep("EP-08", "POST", "/perfiles/{perfil_id}/medicamentos/{medicamento_id}/confirmar", "Confirma el medicamento.", "RF-04"),
        _ep("EP-09", "POST", "/auth/sesiones", "Inicia sesión (repetido).", "RF-03"),
    ]}
    parte3 = {"endpoints": [
        _ep("EP-01", "GET", "/perfiles/{perfil_id}/enlaces-resumen", "Lista los enlaces; para revocar, usa EP-02. Ver también EP-09.", "RF-06"),
        _ep("EP-02", "DELETE", "/perfiles/{perfil_id}/enlaces-resumen/{enlace_id}", "Revoca el enlace.", "RF-06"),
    ]}
    falso = _Paralelo([base, parte1, parte2, parte3])
    orq = Orquestador(p, falso, paralelo=2)
    monkeypatch.setattr(orq, "_grupos_de_api", lambda: [["RF-01", "RF-02"], ["RF-03", "RF-04"], ["RF-05", "RF-06"]])
    orq.proponer()
    eps = {e["id"]: e for e in p.etapas[Etapa.API].artefacto["endpoints"]}
    assert [e["ruta"] for e in eps.values()] == [
        "/auth/registro", "/auth/sesion", "/perfiles/{perfil_id}/recetas/{receta_id}/medicamentos",
        "/perfiles/{perfil_id}/medicamentos/{medicamento_id}/confirmar",
        "/perfiles/{perfil_id}/enlaces-resumen", "/perfiles/{perfil_id}/enlaces-resumen/{enlace_id}",
    ]
    assert "luego se inicia sesión con EP-02" in eps["EP-01"]["descripcion"]
    assert "se confirma con EP-04" in eps["EP-03"]["descripcion"]
    # EP-02 local de la parte 3 es la revocación (EP-06); EP-09 no es de esa parte y queda igual
    assert "para revocar, usa EP-06. Ver también EP-09." in eps["EP-05"]["descripcion"]


def test_la_cita_a_un_repetido_apunta_al_que_quedo():
    mapa = {"EP-09": "EP-02"}
    assert _renumerar_citas({"id": "EP-09", "descripcion": "igual que EP-9"}, mapa) == {"id": "EP-09", "descripcion": "igual que EP-02"}


def test_id_ep_normaliza():
    assert _id_ep("ep-3") == "EP-03"
    assert _id_ep("EP-012") == "EP-12"
    assert _id_ep("otro") == ""


def test_sin_mapa_no_cambia_nada():
    ep = {"descripcion": "usa EP-14"}
    assert _renumerar_citas(copy.deepcopy(ep), {}) == ep
