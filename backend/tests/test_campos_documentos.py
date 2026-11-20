"""T56: los datos que piden los documentos aparecen en «Para aprobar» y no se pueden dar por cumplidos a mano."""

from test_ideator import url

RESUMEN = "Falta el resumen del producto (qué es, en 2 a 4 frases)."


def test_aparecen_como_pendientes_sin_casilla(ana, proyecto):
    detalle = ana.get(url(proyecto, "/etapas/producto")).json()
    assert RESUMEN in detalle["pendientes"]
    requisito = next(r for r in detalle["requisitos"] if r["texto"] == RESUMEN)
    assert requisito["marcable"] is False
    nombre = next(r for r in detalle["requisitos"] if r["texto"] == "Falta el nombre del producto.")
    assert nombre["marcable"] is True


def test_el_owner_no_puede_marcarlos(ana, proyecto):
    version = ana.get(url(proyecto, "/etapas/producto")).json()["version"]
    r = ana.put(url(proyecto, "/etapas/producto/requisitos"), json={"texto": RESUMEN, "cumplido": True, "version": version})
    assert r.status_code == 422
    assert r.json()["error"]["codigo"] == "REQUISITO_NO_MARCABLE"
    assert "documentos" in r.json()["error"]["mensaje"]
