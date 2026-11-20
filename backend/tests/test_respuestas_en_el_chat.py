"""T70: las preguntas se responden desde el chat y su respuesta se puede modificar desde el índice."""

import uuid

from ideator.proveedores import ErrorProveedor
from sqlalchemy import select, update

from app.modelos import RegistroAuditoria
from app.modelos_ideator import Pregunta

from conftest import agregar_miembro
from test_ideator import completar_etapa, url

PREGUNTA = {
    "mensaje": "Para empezar:",
    "preguntas_nuevas": [{"texto": "¿Web o móvil?", "opciones": ["Web", "Android"], "bloqueante": True, "motivo": "Define la plataforma."}],
}


def _con_pregunta_respondida(cliente, proyecto, ia, respuesta="Android"):
    ia.agregar(PREGUNTA, {"mensaje": "Anoté Android.", "cambios": [{"campo": "plataformas", "respaldo": "Android", "valor": ["Android"]}]})
    cliente.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    r = cliente.post(url(proyecto, "/preguntas/P-001/responder"), json={"respuesta": respuesta})
    assert r.status_code == 200, r.text


def _pregunta(cliente, proyecto, codigo="P-001"):
    return next(p for p in cliente.get(url(proyecto, "/preguntas")).json() if p["codigo"] == codigo)


def _acciones(app, proyecto, accion):
    with app.state.fabrica_sesiones() as db:
        return db.scalars(
            select(RegistroAuditoria).where(
                RegistroAuditoria.proyecto_id == uuid.UUID(proyecto["id"]), RegistroAuditoria.accion == accion,
            )
        ).all()


def test_responder_queda_en_la_auditoria(app, ana, proyecto, ia):
    _con_pregunta_respondida(ana, proyecto, ia)
    registros = _acciones(app, proyecto, "pregunta_respondida")
    assert len(registros) == 1
    assert registros[0].detalle == {"detalle": "P-001: Android"}
    assert registros[0].entidad_id == "producto"


def test_modificar_respuesta_pasa_por_la_ia_y_queda_registrada(app, ana, beto, proyecto, ia):
    agregar_miembro(ana, beto, proyecto["id"], "editor")
    _con_pregunta_respondida(ana, proyecto, ia)
    ia.agregar({"mensaje": "Cambié la plataforma a web.", "cambios": [{"campo": "plataformas", "respaldo": "Web", "valor": ["Web"]}]})

    r = beto.put(url(proyecto, "/preguntas/P-001/respuesta"), json={"respuesta": "Web", "respuesta_anterior": "Android"})
    assert r.status_code == 200, r.text
    assert r.json()["campos_cambiados"] == ["plataformas"]

    pregunta = _pregunta(ana, proyecto)
    assert (pregunta["estado"], pregunta["respuesta"], pregunta["respondida_por"]) == ("respondida", "Web", "Beto")
    assert ana.get(url(proyecto, "/etapas/producto")).json()["artefacto"]["plataformas"] == ["Web"]

    # La IA recibió la corrección con el mismo prefijo que una respuesta normal y la respuesta anterior.
    enviado = ia.llamadas[-1]["mensajes"][-1]["content"]
    assert "\nRespuesta a P-001 («¿Web o móvil?»): Web\n\n(Corrijo" in enviado
    assert "Corrijo mi respuesta anterior, que era «Android»" in enviado

    registros = _acciones(app, proyecto, "respuesta_modificada")
    assert [r.detalle for r in registros] == [{"detalle": "P-001: «Android» → «Web»"}]


def test_modificar_con_una_respuesta_vieja_es_409(ana, beto, proyecto, ia):
    """Bloqueo optimista: Beto editaba sobre «Android», pero Ana ya la había cambiado a «iOS»."""
    agregar_miembro(ana, beto, proyecto["id"], "editor")
    _con_pregunta_respondida(ana, proyecto, ia)
    assert ana.put(url(proyecto, "/preguntas/P-001/respuesta"), json={"respuesta": "iOS", "respuesta_anterior": "Android"}).status_code == 200
    llamadas = len(ia.llamadas)

    r = beto.put(url(proyecto, "/preguntas/P-001/respuesta"), json={"respuesta": "Web", "respuesta_anterior": "Android"})
    assert r.status_code == 409
    error = r.json()["error"]
    assert error["codigo"] == "VERSION_DESACTUALIZADA" and error["detalles"] == {"respuesta_actual": "iOS"}
    assert len(ia.llamadas) == llamadas  # no se llamó a la IA
    assert _pregunta(ana, proyecto)["respuesta"] == "iOS"
    assert ana.get(url(proyecto, "/ideator")).json()["ocupado"] is None


