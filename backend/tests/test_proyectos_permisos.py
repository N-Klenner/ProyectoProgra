import uuid

import pytest

from app.permisos import Rol, rol_suficiente

from conftest import agregar_miembro


@pytest.mark.parametrize(
    "rol, minimo, esperado",
    [
        ("owner", Rol.OWNER, True), ("owner", Rol.VIEWER, True),
        ("editor", Rol.EDITOR, True), ("editor", Rol.OWNER, False),
        ("viewer", Rol.VIEWER, True), ("viewer", Rol.EDITOR, False),
    ],
)
def test_jerarquia_de_roles(rol, minimo, esperado):
    assert rol_suficiente(rol, minimo) is esperado


def test_crear_proyecto_deja_al_creador_como_owner(ana, proyecto):
    assert proyecto["mi_rol"] == "owner"
    assert proyecto["version"] == 1
    assert [p["id"] for p in ana.get("/proyectos").json()] == [proyecto["id"]]


def test_proyecto_ajeno_no_aparece_ni_se_puede_abrir(beto, proyecto):
    assert beto.get("/proyectos").json() == []
    r = beto.get(f"/proyectos/{proyecto['id']}")  # IDOR: cambiar el ID en la URL no da acceso
    assert r.status_code == 403
    assert r.json()["error"]["codigo"] == "SIN_ACCESO"


def test_orden_401_404_403(nuevo_cliente, beto, proyecto):
    assert nuevo_cliente().get(f"/proyectos/{proyecto['id']}").status_code == 401
    assert beto.get(f"/proyectos/{uuid.uuid4()}").json()["error"]["codigo"] == "PROYECTO_NO_ENCONTRADO"
    assert beto.get("/proyectos/no-es-un-uuid").status_code == 404
    assert beto.get(f"/proyectos/{proyecto['id']}").status_code == 403


@pytest.mark.parametrize(
    "metodo, ruta, cuerpo",
    [
        ("patch", "", {"nombre": "Nuevo", "version": 1}),
        ("delete", "", None),
        ("get", "/miembros", None),
        ("get", "/invitaciones", None),
        ("post", "/invitaciones", {"email": "x@ejemplo.cl", "rol": "viewer"}),
        ("get", "/auditoria", None),
    ],
)
def test_no_miembro_recibe_403_en_todas_las_rutas(beto, proyecto, metodo, ruta, cuerpo):
    opciones = {"json": cuerpo} if cuerpo else {}
    r = getattr(beto, metodo)(f"/proyectos/{proyecto['id']}{ruta}", **opciones)
    assert r.status_code == 403, (metodo, ruta, r.text)


def test_matriz_de_permisos_por_rol(ana, nuevo_cliente, proyecto):
    pid = proyecto["id"]
    editor = nuevo_cliente("editor@ejemplo.cl", "Ed")
    viewer = nuevo_cliente("viewer@ejemplo.cl", "Vi")
    agregar_miembro(ana, editor, pid, "editor")
    agregar_miembro(ana, viewer, pid, "viewer")
    for cliente, rol in ((editor, "editor"), (viewer, "viewer")):
        assert cliente.get(f"/proyectos/{pid}").json()["mi_rol"] == rol
        assert cliente.get(f"/proyectos/{pid}/miembros").status_code == 200
        assert cliente.get(f"/proyectos/{pid}/auditoria").status_code == 200
        r = cliente.patch(f"/proyectos/{pid}", json={"nombre": "X", "version": 1})
        assert r.status_code == 403 and r.json()["error"]["codigo"] == "ROL_INSUFICIENTE"
        assert cliente.delete(f"/proyectos/{pid}").status_code == 403
        assert cliente.post(f"/proyectos/{pid}/invitaciones", json={"email": "z@ejemplo.cl", "rol": "viewer"}).status_code == 403
        assert cliente.patch(f"/proyectos/{pid}/miembros/{ana.usuario['id']}", json={"rol": "viewer"}).status_code == 403


def test_renombrar_con_version_desactualizada_es_409(ana, nuevo_cliente, proyecto):
    pid = proyecto["id"]
    otra_owner = nuevo_cliente("owner2@ejemplo.cl", "Owner 2")
    agregar_miembro(ana, otra_owner, pid, "owner")
    r = ana.patch(f"/proyectos/{pid}", json={"nombre": "Comparador", "version": 1})
    assert r.status_code == 200 and r.json()["version"] == 2
    r = otra_owner.patch(f"/proyectos/{pid}", json={"nombre": "Otro nombre", "version": 1})
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "VERSION_DESACTUALIZADA"
    assert r.json()["error"]["detalles"] == {"version_actual": 2}
    assert ana.get(f"/proyectos/{pid}").json()["nombre"] == "Comparador"


def test_eliminar_proyecto_borra_miembros_e_invitaciones(ana, beto, proyecto):
    pid = proyecto["id"]
    ana.post(f"/proyectos/{pid}/invitaciones", json={"email": "otro@ejemplo.cl", "rol": "viewer"})
    agregar_miembro(ana, beto, pid, "editor")
    assert ana.delete(f"/proyectos/{pid}").status_code == 204
    assert ana.get(f"/proyectos/{pid}").status_code == 404
    assert beto.get("/proyectos").json() == []


def test_validaciones_de_proyecto(ana):
    r = ana.post("/proyectos", json={"nombre": "  ", "idea_inicial": "x"})
    assert r.status_code == 422
    r = ana.post("/proyectos", json={"nombre": "x" * 121, "idea_inicial": "x"})
    assert r.status_code == 422
