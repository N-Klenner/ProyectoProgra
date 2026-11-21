import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.seguridad import COOKIE_SESION
from app.sso_google import MARGEN_RELOJ_S, DatosGoogle, ErrorSSO, ProveedorGoogle, generar_pkce

from conftest import FRONT, parametros


def _iniciar(cliente):
    r = cliente.get("/auth/google/login", follow_redirects=False)
    assert r.status_code == 302
    return parametros(r.headers["location"])


def test_login_redirige_a_google_con_state_nonce_y_pkce(nuevo_cliente):
    cliente = nuevo_cliente()
    datos = _iniciar(cliente)
    assert datos["state"] and datos["nonce"] and datos["code_challenge"]
    assert "ideator_oauth" in cliente.cookies


def test_callback_crea_cuenta_y_abre_sesion(nuevo_cliente, google):
    cliente = nuevo_cliente()
    datos = _iniciar(cliente)
    google.siguiente = DatosGoogle(subject="g-123", email="Carla@Gmail.com", email_verificado=True, nombre="Carla")
    r = cliente.get(f"/auth/google/callback?code=abc&state={datos['state']}", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == FRONT
    assert google.recibido["nonce"] == datos["nonce"]
    yo = cliente.get("/auth/me").json()
    assert yo["email"] == "carla@gmail.com"
    assert yo["proveedores"] == ["google"]
    assert yo["tiene_password"] is False


def test_segundo_login_con_google_usa_la_misma_cuenta(nuevo_cliente, google):
    google.siguiente = DatosGoogle(subject="g-1", email="c@gmail.com", email_verificado=True, nombre="C")
    ids = []
    for _ in range(2):
        cliente = nuevo_cliente()
        estado = _iniciar(cliente)["state"]
        cliente.get(f"/auth/google/callback?code=x&state={estado}", follow_redirects=False)
        ids.append(cliente.get("/auth/me").json()["id"])
    assert ids[0] == ids[1]


def test_vincula_google_a_una_cuenta_con_password_del_mismo_email(ana, nuevo_cliente, google):
    """T89: antes respondía sso_email_en_uso; ahora entra a la MISMA cuenta y la deja con ambos métodos."""
    cliente = nuevo_cliente()
    estado = _iniciar(cliente)["state"]
    google.siguiente = DatosGoogle(subject="g-ana", email="Ana@Ejemplo.cl", email_verificado=True, nombre="Ana")
    r = cliente.get(f"/auth/google/callback?code=x&state={estado}", follow_redirects=False)
    assert r.headers["location"] == FRONT
    yo = cliente.get("/auth/me").json()
    assert yo["id"] == ana.usuario["id"]
    assert yo["tiene_password"] is True and yo["proveedores"] == ["google"]


@pytest.mark.parametrize(
    "consulta, esperado",
    [
        ("code=x&state=otro", "sso_estado_invalido"),
        ("state=ESTADO", "sso_estado_invalido"),
        ("error=access_denied", "sso_cancelado"),
    ],
)
def test_callback_rechaza_state_invalido_o_cancelado(nuevo_cliente, google, consulta, esperado):
    cliente = nuevo_cliente()
    estado = _iniciar(cliente)["state"]
    google.siguiente = DatosGoogle(subject="g", email="x@gmail.com", email_verificado=True, nombre=None)
    r = cliente.get(f"/auth/google/callback?{consulta.replace('ESTADO', estado)}", follow_redirects=False)
    assert r.headers["location"] == f"{FRONT}/login?error={esperado}"
    assert COOKIE_SESION not in cliente.cookies


def test_callback_sin_cookie_de_estado_es_rechazado(nuevo_cliente, google):
    google.siguiente = DatosGoogle(subject="g", email="x@gmail.com", email_verificado=True, nombre=None)
    r = nuevo_cliente().get("/auth/google/callback?code=x&state=cualquiera", follow_redirects=False)
    assert r.headers["location"] == f"{FRONT}/login?error=sso_estado_invalido"


def test_email_no_verificado_y_codigo_rechazado(nuevo_cliente, google):
    cliente = nuevo_cliente()
    estado = _iniciar(cliente)["state"]
    google.siguiente = DatosGoogle(subject="g", email="x@gmail.com", email_verificado=False, nombre=None)
    r = cliente.get(f"/auth/google/callback?code=x&state={estado}", follow_redirects=False)
    assert r.headers["location"].endswith("error=sso_email_no_verificado")

    estado = _iniciar(cliente)["state"]
    google.siguiente = None
    r = cliente.get(f"/auth/google/callback?code=x&state={estado}", follow_redirects=False)
    assert r.headers["location"].endswith("error=sso_fallido")


def test_sso_sin_configurar_es_503(app, nuevo_cliente):
    app.state.proveedor_google = None
    r = nuevo_cliente().get("/auth/google/login", follow_redirects=False)
    assert r.status_code == 503
    assert r.json()["error"]["codigo"] == "SSO_NO_CONFIGURADO"


# --- Proveedor real con Google simulado (sin internet) -----------------------------------------


class _ClaveFirma:
    def __init__(self, clave):
        self.key = clave


class _JwksFalso:
    def __init__(self, clave_publica):
        self.clave = clave_publica

    def get_signing_key_from_jwt(self, _token):
        return _ClaveFirma(self.clave)


@pytest.fixture
def claves():
    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return privada, privada.public_key()


def _id_token(privada, **cambios):
    datos = {
        "iss": "https://accounts.google.com",
        "aud": "cliente-123",
        "sub": "g-999",
        "email": "dana@gmail.com",
        "email_verified": True,
        "name": "Dana",
        "nonce": "n-1",
        "iat": int(time.time()),
        "exp": int(time.time()) + 300,
    }
    datos.update(cambios)
    return jwt.encode(datos, privada, algorithm="RS256")


def _proveedor(claves, id_token, estado_http=200):
    recibido = {}

    def manejador(request: httpx.Request):
        recibido["cuerpo"] = dict(httpx.QueryParams(request.content.decode()))
        return httpx.Response(estado_http, json={"id_token": id_token, "access_token": "a"})

    proveedor = ProveedorGoogle(
        "cliente-123", "secreto", "http://api/auth/google/callback",
        cliente_http=httpx.Client(transport=httpx.MockTransport(manejador)),
        cliente_jwks=_JwksFalso(claves[1]),
    )
    return proveedor, recibido


def test_proveedor_valida_id_token_y_envia_pkce(claves):
    proveedor, recibido = _proveedor(claves, _id_token(claves[0]))
    datos = proveedor.intercambiar_codigo("codigo", "verificador", "n-1")
    assert datos == DatosGoogle(subject="g-999", email="dana@gmail.com", email_verificado=True, nombre="Dana")
    assert recibido["cuerpo"]["code_verifier"] == "verificador"
    assert recibido["cuerpo"]["grant_type"] == "authorization_code"


@pytest.mark.parametrize(
    "cambios",
    [{"aud": "otra-app"}, {"iss": "https://malicioso.test"}, {"nonce": "otro"}, {"exp": int(time.time()) - MARGEN_RELOJ_S - 10}],
)
def test_proveedor_rechaza_id_token_invalido(claves, cambios):
    proveedor, _ = _proveedor(claves, _id_token(claves[0], **cambios))
    with pytest.raises(ErrorSSO):
        proveedor.intercambiar_codigo("codigo", "v", "n-1")


def test_proveedor_rechaza_firma_de_otra_clave(claves):
    otra = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    proveedor, _ = _proveedor(claves, _id_token(otra))
    with pytest.raises(ErrorSSO):
        proveedor.intercambiar_codigo("codigo", "v", "n-1")


def test_proveedor_rechaza_codigo_invalido(claves):
    proveedor, _ = _proveedor(claves, "", estado_http=400)
    with pytest.raises(ErrorSSO):
        proveedor.intercambiar_codigo("codigo", "v", "n-1")


def test_pkce_s256():
    import base64
    import hashlib

    verificador, desafio = generar_pkce()
    esperado = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    assert desafio == esperado and 43 <= len(verificador) <= 128
    assert json.dumps(desafio)  # es texto seguro para URL


def test_disponibilidad_del_sso(app, nuevo_cliente):
    cliente = nuevo_cliente()
    assert cliente.get("/auth/google/disponible").json() == {"disponible": True}
    app.state.proveedor_google = None
    assert cliente.get("/auth/google/disponible").json() == {"disponible": False}
