"""T121: entrar con Google, cerrar sesión y volver a entrar con Google.

Caso de Nico (21-11): el primer inicio de sesión con Google funcionó, cerró sesión y al volver a
entrar vio «Google rechazó el inicio de sesión». La causa no estaba en el flujo de cuentas sino en
la validación del id_token: sin tolerancia de reloj, si el reloj de la API (Docker en el notebook)
queda atrasado, el token de Google "todavía no es válido". Estas pruebas cubren el recorrido completo
con el proveedor real de Google simulado (firma RSA, nonce, PKCE) y el motivo que queda en el log.
"""

from __future__ import annotations

import logging
import time
from email.utils import formatdate

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.seguridad import COOKIE_SESION
from app.sso_google import MARGEN_RELOJ_S, DatosGoogle, ProveedorGoogle
from app.verificar_sso import revisar_reloj

from conftest import FRONT, parametros


class _Clave:
    def __init__(self, clave):
        self.key = clave


class _JwksFalso:
    def __init__(self, publica):
        self.publica = publica

    def get_signing_key_from_jwt(self, _token):
        return _Clave(self.publica)


class GoogleSimulado:
    """Hace de Google de verdad: guarda el nonce de cada redirección y firma un id_token con él.

    `desfase_s` simula la diferencia de reloj: positivo = Google va adelantado respecto de la API
    (o sea, el reloj de la API está atrasado)."""

    def __init__(self) -> None:
        self.privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.desfase_s = 0
        self.respuesta_error: tuple[int, dict] | None = None
        self.nonces: dict[str, str] = {}  # código -> nonce
        self.codigos_usados: set[str] = set()

    def proveedor(self) -> ProveedorGoogle:
        return ProveedorGoogle(
            "cliente-123",
            "secreto",
            "http://api.test/auth/google/callback",
            cliente_http=httpx.Client(transport=httpx.MockTransport(self._token)),
            cliente_jwks=_JwksFalso(self.privada.public_key()),
        )

    def autorizar(self, url_autorizacion: str, codigo: str) -> str:
        """La persona elige su cuenta en Google: Google recuerda el nonce y devuelve state + code."""
        datos = parametros(url_autorizacion)
        self.nonces[codigo] = datos["nonce"]
        return f"/auth/google/callback?code={codigo}&state={datos['state']}"

    def _token(self, request: httpx.Request) -> httpx.Response:
        if self.respuesta_error:
            estado, cuerpo = self.respuesta_error
            return httpx.Response(estado, json=cuerpo)
        codigo = dict(httpx.QueryParams(request.content.decode()))["code"]
        if codigo in self.codigos_usados:  # Google no acepta dos veces el mismo código
            return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Bad Request"})
        self.codigos_usados.add(codigo)
        ahora = int(time.time()) + self.desfase_s
        id_token = jwt.encode(
            {
                "iss": "https://accounts.google.com",
                "aud": "cliente-123",
                "sub": "g-nico",
                "email": "nico@gmail.com",
                "email_verified": True,
                "name": "Nico",
                "nonce": self.nonces[codigo],
                "iat": ahora,
                "exp": ahora + 3600,
            },
            self.privada,
            algorithm="RS256",
        )
        return httpx.Response(200, json={"id_token": id_token, "access_token": "a"})


@pytest.fixture(autouse=True)
def _log_sso_encendido():
    """Las pruebas de migraciones (fileConfig de Alembic) apagan los loggers ya creados; en la API real
    Alembic corre en otro proceso, antes de uvicorn, y no los toca."""
    registro = logging.getLogger("ideator.sso")
    apagado = registro.disabled
    registro.disabled = False
    yield
    registro.disabled = apagado


@pytest.fixture
def google_real(app) -> GoogleSimulado:
    simulado = GoogleSimulado()
    app.state.proveedor_google = simulado.proveedor()
    return simulado


def _entrar_con_google(cliente, google_real: GoogleSimulado, codigo: str):
    r = cliente.get("/auth/google/login", follow_redirects=False)
    assert r.status_code == 302
    return cliente.get(google_real.autorizar(r.headers["location"], codigo), follow_redirects=False)


