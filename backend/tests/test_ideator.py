"""Proceso de definición a través de la API, con la IA simulada (ProveedorFalso del núcleo)."""

from datetime import timedelta

import pytest
from ideator.proveedores import ErrorProveedor
from sqlalchemy import select, update

from app.modelos import RegistroAuditoria, ahora
from app.modelos_ideator import EstadoIdeator, Mensaje, Pregunta

from conftest import agregar_miembro
from datos_ideator import ARTEFACTOS

ORDEN = ["producto", "datos", "api", "frontend", "pruebas", "arquitectura"]


def url(proyecto, ruta=""):
    return f"/proyectos/{proyecto['id']}{ruta}"


def completar_etapa(cliente, proyecto, tipo):
    version = cliente.get(url(proyecto, f"/etapas/{tipo}")).json()["version"]
    r = cliente.put(url(proyecto, f"/etapas/{tipo}/artefacto"), json={"artefacto": ARTEFACTOS[tipo], "version": version})
    assert r.status_code == 200, r.text
    r = cliente.post(url(proyecto, f"/etapas/{tipo}/aprobar"))
    assert r.status_code == 200, r.text
    return r.json()


def llevar_hasta(cliente, proyecto, ultima):
    for tipo in ORDEN[: ORDEN.index(ultima) + 1]:
        completar_etapa(cliente, proyecto, tipo)


# --- Estado inicial y permisos -----------------------------------------------------------------


def test_proyecto_nuevo_parte_en_producto(ana, proyecto):
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert resumen["etapa_actual"] == "producto"
    assert [(e["tipo"], e["estado"]) for e in resumen["etapas"]] == [
        ("producto", "en_curso"), ("datos", "bloqueada"), ("api", "bloqueada"),
        ("frontend", "bloqueada"), ("pruebas", "bloqueada"), ("arquitectura", "bloqueada"), ("revision", "bloqueada"),
    ]
    assert resumen["listo_para_generar"] is False
    assert resumen["ocupado"] is None
    detalle = ana.get(url(proyecto, "/etapas/producto")).json()
    assert detalle["es_actual"] and detalle["artefacto"]["requisitos_funcionales"] == []
    assert detalle["faltantes_para_aprobar"] == []  # sin bloqueantes: se puede aprobar
    assert "Falta el nombre del producto." in detalle["pendientes"]
    assert resumen["etapas"][0]["pendientes"] > 0 and resumen["etapas"][1]["pendientes"] == 0


def test_permisos_del_proceso(ana, beto, nuevo_cliente, proyecto, ia):
    viewer = nuevo_cliente("vi@ejemplo.cl", "Vi")
    agregar_miembro(ana, viewer, proyecto["id"], "viewer")
    assert viewer.get(url(proyecto, "/ideator")).status_code == 200
    assert viewer.get(url(proyecto, "/etapas/producto/mensajes")).status_code == 200
    r = viewer.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "ROL_INSUFICIENTE"
    assert viewer.post(url(proyecto, "/etapas/producto/aprobar")).status_code == 403
    assert beto.get(url(proyecto, "/ideator")).status_code == 403
    assert nuevo_cliente().get(url(proyecto, "/ideator")).status_code == 401
    assert ia.llamadas == []


def test_etapa_inexistente_es_404(ana, proyecto):
    r = ana.get(url(proyecto, "/etapas/marketing"))
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "ETAPA_NO_ENCONTRADA"


# --- Conversación ----------------------------------------------------------------------------


