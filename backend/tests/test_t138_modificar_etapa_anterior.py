"""T138: la respuesta de una pregunta de una etapa anterior se modifica desde esa etapa, sin reabrirla a mano.

Con `reabrir: true`, el mismo pedido reabre la etapa (las siguientes quedan por revisar) y pasa la respuesta nueva
por la IA. Si algo falla, no se guarda nada: ni la reapertura ni la respuesta."""

from ideator.proveedores import ErrorProveedor

from test_ideator import completar_etapa, llevar_hasta, url
from test_respuestas_en_el_chat import _acciones, _con_pregunta_respondida, _pregunta

CAMBIO_WEB = {"mensaje": "Cambié la plataforma a web.", "cambios": [{"campo": "plataformas", "respaldo": "Web", "valor": ["Web"]}]}


def _estados(cliente, proyecto):
    resumen = cliente.get(url(proyecto, "/ideator")).json()
    return resumen["etapa_actual"], {e["tipo"]: e["estado"] for e in resumen["etapas"]}


def _modificar(cliente, proyecto, respuesta="Web", reabrir=True, anterior=None):
    anterior = _pregunta(cliente, proyecto)["respuesta"] if anterior is None else anterior
    cuerpo = {"respuesta": respuesta, "respuesta_anterior": anterior, "reabrir": reabrir}
    return cliente.put(url(proyecto, "/preguntas/P-001/respuesta"), json=cuerpo)


def test_modificar_desde_una_etapa_aprobada_la_reabre_y_cambia_lo_que_dependia(app, ana, proyecto, ia):
    _con_pregunta_respondida(ana, proyecto, ia)
    llevar_hasta(ana, proyecto, "datos")
    ia.agregar(CAMBIO_WEB)

    r = _modificar(ana, proyecto)
    assert r.status_code == 200, r.text
    assert r.json()["resumen"]["etapa_actual"] == "producto"

    actual, estados = _estados(ana, proyecto)
    assert actual == "producto"
    assert (estados["producto"], estados["datos"], estados["api"], estados["frontend"]) == ("en_curso", "desactualizada", "desactualizada", "bloqueada")
    assert _pregunta(ana, proyecto)["respuesta"] == "Web"
    assert ana.get(url(proyecto, "/etapas/producto")).json()["artefacto"]["plataformas"] == ["Web"]
    assert len(_acciones(app, proyecto, "etapa_reabierta")) == 1
    assert len(_acciones(app, proyecto, "respuesta_modificada")) == 1


def test_desde_la_revision_tambien(ana, proyecto, ia):
    _con_pregunta_respondida(ana, proyecto, ia)
    llevar_hasta(ana, proyecto, "arquitectura")
    assert _estados(ana, proyecto)[0] == "revision"
    ia.agregar(CAMBIO_WEB)

    assert _modificar(ana, proyecto).status_code == 200
    actual, estados = _estados(ana, proyecto)
    assert actual == "producto" and estados["arquitectura"] == "desactualizada"
    assert _pregunta(ana, proyecto)["respuesta"] == "Web"


def test_sin_reabrir_sigue_siendo_409(ana, proyecto, ia):
    _con_pregunta_respondida(ana, proyecto, ia)
    completar_etapa(ana, proyecto, "producto")
    r = _modificar(ana, proyecto, reabrir=False)
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "PREGUNTA_DE_OTRA_ETAPA"
    assert _estados(ana, proyecto)[0] == "datos"


def test_si_la_ia_falla_no_se_reabre_nada(ana, proyecto, ia, monkeypatch):
    _con_pregunta_respondida(ana, proyecto, ia)
    llevar_hasta(ana, proyecto, "datos")

    def falla(*_a, **_k):
        raise ErrorProveedor("sin conexión")

    monkeypatch.setattr(ia, "generar_json", falla)
    assert _modificar(ana, proyecto).status_code >= 500
    actual, estados = _estados(ana, proyecto)
    assert actual == "api" and estados["producto"] == "aprobada" and estados["datos"] == "aprobada"
    assert _pregunta(ana, proyecto)["respuesta"] == "Android"


def test_si_la_ia_no_entiende_no_se_reabre_nada(ana, proyecto, ia):
    _con_pregunta_respondida(ana, proyecto, ia)
    completar_etapa(ana, proyecto, "producto")
    r = _modificar(ana, proyecto, respuesta="asdfghjkl qwerty")
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "RESPUESTA_NO_ENTENDIDA"
    actual, estados = _estados(ana, proyecto)
    assert actual == "datos" and estados["producto"] == "aprobada"
    assert _pregunta(ana, proyecto)["respuesta"] == "Android"


def test_si_la_etapa_no_se_puede_reabrir_no_se_toca_nada(ana, proyecto, ia):
    """Con Producto reabierta, una pregunta de Datos (por revisar) no se puede modificar: falta aprobar Producto."""
    llevar_hasta(ana, proyecto, "producto")
    ia.agregar(
        {"mensaje": "Una duda:", "preguntas_nuevas": [{"texto": "¿Guardamos el historial?", "opciones": ["Sí", "No"], "bloqueante": False, "motivo": "Define una tabla."}]},
        {"mensaje": "Anotado."},
    )
    ana.post(url(proyecto, "/etapas/datos/mensajes"), json={"contenido": "Hola"})
    codigo = next(p["codigo"] for p in ana.get(url(proyecto, "/preguntas")).json() if p["etapa"] == "datos")
    assert ana.post(url(proyecto, f"/preguntas/{codigo}/responder"), json={"respuesta": "Sí"}).status_code == 200
    completar_etapa(ana, proyecto, "datos")
    assert ana.post(url(proyecto, "/etapas/producto/reabrir")).status_code == 200

    r = ana.put(url(proyecto, f"/preguntas/{codigo}/respuesta"), json={"respuesta": "No", "respuesta_anterior": "Sí", "reabrir": True})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "ETAPA_NO_REABRIBLE"
    assert _estados(ana, proyecto)[0] == "producto"


def test_lector_no_puede(ana, beto, proyecto, ia):
    from conftest import agregar_miembro

    agregar_miembro(ana, beto, proyecto["id"], "viewer")
    _con_pregunta_respondida(ana, proyecto, ia)
    completar_etapa(ana, proyecto, "producto")
    assert _modificar(beto, proyecto, anterior="Android").status_code == 403
    assert _estados(ana, proyecto)[0] == "datos"