def test_entrar_cerrar_sesion_y_volver_a_entrar_con_google(nuevo_cliente, google_real):
    cliente = nuevo_cliente()
    r = _entrar_con_google(cliente, google_real, "codigo-1")
    assert r.headers["location"] == FRONT
    primera = cliente.get("/auth/me").json()
    assert primera["email"] == "nico@gmail.com"

    assert cliente.post("/auth/logout").status_code == 204
    assert cliente.get("/auth/me").status_code == 401

    r = _entrar_con_google(cliente, google_real, "codigo-2")
    assert r.headers["location"] == FRONT, r.headers["location"]
    segunda = cliente.get("/auth/me").json()
    assert segunda["id"] == primera["id"]


def test_volver_a_entrar_varias_veces_y_desde_otro_navegador(nuevo_cliente, google_real):
    cliente = nuevo_cliente()
    ids = set()
    for vuelta in range(3):
        assert _entrar_con_google(cliente, google_real, f"c-{vuelta}").headers["location"] == FRONT
        ids.add(cliente.get("/auth/me").json()["id"])
        cliente.post("/auth/logout")
    otro = nuevo_cliente()
    assert _entrar_con_google(otro, google_real, "c-otro").headers["location"] == FRONT
    ids.add(otro.get("/auth/me").json()["id"])
    assert len(ids) == 1


def test_volver_a_entrar_con_google_si_la_cuenta_tambien_tiene_contrasena(nuevo_cliente, google_real):
    """Cuenta de Google a la que se le agregó contraseña (T89) y correo verificado (T118)."""
    cliente = nuevo_cliente()
    _entrar_con_google(cliente, google_real, "c-1")
    assert cliente.post("/auth/password", json={"password_nueva": "otra-clave-segura-9"}).status_code in (200, 204)
    cliente.post("/auth/logout")
    assert _entrar_con_google(cliente, google_real, "c-2").headers["location"] == FRONT
    assert cliente.get("/auth/me").json()["tiene_password"] is True


def test_reloj_de_la_api_atrasado_un_minuto_ya_no_rechaza_el_login(nuevo_cliente, google_real):
    """El caso de Nico: Docker en el notebook con el reloj atrasado tras suspenderlo."""
    google_real.desfase_s = 60
    cliente = nuevo_cliente()
    assert _entrar_con_google(cliente, google_real, "c-1").headers["location"] == FRONT
    cliente.post("/auth/logout")
    assert _entrar_con_google(cliente, google_real, "c-2").headers["location"] == FRONT


def test_reloj_muy_atrasado_falla_y_el_log_dice_por_que(nuevo_cliente, google_real, caplog):
    google_real.desfase_s = MARGEN_RELOJ_S + 120
    cliente = nuevo_cliente()
    with caplog.at_level(logging.WARNING, logger="ideator.sso"):
        r = _entrar_con_google(cliente, google_real, "c-1")
    assert r.headers["location"] == f"{FRONT}/login?error=sso_fallido"
    assert COOKIE_SESION not in cliente.cookies
    assert "reloj" in caplog.text and "atrasado" in caplog.text


def test_el_log_guarda_el_motivo_que_da_google(nuevo_cliente, google_real, caplog):
    google_real.respuesta_error = (401, {"error": "invalid_client", "error_description": "Unauthorized"})
    with caplog.at_level(logging.WARNING, logger="ideator.sso"):
        r = _entrar_con_google(nuevo_cliente(), google_real, "c-1")
    assert r.headers["location"].endswith("error=sso_fallido")
    assert "401" in caplog.text and "Unauthorized" in caplog.text