def test_turno_guarda_artefacto_preguntas_mensajes_y_auditoria(app, ana, proyecto, ia):
    ia.agregar({
        "mensaje": "Registré el nombre y el problema.",
        "cambios": [
            {"campo": "nombre_producto", "respaldo": "Se llama FarmaCerca", "valor": "FarmaCerca"},
            {"campo": "problema", "respaldo": "precios dispersos", "valor": "Precios dispersos"},
        ],
        "preguntas_nuevas": [{
            "texto": "¿De dónde salen los precios?", "opciones": ["Sitios web", "Farmacias"], "bloqueante": True,
            "motivo": "Cambia el modelo de datos y las integraciones.",
            "sugerencia": "Lo habitual es leer los sitios web públicos de cada cadena.",
        }],
        "supuestos_nuevos": ["Precios en CLP"],
    })
    r = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Se llama FarmaCerca. Resuelve los precios dispersos."})
    assert r.status_code == 200, r.text
    turno = r.json()
    assert turno["campos_cambiados"] == ["nombre_producto", "problema"]
    assert turno["preguntas_nuevas"][0]["codigo"] == "P-001" and turno["preguntas_nuevas"][0]["bloqueante"]
    assert turno["supuestos_nuevos"][0]["codigo"] == "S-001"
    assert turno["resumen"]["etapas"][0]["bloqueantes_abiertas"] == 1

    etapa = ana.get(url(proyecto, "/etapas/producto")).json()
    assert etapa["artefacto"]["nombre_producto"] == "FarmaCerca" and etapa["version"] == 1
    assert etapa["preguntas"][0]["sugerencia"].startswith("Lo habitual")

    historial = ana.get(url(proyecto, "/etapas/producto/mensajes")).json()
    assert [(m["rol"], m["autor_nombre"]) for m in historial] == [("usuario", "Ana"), ("asistente", "ThinkIT")]

    # La IA recibió el contexto del proyecto
    assert "Comparar precios de farmacias" in ia.llamadas[0]["mensajes"][-1]["content"]

    with app.state.fabrica_sesiones() as db:
        acciones = db.scalars(select(RegistroAuditoria.accion).where(RegistroAuditoria.accion == "artefacto_actualizado")).all()
        assert acciones == ["artefacto_actualizado"]
        assert db.get(EstadoIdeator, __import__("uuid").UUID(proyecto["id"])).ocupado_desde is None


def test_codigos_de_pregunta_correlativos_entre_solicitudes(ana, proyecto, ia):
    for texto in ("¿Web o móvil?", "¿Hay cuentas?"):
        ia.agregar({"mensaje": "ok", "preguntas_nuevas": [{"texto": texto, "bloqueante": False}]})
        ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "x"})
    codigos = [p["codigo"] for p in ana.get(url(proyecto, "/preguntas")).json()]
    assert codigos == ["P-001", "P-002"]


def test_historial_de_la_etapa_llega_a_la_ia(ana, proyecto, ia):
    ia.agregar({"mensaje": "Primera respuesta"}, {"mensaje": "Segunda respuesta"})
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Primer mensaje"})
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Segundo mensaje"})
    enviados = ia.llamadas[1]["mensajes"]
    assert enviados[0] == {"role": "user", "content": "Primer mensaje"}
    assert enviados[1] == {"role": "assistant", "content": "Primera respuesta"}


def test_responder_pregunta(ana, beto, proyecto, ia):
    agregar_miembro(ana, beto, proyecto["id"], "editor")
    ia.agregar(
        {"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Web o móvil?", "opciones": ["Web", "Android"], "bloqueante": True}]},
        {"mensaje": "Android.", "cambios": [{"campo": "plataformas", "valor": ["Android"]}], "preguntas_resueltas": ["P-001"]},
    )
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    r = beto.post(url(proyecto, "/preguntas/P-001/responder"), json={"respuesta": "Android"})
    assert r.status_code == 200 and r.json()["preguntas_resueltas"] == ["P-001"]
    pregunta = ana.get(url(proyecto, "/preguntas?estado=respondida")).json()[0]
    assert pregunta["respondida_por"] == "Beto" and "Android" in pregunta["respuesta"]
    assert "P-001" in ia.llamadas[1]["mensajes"][-1]["content"]
    assert ana.post(url(proyecto, "/preguntas/P-001/responder"), json={"respuesta": "x"}).status_code == 409
    assert ana.post(url(proyecto, "/preguntas/P-099/responder"), json={"respuesta": "x"}).status_code == 404


