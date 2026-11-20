"""T84: cerrar sesión invalida los tokens ya emitidos, sin romper las sesiones abiertas antes del cambio."""

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient

from app.modelos import Usuario
from app.seguridad import COOKIE_SESION, crear_token


def _token(cliente) -> str:
    return cliente.cookies.get(COOKIE_SESION)


def test_token_copiado_antes_del_logout_deja_de_valer(ana, nuevo_cliente):
    copiado = _token(ana)
    otro = nuevo_cliente()
    assert otro.get("/auth/me", headers={"Authorization": f"Bearer {copiado}"}).status_code == 200

    assert ana.post("/auth/logout").status_code == 204
    r = otro.get("/auth/me", headers={"Authorization": f"Bearer {copiado}"})
    assert r.status_code == 401 and r.json()["error"]["codigo"] == "SESION_INVALIDA"
    # Volver a entrar da un token nuevo que sí vale
    r = ana.post("/auth/login", json={"email": "ana@ejemplo.cl", "password": "clave-segura-1"})
    assert r.status_code == 200
    assert ana.get("/auth/me").status_code == 200


def test_cerrar_sesion_en_un_navegador_cierra_los_demas_del_mismo_usuario(ana, beto, nuevo_cliente):
    segundo = nuevo_cliente()
    assert segundo.post("/auth/login", json={"email": "ana@ejemplo.cl", "password": "clave-segura-1"}).status_code == 200
    ana.post("/auth/logout")
    assert segundo.get("/auth/me").status_code == 401
    assert beto.get("/auth/me").status_code == 200  # otro usuario no se ve afectado


def test_token_de_antes_de_la_actualizacion_sigue_valiendo(app, ana, config):
    """Un token sin "sv" (emitido antes de T84) vale como versión 0: nadie pierde la sesión al actualizar."""
    usuario_id = ana.usuario["id"]
    antiguo = crear_token({"sub": usuario_id, "tipo": "sesion"}, config, timedelta(hours=1))
    cliente = TestClient(app)
    assert cliente.get("/auth/me", headers={"Authorization": f"Bearer {antiguo}"}).status_code == 200
    ana.post("/auth/logout")
    assert cliente.get("/auth/me", headers={"Authorization": f"Bearer {antiguo}"}).status_code == 401
    with app.state.fabrica_sesiones() as db:
        assert db.get(Usuario, uuid.UUID(usuario_id)).sesion_version == 1


def test_logout_sin_sesion_o_dos_veces_responde_204(ana, nuevo_cliente):
    assert nuevo_cliente().post("/auth/logout").status_code == 204
    assert ana.post("/auth/logout").status_code == 204
    assert ana.post("/auth/logout").status_code == 204  # la cookie ya se borró: no es un error
