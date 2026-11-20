"""T83: los roles de endpoints y pantallas existen en Producto, y si hay sesión hay tabla de usuarios."""

import copy

import pytest

from ideator.esquemas.comunes import Etapa
from ideator.orquestador import verificar_etapa
from ideator.orquestador.compuertas import pendientes
from ideator.orquestador.consistencia import _coincide

from conftest import API, DATOS, FRONTEND, PRODUCTO


def _problemas(proyecto, etapa, severidad="error"):
    return [p.descripcion for p in verificar_etapa(proyecto, etapa) if p.severidad == severidad]


def _con_usuarios(proyecto):
    producto = copy.deepcopy(PRODUCTO)
    producto["usuarios"] = [
        {"id": "U-01", "nombre": "Persona"},
        {"id": "U-02", "nombre": "Administrador"},
    ]
    proyecto.guardar_artefacto(Etapa.PRODUCTO, producto, "prueba")


@pytest.mark.parametrize(("rol", "tipo", "esperado"), [
    ("admin", "Administrador", True),
    ("Administradores", "Administrador", True),
    ("clientes", "Cliente", True),
    ("U-02", "U-02", True),
    ("Farmacéutico", "farmaceutico", True),
    ("vendedor", "Administrador", False),
    ("adm", "Administrador", False),  # muy corto para ser una abreviatura confiable
])
def test_coincidencia_tolerante(rol, tipo, esperado):
    assert _coincide(rol, tipo) is esperado


def test_rol_de_endpoint_que_no_esta_en_producto(proyecto_completo):
    _con_usuarios(proyecto_completo)
    api = copy.deepcopy(API)
    for ep in api["endpoints"]:
        ep["roles"] = ["admin"]
    api["endpoints"][0]["roles"] = ["Vendedor"]
    proyecto_completo.guardar_artefacto(Etapa.API, api, "prueba")
    errores = _problemas(proyecto_completo, Etapa.API)
    assert any(e.startswith("El rol «Vendedor» (EP-01) no es un tipo de usuario de Producto") for e in errores)
    assert any("Persona, Administrador" in e for e in errores)
    assert not any("«admin»" in e for e in errores)
    # Es un error de consistencia: aparece como pendiente de la etapa
    assert any("Vendedor" in t for t in pendientes(proyecto_completo, Etapa.API))


def test_roles_genericos_no_se_exigen(proyecto_completo):
    api = copy.deepcopy(API)
    api["endpoints"][0]["roles"] = ["Público", "todos"]
    proyecto_completo.guardar_artefacto(Etapa.API, api, "prueba")
    assert not any("no es un tipo de usuario" in e for e in _problemas(proyecto_completo, Etapa.API))


def test_rol_de_pantalla_que_no_esta_en_producto(proyecto_completo):
    frontend = copy.deepcopy(FRONTEND)
    frontend["pantallas"][0]["roles"] = ["Supervisor"]
    proyecto_completo.guardar_artefacto(Etapa.FRONTEND, frontend, "prueba")
    errores = _problemas(proyecto_completo, Etapa.FRONTEND)
    pantalla = FRONTEND["pantallas"][0]["id"]
    assert f"El rol «Supervisor» ({pantalla}) no es un tipo de usuario de Producto. Agrégalo en Producto o usa uno de: Persona." in errores


def test_sesion_sin_entidad_de_usuarios(proyecto_completo):
    api = copy.deepcopy(API)
    api["endpoints"][0]["requiere_autenticacion"] = True
    proyecto_completo.guardar_artefacto(Etapa.API, api, "prueba")
    assert any("no tiene una entidad para las cuentas de usuario" in e for e in _problemas(proyecto_completo, Etapa.API))

    datos = copy.deepcopy(DATOS)
    datos["entidades"].append({"nombre": "usuario", "atributos": [{"nombre": "id", "tipo": "UUID", "pk": True}]})
    proyecto_completo.guardar_artefacto(Etapa.DATOS, datos, "prueba")
    assert not any("cuentas de usuario" in e for e in _problemas(proyecto_completo, Etapa.API))


def test_varios_roles_sin_donde_guardarlos_es_advertencia(proyecto_completo):
    _con_usuarios(proyecto_completo)
    datos = copy.deepcopy(DATOS)
    datos["entidades"].append({"nombre": "usuario", "atributos": [{"nombre": "id", "tipo": "UUID", "pk": True}]})
    proyecto_completo.guardar_artefacto(Etapa.DATOS, datos, "prueba")
    api = copy.deepcopy(API)
    api["endpoints"][0]["roles"] = ["Persona"]
    api["endpoints"][1]["roles"] = ["Administrador"]
    proyecto_completo.guardar_artefacto(Etapa.API, api, "prueba")
    avisos = _problemas(proyecto_completo, Etapa.API, "advertencia")
    assert any("no guarda el rol de cada usuario" in a for a in avisos)

    datos["entidades"][-1]["atributos"].append({"nombre": "rol", "tipo": "VARCHAR(20)"})
    proyecto_completo.guardar_artefacto(Etapa.DATOS, datos, "prueba")
    assert not any("no guarda el rol" in a for a in _problemas(proyecto_completo, Etapa.API, "advertencia"))
