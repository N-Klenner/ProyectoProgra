"""T143: fallas del programa en la corrida de 0 a 100 con el caso del profesor «Salud Familiar» (3-dic-2026).

1. «Registro de síntomas con IA (P1)» en «MVP excluye» se leía como «sin registro de cuentas»: 10 errores falsos
   en Datos («quita la tabla usuario», «quita contrasena_hash») que bloqueaban generar los documentos.
2. Las respuestas de los endpoints llegaron sin «cuando» y se perdió la lista entera de endpoints.
3. Los supuestos enviados como cambio («supuestos_nuevos», «supuestos+») se perdían con un aviso de «no se guardó».
"""

from __future__ import annotations

import pytest

from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoProducto
from ideator.esquemas.respuestas import Cambio, RespuestaTurno
from ideator.orquestador import coherencia
from ideator.orquestador.aplicar import aplicar_cambios

USUARIOS = [
    {"id": "U-01", "nombre": "Cuidador administrador", "descripcion": "Crea perfiles e invita apoyos."},
    {"id": "U-02", "nombre": "Titular del perfil", "descripcion": "Confirma sus tomas."},
]


@pytest.mark.parametrize("excluye", [
    "Registro de síntomas con IA (P1)",
    "El registro de síntomas queda fuera de esta versión",
    "Sesiones de kinesiología a domicilio",
])
def test_registro_de_otra_cosa_no_quita_las_cuentas(excluye):
    p = ArtefactoProducto.model_validate({"usuarios": USUARIOS, "mvp_excluye": [excluye]})
    assert coherencia.frase_sin_cuentas(p) is None


@pytest.mark.parametrize("excluye", ["Registro de usuarios", "Login", "Sin registro de cuentas", "Inicio de sesión"])
def test_excluir_las_cuentas_sigue_valiendo(excluye):
    p = ArtefactoProducto.model_validate({"usuarios": USUARIOS, "mvp_excluye": [excluye]})
    assert coherencia.frase_sin_cuentas(p)


def _endpoint(respuestas):
    return {"id": "EP-01", "metodo": "POST", "ruta": "/api/v1/sesion", "descripcion": "Inicia sesión",
            "respuestas": respuestas}


def test_respuesta_sin_cuando_toma_el_sinonimo_y_no_bota_la_lista():
    cambio = Cambio(campo="endpoints", valor=[
        _endpoint([{"codigo": 200, "descripcion": "Credenciales correctas"}, {"codigo": 401, "condicion": "Clave errónea"}]),
        _endpoint([{"codigo": 422}]),
    ])
    nuevo, errores, campos = aplicar_cambios({}, [cambio], ArtefactoApi)
    assert errores == [] and campos == ["endpoints"]
    r1, r2 = nuevo["endpoints"][0]["respuestas"]
    assert r1["cuando"] == "Credenciales correctas" and r2["cuando"] == "Clave errónea"
    assert nuevo["endpoints"][1]["respuestas"][0]["cuando"] == "Los datos no cumplen las validaciones."


def test_respuesta_sin_cuando_ni_codigo_conocido_sigue_siendo_error():
    cambio = Cambio(campo="endpoints", valor=[_endpoint([{"codigo": 299}])])
    _, errores, _ = aplicar_cambios({}, [cambio], ArtefactoApi)
    assert errores


@pytest.mark.parametrize("campo", ["supuestos_nuevos", "supuestos+", "supuestos"])
def test_supuestos_enviados_como_cambio_van_a_supuestos(campo):
    r = RespuestaTurno.model_validate({
        "mensaje": "ok",
        "cambios": [
            {"campo": campo, "valor": ["La sesión dura 7 días.", {"texto": "Contraseña de 10 caracteres."}]},
            {"campo": "convenciones.ruta_base", "valor": "/api/v1"},
        ],
    })
    assert [c.campo for c in r.cambios] == ["convenciones.ruta_base"]
    assert r.supuestos_nuevos == ["La sesión dura 7 días.", "Contraseña de 10 caracteres."]


def test_ubicacion_en_ingles_se_traduce():
    cambio = Cambio(campo="endpoints", valor=[{**_endpoint([{"codigo": 200, "cuando": "ok"}]), "parametros": [
        {"nombre": "perfil_id", "ubicacion": "path", "tipo": "int"},
        {"nombre": "datos", "ubicacion": "Body", "tipo": "objeto"},
    ]}])
    nuevo, errores, _ = aplicar_cambios({}, [cambio], ArtefactoApi)
    assert errores == []
    assert [p["ubicacion"] for p in nuevo["endpoints"][0]["parametros"]] == ["ruta", "cuerpo"]


def test_un_elemento_malo_no_bota_la_lista_entera():
    from ideator.orquestador.aplicar import aplicar_uno_por_uno

    bueno = _endpoint([{"codigo": 200, "cuando": "ok"}])
    malo = {**_endpoint([]), "id": "EP-02", "metodo": "VOLAR"}
    nuevo, descartados, campos = aplicar_uno_por_uno({}, [Cambio(campo="endpoints", valor=[bueno, malo])], ArtefactoApi)
    assert campos == ["endpoints"] and [e["id"] for e in nuevo["endpoints"]] == ["EP-01"]
    assert len(descartados) == 1 and "EP-02" in descartados[0][1]


# --- Propuesta de la API por partes ---------------------------------------------------------------

