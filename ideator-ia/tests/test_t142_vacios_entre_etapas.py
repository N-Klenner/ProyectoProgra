"""T142: los vacíos que la IA implementadora tuvo que rellenar a mano al construir el programa de la corrida del 02-12.

A propósito, los ejemplos son de otros rubros (una biblioteca, una veterinaria, un cowork, una panadería): lo que se
prueba es la forma del vacío, no el contenido de la corrida.
"""

from __future__ import annotations

import json

from conftest import ARTEFACTOS as BASE
from conftest import completar_hasta
from ideator.esquemas.artefactos import (
    ArtefactoApi,
    ArtefactoDatos,
    ArtefactoFrontend,
    CasoPrueba,
    ConjuntoDatos,
)
from ideator.esquemas.comunes import Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.exportar import ddl_sql
from ideator.orquestador import coherencia, consistencia, vacios
from ideator.orquestador.consistencia import verificar_etapa


def _datos(entidades: list[dict]) -> ArtefactoDatos:
    return ArtefactoDatos.model_validate({"motor": "PostgreSQL 16", "entidades": entidades})


def _pk(nombre="id"):
    return {"nombre": nombre, "tipo": "BIGINT", "pk": True, "nulo": False, "default": "IDENTITY"}


SOCIO_BIBLIOTECA = {
    "nombre": "lector",
    "atributos": [_pk(), {"nombre": "estado", "tipo": "VARCHAR(20)", "nulo": False}],
    "restricciones": ["estado debe ser 'activo' o 'suspendido'"],
}


def _endpoint(ident, metodo, ruta, **extra) -> dict:
    base = {"id": ident, "metodo": metodo, "ruta": ruta, "descripcion": extra.pop("descripcion", "Hace algo."),
            "respuestas": extra.pop("respuestas", [{"codigo": 200, "cuando": "Listo."}])}
    base.update(extra)
    return base


# ---------------------------------------------------------------------------
# Vacío 1 · un endpoint deja una columna en un valor que la restricción de Datos no permite
# ---------------------------------------------------------------------------


def test_v1_valor_en_el_ejemplo_json_que_la_restriccion_no_permite_es_error():
    api = ArtefactoApi.model_validate({"endpoints": [_endpoint(
        "EP-07", "POST", "/lectores/{id}/baja", entidades=["lector"],
        respuestas=[{"codigo": 200, "cuando": "Lector dado de baja.", "ejemplo": json.dumps({"id": 4, "estado": "dado_de_baja"})}],
    )]})
    hallazgos = vacios.valores_fuera_de_restriccion(_datos([SOCIO_BIBLIOTECA]), api)
    assert len(hallazgos) == 1 and hallazgos[0][0] == "error"
    assert "EP-07" in hallazgos[0][1] and "'dado_de_baja'" in hallazgos[0][1] and "lector.estado" in hallazgos[0][1]


def test_v1_tambien_con_solo_dos_valores_permitidos_y_en_el_texto():
    """El chequeo de estados de la Revisión exigía 3 o más valores permitidos; este no."""
    api = ArtefactoApi.model_validate({"endpoints": [_endpoint(
        "EP-08", "POST", "/lectores/{id}/rechazo", entidades=["lector"],
        descripcion="El bibliotecario rechaza la inscripción: el lector queda en estado 'rechazado' y no se borra.",
    )]})
    hallazgos = vacios.valores_fuera_de_restriccion(_datos([SOCIO_BIBLIOTECA]), api)
    assert [h[0] for h in hallazgos] == ["error"] and "'rechazado'" in hallazgos[0][1]


def test_v1_valor_permitido_o_de_otra_entidad_no_es_hallazgo():
    prestamo = {
        "nombre": "prestamo",
        "atributos": [_pk(), {"nombre": "estado", "tipo": "VARCHAR(20)"}],
        "restricciones": ["estado debe ser 'vigente', 'devuelto' o 'atrasado'"],
    }
    api = ArtefactoApi.model_validate({"endpoints": [
        _endpoint("EP-01", "POST", "/lectores/{id}/suspension", entidades=["lector"],
                  descripcion="Deja al lector en estado 'suspendido'."),
        # «devuelto» es de préstamo, y este endpoint solo usa préstamo: no se compara con lector.
        _endpoint("EP-02", "POST", "/prestamos/{id}/devolucion", entidades=["prestamo"],
                  respuestas=[{"codigo": 200, "cuando": "Devuelto.", "ejemplo": '{"estado": "devuelto"}'}]),
        # Las respuestas de error no cambian el estado: no se miran.
        _endpoint("EP-03", "POST", "/lectores/{id}/reactivacion", entidades=["lector"],
                  respuestas=[{"codigo": 409, "cuando": "El lector no está en estado 'bloqueado_temporal'.", "codigo_error": "NO_SUSPENDIDO"}]),
        # Una etiqueta para mostrar («Activo hoy») no es un valor de la columna.
        _endpoint("EP-04", "GET", "/lectores", entidades=["lector"], descripcion="Muestra el estado 'Activo hoy' en la lista."),
    ]})
    assert vacios.valores_fuera_de_restriccion(_datos([SOCIO_BIBLIOTECA, prestamo]), api) == []


