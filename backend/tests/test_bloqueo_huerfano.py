"""T55: si la API se cierra a mitad de un turno, el proyecto no queda ocupado ~32 minutos."""

from fastapi.testclient import TestClient
import uuid

from sqlalchemy import update

from app.modelos import ahora
from app.modelos_ideator import EstadoIdeator

from test_ideator import url


def _dejar_ocupado(app, proyecto_id, usuario_id):
    with app.state.fabrica_sesiones() as db:
        db.execute(update(EstadoIdeator).values(ocupado_desde=ahora(), ocupado_por=uuid.UUID(usuario_id)))
        db.commit()


def test_al_arrancar_se_liberan_los_bloqueos_de_un_turno_interrumpido(app, ana, proyecto):
    yo = ana.get("/auth/me").json()["id"]
    ana.get(url(proyecto, "/ideator"))  # crea el estado del proceso
    _dejar_ocupado(app, proyecto["id"], yo)
    r = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "PROYECTO_OCUPADO"

    with TestClient(app):  # arranque de la API: corre el ciclo de vida
        pass

    assert ana.get(url(proyecto, "/ideator")).json()["ocupado"] is None
    app.state.ia_falsa.agregar({"mensaje": "Hola de nuevo."})
    assert ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}).status_code == 200


def test_el_arranque_no_falla_sin_proyectos(app):
    with TestClient(app) as cliente:
        assert cliente.get("/health").status_code == 200