def test_solo_se_modifica_una_pregunta_respondida(ana, proyecto, ia):
    ia.agregar({"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Web o móvil?", "bloqueante": False}, {"texto": "¿Hay cuentas?", "bloqueante": False}]})
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    ana.patch(url(proyecto, "/preguntas/P-002"), json={"estado": "descartada"})

    r = ana.put(url(proyecto, "/preguntas/P-001/respuesta"), json={"respuesta": "Web", "respuesta_anterior": ""})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "PREGUNTA_NO_RESPONDIDA"
    assert "respóndela desde el chat" in r.json()["error"]["mensaje"]
    r = ana.put(url(proyecto, "/preguntas/P-002/respuesta"), json={"respuesta": "Sí", "respuesta_anterior": ""})
    assert r.status_code == 409 and "descartada" in r.json()["error"]["mensaje"]
    r = ana.put(url(proyecto, "/preguntas/P-099/respuesta"), json={"respuesta": "Sí", "respuesta_anterior": ""})
    assert r.status_code == 404


def test_misma_respuesta_es_422(ana, proyecto, ia):
    _con_pregunta_respondida(ana, proyecto, ia)
    r = ana.put(url(proyecto, "/preguntas/P-001/respuesta"), json={"respuesta": "Android", "respuesta_anterior": "Android"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "RESPUESTA_SIN_CAMBIOS"


def test_lectores_y_ajenos_no_pueden_modificar(ana, beto, nuevo_cliente, proyecto, ia):
    _con_pregunta_respondida(ana, proyecto, ia)
    lector = nuevo_cliente("lu@ejemplo.cl", "Lu")
    agregar_miembro(ana, lector, proyecto["id"], "viewer")
    cuerpo = {"respuesta": "Web", "respuesta_anterior": "Android"}
    r = lector.put(url(proyecto, "/preguntas/P-001/respuesta"), json=cuerpo)
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "ROL_INSUFICIENTE"
    assert lector.post(url(proyecto, "/preguntas/P-001/responder"), json={"respuesta": "Web"}).status_code == 403
    assert beto.put(url(proyecto, "/preguntas/P-001/respuesta"), json=cuerpo).status_code == 403  # no es miembro
    assert nuevo_cliente().put(url(proyecto, "/preguntas/P-001/respuesta"), json=cuerpo).status_code == 401
    assert _pregunta(ana, proyecto)["respuesta"] == "Android"


def test_pregunta_de_una_etapa_aprobada_hay_que_reabrirla(ana, proyecto, ia):
    _con_pregunta_respondida(ana, proyecto, ia)
    completar_etapa(ana, proyecto, "producto")
    r = ana.put(url(proyecto, "/preguntas/P-001/respuesta"), json={"respuesta": "Web", "respuesta_anterior": "Android"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "PREGUNTA_DE_OTRA_ETAPA"


def test_si_la_ia_falla_queda_la_respuesta_anterior(app, ana, proyecto, ia, monkeypatch):
    _con_pregunta_respondida(ana, proyecto, ia)

    def caida(*args, **kwargs):
        raise ErrorProveedor("No se pudo conectar con LM Studio")

    monkeypatch.setattr(ia, "generar_json", caida)
    r = ana.put(url(proyecto, "/preguntas/P-001/respuesta"), json={"respuesta": "Web", "respuesta_anterior": "Android"})
    assert r.status_code == 503
    assert _pregunta(ana, proyecto)["respuesta"] == "Android"
    assert _acciones(app, proyecto, "respuesta_modificada") == []
    assert ana.get(url(proyecto, "/ideator")).json()["ocupado"] is None


def test_respuesta_guardada_con_el_prefijo_antiguo(app, ana, proyecto, ia):
    """Antes de T63 la respuesta repetía la pregunta; al modificarla, a la IA le llega limpia."""
    _con_pregunta_respondida(ana, proyecto, ia)
    antigua = "Respuesta a P-001 («¿Web o móvil?»): Android"
    with app.state.fabrica_sesiones() as db:
        db.execute(update(Pregunta).where(Pregunta.codigo == "P-001").values(respuesta=antigua))
        db.commit()

    r = ana.put(url(proyecto, "/preguntas/P-001/respuesta"), json={"respuesta": "Android", "respuesta_anterior": antigua})
    assert r.status_code == 422  # es la misma respuesta, sin el prefijo
    r = ana.put(url(proyecto, "/preguntas/P-001/respuesta"), json={"respuesta": "Web", "respuesta_anterior": antigua})
    assert r.status_code == 200, r.text
    assert "que era «Android»" in ia.llamadas[-1]["mensajes"][-1]["content"]
