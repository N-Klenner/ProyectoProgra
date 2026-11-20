"""T89: Google y contraseña quedan vinculados a la misma cuenta, con la misma prioridad."""

from app.seguridad import COOKIE_SESION
from app.sso_google import DatosGoogle

from conftest import FRONT, parametros

PASSWORD_ANA = "clave-segura-1"


def _entrar_con_google(cliente, google, datos: DatosGoogle):
    r = cliente.get("/auth/google/login", follow_redirects=False)
    estado = parametros(r.headers["location"])["state"]
    google.siguiente = datos
    return cliente.get(f"/auth/google/callback?code=x&state={estado}", follow_redirects=False)


def _google_de_ana(subject="g-ana"):
    return DatosGoogle(subject=subject, email="ana@ejemplo.cl", email_verificado=True, nombre="Ana G.")


def test_cuenta_con_password_luego_entra_con_google_y_sigue_entrando_con_ambos(ana, nuevo_cliente, google):
    r = _entrar_con_google(nuevo_cliente(), google, _google_de_ana())
    assert r.headers["location"] == FRONT

    # Después de vincular: la contraseña sigue funcionando y Google también, siempre la misma cuenta.
    con_password = nuevo_cliente()
    r = con_password.post("/auth/login", json={"email": "ana@ejemplo.cl", "password": PASSWORD_ANA})
    assert r.status_code == 200 and r.json()["id"] == ana.usuario["id"]
    assert r.json()["proveedores"] == ["google"] and r.json()["tiene_password"] is True

    con_google = nuevo_cliente()
    _entrar_con_google(con_google, google, _google_de_ana())
    assert con_google.get("/auth/me").json()["id"] == ana.usuario["id"]


def test_vincular_conserva_los_proyectos_y_el_nombre(ana, proyecto, nuevo_cliente, google):
    cliente = nuevo_cliente()
    _entrar_con_google(cliente, google, _google_de_ana())
    assert cliente.get("/auth/me").json()["nombre"] == "Ana"  # no se pisa con el nombre de Google
    ids = [p["id"] for p in cliente.get("/proyectos").json()]
    assert proyecto["id"] in ids


def test_no_vincula_si_google_no_verifico_el_email(ana, nuevo_cliente, google):
    cliente = nuevo_cliente()
    datos = DatosGoogle(subject="g-x", email="ana@ejemplo.cl", email_verificado=False, nombre=None)
    r = _entrar_con_google(cliente, google, datos)
    assert r.headers["location"].endswith("error=sso_email_no_verificado")
    assert COOKIE_SESION not in cliente.cookies
    yo = ana.get("/auth/me").json()
    assert yo["proveedores"] == []


def test_no_vincula_una_segunda_cuenta_de_google_con_el_mismo_email(ana, nuevo_cliente, google):
    _entrar_con_google(nuevo_cliente(), google, _google_de_ana("g-ana"))
    cliente = nuevo_cliente()
    r = _entrar_con_google(cliente, google, _google_de_ana("g-otra"))
    assert r.headers["location"] == f"{FRONT}/login?error=sso_otra_cuenta_google"
    assert COOKIE_SESION not in cliente.cookies


def test_cuenta_creada_con_google_agrega_password_y_entra_con_ambos(nuevo_cliente, google):
    cliente = nuevo_cliente()
    _entrar_con_google(cliente, google, DatosGoogle("g-c", "carla@gmail.com", True, "Carla"))
    assert cliente.post("/auth/login", json={"email": "carla@gmail.com", "password": "nueva-clave-1"}).status_code == 401

    r = cliente.post("/auth/password", json={"password_nueva": "nueva-clave-1"})
    assert r.status_code == 200, r.text
    assert r.json()["tiene_password"] is True and r.json()["proveedores"] == ["google"]
    assert cliente.get("/auth/me").status_code == 200  # el navegador actual sigue con sesión

    otro = nuevo_cliente()
    r = otro.post("/auth/login", json={"email": "carla@gmail.com", "password": "nueva-clave-1"})
    assert r.status_code == 200 and r.json()["id"] == cliente.get("/auth/me").json()["id"]
    google_de_nuevo = nuevo_cliente()
    _entrar_con_google(google_de_nuevo, google, DatosGoogle("g-c", "carla@gmail.com", True, "Carla"))
    assert google_de_nuevo.get("/auth/me").json()["id"] == r.json()["id"]


def test_registrarse_con_el_email_de_una_cuenta_de_google_sigue_rechazado(nuevo_cliente, google):
    """Registrarse no prueba que el email sea propio: no puede sumarse a una cuenta ajena."""
    _entrar_con_google(nuevo_cliente(), google, DatosGoogle("g-c", "carla@gmail.com", True, "Carla"))
    r = nuevo_cliente().post("/auth/registro", json={"email": "carla@gmail.com", "nombre": "X", "password": "otra-clave-1"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "EMAIL_EN_USO"


def test_cambiar_password_exige_la_actual_y_cierra_las_demas_sesiones(ana, nuevo_cliente):
    otra_sesion = nuevo_cliente()
    otra_sesion.post("/auth/login", json={"email": "ana@ejemplo.cl", "password": PASSWORD_ANA})

    r = ana.post("/auth/password", json={"password_nueva": "otra-clave-9"})
    assert r.status_code == 400 and r.json()["error"]["codigo"] == "PASSWORD_ACTUAL_INCORRECTA"
    r = ana.post("/auth/password", json={"password_actual": "mala", "password_nueva": "otra-clave-9"})
    assert r.status_code == 400

    r = ana.post("/auth/password", json={"password_actual": PASSWORD_ANA, "password_nueva": "otra-clave-9"})
    assert r.status_code == 200
    assert ana.get("/auth/me").status_code == 200
    assert otra_sesion.get("/auth/me").status_code == 401
    assert nuevo_cliente().post("/auth/login", json={"email": "ana@ejemplo.cl", "password": PASSWORD_ANA}).status_code == 401
    assert nuevo_cliente().post("/auth/login", json={"email": "ana@ejemplo.cl", "password": "otra-clave-9"}).status_code == 200


def test_password_requiere_sesion_y_largo_minimo(ana, nuevo_cliente):
    assert nuevo_cliente().post("/auth/password", json={"password_nueva": "nueva-clave-1"}).status_code == 401
    r = ana.post("/auth/password", json={"password_actual": PASSWORD_ANA, "password_nueva": "corta"})
    assert r.status_code == 422


def test_con_sesion_de_google_cambia_la_password_sin_pedir_la_actual(ana, nuevo_cliente, google):
    """Quien entró con Google probó ser dueña del email: puede reemplazar una contraseña que no recuerda
    (o que puso otra persona) y eso cierra las sesiones abiertas con la contraseña anterior."""
    con_google = nuevo_cliente()
    _entrar_con_google(con_google, google, _google_de_ana())
    assert con_google.get("/auth/me").json()["sesion_con_google"] is True
    assert ana.get("/auth/me").json()["sesion_con_google"] is False
    r = con_google.post("/auth/password", json={"password_nueva": "recuperada-1"})
    assert r.status_code == 200, r.text
    assert ana.get("/auth/me").status_code == 401  # la sesión abierta con la contraseña vieja se cierra
    assert con_google.get("/auth/me").status_code == 200
    # La cookie nueva sigue marcada como sesión de Google
    assert con_google.post("/auth/password", json={"password_nueva": "recuperada-2"}).status_code == 200
    assert nuevo_cliente().post("/auth/login", json={"email": "ana@ejemplo.cl", "password": "recuperada-2"}).status_code == 200