def test_descartar_y_reclasificar_pregunta(ana, proyecto, ia):
    ia.agregar({"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Color del logo?", "bloqueante": True}]})
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    r = ana.patch(url(proyecto, "/preguntas/P-001"), json={"bloqueante": False})
    assert r.status_code == 200 and r.json()["bloqueante"] is False
    r = ana.patch(url(proyecto, "/preguntas/P-001"), json={"estado": "descartada"})
    assert r.json()["estado"] == "descartada" and r.json()["respondida_por"] == "Ana"
    assert ana.patch(url(proyecto, "/preguntas/P-001"), json={}).status_code == 422
    assert ana.patch(url(proyecto, "/preguntas/P-404"), json={"bloqueante": True}).status_code == 404


def test_respuesta_invalida_de_la_ia_no_guarda_nada(app, ana, proyecto, ia):
    # T115: un cambio que no se puede aplicar ya no hace fallar el turno (se descarta); lo que sí falla es una
    # respuesta que no sirve en absoluto, como un texto que no es JSON, repetida en los 3 intentos.
    malo = "no es un JSON"
    ia.agregar(malo, malo, malo)
    r = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    assert r.status_code == 422  # T109: antes 502, que el túnel puede reemplazar
    assert r.json()["error"]["codigo"] == "IA_RESPUESTA_INVALIDA"
    assert "volvió al cuadro" in r.json()["error"]["mensaje"]
    assert r.json()["error"]["detalles"]
    assert ana.get(url(proyecto, "/etapas/producto/mensajes")).json() == []
    # el bloqueo quedó libre: el siguiente turno funciona
    ia.agregar({"mensaje": "Ahora sí"})
    assert ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}).status_code == 200


def test_ia_no_disponible_es_503_y_libera_el_bloqueo(app, ana, proyecto, ia, monkeypatch):
    def caida(*_args, **_kwargs):
        raise ErrorProveedor("No se pudo conectar con LM Studio")

    monkeypatch.setattr(ia, "generar_json", caida)
    r = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    assert r.status_code == 503 and r.json()["error"]["codigo"] == "IA_NO_DISPONIBLE"
    assert "LM Studio" in r.json()["error"]["mensaje"]
    assert ana.get(url(proyecto, "/ideator")).json()["ocupado"] is None


def test_proyecto_ocupado_por_otro_integrante(app, ana, beto, proyecto, ia):
    import uuid

    agregar_miembro(ana, beto, proyecto["id"], "editor")
    ana.get(url(proyecto, "/ideator"))  # inicializa el estado
    pid = uuid.UUID(proyecto["id"])
    with app.state.fabrica_sesiones() as db:
        db.execute(update(EstadoIdeator).where(EstadoIdeator.proyecto_id == pid).values(
            ocupado_desde=ahora(), ocupado_por=uuid.UUID(ana.usuario["id"])))
        db.commit()
    r = beto.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "PROYECTO_OCUPADO"
    assert r.json()["error"]["detalles"]["ocupado_por"] == "Ana"
    assert beto.get(url(proyecto, "/ideator")).json()["ocupado"]["por"] == "Ana"
    assert ia.llamadas == []

    # Un bloqueo abandonado (más viejo que el máximo) no impide trabajar
    with app.state.fabrica_sesiones() as db:
        db.execute(update(EstadoIdeator).where(EstadoIdeator.proyecto_id == pid).values(
            ocupado_desde=ahora() - timedelta(minutes=10)))
        db.commit()
    ia.agregar({"mensaje": "ok"})
    assert beto.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}).status_code == 200


