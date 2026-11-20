import copy

from ideator.esquemas.comunes import Etapa
from ideator.orquestador import verificar_etapa, verificar_todo

from conftest import API, ARQUITECTURA, DATOS, FRONTEND


def _errores(problemas):
    return [p.descripcion for p in problemas if p.severidad == "error"]


def test_proyecto_completo_no_tiene_errores(proyecto_completo):
    assert _errores(verificar_todo(proyecto_completo)) == []


def test_fk_a_entidad_inexistente(proyecto_completo):
    datos = copy.deepcopy(DATOS)
    datos["entidades"][1]["atributos"][1]["fk"] = "farmacia.id"
    proyecto_completo.guardar_artefacto(Etapa.DATOS, datos, "prueba")
    assert any("farmacia" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.DATOS)))


def test_entidad_sin_clave_primaria(proyecto_completo):
    datos = copy.deepcopy(DATOS)
    datos["entidades"][0]["atributos"][0]["pk"] = False
    proyecto_completo.guardar_artefacto(Etapa.DATOS, datos, "prueba")
    assert any("clave primaria" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.DATOS)))


def test_endpoint_con_entidad_o_requisito_inexistente(proyecto_completo):
    api = copy.deepcopy(API)
    api["endpoints"][0]["entidades"] = ["cupon"]
    api["endpoints"][0]["requisitos"] = ["RF-99"]
    proyecto_completo.guardar_artefacto(Etapa.API, api, "prueba")
    errores = _errores(verificar_etapa(proyecto_completo, Etapa.API))
    assert any("cupon" in e for e in errores)
    assert any("RF-99" in e for e in errores)


def test_autenticacion_exige_401_y_roles_403(proyecto_completo):
    api = copy.deepcopy(API)
    api["endpoints"][0]["requiere_autenticacion"] = True
    api["endpoints"][0]["roles"] = ["admin"]
    proyecto_completo.guardar_artefacto(Etapa.API, api, "prueba")
    errores = _errores(verificar_etapa(proyecto_completo, Etapa.API))
    assert any("401" in e for e in errores)
    assert any("403" in e for e in errores)


def test_accion_con_endpoint_inexistente(proyecto_completo):
    frontend = copy.deepcopy(FRONTEND)
    frontend["pantallas"][0]["acciones"][0]["endpoint"] = "EP-09"
    proyecto_completo.guardar_artefacto(Etapa.FRONTEND, frontend, "prueba")
    assert any("EP-09" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.FRONTEND)))


def test_destino_externo_en_navegacion_es_valido(proyecto_completo):
    # "Google Maps" no es una pantalla PANT-xx, así que no es error
    assert _errores(verificar_etapa(proyecto_completo, Etapa.FRONTEND)) == []


def test_arquitectura_fuera_del_catalogo(proyecto_completo):
    arq = copy.deepcopy(ARQUITECTURA)
    arq["arquitectura_base"] = "inventada"
    arq["despliegue"][0]["depende_de"] = ["cache"]
    proyecto_completo.guardar_artefacto(Etapa.ARQUITECTURA, arq, "prueba")
    errores = _errores(verificar_etapa(proyecto_completo, Etapa.ARQUITECTURA))
    assert any("catálogo" in e for e in errores)
    assert any("cache" in e for e in errores)