def _con_requisitos(n: int):
    from conftest import completar_hasta

    from ideator.esquemas.comunes import Etapa
    from ideator.esquemas.proyecto import Proyecto

    proyecto = completar_hasta(Proyecto.nuevo("Salud", "Un caso"), Etapa.DATOS)
    producto = proyecto.etapas[Etapa.PRODUCTO].artefacto
    base = producto["requisitos_funcionales"][0]
    producto["requisitos_funcionales"] = [
        {**base, "id": f"RF-{i:02d}", "descripcion": f"Requisito {i}"} for i in range(1, n + 1)
    ]
    return proyecto


def _ep(ident, metodo, ruta, rf, ubicacion="ruta"):
    return {"id": ident, "metodo": metodo, "ruta": ruta, "descripcion": f"{metodo} {ruta}", "requisitos": [rf],
            "parametros": [{"nombre": "id", "ubicacion": ubicacion, "tipo": "int"}] if "{" in ruta else [],
            "respuestas": [{"codigo": 200, "cuando": "ok"}, {"codigo": 404}]}


def test_con_pocos_requisitos_la_api_sigue_siendo_una_llamada():
    from ideator.orquestador import Orquestador
    from ideator.proveedores import ProveedorFalso

    assert Orquestador(_con_requisitos(4), ProveedorFalso(), paralelo=4)._grupos_de_api() == []
    assert Orquestador(_con_requisitos(6), ProveedorFalso())._grupos_de_api() == []  # sin llamadas simultáneas


def test_propuesta_de_api_por_partes_junta_sin_repetidos_y_renumera():
    from ideator.esquemas.comunes import Etapa
    from ideator.orquestador import Orquestador
    from ideator.proveedores import ProveedorFalso

    proyecto = _con_requisitos(6)
    falso = ProveedorFalso([
        {"mensaje": "Convenciones listas.", "artefacto": {"convenciones": {"ruta_base": "/api/v1"}, "endpoints": []},
         "supuestos_nuevos": ["Sesión de 7 días."]},
        {"mensaje": "ok", "endpoints": [_ep("EP-01", "POST", "/sesiones", "RF-01"),
                                        _ep("EP-02", "GET", "/perfiles/{perfil_id}", "RF-02", ubicacion="path")]},
        {"mensaje": "ok", "endpoints": [_ep("EP-01", "GET", "/perfiles/{id}", "RF-03"),
                                        _ep("EP-02", "POST", "/documentos", "RF-04")]},
        {"mensaje": "ok", "endpoints": [_ep("EP-01", "POST", "/resumenes", "RF-05")]},
    ])
    resultado = Orquestador(proyecto, falso, paralelo=3).proponer()
    api = proyecto.etapas[Etapa.API].artefacto
    assert api["convenciones"]["ruta_base"] == "/api/v1"
    assert [(e["id"], e["metodo"], e["ruta"]) for e in api["endpoints"]] == [
        ("EP-01", "POST", "/sesiones"), ("EP-02", "GET", "/perfiles/{perfil_id}"),
        ("EP-03", "POST", "/documentos"), ("EP-04", "POST", "/resumenes"),
    ]
    assert api["endpoints"][1]["requisitos"] == ["RF-02", "RF-03"]
    assert api["endpoints"][1]["parametros"][0]["ubicacion"] == "ruta"  # «path» ajustado sin reintentar
    assert api["endpoints"][0]["respuestas"][1]["cuando"] == "El recurso no existe o no es visible para la sesión."
    assert "Escribí 4 endpoints para los 6 requisitos." in resultado.mensaje
    assert len(falso.llamadas) == 4
    assert "RF-03, RF-04" in falso.llamadas[2]["mensajes"][-1]["content"]


def test_campos_del_proceso_como_cambio_se_ignoran_sin_aviso():
    r = RespuestaTurno.model_validate({"mensaje": "ok", "cambios": [
        {"campo": "pendientes+", "valor": ["x"]}, {"campo": "preguntas_abiertas", "valor": []},
        {"campo": "endpoints+", "valor": []},
    ]})
    assert [c.campo for c in r.cambios] == ["endpoints+"]


def test_ejemplo_como_objeto_queda_como_json():
    import json as _json

    ep = {**_endpoint([{"codigo": 200, "cuando": "ok", "ejemplo": {"id": 1}}]),
          "cuerpo_ejemplo": {"desde": "2026-01-01", "excluir_documento_ids": [14]}}
    nuevo, errores, _ = aplicar_cambios({}, [Cambio(campo="endpoints", valor=[ep])], ArtefactoApi)
    assert errores == []
    assert _json.loads(nuevo["endpoints"][0]["cuerpo_ejemplo"]) == {"desde": "2026-01-01", "excluir_documento_ids": [14]}
    assert _json.loads(nuevo["endpoints"][0]["respuestas"][0]["ejemplo"]) == {"id": 1}


def test_rol_con_la_palabra_unica_de_un_tipo_de_usuario_es_conocido():
    from ideator.orquestador.consistencia import _roles_desconocidos

    p = ArtefactoProducto.model_validate({"usuarios": [
        {"id": "U-01", "nombre": "Cuidador administrador", "descripcion": "x"},
        {"id": "U-02", "nombre": "Cuidador colaborador", "descripcion": "x"},
        {"id": "U-03", "nombre": "Titular del perfil", "descripcion": "x"},
    ]})
    usos = {"Administrador": ["EP-01"], "Colaborador": ["EP-02"], "Titular": ["EP-03"], "Médico": ["EP-04"]}
    assert [r for r, _ in _roles_desconocidos(usos, p)] == ["Médico"]
