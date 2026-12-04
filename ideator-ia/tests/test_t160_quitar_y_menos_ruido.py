"""T160 (ensayo Salud Familiar 4-dic, tarde): quitar por id, 403 solo si restringe, menos avisos de ruido."""
import copy
import json
from pathlib import Path

from ideator.esquemas.artefactos import ArtefactoApi
from ideator.esquemas.respuestas import Cambio
from ideator.orquestador import consistencia, vacios
from ideator.orquestador.aplicar import aplicar_uno_por_uno
from ideator.orquestador.conservar import mantener_lo_definido
from ideator.orquestador.orquestador import _resumir_mantenidos

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0412.json").read_text(encoding="utf-8"))


def test_quitar_un_endpoint_por_su_id_sin_reenviar_la_lista():
    api = copy.deepcopy(DATOS["api"])
    total = len(api["endpoints"])
    nuevo, fuera, campos = aplicar_uno_por_uno(api, [Cambio(campo="endpoints-", valor=["EP-38"])], ArtefactoApi)
    assert not fuera and campos == ["endpoints"]
    ids = [e["id"] for e in nuevo["endpoints"]]
    assert "EP-38" not in ids and len(ids) == total - 1


def test_quitar_algo_que_no_existe_se_informa_y_no_cambia_nada():
    api = copy.deepcopy(DATOS["api"])
    nuevo, fuera, _ = aplicar_uno_por_uno(api, [Cambio(campo="endpoints-", valor=["EP-999"])], ArtefactoApi)
    assert fuera and "EP-999" in fuera[0][1].upper() and nuevo == api


def test_conservar_no_vuelve_a_poner_lo_que_se_pidio_quitar():
    api = copy.deepcopy(DATOS["api"])
    cambios, avisos = mantener_lo_definido(api, [Cambio(campo="endpoints-", valor=["EP-38"])], "quita EP-38", solo_con_clave=True)
    assert cambios[0].campo == "endpoints-" and not avisos


def test_un_endpoint_que_acepta_a_todos_los_roles_no_necesita_403():
    api = copy.deepcopy(DATOS["api"])
    roles = sorted({r for e in api["endpoints"] for r in e.get("roles", [])})
    ep = next(e for e in api["endpoints"] if e.get("roles"))
    ep["roles"] = roles
    ep["respuestas"] = [r for r in ep["respuestas"] if r["codigo"] != 403]
    a = ArtefactoApi.model_validate(api)
    roles_api = {consistencia._rol(r) for x in a.endpoints for r in x.roles}
    assert consistencia._acepta_todos(roles, roles_api)
    assert not consistencia._acepta_todos(roles[:1], roles_api)


def test_variantes_de_no_encontrado_y_enumeraciones_no_avisan():
    api = ArtefactoApi.model_validate({"endpoints": [{
        "id": "EP-08", "metodo": "GET", "ruta": "/perfiles/{perfil_id}", "descripcion": "x", "respuestas": [
            {"codigo": 404, "cuando": "El perfil no existe o la cuenta no tiene membresía activa en él.", "codigo_error": "PERFIL_NO_ENCONTRADO"},
            {"codigo": 422, "cuando": "Falta la fecha, la finalidad o la forma de la autorización del titular.", "codigo_error": "AUTORIZACION_INCOMPLETA"},
            {"codigo": 422, "cuando": "El cuerpo no es JSON válido, falta el campo o el valor es negativo.", "codigo_error": "CUERPO_INVALIDO"},
        ]}]})
    assert vacios.respuestas_sin_codigo(api) == []


def test_muchos_mantenidos_se_resumen_en_uno():
    lineas = [f"endpoints: se mantuvo «EP-{i:02d}» porque no pediste quitarlo" for i in range(45)]
    assert _resumir_mantenidos(lineas) == ["endpoints: se mantuvo «45 elementos que no venían en el cambio» porque no pediste quitarlos"]
    assert _resumir_mantenidos(lineas[:2]) == lineas[:2]
