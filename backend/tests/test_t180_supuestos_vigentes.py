"""T180: los supuestos se retiran (la IA, el equipo o un reemplazo) y lo retirado no vuelve a la IA ni a los .md."""

from test_ideator import url


def _turno_con_supuestos(ana, proyecto, ia, nuevos, retirados=()):
    ia.agregar({"mensaje": "Anotado.", "supuestos_nuevos": list(nuevos), "supuestos_retirados": list(retirados)})
    r = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    assert r.status_code == 200, r.text
    return r.json()


def test_el_equipo_descarta_un_supuesto(ana, proyecto, ia):
    _turno_con_supuestos(ana, proyecto, ia, ["Un perfil ajeno responde 403.", "La sesión dura 12 horas."])
    etapa = ana.get(url(proyecto, "/etapas/producto")).json()
    assert [s["codigo"] for s in etapa["supuestos"]] == ["S-001", "S-002"]

    r = ana.patch(url(proyecto, "/supuestos/S-001"), json={"vigente": False})
    assert r.status_code == 200, r.text
    assert r.json()["vigente"] is False

    etapa = ana.get(url(proyecto, "/etapas/producto")).json()
    assert [s["codigo"] for s in etapa["supuestos"]] == ["S-002"]
    assert ana.get(url(proyecto, "/ideator")).json()["supuestos"] == 1
    # Lo retirado no vuelve a la IA en el turno siguiente.
    ia.agregar({"mensaje": "Ok."})
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Sigamos"})
    assert "403" not in ia.llamadas[-1]["mensajes"][-1]["content"]
    assert "S-002: La sesión dura 12 horas." in ia.llamadas[-1]["mensajes"][-1]["content"]


def test_la_ia_retira_un_supuesto_y_queda_guardado(ana, proyecto, ia):
    _turno_con_supuestos(ana, proyecto, ia, ["Los perfiles no tienen zona horaria propia."])
    _turno_con_supuestos(ana, proyecto, ia, ["Cada perfil guarda su zona horaria."], retirados=["S-001"])
    codigos = [s["codigo"] for s in ana.get(url(proyecto, "/etapas/producto")).json()["supuestos"]]
    assert codigos == ["S-002"]


def test_descartar_pide_editor_y_un_supuesto_que_existe(ana, beto, proyecto, ia):
    from conftest import agregar_miembro

    _turno_con_supuestos(ana, proyecto, ia, ["Un supuesto."])
    assert ana.patch(url(proyecto, "/supuestos/S-099"), json={"vigente": False}).status_code == 404
    assert ana.patch(url(proyecto, "/supuestos/S-001"), json={"vigente": True}).status_code == 422
    agregar_miembro(ana, beto, proyecto["id"], "viewer")
    assert beto.patch(url(proyecto, "/supuestos/S-001"), json={"vigente": False}).status_code == 403
