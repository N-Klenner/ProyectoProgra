"""T165: las rutas de los endpoints quedan relativas a la ruta base aunque la IA repita la base."""

from ideator.esquemas.artefactos import ArtefactoApi


def test_quita_la_base_repetida():
    api = ArtefactoApi.model_validate({
        "convenciones": {"ruta_base": "/api/v1/"},
        "endpoints": [
            {"id": "EP-01", "metodo": "GET", "ruta": "/perfiles", "descripcion": "a"},
            {"id": "EP-32", "metodo": "GET", "ruta": "/api/v1/perfiles/{perfil_id}/tomas", "descripcion": "b"},
            {"id": "EP-50", "metodo": "GET", "ruta": "/api/v1x/otra", "descripcion": "c"},
        ],
    })
    assert [e.ruta for e in api.endpoints] == ["/perfiles", "/perfiles/{perfil_id}/tomas", "/api/v1x/otra"]


def test_si_todas_traen_la_base_no_se_tocan():
    api = ArtefactoApi.model_validate({
        "convenciones": {"ruta_base": "/api/v1"},
        "endpoints": [{"id": "EP-01", "metodo": "GET", "ruta": "/api/v1/a", "descripcion": "a"}],
    })
    assert api.endpoints[0].ruta == "/api/v1/a"