# ---------------------------------------------------------------------------
# Vacío 2 · un índice «parcial» sin condición
# ---------------------------------------------------------------------------

CITA_VETERINARIA = {
    "nombre": "cita",
    "atributos": [
        _pk(), {"nombre": "veterinario_id", "tipo": "BIGINT"}, {"nombre": "inicio", "tipo": "TIMESTAMPTZ"},
        {"nombre": "estado", "tipo": "VARCHAR(20)"},
    ],
    "restricciones": ["estado debe ser 'agendada', 'atendida' o 'anulada'"],
}


def test_v2_indice_que_dice_ser_parcial_sin_condicion_es_error():
    cita = dict(CITA_VETERINARIA, indices=[{
        "columnas": ["veterinario_id", "inicio"], "unico": True,
        "descripcion": "Índice único parcial: solo aplica a las citas agendadas o atendidas.",
    }])
    hallazgos = vacios.indices_parciales(_datos([cita]))
    assert len(hallazgos) == 1 and hallazgos[0][0] == "error" and "condicion" in hallazgos[0][1]


def test_v2_con_condicion_el_ddl_lleva_where_y_no_hay_hallazgo():
    cita = dict(CITA_VETERINARIA, indices=[{
        "columnas": ["veterinario_id", "inicio"], "unico": True, "condicion": "estado IN ('agendada', 'atendida')",
        "descripcion": "Índice único parcial: solo aplica a las citas agendadas o atendidas.",
    }])
    datos = _datos([cita])
    assert vacios.indices_parciales(datos) == []
    assert "ON cita (veterinario_id, inicio) WHERE estado IN ('agendada', 'atendida');" in ddl_sql(datos)


def test_v2_condicion_que_no_usa_ninguna_columna_es_error_y_un_indice_normal_no_es_hallazgo():
    cita = dict(CITA_VETERINARIA, indices=[
        {"columnas": ["veterinario_id"], "condicion": "situacion = 'abierta'"},
        {"columnas": ["inicio"], "descripcion": "Para la agenda del día."},
    ])
    hallazgos = vacios.indices_parciales(_datos([cita]))
    assert len(hallazgos) == 1 and "situacion = 'abierta'" in hallazgos[0][1]


def test_v2_el_error_aparece_en_la_etapa_datos():
    p = completar_hasta(Proyecto.nuevo("Cowork Sur", "Reservas de salas."), Etapa.DATOS)
    datos = json.loads(json.dumps(BASE[Etapa.DATOS]))
    datos["entidades"][0]["indices"] = [{"columnas": [datos["entidades"][0]["atributos"][0]["nombre"]], "unico": True,
                                         "descripcion": "Solo cuenta las filas vigentes."}]
    p.etapas[Etapa.DATOS].artefacto = ArtefactoDatos.model_validate(datos).model_dump(mode="json")
    assert any("condición" in x.descripcion and x.severidad == "error" for x in verificar_etapa(p, Etapa.DATOS))


# ---------------------------------------------------------------------------
# Vacío 3 · una acción de una persona que ninguna pantalla ofrece
# ---------------------------------------------------------------------------


def _frontend(acciones: list[dict]) -> ArtefactoFrontend:
    return ArtefactoFrontend.model_validate({"pantallas": [{"id": "PANT-01", "nombre": "Salas", "acciones": acciones}]})


API_COWORK = ArtefactoApi.model_validate({"endpoints": [
    _endpoint("EP-01", "GET", "/salas", roles=["Miembro"], requiere_autenticacion=True),
    _endpoint("EP-02", "POST", "/reservas", roles=["Miembro"], requiere_autenticacion=True, requisitos=["RF-02"]),
    _endpoint("EP-03", "POST", "/miembros/{id}/rechazo", roles=["Encargado"], requiere_autenticacion=True, requisitos=["RF-05"]),
    _endpoint("EP-04", "POST", "/reservas/vencidas", roles=["Sistema"], descripcion="Cancela las reservas sin pago."),
    _endpoint("EP-05", "POST", "/pagos/aviso", roles=["Encargado"], descripcion="Webhook del proveedor de pagos."),
    _endpoint("EP-06", "GET", "/informes/uso", roles=["Encargado"], requiere_autenticacion=True),
]})


