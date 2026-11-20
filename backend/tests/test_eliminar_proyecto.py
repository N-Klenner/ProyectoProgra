"""Eliminar un proyecto: solo el owner, con registro de auditoría que sobrevive a la cascada."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.modelos import RegistroAuditoria

from conftest import agregar_miembro


def test_solo_el_owner_puede_eliminar(ana, beto, nuevo_cliente, proyecto):
    pid = proyecto["id"]
    carla = nuevo_cliente("carla@ejemplo.cl", "Carla")
    agregar_miembro(ana, beto, pid, "editor")
    agregar_miembro(ana, carla, pid, "viewer")
    extrano = nuevo_cliente("eva@ejemplo.cl", "Eva")

    for cliente, codigo in ((beto, "ROL_INSUFICIENTE"), (carla, "ROL_INSUFICIENTE"), (extrano, "SIN_ACCESO")):
        r = cliente.delete(f"/proyectos/{pid}")
        assert r.status_code == 403
        assert r.json()["error"]["codigo"] == codigo
    assert ana.get(f"/proyectos/{pid}").status_code == 200


def test_sin_sesion_y_proyecto_inexistente(app, ana):
    assert TestClient(app).delete(f"/proyectos/{uuid.uuid4()}").status_code == 401
    assert ana.delete(f"/proyectos/{uuid.uuid4()}").status_code == 404


def test_eliminar_borra_el_proceso_y_deja_auditoria(app, ana, beto, proyecto):
    pid = proyecto["id"]
    agregar_miembro(ana, beto, pid, "editor")
    assert ana.get(f"/proyectos/{pid}/ideator").status_code == 200  # crea el estado del proceso

    assert ana.delete(f"/proyectos/{pid}").status_code == 204
    assert ana.get(f"/proyectos/{pid}").status_code == 404
    assert ana.get("/proyectos").json() == []
    assert beto.get("/proyectos").json() == []

    with app.state.fabrica_sesiones() as db:
        registros = db.scalars(select(RegistroAuditoria).where(RegistroAuditoria.accion == "proyecto_eliminado")).all()
        assert len(registros) == 1
        registro = registros[0]
        assert registro.proyecto_id is None
        assert registro.entidad_id == pid
        assert str(registro.usuario_id) == ana.usuario["id"]
        assert registro.detalle == {"nombre": proyecto["nombre"]}
        # El resto del historial del proyecto se borró con él
        assert db.scalars(select(RegistroAuditoria).where(RegistroAuditoria.entidad_id == pid, RegistroAuditoria.accion != "proyecto_eliminado")).all() == []
