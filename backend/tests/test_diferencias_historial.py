"""T82: el Historial muestra qué cambió y se pueden comparar dos versiones de una etapa."""

import copy

from conftest import agregar_miembro
from datos_ideator import ARTEFACTOS
from test_ideator import completar_etapa, url


def _editar(cliente, proyecto, tipo, artefacto):
    version = cliente.get(url(proyecto, f"/etapas/{tipo}")).json()["version"]
    r = cliente.put(url(proyecto, f"/etapas/{tipo}/artefacto"), json={"artefacto": artefacto, "version": version})
    assert r.status_code == 200, r.text


def _ultimo(cliente, proyecto, accion):
    return next(r for r in cliente.get(url(proyecto, "/auditoria")).json() if r["accion"] == accion)


def test_el_historial_guarda_que_cambio(ana, proyecto):
    _editar(ana, proyecto, "producto", ARTEFACTOS["producto"])
    registro = _ultimo(ana, proyecto, "artefacto_actualizado")
    textos = [c["texto"] for c in registro["detalle"]["cambios"]]
    assert "Nombre del producto: definió «Comparador de Farmacias RM»" in textos
    assert "Requisitos funcionales: agregó «RF-01»" in textos
    assert registro["detalle"]["version"] == 1

    otro = copy.deepcopy(ARTEFACTOS["producto"])
    otro["mvp_incluye"].append("Alertas de precio")
    otro["requisitos_funcionales"][0]["prioridad"] = "alta"
    _editar(ana, proyecto, "producto", otro)
    cambios = _ultimo(ana, proyecto, "artefacto_actualizado")["detalle"]["cambios"]
    assert [c["texto"] for c in cambios] == [
        "MVP incluye: agregó «Alertas de precio»",
        "Requisitos funcionales: cambió «RF-01» (prioridad: media → alta)",
    ]
    assert cambios[1]["tipo"] == "modificado" and cambios[1]["elemento"] == "RF-01"


def test_comparar_versiones_aprobadas_y_la_vigente(ana, nuevo_cliente, proyecto):
    completar_etapa(ana, proyecto, "producto")  # versión aprobada 1
    assert ana.post(url(proyecto, "/etapas/producto/reabrir")).status_code == 200
    otro = copy.deepcopy(ARTEFACTOS["producto"])
    otro["usuarios"].append({"id": "U-02", "nombre": "Farmacéutico"})
    _editar(ana, proyecto, "producto", otro)
    assert ana.post(url(proyecto, "/etapas/producto/aprobar")).status_code == 200  # versión aprobada 2

    viewer = nuevo_cliente("vi@ejemplo.cl", "Vi")
    agregar_miembro(ana, viewer, proyecto["id"], "viewer")
    versiones = viewer.get(url(proyecto, "/etapas/producto/versiones")).json()
    assert [v["version"] for v in versiones] == [2, 1]
    assert versiones[0]["aprobada_por"] == "Ana"

    r = viewer.get(url(proyecto, "/etapas/producto/comparar?desde=1&hasta=2"))
    assert r.status_code == 200
    assert [c["texto"] for c in r.json()["cambios"]] == ["Usuarios: agregó «U-02 (Farmacéutico)»"]
    # Sin "hasta" compara con lo vigente; si no cambió nada desde la versión, no hay cambios
    assert viewer.get(url(proyecto, "/etapas/producto/comparar?desde=2")).json()["cambios"] == []


def test_comparar_errores_y_permisos(ana, nuevo_cliente, proyecto):
    r = ana.get(url(proyecto, "/etapas/producto/comparar?desde=7"))
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "VERSION_NO_ENCONTRADA"
    assert ana.get(url(proyecto, "/etapas/marketing/versiones")).status_code == 404
    ajeno = nuevo_cliente("ajeno@ejemplo.cl", "Ajeno")
    assert ajeno.get(url(proyecto, "/etapas/producto/versiones")).status_code == 403
    assert nuevo_cliente().get(url(proyecto, "/etapas/producto/comparar?desde=1")).status_code == 401