def test_solo_se_trabaja_en_la_etapa_actual(ana, proyecto):
    r = ana.post(url(proyecto, "/etapas/datos/mensajes"), json={"contenido": "Hola"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "ETAPA_NO_ACTUAL"
    assert r.json()["error"]["detalles"] == {"etapa_actual": "producto"}
    assert ana.post(url(proyecto, "/etapas/datos/aprobar")).status_code == 409


# --- Edición manual, aprobación y reapertura -------------------------------------------------


def test_edicion_manual_con_version_y_validacion(ana, proyecto):
    r = ana.put(url(proyecto, "/etapas/producto/artefacto"), json={"artefacto": ARTEFACTOS["producto"], "version": 3})
    assert r.status_code == 409 and r.json()["error"]["detalles"] == {"version_actual": 0}
    r = ana.put(url(proyecto, "/etapas/producto/artefacto"), json={"artefacto": {"requisitos_funcionales": [{"x": 1}]}, "version": 0})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "ARTEFACTO_INVALIDO"
    assert any("Requisitos funcionales" in d for d in r.json()["error"]["detalles"])  # T137: en palabras del cliente
    r = ana.put(url(proyecto, "/etapas/producto/artefacto"), json={"artefacto": ARTEFACTOS["producto"], "version": 0})
    assert r.status_code == 200 and r.json()["version"] == 1
    assert r.json()["faltantes_para_aprobar"] == []


def test_aprobar_con_bloqueante_es_409_con_la_lista(ana, proyecto, ia):
    ia.agregar({
        "mensaje": "Una duda vital.",
        "preguntas_nuevas": [{"texto": "¿Los usuarios necesitan cuenta?", "bloqueante": True, "motivo": "Cambia datos y API."}],
    })
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Quiero una app"})
    r = ana.post(url(proyecto, "/etapas/producto/aprobar"))
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "ETAPA_NO_APROBABLE"
    detalles = r.json()["error"]["detalles"]
    assert detalles == ["Pregunta bloqueante abierta P-001: ¿Los usuarios necesitan cuenta?"]


def test_aprobar_con_pendientes_avanza_y_los_exige_al_generar(ana, proyecto):
    r = ana.post(url(proyecto, "/etapas/producto/aprobar"))
    assert r.status_code == 200, r.text
    resumen = r.json()
    assert resumen["etapa_actual"] == "datos" and resumen["etapas"][0]["pendientes"] > 0
    assert "Pendiente de Producto: Falta el nombre del producto." in resumen["problemas_para_generar"]
    producto = ana.get(url(proyecto, "/etapas/producto")).json()
    assert producto["estado"] == "aprobada" and "Falta el nombre del producto." in producto["pendientes"]


def test_aprobar_avanza_y_guarda_la_version_aprobada(ana, proyecto):
    resumen = completar_etapa(ana, proyecto, "producto")
    assert resumen["etapa_actual"] == "datos"
    assert resumen["etapas"][0]["estado"] == "aprobada" and resumen["etapas"][1]["estado"] == "en_curso"
    producto = ana.get(url(proyecto, "/etapas/producto")).json()
    assert producto["versiones_aprobadas"] == [{"version": 1, "aprobada_en": producto["versiones_aprobadas"][0]["aprobada_en"], "aprobada_por": "Ana"}]
    r = ana.put(url(proyecto, "/etapas/producto/artefacto"), json={"artefacto": ARTEFACTOS["producto"], "version": 1})
    assert r.status_code == 409  # ya no es la etapa actual


def test_reabrir_desactualiza_las_siguientes(ana, proyecto):
    llevar_hasta(ana, proyecto, "api")
    r = ana.post(url(proyecto, "/etapas/datos/reabrir"))
    assert r.status_code == 200
    assert r.json()["desactualizadas"] == ["api", "frontend"]
    estados = {e["tipo"]: e["estado"] for e in r.json()["resumen"]["etapas"]}
    assert estados == {"producto": "aprobada", "datos": "en_curso", "api": "desactualizada",
                       "frontend": "desactualizada", "pruebas": "bloqueada", "arquitectura": "bloqueada",
                       "revision": "bloqueada"}
    # reaprobar sin cambios no duplica la versión guardada
    assert ana.post(url(proyecto, "/etapas/datos/aprobar")).status_code == 200
    assert len(ana.get(url(proyecto, "/etapas/datos")).json()["versiones_aprobadas"]) == 1
    assert ana.post(url(proyecto, "/etapas/revision/reabrir")).status_code == 409


def test_proponer_genera_el_artefacto_de_la_etapa(ana, proyecto, ia):
    completar_etapa(ana, proyecto, "producto")
    ia.agregar({"mensaje": "Propuesta del modelo de datos.", "artefacto": ARTEFACTOS["datos"], "supuestos_nuevos": ["IDs BIGINT"]})
    r = ana.post(url(proyecto, "/etapas/datos/proponer"))
    assert r.status_code == 200, r.text
    assert ia.llamadas[-1]["nombre_esquema"] == "propuesta_datos"
    assert ana.get(url(proyecto, "/etapas/datos")).json()["artefacto"]["motor"] == "PostgreSQL 16"
    r = ana.post(url(proyecto, "/etapas/producto/proponer"))
    assert r.status_code == 409


def test_pregunta_de_etapa_anterior_no_se_responde_desde_otra(ana, proyecto, ia):
    ia.agregar({"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Tono de los textos?", "bloqueante": False}]})
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    completar_etapa(ana, proyecto, "producto")  # la pregunta no bloquea, así que se puede aprobar
    r = ana.post(url(proyecto, "/preguntas/P-001/responder"), json={"respuesta": "Formal"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "PREGUNTA_DE_OTRA_ETAPA"


def test_contradiccion_bloquea_la_aprobacion(ana, proyecto, ia):
    version = ana.get(url(proyecto, "/etapas/producto")).json()["version"]
    ana.put(url(proyecto, "/etapas/producto/artefacto"), json={"artefacto": ARTEFACTOS["producto"], "version": version})
    ia.agregar({"mensaje": "Detecté un choque.", "contradicciones": [{"descripcion": "RN-01 choca con lo nuevo", "antes": "RN-01: solo sucursales con stock", "ahora": "Mostrar también sin stock"}]})
    turno = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Mostrar también sin stock"}).json()
    assert turno["contradicciones"][0]["origen"] == "contradiccion"
    r = ana.post(url(proyecto, "/etapas/producto/aprobar"))
    assert r.status_code == 409 and any("Contradicción" in d for d in r.json()["error"]["detalles"])


def test_proyecto_eliminado_borra_el_proceso(app, ana, proyecto, ia):
    ia.agregar({"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Algo?", "bloqueante": True}]})
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    assert ana.delete(url(proyecto)).status_code == 204
    with app.state.fabrica_sesiones() as db:
        assert db.scalars(select(Pregunta)).all() == []
        assert db.scalars(select(Mensaje)).all() == []


