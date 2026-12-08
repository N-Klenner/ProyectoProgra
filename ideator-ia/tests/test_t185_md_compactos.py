"""T185: los errores comunes de la API van una vez en Convenciones y las pruebas se muestran como tabla."""

import copy

from ideator.esquemas.artefactos import ArtefactoApi
from ideator.esquemas.comunes import Etapa
from ideator.exportar import errores_comunes, renderizar

from conftest import API


def _ep(i, extra=(), auth=True):
    return {
        "id": f"EP-{i:02d}", "metodo": "GET", "ruta": f"/api/v1/cosas{i}", "descripcion": f"Cosa {i}",
        "requisitos": ["RF-01"], "entidades": ["cadena"], "requiere_autenticacion": auth,
        "respuestas": [
            {"codigo": 200, "cuando": "Bien"},
            {"codigo": 401, "cuando": "Sin sesión válida", "codigo_error": "NO_AUTENTICADO"},
            {"codigo": 500, "cuando": "Error inesperado"},
            *extra,
        ],
    }


def _api(n=4):
    eps = [_ep(i) for i in range(1, n + 1)]
    eps[0]["respuestas"].append({"codigo": 409, "cuando": "Ya existe", "codigo_error": "DUPLICADO"})
    return ArtefactoApi.model_validate({"convenciones": {"ruta_base": "/api/v1"}, "endpoints": eps})


def test_detecta_los_comunes():
    comunes = errores_comunes(_api())
    filas = {(f["codigo"], f["codigo_error"]): f for f in comunes["filas"]}
    assert set(filas) == {(401, "NO_AUTENTICADO"), (500, "")}
    assert filas[(401, "NO_AUTENTICADO")]["aplica"] == "Todos los endpoints"


def test_un_error_de_un_solo_endpoint_no_es_comun():
    assert all(f["codigo"] != 409 for f in errores_comunes(_api())["filas"])


def test_con_pocos_endpoints_no_hay_comunes():
    assert errores_comunes(_api(2))["filas"] == []


def test_aplica_a_los_que_requieren_autenticacion():
    api = _api(5)
    api.endpoints.append(ArtefactoApi.model_validate({"endpoints": [_ep(9, auth=False)]}).endpoints[0])
    api.endpoints[-1].respuestas = [r for r in api.endpoints[-1].respuestas if r.codigo != 401]
    filas = {(f["codigo"], f["codigo_error"]): f for f in errores_comunes(api)["filas"]}
    assert filas[(401, "NO_AUTENTICADO")]["aplica"] == "Todos los que requieren autenticación"
    assert filas[(500, "")]["aplica"] == "Todos los endpoints"


def test_documento_los_escribe_una_vez(proyecto_completo):
    api = copy.deepcopy(API)
    for ep in api["endpoints"]:
        ep["respuestas"].append({"codigo": 500, "cuando": "Error inesperado", "codigo_error": "ERROR_INTERNO"})
    api["endpoints"].append({
        "id": "EP-03", "metodo": "GET", "ruta": "/api/v1/cadenas", "descripcion": "Cadenas", "requisitos": ["RF-01"],
        "entidades": ["cadena"], "respuestas": [{"codigo": 200, "cuando": "Siempre"},
                                                {"codigo": 500, "cuando": "Error inesperado", "codigo_error": "ERROR_INTERNO"}],
    })
    proyecto_completo.etapas[Etapa.API].artefacto = api
    espec = renderizar(proyecto_completo)["especificacion-producto.md"]
    assert "### Errores comunes" in espec
    assert "| 500 | Error inesperado | ERROR_INTERNO | Todos los endpoints |" in espec
    assert espec.count("| 500 | Error inesperado | ERROR_INTERNO") == 1
    assert "- **Errores comunes:** 500 ERROR_INTERNO (ver Convenciones)" in espec
    assert "| 404 | No existe |" in espec  # lo propio de cada endpoint sigue en su tabla


def test_pruebas_en_tabla(proyecto_completo):
    texto = renderizar(proyecto_completo)["pruebas.md"]
    assert "| ID | Prueba | Tipo · clase | Origen | Dado | Cuando | Entonces |" in texto
    assert "| PR-03 | Lista solo sucursales con stock (EP-02) | funcional · normal |" in texto
    assert "### PR-03" not in texto
