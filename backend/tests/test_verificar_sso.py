"""T77: el comando que revisa la configuración del SSO antes de la demo."""

import httpx

from app.config import Config
from app.verificar_sso import main, revisar_configuracion, revisar_red

ID = "123-abc.apps.googleusercontent.com"


def _niveles(config):
    return {r.nivel for r in revisar_configuracion(config)}


def _errores(config):
    return [r.texto for r in revisar_configuracion(config) if r.nivel == "error"]


def test_configuracion_correcta_no_tiene_errores():
    config = Config(google_client_id=ID, google_client_secret="secreto", _env_file=None)
    assert "error" not in _niveles(config)


def test_sin_client_id_avisa_que_el_boton_no_aparece():
    errores = _errores(Config(google_client_id=None, google_client_secret=None, _env_file=None))
    assert any("no aparece" in e for e in errores)
    assert any("GOOGLE_CLIENT_SECRET" in e for e in errores)


def test_client_id_con_formato_raro():
    assert any("no parece" in e for e in _errores(Config(google_client_id="123", google_client_secret="s", _env_file=None)))


def test_redireccion_con_127_0_0_1_es_error():
    config = Config(
        google_client_id=ID, google_client_secret="s", google_redirect_uri="http://127.0.0.1:8000/auth/google/callback",
        _env_file=None,
    )
    assert any("127.0.0.1" in e for e in _errores(config))


def test_redireccion_con_otra_ruta_es_error():
    config = Config(google_client_id=ID, google_client_secret="s", google_redirect_uri="http://localhost:8000/callback", _env_file=None)
    assert any("debe terminar" in e for e in _errores(config))


def test_http_fuera_de_localhost_es_error():
    config = Config(
        google_client_id=ID, google_client_secret="s", google_redirect_uri="http://ideator.cl/auth/google/callback",
        frontend_url="http://ideator.cl", _env_file=None,
    )
    assert any("https" in e for e in _errores(config))


def test_revisar_red_con_google_simulado():
    ok = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"keys": [{"kid": "1"}]})))
    assert revisar_red(ok).nivel == "ok"
    caido = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    assert revisar_red(caido).nivel == "error"


def test_main_devuelve_1_si_hay_errores(monkeypatch, capsys):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.setattr("app.verificar_sso.Config", lambda: Config(google_client_id=None, _env_file=None))
    assert main(["--sin-red"]) == 1
    assert "error(es) que corregir" in capsys.readouterr().out