@pytest.mark.parametrize("ruta", ["/etapas/producto/mensajes", "/preguntas"])
def test_lecturas_de_proyecto_ajeno_son_403(beto, proyecto, ruta):
    assert beto.get(url(proyecto, ruta)).status_code == 403


@pytest.mark.skipif(not __import__("conftest").URL_PRUEBAS.startswith("postgresql"), reason="requiere PostgreSQL")
def test_dos_turnos_simultaneos_uno_espera(ana, beto, proyecto, ia, monkeypatch):
    """Dos integrantes envían un mensaje a la vez: uno se procesa y el otro recibe 409, sin perder datos."""
    import threading
    import time

    agregar_miembro(ana, beto, proyecto["id"], "editor")
    ana.get(url(proyecto, "/ideator"))
    original = ia.generar_json

    def lenta(*args, **kwargs):
        time.sleep(1.0)
        return original(*args, **kwargs)

    monkeypatch.setattr(ia, "generar_json", lenta)
    ia.agregar({"mensaje": "Primer turno", "cambios": [{"campo": "problema", "respaldo": "ana", "valor": "Precios dispersos"}]},
               {"mensaje": "Segundo turno"})
    estados = {}

    def enviar(nombre, cliente):
        estados[nombre] = cliente.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": nombre}).status_code

    hilos = [threading.Thread(target=enviar, args=(n, c)) for n, c in (("ana", ana), ("beto", beto))]
    for hilo in hilos:
        hilo.start()
        time.sleep(0.2)
    for hilo in hilos:
        hilo.join()
    assert sorted(estados.values()) == [200, 409]
    assert len(ana.get(url(proyecto, "/etapas/producto/mensajes")).json()) == 2
    assert ana.get(url(proyecto, "/etapas/producto")).json()["artefacto"]["problema"] == "Precios dispersos"
    assert ana.get(url(proyecto, "/ideator")).json()["ocupado"] is None
