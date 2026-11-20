from datetime import timedelta

from sqlalchemy import update

from app.modelos import Invitacion, ahora

from conftest import agregar_miembro


def _invitar(owner, pid, email, rol="editor"):
    return owner.post(f"/proyectos/{pid}/invitaciones", json={"email": email, "rol": rol})


def test_flujo_completo_de_invitacion(ana, beto, proyecto):
    pid = proyecto["id"]
    r = _invitar(ana, pid, "BETO@ejemplo.cl")
    assert r.status_code == 201
    invitacion = r.json()
    assert invitacion["email"] == "beto@ejemplo.cl" and invitacion["estado"] == "pendiente"
    assert invitacion["invitado_por"] == "Ana"

    pendientes = beto.get("/invitaciones").json()
    assert [i["id"] for i in pendientes] == [invitacion["id"]]
    assert pendientes[0]["proyecto_nombre"] == "Farmacias"

    r = beto.post(f"/invitaciones/{invitacion['id']}/aceptar")
    assert r.status_code == 200 and r.json()["mi_rol"] == "editor"
    assert [p["id"] for p in beto.get("/proyectos").json()] == [pid]
    assert beto.get("/invitaciones").json() == []
    assert ana.get(f"/proyectos/{pid}/invitaciones").json() == []
    roles = {m["email"]: m["rol"] for m in ana.get(f"/proyectos/{pid}/miembros").json()}
    assert roles == {"ana@ejemplo.cl": "owner", "beto@ejemplo.cl": "editor"}


def test_invitacion_a_quien_aun_no_tiene_cuenta(ana, proyecto, nuevo_cliente):
    _invitar(ana, proyecto["id"], "nueva@ejemplo.cl")
    nueva = nuevo_cliente("nueva@ejemplo.cl", "Nueva")
    assert len(nueva.get("/invitaciones").json()) == 1


def test_no_se_duplican_invitaciones_ni_miembros(ana, beto, proyecto):
    pid = proyecto["id"]
    assert _invitar(ana, pid, "x@ejemplo.cl").status_code == 201
    r = _invitar(ana, pid, "X@ejemplo.cl")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "INVITACION_PENDIENTE"
    agregar_miembro(ana, beto, pid, "viewer")
    r = _invitar(ana, pid, "beto@ejemplo.cl")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "YA_ES_MIEMBRO"
    r = _invitar(ana, pid, "ana@ejemplo.cl")
    assert r.json()["error"]["codigo"] == "YA_ES_MIEMBRO"


def test_invitacion_ajena_inexistente_o_ya_respondida(ana, beto, nuevo_cliente, proyecto):
    invitacion = _invitar(ana, proyecto["id"], "beto@ejemplo.cl").json()
    intruso = nuevo_cliente("intruso@ejemplo.cl", "Intruso")
    r = intruso.post(f"/invitaciones/{invitacion['id']}/aceptar")
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "INVITACION_AJENA"
    assert intruso.post("/invitaciones/00000000-0000-0000-0000-000000000000/aceptar").status_code == 404
    assert beto.post(f"/invitaciones/{invitacion['id']}/rechazar").status_code == 204
    r = beto.post(f"/invitaciones/{invitacion['id']}/aceptar")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "INVITACION_NO_PENDIENTE"
    assert beto.get("/proyectos").json() == []


def test_invitacion_expirada(app, ana, beto, proyecto):
    pid = proyecto["id"]
    invitacion = _invitar(ana, pid, "beto@ejemplo.cl").json()
    with app.state.fabrica_sesiones() as db:
        db.execute(update(Invitacion).values(expira_en=ahora() - timedelta(minutes=1)))
        db.commit()
    assert beto.get("/invitaciones").json() == []
    r = beto.post(f"/invitaciones/{invitacion['id']}/aceptar")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "INVITACION_EXPIRADA"
    assert _invitar(ana, pid, "beto@ejemplo.cl").status_code == 201  # se puede volver a invitar


