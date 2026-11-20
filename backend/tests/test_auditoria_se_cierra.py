"""T57: una pregunta de la auditoría se cierra sola al completar su dato, también editando a mano."""

from datos_ideator import ARTEFACTOS
from test_ideator import ORDEN, completar_etapa, url

RESUMEN = "Producto: Falta el resumen del producto (qué es, en 2 a 4 frases)."


def test_editar_a_mano_cierra_la_pregunta_de_la_auditoria(ana, proyecto, app):
    sin_resumen = dict(ARTEFACTOS["producto"], resumen=None)
    version = ana.get(url(proyecto, "/etapas/producto")).json()["version"]
    ana.put(url(proyecto, "/etapas/producto/artefacto"), json={"artefacto": sin_resumen, "version": version})
    ana.post(url(proyecto, "/etapas/producto/aprobar"))
    for tipo in ORDEN[1:]:
        completar_etapa(ana, proyecto, tipo)

    r = ana.post(url(proyecto, "/preparacion"))
    assert r.status_code == 200, r.text
    nueva = next(p for p in r.json()["preguntas_nuevas"] if p["texto"] == RESUMEN)
    assert nueva["bloqueante"]

    ana.post(url(proyecto, "/etapas/producto/reabrir"))
    version = ana.get(url(proyecto, "/etapas/producto")).json()["version"]
    r = ana.put(url(proyecto, "/etapas/producto/artefacto"), json={"artefacto": ARTEFACTOS["producto"], "version": version})
    assert r.status_code == 200, r.text

    pregunta = next(p for p in ana.get(url(proyecto, "/preguntas")).json() if p["codigo"] == nueva["codigo"])
    assert pregunta["estado"] == "respondida"
    assert pregunta["respondida_por"] == "Ana"
