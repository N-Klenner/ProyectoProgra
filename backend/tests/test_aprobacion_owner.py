"""T92: solo el owner fuerza la aprobación de una etapa; el editor aprueba solo si la etapa está lista."""

from sqlalchemy import select

from app.modelos import RegistroAuditoria

from conftest import agregar_miembro
from datos_ideator import ARTEFACTOS
from test_ideator import url

NOMBRE = "Falta el nombre del producto."


def equipo(ana, nuevo_cliente, proyecto):
    editor = nuevo_cliente("ed@ejemplo.cl", "Edi")
    viewer = nuevo_cliente("vi@ejemplo.cl", "Vi")
    agregar_miembro(ana, editor, proyecto["id"], "editor")
    agregar_miembro(ana, viewer, proyecto["id"], "viewer")
    return editor, viewer


def completar(cliente, proyecto, tipo="producto"):
    version = cliente.get(url(proyecto, f"/etapas/{tipo}")).json()["version"]
    r = cliente.put(url(proyecto, f"/etapas/{tipo}/artefacto"), json={"artefacto": ARTEFACTOS[tipo], "version": version})
    assert r.status_code == 200, r.text


def aprobar(cliente, proyecto, tipo="producto"):
    return cliente.post(url(proyecto, f"/etapas/{tipo}/aprobar"))


def acciones(app, accion):
    with app.state.fabrica_sesiones() as db:
        return db.scalars(select(RegistroAuditoria.detalle).where(RegistroAuditoria.accion == accion)).all()


def con_bloqueante(ana, proyecto, ia):
    ia.agregar({"mensaje": "Una duda vital.", "preguntas_nuevas": [
        {"texto": "¿Los usuarios necesitan cuenta?", "bloqueante": True, "motivo": "Cambia datos y API."}
    ]})
    assert ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Quiero una app"}).status_code == 200


def test_el_editor_no_fuerza_con_pendientes(app, ana, nuevo_cliente, proyecto):
    editor, _ = equipo(ana, nuevo_cliente, proyecto)
    r = aprobar(editor, proyecto)
    assert r.status_code == 403, r.text
    error = r.json()["error"]
    assert error["codigo"] == "APROBAR_SOLO_OWNER" and NOMBRE in error["detalles"]
    # No avanzó nada ni quedó el proyecto ocupado
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert resumen["etapa_actual"] == "producto" and resumen["ocupado"] is None
    assert acciones(app, "etapa_aprobada") == []


def test_el_viewer_no_aprueba_nunca(ana, nuevo_cliente, proyecto):
    _, viewer = equipo(ana, nuevo_cliente, proyecto)
    r = aprobar(viewer, proyecto)
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "ROL_INSUFICIENTE"
    completar(ana, proyecto)
    r = aprobar(viewer, proyecto)  # tampoco con la etapa lista
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "ROL_INSUFICIENTE"


def test_el_editor_aprueba_cuando_la_etapa_esta_lista(app, ana, nuevo_cliente, proyecto):
    editor, _ = equipo(ana, nuevo_cliente, proyecto)
    completar(editor, proyecto)
    assert ana.get(url(proyecto, "/etapas/producto")).json()["pendientes"] == []
    r = aprobar(editor, proyecto)
    assert r.status_code == 200, r.text
    assert r.json()["etapa_actual"] == "datos"
    assert acciones(app, "etapa_aprobada_forzada") == []


def test_el_editor_aprueba_si_el_owner_marco_los_pendientes(ana, nuevo_cliente, proyecto):
    editor, _ = equipo(ana, nuevo_cliente, proyecto)
    detalle = ana.get(url(proyecto, "/etapas/producto")).json()
    marcables = [r["texto"] for r in detalle["requisitos"] if r["marcable"]]
    no_marcables = [r["texto"] for r in detalle["requisitos"] if not r["marcable"]]
    for texto in marcables:
        version = ana.get(url(proyecto, "/etapas/producto")).json()["version"]
        r = ana.put(url(proyecto, "/etapas/producto/requisitos"), json={"texto": texto, "cumplido": True, "version": version})
        assert r.status_code == 200, r.text
    r = aprobar(editor, proyecto)
    if no_marcables:
        # Los datos que piden los documentos (T56) no se marcan: hay que completarlos.
        assert r.status_code == 403 and r.json()["error"]["detalles"] == no_marcables
        completar(editor, proyecto)
        r = aprobar(editor, proyecto)
    assert r.status_code == 200, r.text


def test_el_owner_fuerza_y_queda_en_la_auditoria(app, ana, proyecto):
    r = aprobar(ana, proyecto)
    assert r.status_code == 200, r.text
    assert r.json()["etapa_actual"] == "datos"
    forzadas = acciones(app, "etapa_aprobada_forzada")
    assert len(forzadas) == 1 and NOMBRE in forzadas[0]["detalle"]


def test_bloqueante_impide_aprobar_incluso_al_owner(ana, nuevo_cliente, proyecto, ia):
    editor, _ = equipo(ana, nuevo_cliente, proyecto)
    con_bloqueante(ana, proyecto, ia)
    completar(ana, proyecto)
    for cliente in (ana, editor):
        r = aprobar(cliente, proyecto)
        assert r.status_code == 409 and r.json()["error"]["codigo"] == "ETAPA_NO_APROBABLE"


def test_solo_el_owner_quita_lo_bloqueante_o_descarta_una_bloqueante(ana, nuevo_cliente, proyecto, ia):
    editor, viewer = equipo(ana, nuevo_cliente, proyecto)
    con_bloqueante(ana, proyecto, ia)
    ruta = url(proyecto, "/preguntas/P-001")
    for cuerpo in ({"bloqueante": False}, {"estado": "descartada"}):
        r = editor.patch(ruta, json=cuerpo)
        assert r.status_code == 403 and r.json()["error"]["codigo"] == "APROBAR_SOLO_OWNER", cuerpo
        assert viewer.patch(ruta, json=cuerpo).status_code == 403
    assert ana.get(url(proyecto, "/ideator")).json()["ocupado"] is None
    # El editor sí puede marcar como bloqueante (más estricto) y el owner sí puede quitarlo
    assert editor.patch(ruta, json={"bloqueante": True}).status_code == 200
    r = ana.patch(ruta, json={"bloqueante": False})
    assert r.status_code == 200 and r.json()["bloqueante"] is False
    # Una que ya no bloquea la puede descartar el editor
    r = editor.patch(ruta, json={"estado": "descartada"})
    assert r.status_code == 200 and r.json()["estado"] == "descartada"