def test_cancelar_invitacion(ana, beto, proyecto):
    pid = proyecto["id"]
    invitacion = _invitar(ana, pid, "beto@ejemplo.cl").json()
    assert ana.delete(f"/proyectos/{pid}/invitaciones/{invitacion['id']}").status_code == 204
    assert beto.get("/invitaciones").json() == []
    assert ana.delete(f"/proyectos/{pid}/invitaciones/{invitacion['id']}").status_code == 409


def test_cambiar_rol_y_proteccion_del_ultimo_owner(ana, beto, proyecto):
    pid = proyecto["id"]
    agregar_miembro(ana, beto, pid, "viewer")
    r = ana.patch(f"/proyectos/{pid}/miembros/{ana.usuario['id']}", json={"rol": "editor"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "SIN_OWNER"
    r = ana.delete(f"/proyectos/{pid}/miembros/{ana.usuario['id']}")
    assert r.status_code == 409

    r = ana.patch(f"/proyectos/{pid}/miembros/{beto.usuario['id']}", json={"rol": "owner"})
    assert r.status_code == 200 and r.json()["rol"] == "owner"
    # ahora hay dos owners: Ana puede bajar de rol
    assert ana.patch(f"/proyectos/{pid}/miembros/{ana.usuario['id']}", json={"rol": "editor"}).status_code == 200
    assert ana.patch(f"/proyectos/{pid}/miembros/{beto.usuario['id']}", json={"rol": "viewer"}).status_code == 403


def test_rol_invalido_y_miembro_inexistente(ana, proyecto):
    pid = proyecto["id"]
    assert ana.patch(f"/proyectos/{pid}/miembros/{ana.usuario['id']}", json={"rol": "admin"}).status_code == 422
    r = ana.patch(f"/proyectos/{pid}/miembros/00000000-0000-0000-0000-000000000000", json={"rol": "viewer"})
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "MIEMBRO_NO_ENCONTRADO"


def test_salir_del_proyecto_y_quitar_miembros(ana, beto, nuevo_cliente, proyecto):
    pid = proyecto["id"]
    carla = nuevo_cliente("carla@ejemplo.cl", "Carla")
    agregar_miembro(ana, beto, pid, "editor")
    agregar_miembro(ana, carla, pid, "viewer")
    r = beto.delete(f"/proyectos/{pid}/miembros/{carla.usuario['id']}")
    assert r.status_code == 403  # un editor no puede quitar a otros
    assert beto.delete(f"/proyectos/{pid}/miembros/{beto.usuario['id']}").status_code == 204  # sí puede salir
    assert ana.delete(f"/proyectos/{pid}/miembros/{carla.usuario['id']}").status_code == 204
    assert carla.get(f"/proyectos/{pid}").status_code == 403
    assert len(ana.get(f"/proyectos/{pid}/miembros").json()) == 1


def test_auditoria_registra_quien_hizo_cada_cambio(ana, beto, proyecto):
    pid = proyecto["id"]
    agregar_miembro(ana, beto, pid, "editor")
    ana.patch(f"/proyectos/{pid}", json={"nombre": "Comparador", "version": 1})
    ana.patch(f"/proyectos/{pid}/miembros/{beto.usuario['id']}", json={"rol": "viewer"})
    registros = beto.get(f"/proyectos/{pid}/auditoria").json()
    acciones = [(r["accion"], r["usuario_nombre"]) for r in registros]
    assert acciones == [
        ("rol_cambiado", "Ana"),
        ("proyecto_renombrado", "Ana"),
        ("invitacion_aceptada", "Beto"),
        ("invitacion_creada", "Ana"),
        ("proyecto_creado", "Ana"),
    ]
    assert registros[0]["detalle"] == {"antes": "editor", "despues": "viewer"}
    assert registros[1]["detalle"] == {"antes": "Farmacias", "despues": "Comparador"}
    assert len(beto.get(f"/proyectos/{pid}/auditoria?limite=2").json()) == 2
