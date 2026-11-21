"""T108: al entrar a una etapa técnica vacía, su agente la propone solo; y cada etapa la atiende su agente."""

import copy

from datos_ideator import DATOS
from test_ideator import llevar_hasta, url


def test_al_aprobar_producto_el_resumen_pide_la_propuesta_de_datos(ana, proyecto):
    assert ana.get(url(proyecto, "/ideator")).json()["necesita_propuesta"] is False
    llevar_hasta(ana, proyecto, "producto")
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert resumen["etapa_actual"] == "datos" and resumen["necesita_propuesta"] is True


def test_propuesta_automatica_la_hace_el_constructor_y_no_se_repite(ana, proyecto, ia):
    llevar_hasta(ana, proyecto, "producto")
    ia.agregar({"mensaje": "Propongo el modelo.", "artefacto": copy.deepcopy(DATOS)})
    r = ana.post(url(proyecto, "/etapas/datos/proponer?automatica=true"))
    assert r.status_code == 200, r.text
    assert r.json()["agente"] == "constructor"
    assert r.json()["resumen"]["necesita_propuesta"] is False
    mensajes = ana.get(url(proyecto, "/etapas/datos/mensajes")).json()
    assert mensajes[0]["contenido"] == "[Propuesta automática al entrar a la etapa]"
    otra = ana.post(url(proyecto, "/etapas/datos/proponer?automatica=true"))
    assert otra.status_code == 409 and otra.json()["error"]["codigo"] == "YA_INICIADO"
    # El botón «Pedir una propuesta completa» sigue funcionando cuando se quiera.
    ia.agregar({"mensaje": "Otra propuesta.", "artefacto": copy.deepcopy(DATOS)})
    assert ana.post(url(proyecto, "/etapas/datos/proponer")).status_code == 200


def test_un_mensaje_en_datos_lo_responde_el_constructor(ana, proyecto, ia):
    llevar_hasta(ana, proyecto, "producto")
    ia.agregar({"mensaje": "Anotado."})
    r = ana.post(url(proyecto, "/etapas/datos/mensajes"), json={"contenido": "Quiero guardar solo el último precio"})
    assert r.status_code == 200, r.text
    assert r.json()["agente"] == "constructor"
    assert "Eres el Constructor de ThinkIT, un arquitecto" in ia.llamadas[-1]["sistema"]
