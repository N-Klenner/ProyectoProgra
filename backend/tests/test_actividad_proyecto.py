"""T62: trabajar en un proyecto actualiza su fecha y su lugar en la lista."""

from test_ideator import url


def _fechas(cliente):
    return {p["nombre"]: p["actualizado_en"] for p in cliente.get("/proyectos").json()}


def test_trabajar_con_la_ia_actualiza_la_fecha_y_el_orden(ana, app):
    viejo = ana.post("/proyectos", json={"nombre": "Viejo", "idea_inicial": "idea"}).json()
    ana.post("/proyectos", json={"nombre": "Nuevo", "idea_inicial": "idea"})
    assert [p["nombre"] for p in ana.get("/proyectos").json()] == ["Nuevo", "Viejo"]
    antes = _fechas(ana)["Viejo"]

    app.state.ia_falsa.agregar({"mensaje": "Hola."})
    assert ana.post(url(viejo, "/etapas/producto/mensajes"), json={"contenido": "Hola"}).status_code == 200

    lista = ana.get("/proyectos").json()
    assert lista[0]["nombre"] == "Viejo"
    assert lista[0]["actualizado_en"] > antes
    assert lista[0]["version"] == 1  # la versión solo protege el nombre: no cambia


def test_marcar_un_pendiente_tambien_cuenta(ana):
    proyecto = ana.post("/proyectos", json={"nombre": "P", "idea_inicial": "idea"}).json()
    antes = _fechas(ana)["P"]
    version = ana.get(url(proyecto, "/etapas/producto")).json()["version"]
    r = ana.put(url(proyecto, "/etapas/producto/requisitos"),
                json={"texto": "Falta el nombre del producto.", "cumplido": True, "version": version})
    assert r.status_code == 200
    assert _fechas(ana)["P"] > antes
