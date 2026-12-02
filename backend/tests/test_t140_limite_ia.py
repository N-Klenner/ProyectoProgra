"""T140: tope diario de pedidos a la IA por cuenta, por IP y en total."""

from __future__ import annotations

from app.config import Config
from app.limite import DIA, Limitador
from app.limite_ia import es_pedido_ia


def _mensaje(cliente, pid, texto="Hola", **kw):
    return cliente.post(f"/proyectos/{pid}/etapas/producto/mensajes", json={"contenido": texto}, **kw)


def test_rutas_que_cuentan():
    assert es_pedido_ia("POST", "/proyectos/abc/etapas/producto/mensajes")
    assert es_pedido_ia("POST", "/proyectos/abc/etapas/api/proponer")
    assert es_pedido_ia("POST", "/proyectos/abc/ideator/iniciar")
    assert es_pedido_ia("POST", "/proyectos/abc/preguntas/P-001/responder")
    assert es_pedido_ia("PUT", "/proyectos/abc/preguntas/P-001/respuesta")
    assert es_pedido_ia("POST", "/proyectos/abc/preparacion")
    assert not es_pedido_ia("GET", "/proyectos/abc/etapas/producto/mensajes")
    assert not es_pedido_ia("PUT", "/proyectos/abc/etapas/producto/artefacto")
    assert not es_pedido_ia("POST", "/auth/login")


def test_limite_por_cuenta(app, ana, beto, proyecto):
    app.state.limitador = Limitador(True, {"ia_usuario": (2, DIA)})
    pid = proyecto["id"]
    assert _mensaje(ana, pid).status_code == 200
    assert _mensaje(ana, pid).status_code == 200
    r = _mensaje(ana, pid)
    assert r.status_code == 429
    assert r.json()["error"]["codigo"] == "LIMITE_IA"
    assert "2 pedidos" in r.json()["error"]["mensaje"]
    assert int(r.headers["Retry-After"]) > 0
    # Leer sigue funcionando y otra cuenta no queda bloqueada.
    assert ana.get(f"/proyectos/{pid}/etapas/producto/mensajes").status_code == 200
    r = beto.post("/proyectos", json={"nombre": "Otro", "idea_inicial": "Una idea"})
    assert _mensaje(beto, r.json()["id"]).status_code == 200


def test_limite_total_y_por_ip(app, ana, proyecto):
    pid = proyecto["id"]
    app.state.limitador = Limitador(True, {"ia_ip": (1, DIA)})
    assert _mensaje(ana, pid, headers={"X-Forwarded-For": "200.1.1.1"}).status_code == 200
    assert _mensaje(ana, pid, headers={"X-Forwarded-For": "200.1.1.1"}).status_code == 429
    assert _mensaje(ana, pid, headers={"X-Forwarded-For": "200.2.2.2"}).status_code == 200

    app.state.limitador = Limitador(True, {"ia_total": (1, DIA)})
    assert _mensaje(ana, pid).status_code == 200
    r = _mensaje(ana, pid)
    assert r.status_code == 429 and "límite de uso" in r.json()["error"]["mensaje"]


def test_sin_sesion_no_cuenta(app, nuevo_cliente, proyecto):
    app.state.limitador = Limitador(True, {"ia_total": (1, DIA)})
    anonimo = nuevo_cliente()
    for _ in range(3):
        assert _mensaje(anonimo, proyecto["id"]).status_code == 401


def test_cero_es_sin_limite_y_se_lee_de_la_configuracion():
    config = Config(_env_file=None, limite_ia_usuario_dia=0, limite_registros_ip_hora=200)
    limites = Limitador.desde_config(config)
    assert limites.limites["registro_ip"] == (200, 3600)
    for _ in range(500):
        limites.revisar("ia_usuario", "u1")
