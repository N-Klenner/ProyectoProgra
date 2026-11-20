"""T90: frontend publicado en Vercel, que reenvía /api/* a la API por un túnel."""

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import crear_app
from app.rutas.sso import ruta_cookie_oauth
from app.verificar_sso import recordatorios, revisar_configuracion

from conftest import FRONT, URL_PRUEBAS, GoogleFalso

VERCEL = "https://ideator-equipo.vercel.app"
ID = "123-abc.apps.googleusercontent.com"


def _config(**cambios) -> Config:
    base = dict(_env_file=None, database_url=URL_PRUEBAS, secret_key="clave-de-pruebas-suficientemente-larga-123")
    return Config(**{**base, **cambios})


def test_origenes_cors_suma_los_extra_sin_repetir_ni_barras():
    config = _config(frontend_url=f"{VERCEL}/", cors_origenes_extra=" http://localhost:5173, ,https://ideator-equipo.vercel.app ")
    assert config.origenes_cors() == [VERCEL, "http://localhost:5173"]


def test_sin_extra_solo_frontend_url():
    assert _config(frontend_url=FRONT).origenes_cors() == [FRONT]


@pytest.mark.parametrize("origen,permitido", [(VERCEL, True), ("http://localhost:5173", True), ("https://otro.vercel.app", False)])
def test_cors_acepta_frontend_url_y_los_extra(origen, permitido):
    app = crear_app(_config(frontend_url=VERCEL, cors_origenes_extra="http://localhost:5173"))
    with TestClient(app) as cliente:
        r = cliente.options("/auth/me", headers={"Origin": origen, "Access-Control-Request-Method": "GET"})
    assert (r.headers.get("access-control-allow-origin") == origen) is permitido
    if permitido:
        assert r.headers["access-control-allow-credentials"] == "true"


@pytest.mark.parametrize(
    "redireccion,ruta",
    [
        ("http://localhost:8000/auth/google/callback", "/auth/google"),
        (f"{VERCEL}/api/auth/google/callback", "/api/auth/google"),
        (f"{VERCEL}/api/auth/google/callback/", "/api/auth/google"),
    ],
)
def test_ruta_de_la_cookie_oauth_sigue_a_la_redireccion(redireccion, ruta):
    assert ruta_cookie_oauth(_config(google_redirect_uri=redireccion)) == ruta


def test_detras_del_proxy_la_cookie_oauth_queda_bajo_api():
    """El navegador ve /api/auth/google/...: con la ruta antigua, la cookie no volvería con Google."""
    app = crear_app(_config(frontend_url=VERCEL, google_redirect_uri=f"{VERCEL}/api/auth/google/callback", cookie_segura=True))
    app.state.proveedor_google = GoogleFalso()
    with TestClient(app) as cliente:
        r = cliente.get("/auth/google/login", follow_redirects=False)
        cookie = r.headers["set-cookie"]
        assert "Path=/api/auth/google" in cookie and "Secure" in cookie
        fallo = cliente.get("/auth/google/callback?error=access_denied", follow_redirects=False)
    assert fallo.headers["location"] == f"{VERCEL}/login?error=sso_cancelado"
    assert "Path=/api/auth/google" in fallo.headers["set-cookie"]


def test_verificar_sso_acepta_la_ruta_con_prefijo_api():
    config = _config(google_client_id=ID, google_client_secret="s", frontend_url=VERCEL, google_redirect_uri=f"{VERCEL}/api/auth/google/callback")
    resultados = revisar_configuracion(config)
    assert not [r for r in resultados if r.nivel in ("error", "aviso")]
    assert any(VERCEL in t for t in recordatorios(config))


def test_verificar_sso_detecta_redireccion_a_localhost_con_frontend_publicado():
    config = _config(google_client_id=ID, google_client_secret="s", frontend_url=VERCEL)
    errores = [r.texto for r in revisar_configuracion(config) if r.nivel == "error"]
    assert any(f"{VERCEL}/api/auth/google/callback" in e for e in errores)
