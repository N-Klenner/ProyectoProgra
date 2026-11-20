"""T54: reabrir una etapa nunca deja el proyecto sin salida."""

from test_ideator import llevar_hasta, url


def test_no_se_reabre_si_una_anterior_no_esta_aprobada(ana, proyecto):
    llevar_hasta(ana, proyecto, "datos")
    assert ana.post(url(proyecto, "/etapas/producto/reabrir")).status_code == 200
    r = ana.post(url(proyecto, "/etapas/datos/reabrir"))
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "ETAPA_NO_REABRIBLE"
    assert "Producto" in r.json()["error"]["mensaje"]
    assert ana.get(url(proyecto, "/ideator")).json()["etapa_actual"] == "producto"


def test_al_reaprobar_la_anterior_se_puede_seguir(ana, proyecto):
    llevar_hasta(ana, proyecto, "datos")
    ana.post(url(proyecto, "/etapas/producto/reabrir"))
    assert ana.post(url(proyecto, "/etapas/producto/aprobar")).status_code == 200
    # Ahora Datos (por revisar) es la actual y se puede aprobar de nuevo
    resumen = ana.post(url(proyecto, "/etapas/datos/aprobar")).json()
    assert resumen["etapa_actual"] == "api"