def test_v3_endpoint_con_roles_que_cambia_datos_y_ninguna_pantalla_usa_es_error():
    hallazgos, senalados = vacios.acciones_sin_pantalla(API_COWORK, _frontend([
        {"etiqueta": "Ver salas", "endpoint": "EP-01"}, {"etiqueta": "Reservar", "endpoint": "EP-02"},
    ]))
    assert senalados == {"EP-03"}
    assert hallazgos[0][0] == "error" and "EP-03" in hallazgos[0][1] and "RF-05" in hallazgos[0][1] and "Encargado" in hallazgos[0][1]


def test_v3_en_la_etapa_frontend_es_error_y_no_se_repite_como_advertencia():
    p = completar_hasta(Proyecto.nuevo("Cowork Sur", "Reservas de salas."), Etapa.FRONTEND)
    p.etapas[Etapa.API].artefacto = API_COWORK.model_dump(mode="json")
    p.etapas[Etapa.FRONTEND].artefacto = _frontend([{"etiqueta": "Reservar", "endpoint": "EP-02"}]).model_dump(mode="json")
    sobre_ep03 = [x for x in verificar_etapa(p, Etapa.FRONTEND) if "EP-03" in x.descripcion]
    assert [x.severidad for x in sobre_ep03] == ["error"]
    # GET sin pantalla, procesos automáticos y webhooks siguen siendo solo una advertencia (o nada).
    sobre_ep06 = [x for x in verificar_etapa(p, Etapa.FRONTEND) if "EP-06" in x.descripcion]
    assert [x.severidad for x in sobre_ep06] == ["advertencia"]


def test_v3_sin_pantallas_no_se_exige_nada():
    assert vacios.acciones_sin_pantalla(API_COWORK, ArtefactoFrontend()) == ([], set())


# ---------------------------------------------------------------------------
# Vacío 4 · la prueba espera un código de error que el endpoint no documenta («403 CODIGO», sin la palabra código)
# ---------------------------------------------------------------------------


def _caso(ident: str, componente: str, entonces: str, dado: str = "Datos.") -> CasoPrueba:
    return CasoPrueba(id=ident, nombre="Caso", tipo="funcional", clase="error", origen="RF-01", cita="x",
                      componente=componente, dado=dado, cuando="Acción.", entonces=entonces)


def test_v4_codigo_citado_junto_al_http_sin_la_palabra_codigo():
    api = ArtefactoApi.model_validate({"endpoints": [_endpoint("EP-04", "POST", "/pedidos", respuestas=[
        {"codigo": 403, "cuando": "Cuenta pendiente.", "codigo_error": "CUENTA_PENDIENTE"},
        {"codigo": 409, "cuando": "Sin stock.", "codigo_error": "SIN_STOCK"},
    ])]})
    hallazgos = coherencia.problemas_codigos_de_error(api, [
        _caso("PR-10", "EP-04", "403 CUENTA_BLOQUEADA. No se crea el pedido."),
        _caso("PR-11", "EP-04", "Responde 409 (SIN_STOCK) y el stock no cambia."),
    ])
    assert len(hallazgos) == 1 and "PR-10" in hallazgos[0][1] and "CUENTA_BLOQUEADA" in hallazgos[0][1]


# ---------------------------------------------------------------------------
# Vacío 5 · respuestas de error sin código, o un código para dos causas
# ---------------------------------------------------------------------------


def test_v5_respuesta_de_error_sin_codigo_cuando_las_demas_lo_traen_es_error():
    api = ArtefactoApi.model_validate({"endpoints": [
        _endpoint("EP-01", "POST", "/lectores", respuestas=[
            {"codigo": 201, "cuando": "Creado."},
            {"codigo": 409, "cuando": "El RUT ya está inscrito."},
            {"codigo": 422, "cuando": "Faltan datos.", "codigo_error": "VALIDACION_FALLIDA"},
        ]),
        _endpoint("EP-02", "POST", "/prestamos", respuestas=[
            {"codigo": 401, "cuando": "Sin sesión.", "codigo_error": "NO_AUTENTICADO"},
            {"codigo": 409, "cuando": "Libro prestado.", "codigo_error": "LIBRO_NO_DISPONIBLE"},
        ]),
    ]})
    errores = [h for h in vacios.respuestas_sin_codigo(api) if h[0] == "error"]
    assert len(errores) == 1 and "EP-01 responde 409" in errores[0][1]


def test_v5_una_api_sin_codigos_de_error_no_exige_codigos():
    api = ArtefactoApi.model_validate({"endpoints": [_endpoint("EP-01", "POST", "/x", respuestas=[
        {"codigo": 404, "cuando": "No existe."}, {"codigo": 409, "cuando": "Repetido."},
    ])]})
    assert vacios.respuestas_sin_codigo(api) == []


