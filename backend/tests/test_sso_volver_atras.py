"""T93: si la persona va a Google y vuelve atrás sin elegir cuenta, no queda ninguna sesión.

Nunca existe una sesión sin una cuenta con correo verificado: solo el callback exitoso la abre.
"""

from app.seguridad import COOKIE_SESION
from app.sso_google import DatosGoogle

from conftest import FRONT, parametros

DATOS = DatosGoogle(subject="g-1", email="carla@gmail.com", email_verificado=True, nombre="Carla")


def _iniciar(cliente):
    r = cliente.get("/auth/google/login", follow_redirects=False)
    assert r.status_code == 302
    return r, parametros(r.headers["location"])["state"]


def _sin_sesion(cliente):
    r = cliente.get("/auth/me")
    assert r.status_code == 401, r.text
    assert COOKIE_SESION not in cliente.cookies


def test_ir_a_google_y_volver_atras_no_abre_sesion(nuevo_cliente, google):
    cliente = nuevo_cliente()
    _iniciar(cliente)
    google.siguiente = DATOS  # aunque Google "tuviera" una cuenta lista, sin callback no hay sesión
    _sin_sesion(cliente)


def test_empezar_con_google_cierra_la_sesion_anterior(ana):
    assert ana.get("/auth/me").status_code == 200
    r, _ = _iniciar(ana)
    assert any(c.startswith(f"{COOKIE_SESION}=") and "Max-Age=0" in c for c in r.headers.get_list("set-cookie"))
    _sin_sesion(ana)


def test_cancelar_en_google_no_deja_sesion(ana):
    _, estado = _iniciar(ana)
    r = ana.get(f"/auth/google/callback?error=access_denied&state={estado}", follow_redirects=False)
    assert r.headers["location"] == f"{FRONT}/login?error=sso_cancelado"
    _sin_sesion(ana)


def test_callback_sin_codigo_o_con_state_viejo_no_abre_sesion(nuevo_cliente, google):
    google.siguiente = DATOS
    cliente = nuevo_cliente()
    _, viejo = _iniciar(cliente)
    _iniciar(cliente)  # volvió atrás y empezó de nuevo: el state anterior ya no vale
    r = cliente.get(f"/auth/google/callback?code=abc&state={viejo}", follow_redirects=False)
    assert r.headers["location"] == f"{FRONT}/login?error=sso_estado_invalido"
    _sin_sesion(cliente)
    _, estado = _iniciar(cliente)
    r = cliente.get(f"/auth/google/callback?state={estado}", follow_redirects=False)
    assert r.headers["location"] == f"{FRONT}/login?error=sso_estado_invalido"
    _sin_sesion(cliente)


def test_el_callback_no_se_puede_repetir_desde_el_historial(nuevo_cliente, google):
    google.siguiente = DATOS
    cliente = nuevo_cliente()
    _, estado = _iniciar(cliente)
    assert cliente.get(f"/auth/google/callback?code=abc&state={estado}", follow_redirects=False).headers["location"] == FRONT
    assert "ideator_oauth" not in cliente.cookies
    assert cliente.post("/auth/logout").status_code == 204
    r = cliente.get(f"/auth/google/callback?code=abc&state={estado}", follow_redirects=False)
    assert r.headers["location"] == f"{FRONT}/login?error=sso_estado_invalido"
    _sin_sesion(cliente)


def test_google_sin_correo_no_abre_sesion(nuevo_cliente, google):
    google.siguiente = DatosGoogle(subject="g-2", email="", email_verificado=True, nombre=None)
    cliente = nuevo_cliente()
    _, estado = _iniciar(cliente)
    r = cliente.get(f"/auth/google/callback?code=abc&state={estado}", follow_redirects=False)
    assert r.headers["location"] == f"{FRONT}/login?error=sso_email_no_verificado"
    _sin_sesion(cliente)


def test_las_respuestas_de_auth_no_se_guardan_en_cache(nuevo_cliente, ana):
    assert ana.get("/auth/me").headers["cache-control"] == "no-store"
    assert nuevo_cliente().get("/auth/me").headers["cache-control"] == "no-store"
    r = nuevo_cliente().get("/auth/google/login", follow_redirects=False)
    assert r.headers["cache-control"] == "no-store"
    assert "no-store" not in ana.get("/health").headers.get("cache-control", "")


def test_el_login_completo_sigue_funcionando(nuevo_cliente, google):
    google.siguiente = DATOS
    cliente = nuevo_cliente()
    _, estado = _iniciar(cliente)
    r = cliente.get(f"/auth/google/callback?code=abc&state={estado}", follow_redirects=False)
    assert r.headers["location"] == FRONT
    yo = cliente.get("/auth/me").json()
    assert yo["email"] == "carla@gmail.com" and yo["nombre"] == "Carla"