def test_un_callback_repetido_no_abre_sesion_y_queda_en_el_log(nuevo_cliente, google_real, caplog):
    cliente = nuevo_cliente()
    r = cliente.get("/auth/google/login", follow_redirects=False)
    vuelta = google_real.autorizar(r.headers["location"], "c-1")
    assert cliente.get(vuelta, follow_redirects=False).headers["location"] == FRONT
    with caplog.at_level(logging.WARNING, logger="ideator.sso"):
        r = cliente.get(vuelta, follow_redirects=False)  # atrás en el navegador: la cookie temporal ya se usó
    assert r.headers["location"].endswith("error=sso_estado_invalido")
    assert "cookie temporal" in caplog.text


def test_con_el_google_falso_tambien_se_puede_volver_a_entrar(nuevo_cliente, google):
    """Mismo recorrido con el Google falso de conftest (sin firmas), igual que el resto de las pruebas."""
    google.siguiente = DatosGoogle(subject="g-1", email="c@gmail.com", email_verificado=True, nombre="C")
    cliente = nuevo_cliente()
    for _ in range(2):
        estado = parametros(cliente.get("/auth/google/login", follow_redirects=False).headers["location"])["state"]
        r = cliente.get(f"/auth/google/callback?code=x&state={estado}", follow_redirects=False)
        assert r.headers["location"] == FRONT
        assert cliente.get("/auth/me").status_code == 200
        assert cliente.post("/auth/logout").status_code == 204


# --- revisar_reloj (python -m app.verificar_sso) ------------------------------------------------


def _google_con_hora(segundos: float) -> httpx.Client:
    fecha = formatdate(segundos, usegmt=True)
    return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, headers={"date": fecha}, json={"keys": [1]})))


def test_revisar_reloj_detecta_reloj_atrasado():
    ahora = time.time()
    assert revisar_reloj(_google_con_hora(ahora), ahora=ahora).nivel == "ok"
    assert revisar_reloj(_google_con_hora(ahora + 90), ahora=ahora).nivel == "aviso"
    atrasado = revisar_reloj(_google_con_hora(ahora + MARGEN_RELOJ_S + 60), ahora=ahora)
    assert atrasado.nivel == "error" and "atrasado" in atrasado.texto


def test_revisar_reloj_sin_red_solo_avisa():
    caido = httpx.Client(transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("sin red"))))
    assert revisar_reloj(caido).nivel == "aviso"


# --- T123: conexión con Google cortada (uno sí, uno no) -----------------------------------------


def test_conexion_cortada_con_google_se_reintenta_y_el_login_funciona(nuevo_cliente, google_real, app):
    """Caso de Nico con T121: un intento rechazado y el siguiente aceptado, alternando. La conexión a
    Google que quedaba abierta entre logins llegaba muerta (Docker en Windows + túnel)."""
    llamadas = {"n": 0}
    real = google_real._token

    def corta_la_primera(request):
        llamadas["n"] += 1
        if llamadas["n"] % 2 == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return real(request)

    proveedor = app.state.proveedor_google
    proveedor.cliente_http = httpx.Client(transport=httpx.MockTransport(corta_la_primera))
    cliente = nuevo_cliente()
    for vuelta in range(3):
        assert _entrar_con_google(cliente, google_real, f"c-{vuelta}").headers["location"] == FRONT
        assert cliente.post("/auth/logout").status_code == 204
    assert llamadas["n"] == 6  # cada login: un corte y un reintento que funciona


def test_google_inalcanzable_falla_con_el_motivo_en_el_log(nuevo_cliente, google_real, app, caplog):
    def sin_red(request):
        raise httpx.ConnectError("sin red")

    app.state.proveedor_google.cliente_http = httpx.Client(transport=httpx.MockTransport(sin_red))
    with caplog.at_level(logging.WARNING, logger="ideator.sso"):
        r = _entrar_con_google(nuevo_cliente(), google_real, "c-1")
    assert r.headers["location"].endswith("error=sso_fallido")
    assert "No se pudo contactar a Google (ConnectError" in caplog.text


def test_el_cliente_http_por_defecto_no_guarda_conexiones():
    proveedor = ProveedorGoogle("id", "s", "http://api.test/auth/google/callback")
    pool = proveedor.cliente_http._transport._pool
    assert pool._max_keepalive_connections == 0