def test_v5_un_codigo_que_nombra_solo_una_de_dos_causas_es_advertencia():
    api = ArtefactoApi.model_validate({"endpoints": [_endpoint("EP-01", "POST", "/clientes", respuestas=[
        {"codigo": 409, "cuando": "Ya existe un cliente con ese correo o con ese RUT.", "codigo_error": "CORREO_EN_USO"},
        {"codigo": 409, "cuando": "La mesa ya está ocupada o bloqueada por limpieza.", "codigo_error": "MESA_NO_DISPONIBLE"},
    ])]})
    hallazgos = vacios.respuestas_sin_codigo(api)
    assert [h[0] for h in hallazgos] == ["advertencia"]
    assert "CORREO_EN_USO" in hallazgos[0][1] and "rut" in hallazgos[0][1]


# ---------------------------------------------------------------------------
# Vacío 6 · una prueba cuenta como vigente un registro que a la hora simulada ya venció
# ---------------------------------------------------------------------------

DATOS_PANADERIA = _datos([{
    "nombre": "encargo",
    "atributos": [_pk(), {"nombre": "estado", "tipo": "VARCHAR(20)"}, {"nombre": "vence_en", "tipo": "TIMESTAMPTZ"}],
}])
ENCARGOS = [ConjuntoDatos(nombre="encargos", entidad="encargo", registros=json.dumps([
    {"id": 7, "estado": "por_retirar", "vence_en": "2025-03-04T09:55:00-03:00"},
    {"id": 8, "estado": "por_retirar", "vence_en": "2025-03-04T18:00:00-03:00"},
    {"id": 9, "estado": "anulado", "vence_en": "2025-03-04T08:00:00-03:00"},
]))]


def test_v6_registro_vencido_a_la_hora_simulada_es_error():
    casos = [_caso("PR-20", "EP-03", "422 LIMITE_ENCARGOS.", dado="Cliente con encargo 7 y encargo 8 por retirar. Hora simulada 2025-03-04 10:00 (-03:00).")]
    hallazgos = vacios.registros_vencidos(DATOS_PANADERIA, casos, ENCARGOS)
    assert len(hallazgos) == 1 and hallazgos[0][0] == "error"
    assert "PR-20" in hallazgos[0][1] and "encargo 7" in hallazgos[0][1]


def test_v6_usa_la_hora_simulada_de_las_otras_pruebas_y_la_inicial_del_registro():
    casos = [
        _caso("PR-01", "EP-01", "200.", dado="Hora simulada 2025-03-04 10:00 (-03:00)."),
        _caso("PR-02", "EP-03", "201.", dado="El cliente tiene E7 y E8."),
    ]
    assert [h[1][:5] for h in vacios.registros_vencidos(DATOS_PANADERIA, casos, ENCARGOS)] == ["PR-02"]


def test_v6_sin_hallazgo_si_la_prueba_habla_del_vencimiento_o_el_registro_esta_terminado():
    casos = [
        _caso("PR-30", "EP-05", "El encargo 7 queda anulado.", dado="Encargo 7 vencido. Hora simulada 2025-03-04 10:00."),
        _caso("PR-31", "EP-03", "201.", dado="Encargo 9 anulado y encargo 8. Hora simulada 2025-03-04 10:00 (-03:00)."),
    ]
    assert vacios.registros_vencidos(DATOS_PANADERIA, casos, ENCARGOS) == []


# ---------------------------------------------------------------------------
# En la Revisión se agregan endpoints, estados y pruebas: los cruces se repiten ahí
# ---------------------------------------------------------------------------


def test_revision_repite_los_cruces_entre_etapas():
    p = completar_hasta(Proyecto.nuevo("Biblioteca Norte", "Préstamos de libros."), Etapa.ARQUITECTURA)
    assert consistencia._cruces_t142(p) == []
    datos = ArtefactoDatos.model_validate(p.etapas[Etapa.DATOS].artefacto)
    datos.entidades.append(ArtefactoDatos.model_validate({"entidades": [SOCIO_BIBLIOTECA]}).entidades[0])
    p.etapas[Etapa.DATOS].artefacto = datos.model_dump(mode="json")
    api = ArtefactoApi.model_validate(p.etapas[Etapa.API].artefacto)
    api.endpoints.append(ArtefactoApi.model_validate({"endpoints": [_endpoint(
        "EP-90", "POST", "/lectores/{id}/rechazo", entidades=["lector"], roles=["Bibliotecario"], requiere_autenticacion=True,
        descripcion="Deja al lector en estado 'rechazado'.",
    )]}).endpoints[0])
    p.etapas[Etapa.API].artefacto = api.model_dump(mode="json")
    textos = [x.descripcion for x in verificar_etapa(p, Etapa.REVISION) if x.severidad == "error"]
    assert any("'rechazado'" in t for t in textos)
    assert any("EP-90" in t and "ninguna pantalla" in t for t in textos)
